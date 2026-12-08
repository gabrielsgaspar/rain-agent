"""Golden tests for the R regression discontinuity backend (decision G1).

rd_sample has a known jump of 0.5 at a cutoff of 0, a uniform running variable, a smooth
covariate z and a covariate w that jumps only when asked to.
"""

from pathlib import Path

import pytest

from rain.data import add_dataset
from rain.estimate import run_spec
from rain.ledger import Ledger
from rain.ledger.schema import outcome_fields
from rain.synthetic import RD_DATASET, rd_sample

pytestmark = pytest.mark.needs_r
JUMP = 0.5
SEEDS = [1, 2, 3, 4, 5]


def _rd(project: Path, spec_extra: str = "", **sample) -> dict:
    path = rd_sample(project / RD_DATASET["path"], **sample)
    add_dataset(
        RD_DATASET["id"],
        path,
        use_restriction="public",
        roles=RD_DATASET["roles"],
        predetermined=RD_DATASET["predetermined"],
        root=project,
    )
    spec = project / "spec.toml"
    spec.write_text(
        '[spec]\nestimator = "rd"\noutcome = "y"\nrunning_variable = "x"\n'
        + spec_extra
        + f'\n[data]\ndataset = "{RD_DATASET["id"]}"\n',
        encoding="utf-8",
    )
    result = run_spec(spec, project)
    assert result.status == "ok", result.error
    return result.results


@pytest.mark.parametrize("seed", SEEDS)
def test_rd_recovers_the_known_jump(project, seed):
    rd = _rd(project, seed=seed, n=5000, jump=JUMP)["estimates"]["rd"]
    assert abs(rd["estimate"] - JUMP) < 4 * rd["se"]
    assert abs(rd["estimate"] - JUMP) < 0.1
    assert rd["ci_low"] < rd["ci_high"] and rd["h_left"] == rd["h_right"] > 0
    assert rd["n_left"] > 0 and rd["n_right"] > 0


@pytest.mark.parametrize("seed", SEEDS)
def test_density_test_passes_a_uniform_running_variable(project, seed):
    density = _rd(project, seed=seed)["diagnostics"]["density"]
    assert density["p_value"] > 0.05


@pytest.mark.parametrize("seed", SEEDS)
def test_density_test_rejects_bunching_above_the_cutoff(project, seed):
    density = _rd(project, seed=seed, bunching=0.8)["diagnostics"]["density"]
    assert density["p_value"] < 0.01


@pytest.mark.parametrize("seed", SEEDS)
def test_balance_passes_a_smooth_covariate_and_flags_a_jump(project, seed):
    results = _rd(project, 'predetermined = ["z", "w"]', seed=seed, covariate_jump=0.5)
    balance = results["diagnostics"]["balance"]
    assert balance["z"]["flagged"] is False and balance["z"]["p_value"] > 0.05
    assert balance["w"]["flagged"] is True and balance["w"]["p_value"] < 0.01
    assert abs(balance["w"]["estimate"] - 0.5) < 0.15
    assert results["diagnostics"]["balance_flagged"] == ["w"]


def test_a_placebo_cutoff_finds_no_jump_on_most_seeds(project):
    near_zero = []
    for seed in SEEDS:  # one project; registering the data again supersedes the last entry
        results = _rd(project, "placebo_cutoffs = [0.5, -0.5]", seed=seed)
        robustness = results["estimates"]["robustness"]
        assert robustness["placebo_1"]["side"] == "right"
        assert robustness["placebo_2"]["side"] == "left"
        for placebo in (robustness["placebo_1"], robustness["placebo_2"]):
            near_zero.append(abs(placebo["estimate"]) < 3 * placebo["se"])
    assert sum(near_zero) >= 8, near_zero  # most of 10 (5 seeds x 2 placebo cutoffs)


def test_robustness_bandwidths_scale_the_chosen_one(project):
    estimates = _rd(project)["estimates"]
    h = estimates["rd"]["h_left"]
    assert estimates["robustness"]["bandwidth_half"]["h_left"] == pytest.approx(h / 2)
    assert estimates["robustness"]["bandwidth_double"]["h_left"] == pytest.approx(2 * h)
    for check in ("bandwidth_half", "bandwidth_double"):
        assert abs(estimates["robustness"][check]["estimate"] - JUMP) < 0.15


def test_diagnostics_are_process_and_robustness_is_outcome(project):
    results = _rd(project, 'predetermined = ["z"]\nplacebo_cutoffs = [0.5]\ndonut = 0.02')
    ledger = Ledger(project)
    run = next(ledger.entries("run"))
    hidden = outcome_fields("run")
    assert "diagnostics" not in hidden and "rows" not in hidden
    assert "estimates" in hidden
    assert run["visibility"] == "outcome"
    body = run["body"]
    assert set(body["diagnostics"]) >= {"density", "balance", "near_cutoff", "donut"}
    assert set(body["estimates"]) == {"rd", "robustness"}
    assert set(body["estimates"]["robustness"]) == {
        "bandwidth_half",
        "bandwidth_double",
        "placebo_1",
    }
    # What the learner would see: process fields only, and nothing in them reads y.
    learner = {k: v for k, v in body.items() if k not in hidden}
    assert "robustness" not in str(learner) and '"rd"' not in str(learner)
    donut = body["diagnostics"]["donut"]
    assert donut["radius"] == 0.02 and 0.01 < donut["share_dropped"] < 0.03
    assert results["rows"]["dropped"]["donut"] == donut["dropped"]
    spec = ledger.get(run["links"]["spec"])["body"]
    assert spec["running_variable"] == "x" and spec["donut"] == 0.02
    assert spec["predetermined"] == ["z"] and spec["placebo_cutoffs"] == [0.5]


def test_covariates_and_cluster_are_used(project):
    results = _rd(project, 'covariates = ["z"]\ncluster = "g"', seed=2)
    rd = results["estimates"]["rd"]
    assert abs(rd["estimate"] - JUMP) < 0.1 and abs(rd["estimate"] - JUMP) < 4 * rd["se"]
    assert results["vcov"] == "cluster: g" and "covs = z" in results["formula"]


def test_rain_estimate_prints_an_rd_run(project, monkeypatch, capsys):
    from rain.cli.main import main

    _rd(project, 'predetermined = ["z"]\nplacebo_cutoffs = [0.5]')  # registers and writes spec
    monkeypatch.chdir(project)
    assert main(["estimate", "spec.toml"]) == 0
    out = capsys.readouterr().out
    assert "rd " in out and "  bandwidth_half" in out and "  placebo_1" in out
    assert "density test p = " in out and "balance flagged: none" in out


def test_a_fixed_bandwidth_is_used_and_counted(project):
    results = _rd(project, "bandwidth = 0.3")
    rd = results["estimates"]["rd"]
    assert rd["h_left"] == pytest.approx(0.3) and rd["bwselect"] == "fixed"
    near = results["diagnostics"]["near_cutoff"]
    assert near["source"] == "spec" and 600 < near["n_left"] < 900  # about 5,000 x 0.15
