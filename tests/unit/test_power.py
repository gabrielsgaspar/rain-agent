"""The power gate (M4): formulas, the marginal-moments read, the gate, `--share auto`."""

import csv
import math
import random
import statistics
from pathlib import Path

import pytest

import rain
from rain.cli.main import main
from rain.data import DataError, add_dataset, draw_split, marginal_moments, view
from rain.ledger import Ledger
from rain.power import (
    RD_KERNEL_CONSTANTS,
    PowerError,
    mde_from_se,
    run_power,
    se_cluster_diff_means,
    se_diff_means,
    se_rd_local_linear,
    z_multiplier,
)

Z_CRIT = statistics.NormalDist().inv_cdf(0.975)


def _var(xs):
    """Sample variance; statistics.variance is exact and too slow for 1,000 draws."""
    m = statistics.fmean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)


RULES_TOML = """[[kill_rules]]
id = "k1"
field = "estimates.d.se"
op = ">"
value = 0.5
says = "Too noisy."
"""


# --- Closed forms -----------------------------------------------------------------------------


def test_z_multiplier_is_2_80_at_the_defaults():
    assert z_multiplier() == pytest.approx(2.8016, abs=1e-4)
    assert mde_from_se(0.1) == pytest.approx(0.28016, abs=1e-5)


@pytest.mark.parametrize(
    ("name", "kernel"),
    [
        ("uniform", lambda u: 1.0),
        ("triangular", lambda u: 1 - u),
        ("epanechnikov", lambda u: 1 - u * u),
    ],
)
def test_rd_kernel_constants_by_quadrature(name, kernel):
    n = 20_000  # midpoint rule on [0, 1]
    us = [(i + 0.5) / n for i in range(n)]
    g = [[sum(u ** (j + k) * kernel(u) for u in us) / n for k in (0, 1)] for j in (0, 1)]
    ell = [[sum(u ** (j + k) * kernel(u) ** 2 for u in us) / n for k in (0, 1)] for j in (0, 1)]
    det = g[0][0] * g[1][1] - g[0][1] ** 2
    row = [g[1][1] / det, -g[0][1] / det]  # e1' G^-1
    c_k = sum(row[j] * ell[j][k] * row[k] for j in (0, 1) for k in (0, 1))
    assert c_k == pytest.approx(RD_KERNEL_CONSTANTS[name], rel=1e-4)


def _local_linear_intercept(xs, ys, h):
    """Triangular-kernel local linear fit at 0 from one side; returns the intercept."""
    w = [1 - abs(x) / h for x in xs]
    s0, s1, s2 = (
        sum(w),
        sum(wi * x for wi, x in zip(w, xs, strict=True)),
        sum(wi * x * x for wi, x in zip(w, xs, strict=True)),
    )
    t0, t1 = (
        sum(wi * y for wi, y in zip(w, ys, strict=True)),
        sum(wi * x * y for wi, x, y in zip(w, xs, ys, strict=True)),
    )
    return (s2 * t0 - s1 * t1) / (s0 * s2 - s1 * s1)


def test_rd_se_matches_simulation():
    """A sharp RD with a flat running variable: the formula's SE is the jump's real spread."""
    rng, h, sd, n_left, n_right = random.Random(7), 1.0, 2.0, 300, 200
    jumps = []
    for _ in range(1000):
        left = [-rng.random() * h for _ in range(n_left)]
        right = [rng.random() * h for _ in range(n_right)]
        y_left = [rng.gauss(0, sd) for _ in left]
        y_right = [rng.gauss(0, sd) for _ in right]
        jumps.append(
            _local_linear_intercept(right, y_right, h) - _local_linear_intercept(left, y_left, h)
        )
    assert statistics.stdev(jumps) == pytest.approx(
        se_rd_local_linear(sd, n_left, n_right, "triangular"), rel=0.07
    )


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_diff_means_mde_gives_80_percent_power(seed):
    """1,000 draws with a true effect equal to the predicted MDE reject about 80% of the time."""
    rng, sd, n1, n0 = random.Random(seed), 2.0, 150, 250
    mde = mde_from_se(se_diff_means(sd, n1, n0))
    rejected = 0
    for _ in range(1000):
        treated = [rng.gauss(mde, sd) for _ in range(n1)]
        control = [rng.gauss(0, sd) for _ in range(n0)]
        se = math.sqrt(_var(treated) / n1 + _var(control) / n0)
        rejected += abs(statistics.fmean(treated) - statistics.fmean(control)) / se > Z_CRIT
    assert 0.75 <= rejected / 1000 <= 0.85


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_clustered_diff_means_mde_gives_80_percent_power(seed):
    """Treatment by cluster, ICC 0.1: the design effect makes the MDE right (cluster means)."""
    rng, sd, icc, size, k1, k0 = random.Random(seed), 1.0, 0.1, 8, 60, 60
    mde = mde_from_se(se_cluster_diff_means(sd, k1 * size, k0 * size, size, icc))
    rejected = 0
    for _ in range(1000):

        def cluster_mean(effect):
            shared = rng.gauss(0, sd * math.sqrt(icc))
            noise = sd * math.sqrt(1 - icc)
            return effect + shared + statistics.fmean(rng.gauss(0, noise) for _ in range(size))

        treated = [cluster_mean(mde) for _ in range(k1)]
        control = [cluster_mean(0) for _ in range(k0)]
        se = math.sqrt(_var(treated) / k1 + _var(control) / k0)
        rejected += abs(statistics.fmean(treated) - statistics.fmean(control)) / se > Z_CRIT
    assert 0.75 <= rejected / 1000 <= 0.85


# --- Fixtures ---------------------------------------------------------------------------------


def write_trial(path: Path, *, n: int = 400, seed: int = 1, treat_share: float = 0.4) -> Path:
    """Units with a 0/1 treatment and an outcome strongly driven by it (y = 5 d + noise)."""
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["unit", "cluster", "d", "y", "x"])
        for i in range(n):
            d = 1 if i < treat_share * n else 0
            y = 5 * d + rng.gauss(0, 1) if rng.random() > 0.2 else 0.0
            writer.writerow([f"u{i:04d}", f"c{i // 8:03d}", d, f"{y:.6f}", rng.choice("AB")])
    return path


ROLES = {"outcome": ["y"], "treatment": ["d"], "covariate": ["x"], "id": ["unit", "cluster"]}


def register(root: Path, dataset: str = "trial", **kwargs) -> Path:
    path = write_trial(root / "data" / f"{dataset}.csv", **kwargs)
    add_dataset(
        dataset, path, use_restriction="public", roles=ROLES, predetermined=["x"], root=root
    )
    return path


def add_idea(root: Path, sesoi: float = 1.0, **body) -> str:
    body = {
        "question": "Does d move y?",
        "design_family": "rct",
        "outcome": "y",
        "datasets": ["trial"],
        "sesoi": {"value": sesoi, "source": "Smith (2020), table 2"},
        "kill_rules": [
            {"id": "k1", "field": "estimates.d.se", "op": ">", "value": 0.5, "says": "Too noisy."}
        ],
    } | body
    return rain.log("idea", body, root=root)


def power_spec(root: Path, idea: str | None = None, **power) -> Path:
    power = {"method": "diff_means", "sd": 1.0, "sd_source": "pre-period SD, Smith (2020)"} | power
    lines = [f"{k} = {v!r}".replace("'", '"') for k, v in power.items() if v is not None]
    text = f"""[spec]
estimator = "fe"
outcome = "y"
treatment = "d"
{f'idea = "{idea}"' if idea else ""}

[data]
dataset = "trial"

[power]
{chr(10).join(lines)}
"""
    path = root / "power.toml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def clock(monkeypatch):
    times = iter(f"2026-12-08T11:{m:02d}:00.000000Z" for m in range(1, 60))
    monkeypatch.setattr("rain.ledger.store.now_utc", lambda: next(times))


# --- The marginal-moments read ------------------------------------------------------------------


def test_marginal_moments_ignore_treatment(project):
    """y = 5 d + noise, so any statistic by treatment would move when d is shuffled."""
    path = register(project)
    first, read = marginal_moments("trial", "y", fit_columns=["d"], root=project)
    assert set(first) == {"n", "mean", "variance", "share_zero"}
    assert read["body"]["marginal_only"] is True and read["body"]["purpose"] == "power"
    with open(path, encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    shuffled = [r[2] for r in rows[1:]]
    random.Random(3).shuffle(shuffled)
    assert shuffled != [r[2] for r in rows[1:]]
    other = project / "data" / "shuffled.csv"
    with open(other, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(rows[0])
        writer.writerows(r[:2] + [d] + r[3:] for r, d in zip(rows[1:], shuffled, strict=True))
    add_dataset("shuffled", other, use_restriction="public", roles=ROLES, root=project)
    second, _ = marginal_moments("shuffled", "y", fit_columns=["d"], root=project)
    assert second == first


def test_marginal_moments_only_count_fit_rows(project):
    path = register(project)
    text = path.read_text(encoding="utf-8").splitlines()
    text[1] = ",".join(["u9999", "c999", "", "1000000", "A"])  # no treatment: not a fit row
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    add_dataset("trial", path, use_restriction="public", roles=ROLES, root=project)
    stats, _ = marginal_moments("trial", "y", fit_columns=["d"], root=project)
    assert stats["n"] == 399 and stats["mean"] < 10


def test_a_kill_rule_after_a_marginal_read_is_not_post_hoc(project, clock):
    register(project)
    marginal_moments("trial", "y", fit_columns=["d"], root=project)
    idea = Ledger(project).get(add_idea(project))
    assert idea["body"]["post_hoc"] is False
    assert idea["body"]["kill_rules"][0]["post_hoc"] is False


def test_a_kill_rule_after_an_ordinary_read_is_post_hoc(project, clock):
    register(project)
    view("trial", ["y"], "power", root=project)  # a view serves values: a look
    idea = Ledger(project).get(add_idea(project))
    assert idea["body"]["post_hoc"] is True
    assert idea["body"]["kill_rules"][0]["post_hoc"] is True


def test_marginal_reads_still_count_as_looks(project):
    from rain.credibility import count

    register(project)
    marginal_moments("trial", "y", root=project)
    assert count(list(Ledger(project).entries()), "trial", "y")["looks"] == {"all": 1}


def test_a_self_reported_read_cannot_claim_marginal_only(project, tmp_path):
    register(project)
    body = {
        "dataset": "trial",
        "columns": {"outcome": ["y"]},
        "row_scope": "all",
        "purpose": "power",
        "kernel_mediated": True,
        "marginal_only": True,
    }
    with pytest.raises(ValueError, match="cannot set marginal_only"):
        rain.log("read", body, root=project)
    path = tmp_path / "read.json"
    path.write_text(__import__("json").dumps(body), encoding="utf-8")
    assert main(["--root", str(project), "log", "read", "--body", str(path)]) == 1


def test_register_first_refuses_marginal_reads(project_in):
    root = project_in("register_first")
    register(root)
    with pytest.raises(DataError, match="register_first mode: a power check reads no outcome"):
        marginal_moments("trial", "y", root=root)
    idea = add_idea(root)
    with pytest.raises(DataError, match="register_first"):
        run_power(power_spec(root, idea, sd=None, sd_source=None), root)
    run = run_power(power_spec(root, idea), root)  # stated values with a source work
    assert run["body"]["power"]["inputs"]["outcome_moments"] == "stated"
    assert not [
        r for r in Ledger(root).entries("read") if r["body"].get("columns", {}).get("outcome")
    ]


# --- rain power and the gate ----------------------------------------------------------------------


def test_power_run_records_the_check(project):
    register(project)
    idea = add_idea(project)
    run = run_power(power_spec(project, idea), project)
    p = run["body"]["power"]
    assert run["body"]["kind"] == "power" and run["links"]["idea"] == idea
    assert p["inputs"]["n1"] == 160 and p["inputs"]["n0"] == 240
    assert p["se"] == pytest.approx(se_diff_means(1.0, 160, 240))
    assert p["mde"] == pytest.approx(z_multiplier() * p["se"]) and p["bar"] == pytest.approx(0.8)
    assert p["passed"] is True and run["body"]["status"] == "ok"
    assert run["body"]["kill_rules"][0]["reads_outcome"] is False
    read = Ledger(project).get(run["links"]["read"])
    assert read["body"]["columns"] == {
        "outcome": [],
        "treatment": ["d"],
        "covariate": [],
        "id": [],
        "other": [],
    }


def test_power_with_marginal_moments_and_cluster_design(project):
    register(project)
    spec = power_spec(
        project,
        sesoi=2.0,
        sesoi_source="a policy threshold",
        method="cluster_diff_means",
        sd=None,
        sd_source=None,
        icc=0.05,
        icc_source="Smith (2020)",
    )
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            'treatment = "d"', 'treatment = "d"\ncluster = "cluster"'
        ),
        encoding="utf-8",
    )
    run = run_power(spec, project)
    p = run["body"]["power"]
    assert p["inputs"]["outcome_moments"] == "marginal" and p["inputs"]["cluster_size"] == 8
    assert len(run["links"]["read"]) == 2
    marginal = Ledger(project).get(run["links"]["read"][1])
    assert marginal["body"]["marginal_only"] is True


def test_power_refuses_values_without_a_source(project):
    register(project)
    with pytest.raises(PowerError, match="sd_source"):
        run_power(power_spec(project, sesoi=1.0, sesoi_source="x", sd_source=None), project)
    with pytest.raises(PowerError, match="unknown keys"):
        run_power(power_spec(project, sesoi=1.0, sesoi_source="x", sd_sorce="typo"), project)
    idea = add_idea(project)
    with pytest.raises(PowerError, match="idea's SESOI"):
        run_power(power_spec(project, idea, sesoi=0.1, sesoi_source="x"), project)


def _status(root, idea, status="exploring", reason="power is fine"):
    return main(["--root", str(root), "idea", "status", idea, status, "--reason", reason])


def test_exploring_is_refused_without_a_passing_power_run(project, capsys):
    register(project)
    idea = add_idea(project, sesoi=0.1)
    assert _status(project, idea) == 1
    assert "no power check" in capsys.readouterr().err
    run_power(power_spec(project, idea), project)  # MDE about 0.29, bar 0.08: fails
    assert _status(project, idea) == 1
    assert "failed: MDE" in capsys.readouterr().err
    body = {"target": idea, "to": "exploring", "reason": "sneaking past"}
    with pytest.raises(PowerError, match="power gate"):
        rain.log("status_change", body, root=project)  # every route is gated
    assert not list(Ledger(project).entries("status_change"))


def test_exploring_passes_with_a_passing_power_run(project, capsys):
    register(project)
    idea = add_idea(project, sesoi=1.0)
    run_power(power_spec(project, idea), project)
    assert _status(project, idea) == 0
    change = list(Ledger(project).entries("status_change"))[-1]["body"]
    assert change["from"] == "proposed" and change["to"] == "exploring"
    assert main(["--root", str(project), "idea", "list"]) == 0
    assert "exploring" in capsys.readouterr().out


def test_exploring_passes_with_a_human_override(project):
    register(project)
    idea = add_idea(project, sesoi=0.1)
    run_power(power_spec(project, idea), project)  # fails
    rain.log(
        "decision",
        {"kind": "power_override", "what": "Pilot; power is not the point", "by": "gabriel"},
        links={"idea": idea},
        root=project,
    )
    assert _status(project, idea) == 0


def test_an_agent_cannot_override_the_power_gate(project, monkeypatch, capsys):
    register(project)
    idea = add_idea(project, sesoi=0.1)
    monkeypatch.setenv("RAIN_ACTOR_KIND", "agent")
    with pytest.raises(PowerError, match="needs a human"):
        rain.log(
            "decision",
            {"kind": "power_override", "what": "trust me", "by": "explorer"},
            links={"idea": idea},
            root=project,
        )
    assert _status(project, idea) == 1
    assert "power gate" in capsys.readouterr().err


def test_a_power_run_cannot_be_written_by_hand(project):
    register(project)
    idea = add_idea(project, sesoi=0.1)
    forged = {
        "kind": "power",
        "status": "ok",
        "kernel_mediated": True,
        "power": {
            "method": "published_se",
            "se": 0.01,
            "mde": 0.03,
            "sesoi": {},
            "margin": 0.8,
            "passed": True,
        },
    }
    with pytest.raises(ValueError, match="only by rain power"):
        rain.log("run", forged, links={"idea": idea}, root=project)
    with pytest.raises(ValueError, match="only by rain power"):
        rain.log_run(kind="power", links={"idea": idea}, root=project)
    assert _status(project, idea) == 1


def test_an_override_written_outside_the_kernel_by_an_agent_does_not_count(project):
    """A forged file is caught by `rain verify`; the gate still ignores non-human overrides."""
    from rain.ledger.envelope import make_entry
    from rain.power import gate_problem

    register(project)
    idea = add_idea(project, sesoi=0.1)
    forged = make_entry(
        "decision",
        {"kind": "power_override", "what": "trust me", "by": "explorer"},
        root=project,
        actor={"kind": "agent"},
        links={"idea": idea},
    )
    Ledger(project).write(forged)
    assert "no power check" in gate_problem(list(Ledger(project).entries()), idea, "look_logging")


def test_idea_cli_add_and_show(project, capsys):
    register(project)
    rules = project / "rules.toml"
    rules.write_text(RULES_TOML, encoding="utf-8")
    args = ["--root", str(project), "idea", "add", "--question", "Does d move y?", "--design"]
    args += ["rct", "--sesoi", "1.0", "--sesoi-source", "Smith (2020)", "--kill-rules", str(rules)]
    assert main([*args, "--dataset", "trial", "--outcome", "y"]) == 0
    idea = list(Ledger(project).entries("idea"))[-1]
    assert idea["body"]["kill_rules"][0]["reads_outcome"] is True
    assert idea["body"]["credibility_mode"] == "look_logging"
    capsys.readouterr()
    assert main(["--root", str(project), "power", str(power_spec(project, idea["id"]))]) == 0
    out = capsys.readouterr().out
    assert "PASS" in out and "SESOI 1 (source: Smith (2020))" in out
    assert "margin 0.8, so the bar is 0.8" in out and "n1: 160" in out
    assert main(["--root", str(project), "idea", "show", idea["id"]]) == 0
    assert "diff_means" in capsys.readouterr().out


# --- Split mode: --share auto, and the confirmation part ----------------------------------------


def test_share_auto_picks_the_largest_share_that_keeps_the_confirmation_mde(project_in):
    root = project_in("split")
    register(root, n=1000, treat_share=0.5)
    idea = add_idea(root, sesoi=0.28)  # bar 0.224
    run = run_power(power_spec(root, idea), root)  # all rows: no split yet
    mde = z_multiplier() * se_diff_means(1.0, 500, 500)
    p = run["body"]["power"]
    assert p["basis"] == "all" and p["mde"] == pytest.approx(mde)
    expected = math.floor((1 - (mde / 0.224) ** 2) * 100) / 100
    assert expected == 0.37
    split = draw_split("trial", unit="unit", share="auto", idea=idea, seed=1, root=root)
    assert split["body"]["details"]["share"] == expected
    assert split["body"]["details"]["share_from"]["power_run"] == run["id"]
    # the confirmation part's MDE at that share is at or below the bar; one point more is not
    assert mde / math.sqrt(1 - expected) <= 0.224 < mde / math.sqrt(1 - expected - 0.01)

    # In split mode a check on all rows does not open exploring: the confirmation part decides.
    assert _status(root, idea) == 1
    noisy = run_power(power_spec(root, idea, sd=None, sd_source=None), root)  # marginal: allowed
    q = noisy["body"]["power"]
    assert q["basis"] == "confirmation" and q["row_scope"] == "exploration"
    assert q["mde"] == pytest.approx(q["mde_exploration"] * math.sqrt(0.37 / 0.63))
    assert q["passed"] is False and _status(root, idea) == 1  # y = 5 d + noise: large variance
    quiet = run_power(power_spec(root, idea, sd=0.5), root)
    assert quiet["body"]["power"]["passed"] is True and _status(root, idea) == 0


def test_share_auto_refuses_when_no_share_works(project_in, capsys):
    root = project_in("split")
    register(root, n=1000, treat_share=0.5)
    idea = add_idea(root, sesoi=0.2)  # bar 0.16, MDE on all rows about 0.18
    run_power(power_spec(root, idea), root)
    with pytest.raises(
        PowerError, match="split mode does not fit.*register_first is the alternative"
    ):
        draw_split("trial", unit="unit", share="auto", idea=idea, seed=1, root=root)
    split = ["--root", str(root), "split", "--dataset", "trial", "--unit", "unit", "--seed", "1"]
    assert main([*split, "--share", "auto", "--idea", idea]) == 1
    assert "register_first" in capsys.readouterr().err
    assert not [e for e in Ledger(root).entries("decision") if e["body"].get("kind") == "split"]


def test_share_auto_needs_a_power_run_on_all_rows(project_in):
    root = project_in("split")
    register(root)
    idea = add_idea(root)
    with pytest.raises(PowerError, match="needs a power check"):
        draw_split("trial", unit="unit", share="auto", idea=idea, seed=1, root=root)


def test_split_mode_refuses_marginal_reads_before_the_split(project_in):
    root = project_in("split")
    register(root)
    with pytest.raises(DataError, match="before its split"):
        marginal_moments("trial", "y", root=root)
