"""The power gate (milestone M4): no idea starts exploring until a power check, computed
without reading any treatment-outcome contrast, shows the design could detect the smallest
effect worth knowing (lesson 1; terrain's R-POWER).

    MDE = (z_{1 - alpha/2} + z_{target}) x SE        the gate passes when MDE <= margin x SESOI

with alpha, target and margin from ``rain.toml`` [power] (0.05, 0.80, 0.8).

The SE comes from one of two routes, both from inputs a power check may use: counts and
non-outcome columns (through a data view), a variance or base rate stated with a source, a
published standard error, and, where the mode allows, the outcome's *marginal* moments on
the rows the model will fit (``rain.data.marginal_moments``; never in register_first mode).

1. Closed forms: difference in means, clustered difference in means (Kish design effect),
   local-linear RD, a published SE. Ported from research-terrain ``src/terrain/power.py``.
2. Simulation through the real backend: the outcome is replaced by noise draws matched to
   the marginal (or stated) moments, the actual estimator runs on the real design once per
   draw (50 by default), and the median SE is used. It works for any estimator that
   defines ``rain_fit`` in R (``backends/r/draws.R``).

Every check is a ``run`` entry of kind ``power`` whose kill rule has ``reads_outcome:
false``. The ledger refuses a ``status_change`` of an idea to ``exploring`` unless the
latest eligible power run passed, or a human wrote a ``decision`` of kind ``power_override``
for that idea (``Ledger.add`` calls :func:`gate_problem`).
"""

from __future__ import annotations

import csv
import math
import random
import statistics
import tomllib
from pathlib import Path
from statistics import NormalDist
from typing import Any

__all__ = [
    "PowerError",
    "auto_share",
    "design_effect",
    "gate_problem",
    "mde_from_se",
    "run_power",
    "se_cluster_diff_means",
    "se_diff_means",
    "se_rd_local_linear",
    "z_multiplier",
]

METHODS = ("diff_means", "cluster_diff_means", "rd_local_linear", "published_se", "simulation")
POWER_KEYS = {
    "method",
    "sesoi",
    "sesoi_source",
    "sesoi_unit",
    "sd",
    "sd_source",
    "mean",
    "share_zero",
    "icc",
    "icc_source",
    "se",
    "se_source",
    "running",
    "cutoff",
    "bandwidth",
    "kernel",
    "draws",
    "seed",
}
DRAWS = 50
OVERRIDE = "power_override"

# Variance constants of a local linear estimate at a boundary point, for a kernel K on
# [0, 1]: C_K = e1' G^-1 L G^-1 e1, G_jk = int u^(j+k) K(u) du, L_jk = int u^(j+k) K(u)^2 du.
# Uniform 4, triangular 24/5, Epanechnikov 56832/12635 (Fan and Gijbels 1996, ch. 3;
# Cattaneo, Idrobo and Titiunik 2020). tests/unit/test_power.py checks them by quadrature.
RD_KERNEL_CONSTANTS: dict[str, float] = {
    "uniform": 4.0,
    "triangular": 24.0 / 5.0,
    "epanechnikov": 56832.0 / 12635.0,
}


class PowerError(ValueError):
    """A power check cannot run, or the gate refuses. The message says why."""


# --- Closed forms (from research-terrain src/terrain/power.py) ------------------------------


def _positive(name: str, value: float) -> None:
    if not (value > 0 and math.isfinite(value)):
        raise PowerError(f"{name} must be a positive finite number, got {value!r}")


def z_multiplier(alpha: float = 0.05, power: float = 0.80) -> float:
    """z_{1 - alpha/2} + z_{power}: about 2.80 at the defaults (Bloom 1995)."""
    if not 0 < alpha < 1 or not 0 < power < 1:
        raise PowerError(f"alpha and power must be in (0, 1), got {alpha!r} and {power!r}")
    return NormalDist().inv_cdf(1 - alpha / 2) + NormalDist().inv_cdf(power)


def mde_from_se(se: float, alpha: float = 0.05, power: float = 0.80) -> float:
    _positive("se", se)
    return z_multiplier(alpha, power) * se


def se_diff_means(sd: float, n1: int, n0: int) -> float:
    """SE of a difference in means between two independent groups of unequal size:
    sd * sqrt(1/n1 + 1/n0), with sd the outcome's standard deviation."""
    _positive("sd", sd)
    _positive("n1", n1)
    _positive("n0", n0)
    return sd * math.sqrt(1 / n1 + 1 / n0)


def design_effect(cluster_size: float, icc: float) -> float:
    """Kish's design effect for clusters of (mean) size m: 1 + (m - 1) * icc."""
    if not (cluster_size >= 1 and math.isfinite(cluster_size)):
        raise PowerError(f"cluster_size must be at least 1, got {cluster_size!r}")
    if not 0 <= icc <= 1:
        raise PowerError(f"icc must be in [0, 1], got {icc!r}")
    return 1 + (cluster_size - 1) * icc


def se_cluster_diff_means(sd: float, n1: int, n0: int, cluster_size: float, icc: float) -> float:
    """SE of a difference in means when treatment is assigned by cluster: the unclustered SE
    times the square root of the design effect. ``n1`` and ``n0`` count units, not clusters.
    """
    return se_diff_means(sd, n1, n0) * math.sqrt(design_effect(cluster_size, icc))


def se_rd_local_linear(sd_y: float, n_left: int, n_right: int, kernel: str = "triangular") -> float:
    """SE of a sharp RD jump from local linear fits on each side of the cutoff:
    sqrt(C_K * sd_y^2 * (1/n_left + 1/n_right)), with n_left and n_right the units inside the
    bandwidth on each side. Assumes a flat running-variable density inside the bandwidth and
    equal variance on both sides; ignores smoothing bias (a conventional, not a robust
    bias-corrected interval) and clustering (Imbens and Kalyanaraman 2012; Cattaneo, Idrobo
    and Titiunik 2020, section 4)."""
    _positive("sd_y", sd_y)
    _positive("n_left", n_left)
    _positive("n_right", n_right)
    if kernel not in RD_KERNEL_CONSTANTS:
        raise PowerError(f"kernel must be one of {sorted(RD_KERNEL_CONSTANTS)}, got {kernel!r}")
    return math.sqrt(RD_KERNEL_CONSTANTS[kernel] * sd_y**2 * (1 / n_left + 1 / n_right))


# --- Simulated outcomes -------------------------------------------------------------------


def outcome_draw(rng: random.Random, moments: dict[str, float], shared: float = 0.0) -> float:
    """One outcome value with the given mean, variance and share of zeros.

    Zeros come with probability ``share_zero``; the rest is normal, with the mean and
    variance that make the whole draw match. ``shared`` is the cluster's N(0, icc) part,
    so the within-cluster correlation of the non-zero part is ``icc``.
    """
    mean, var, p0, icc = (moments.get(k, 0.0) for k in ("mean", "variance", "share_zero", "icc"))
    if p0 and rng.random() < p0:
        return 0.0
    m1 = mean / (1 - p0)
    v1 = max((var + mean**2) / (1 - p0) - m1**2, 0.0)
    return m1 + math.sqrt(v1) * (shared + math.sqrt(1 - icc) * rng.gauss(0, 1))


def _write_draws(
    view: Path, out: Path, moments: dict[str, float], cluster: str | None, draws: int, seed: int
) -> None:
    """Copy the design view and add one simulated outcome column per draw (streamed)."""
    rng = random.Random(seed)
    icc = moments.get("icc", 0.0)
    shared: dict[str, list[float]] = {}
    with (
        open(view, encoding="utf-8", newline="") as src,
        open(out, "w", encoding="utf-8", newline="") as dst,
    ):
        reader, writer = csv.reader(src), csv.writer(dst, lineterminator="\n")
        header = next(reader)
        writer.writerow([*header, *(f".rain_draw_{k + 1}" for k in range(draws))])
        at = header.index(cluster) if cluster and icc else None
        for row in reader:
            if at is None:
                parts = [0.0] * draws
            else:
                if row[at] not in shared:
                    shared[row[at]] = [math.sqrt(icc) * rng.gauss(0, 1) for _ in range(draws)]
                parts = shared[row[at]]
            writer.writerow([*row, *(f"{outcome_draw(rng, moments, u):.10g}" for u in parts)])


# --- rain power -----------------------------------------------------------------------------


def _stated(p: dict[str, Any], key: str, kind: type = float) -> Any:
    """A value stated in [power], which needs its source (`<key>_source`)."""
    if key not in p:
        return None
    if not str(p.get(f"{key}_source", "")).strip():
        raise PowerError(f"[power] {key} needs {key}_source: where the value comes from")
    return kind(p[key])


def _sesoi(p: dict[str, Any], idea: dict[str, Any] | None) -> dict[str, Any]:
    if idea is not None:
        if "sesoi" in p:
            raise PowerError(
                "[power] sesoi is not used when the spec names an idea: the idea's SESOI is "
                "the one the gate checks. Remove it from [power]."
            )
        sesoi = idea["body"].get("sesoi") or {}
        if not isinstance(sesoi.get("value"), int | float) or not sesoi.get("source"):
            raise PowerError(f"idea {idea['id']} has no SESOI with a value and a source")
        return sesoi
    value = _stated(p, "sesoi")
    if value is None:
        raise PowerError("give [spec] idea = <id>, or [power] sesoi and sesoi_source")
    return {"value": value, "source": p["sesoi_source"], "unit": p.get("sesoi_unit", "")}


def _binary(value: str, column: str) -> int:
    try:
        number = float(value)
    except ValueError:
        number = math.nan
    if number not in (0.0, 1.0):
        raise PowerError(
            f"{column} must be 0 or 1 for this method. Use method = 'simulation' for other "
            "treatments."
        )
    return int(number)


def _design_counts(view: Path, method: str, spec: dict[str, Any], p: dict[str, Any]) -> dict:
    """Counts from non-outcome columns only (the design view holds no outcome)."""
    with open(view, encoding="utf-8", newline="") as handle:
        rows = [
            r for r in csv.DictReader(handle) if "" not in r.values() and "NA" not in r.values()
        ]
    if method == "rd_local_linear":
        c, h = float(p["cutoff"]), float(p["bandwidth"])
        values = [float(r[p["running"]]) for r in rows]
        return {
            "n_left": sum(1 for v in values if c - h <= v < c),
            "n_right": sum(1 for v in values if c <= v <= c + h),
        }
    if method == "simulation":
        return {"n": len(rows)}
    treated = [_binary(r[spec["treatment"]], spec["treatment"]) for r in rows]
    counts = {"n1": sum(treated), "n0": len(treated) - sum(treated)}
    if method == "cluster_diff_means":
        clusters = len({r[spec["cluster"]] for r in rows})
        counts |= {"n_clusters": clusters, "cluster_size": len(rows) / max(clusters, 1)}
    return counts


def _design_columns(method: str, spec: dict[str, Any], p: dict[str, Any]) -> list[str]:
    if method == "diff_means":
        return [spec["treatment"]]
    if method == "cluster_diff_means":
        if not spec.get("cluster"):
            raise PowerError("cluster_diff_means needs [spec] cluster")
        return [spec["treatment"], spec["cluster"]]
    if method == "rd_local_linear":
        missing = [k for k in ("running", "cutoff", "bandwidth") if k not in p]
        if missing:
            raise PowerError(f"rd_local_linear needs [power] {', '.join(missing)}")
        _positive("bandwidth", float(p["bandwidth"]))
        return [p["running"]]
    cols = [spec.get("treatment"), *spec["controls"], *spec["fixed_effects"], spec.get("cluster")]
    return list(dict.fromkeys(c for c in cols if c))


def run_power(
    spec_path: Path,
    root: Path | None = None,
    *,
    links: dict[str, Any] | None = None,
    campaign: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the power check of a spec file and record it. Returns the ``run`` entry.

    The spec file is the one ``rain estimate`` takes, plus a ``[power]`` table. Its
    ``[[kill_rules]]`` read the ``power`` object (``power.mde``, ``power.se``, ...) and are
    gate rules: a power check reads no outcome contrast. ``links`` are added to the read and
    run entries; ``campaign`` ({slug, step, fork}) marks the run as a campaign step.
    """
    from rain.backends import run_r
    from rain.config import load as load_config
    from rain.data import marginal_moments, open_view, split_entry
    from rain.estimate import load_spec
    from rain.ledger.envelope import file_sha256, now_utc
    from rain.ledger.store import Ledger, project_path
    from rain.rules import evaluate_all, verdict

    ledger = Ledger.find(root or spec_path.parent)
    config = load_config(ledger.root)
    mode, settings = config["project"]["credibility_mode"], config["power"]
    loaded = load_spec(spec_path)
    spec, dataset = loaded["spec"], loaded["data"]["dataset"]
    p = tomllib.loads(spec_path.read_text(encoding="utf-8")).get("power")
    if not isinstance(p, dict) or p.get("method") not in METHODS:
        raise PowerError(f"{spec_path} needs a [power] table with method = one of {METHODS}")
    unknown = sorted(set(p) - POWER_KEYS)
    if unknown:
        raise PowerError(f"[power] has unknown keys {unknown}; known: {sorted(POWER_KEYS)}")
    method = p["method"]
    entries = list(ledger.entries())
    idea = None
    if spec.get("idea"):
        idea = next((e for e in entries if e["id"] == spec["idea"] and e["type"] == "idea"), None)
        if idea is None:
            raise PowerError(f"there is no idea entry with id {spec['idea']}")
    sesoi = _sesoi(p, idea)
    extra_rules = []
    for rule in loaded["kill_rules"]:
        if rule.get("reads_outcome"):
            raise PowerError(
                f"kill rule {rule.get('id')!r} says reads_outcome = true, but a power check "
                "reads no outcome contrast: its rules are gate rules (reads_outcome = false)"
            )
        extra_rules.append({**rule, "reads_outcome": False})
    if method == "simulation" and spec["estimator"] != "fe":
        raise PowerError(
            f"simulation runs the estimator's R rain_fit once per draw, and only fe defines it "
            f"so far, not {spec['estimator']!r}. For rd use method rd_local_linear."
        )
    links: dict[str, Any] = ({"idea": idea["id"]} if idea else {}) | (links or {})
    alpha, target, margin = settings["alpha"], settings["target"], settings["margin"]
    z = z_multiplier(alpha, target)
    started = now_utc()
    seed = int(p.get("seed", 1))
    reads: list[str] = []
    inputs: dict[str, Any] = {}
    extra: dict[str, Any] = {}

    if method == "published_se":
        se = _stated(p, "se")
        if se is None:
            raise PowerError("published_se needs [power] se and se_source")
        _positive("se", se)
        inputs = {"se": se, "se_source": p["se_source"]}
        basis = row_scope = "stated"
    else:
        columns = _design_columns(method, spec, p)
        view, read = open_view(dataset, columns, "power", links=links, root=ledger.root)
        reads.append(read["id"])
        row_scope = basis = read["body"]["row_scope"]
        try:
            inputs.update(_design_counts(view, method, spec, p))
            sd = _stated(p, "sd")
            if sd is not None:
                _positive("sd", sd)
                moments = {
                    "mean": float(p.get("mean", 0.0)),
                    "variance": sd**2,
                    "share_zero": float(p.get("share_zero", 0.0)),
                }
                inputs |= {"outcome_moments": "stated", "sd_source": p["sd_source"]}
            else:
                window = (
                    (p["running"], float(p["cutoff"]), float(p["bandwidth"]))
                    if method == "rd_local_linear"
                    else None
                )
                moments, mread = marginal_moments(
                    dataset,
                    spec["outcome"],
                    fit_columns=columns,
                    window=window,
                    links=links,
                    root=ledger.root,
                )
                reads.append(mread["id"])
                inputs["outcome_moments"] = "marginal"
            inputs |= {k: moments[k] for k in ("mean", "variance", "share_zero")}
            _positive("outcome variance", moments["variance"])
            if not 0 <= moments["share_zero"] < 1:
                raise PowerError("share_zero must be in [0, 1): the outcome cannot be all zeros")
            sd = math.sqrt(moments["variance"])
            icc = _stated(p, "icc")
            if icc is not None:
                design_effect(1, icc)  # checks 0 <= icc <= 1
                inputs |= {"icc": icc, "icc_source": p["icc_source"]}
            if method == "diff_means":
                se = se_diff_means(sd, inputs["n1"], inputs["n0"])
            elif method == "cluster_diff_means":
                if icc is None:
                    raise PowerError("cluster_diff_means needs [power] icc and icc_source")
                se = se_cluster_diff_means(
                    sd, inputs["n1"], inputs["n0"], inputs["cluster_size"], icc
                )
            elif method == "rd_local_linear":
                kernel = p.get("kernel", "triangular")
                inputs |= {"kernel": kernel, "cutoff": p["cutoff"], "bandwidth": p["bandwidth"]}
                se = se_rd_local_linear(sd, inputs["n_left"], inputs["n_right"], kernel)
            else:
                if not spec.get("treatment"):
                    raise PowerError("simulation needs [spec] treatment: its SE is the one used")
                draws = int(p.get("draws", DRAWS))
                if draws < 1:
                    raise PowerError("[power] draws must be at least 1")
                sim = view.with_name(f"{view.stem}-draws.csv")
                try:
                    _write_draws(
                        view, sim, moments | {"icc": icc or 0.0}, spec["cluster"], draws, seed
                    )
                    out = run_r(spec["estimator"], spec, sim, draws=True)
                finally:
                    sim.unlink(missing_ok=True)
                se = statistics.median(out["se"])
                extra = {
                    "estimator": spec["estimator"],
                    "draws": draws,
                    "seed": seed,
                    "se_draws": {"min": min(out["se"]), "max": max(out["se"])},
                    "vcov": out.get("vcov"),
                }
        finally:
            view.unlink(missing_ok=True)

    mde = z * se
    split = split_entry(entries, dataset) if mode == "split" else None
    if split is not None and basis == "exploration":
        # The confirmation part is what must detect the effect: SE scales as 1/sqrt(units).
        share = split["body"]["details"]["share"]
        extra |= {"mde_exploration": mde, "split_share": share}
        mde *= math.sqrt(share / (1 - share))
        basis = "confirmation"
    bar = margin * abs(sesoi["value"])
    rule = {
        "id": "power",
        "field": "power.mde",
        "op": ">",
        "value": bar,
        "says": "The design cannot detect the smallest effect worth knowing, with the margin.",
        "reads_outcome": False,
    }
    gate = evaluate_all([rule], {"power": {"mde": mde}})
    passed = verdict(gate) == "ok"
    body = {
        "kind": "power",
        "kernel_mediated": True,
        "started_at": started,
        "ended_at": now_utc(),
        "power": {
            "method": method,
            "dataset": dataset,
            "row_scope": row_scope,
            "basis": basis,
            "spec_file": {
                "path": project_path(spec_path, ledger.root),
                "sha256": file_sha256(spec_path),
            },
            "inputs": inputs,
            "alpha": alpha,
            "target": target,
            "z": z,
            "se": se,
            "mde": mde,
            "sesoi": sesoi,
            "margin": margin,
            "bar": bar,
            "passed": passed,
            **extra,
        },
    }
    # The step's own rules read the same power object; the gate (`passed`) is only the first.
    evaluated = gate + evaluate_all(extra_rules, {"power": body["power"]})
    body |= {"status": verdict(evaluated), "kill_rules": evaluated}
    if campaign:
        body["campaign"] = campaign
    if method == "simulation":
        body["seed"] = seed
    if reads:
        links["read"] = reads[0] if len(reads) == 1 else reads
    return ledger.add("run", body, links=links)


# --- The gate -------------------------------------------------------------------------------


def _power_runs(entries: list[dict[str, Any]], idea: str) -> list[dict[str, Any]]:
    from rain.credibility import linked

    return [
        e
        for e in entries
        if e["type"] == "run"
        and e["body"].get("kind") == "power"
        and idea in linked(e["links"], "idea")
    ]


def gate_problem(entries: list[dict[str, Any]], idea: str, mode: str) -> str | None:
    """Why ``idea`` may not move to ``exploring``, or None if it may.

    It may when a human wrote a ``decision`` of kind ``power_override`` linked to it, or
    when the latest eligible power run linked to it passed. In split mode only runs that
    judge the confirmation part are eligible (run after the split).
    """
    from rain.credibility import linked

    if not any(e["id"] == idea and e["type"] == "idea" for e in entries):
        return f"there is no idea entry with id {idea}"
    if any(
        e["type"] == "decision"
        and e["body"].get("kind") == OVERRIDE
        and idea in linked(e["links"], "idea")
        and e["actor"]["kind"] == "human"
        for e in entries
    ):
        return None
    runs = _power_runs(entries, idea)
    if mode == "split":
        runs = [r for r in runs if r["body"]["power"].get("basis") == "confirmation"]
    how = (
        f'Run `rain power <spec.toml>` with `idea = "{idea}"` in [spec]'
        + (" after the split, so it judges the confirmation part" if mode == "split" else "")
        + f". Or a human overrides the gate: rain log decision --body d.json --link idea={idea},"
        ' where d.json holds {"kind": "power_override", "what": "<why>", "by": "<your name>"}.'
    )
    if not runs:
        return f"idea {idea} has no power check that counts in {mode} mode. {how}"
    last = runs[-1]["body"]["power"]
    if last.get("passed"):
        return None
    return (
        f"idea {idea}: the latest power check (run {runs[-1]['id']}) failed: MDE "
        f"{last['mde']:.4g} is above {last['bar']:.4g} (margin {last['margin']:g} x SESOI "
        f"{abs(last['sesoi']['value']):g}). Redesign for power, park the idea, or: {how}"
    )


def auto_share(entries: list[dict[str, Any]], idea: str, dataset: str) -> tuple[float, str]:
    """The largest exploration share (to 0.01) that keeps the confirmation part's MDE at or
    below margin x SESOI, from the idea's latest power run on all rows of ``dataset``.

    The confirmation part holds 1 - share of the units, so its MDE is MDE_all / sqrt(1 -
    share); the share is 1 - (MDE_all / bar)^2, rounded down. Returns (share, run id).
    """
    runs = [
        r
        for r in _power_runs(entries, idea)
        if r["body"]["power"]["dataset"] == dataset and r["body"]["power"]["basis"] == "all"
    ]
    if not runs:
        raise PowerError(
            f"--share auto needs a power check of idea {idea} on all rows of {dataset}, before "
            f'the split: rain power <spec.toml>, with idea = "{idea}" in [spec].'
        )
    p = runs[-1]["body"]["power"]
    share = math.floor((1 - (p["mde"] / p["bar"]) ** 2) * 100) / 100
    if share <= 0:
        raise PowerError(
            f"split mode does not fit idea {idea}: the MDE on all rows is {p['mde']:.4g} and the "
            f"bar is {p['bar']:.4g} (margin x SESOI; power run {runs[-1]['id']}), so no "
            "exploration share of 1% or more keeps the confirmation part's MDE at or below the "
            "bar. register_first is the alternative: register the analysis "
            "before any outcome is read, and use all rows once."
        )
    return share, runs[-1]["id"]


def current_status(entries: list[dict[str, Any]], target: str) -> str:
    """The latest status of an entry; ``proposed`` if none was recorded."""
    changes = [e for e in entries if e["type"] == "status_change" and e["body"]["target"] == target]
    return changes[-1]["body"]["to"] if changes else "proposed"
