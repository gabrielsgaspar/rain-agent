"""Seeded synthetic data with known effects, for golden tests and the quickstart (decision G1).

Standard library only, so it runs anywhere Rain is installed.
"""

from __future__ import annotations

import csv
import math
import random
from pathlib import Path


def fe_panel(
    path: str | Path,
    *,
    seed: int = 1,
    n_units: int = 200,
    n_periods: int = 10,
    effect: float = 2.0,
) -> Path:
    """Write a unit-by-period panel where only a fixed-effects model recovers ``effect``.

    y = a_i + g_t + effect * d + 0.5 * x1 + e, with e ~ N(0, 1).
    Treatment d is more likely in units with a high a_i, and x1 also loads on a_i, so a
    regression without unit fixed effects is biased; with unit and period fixed effects it
    is not. Columns: unit, period, y, d, x1.
    """
    rng = random.Random(seed)
    unit_effect = [rng.gauss(0, 1) for _ in range(n_units)]
    period_effect = [rng.gauss(0, 0.5) for _ in range(n_periods)]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["unit", "period", "y", "d", "x1"])
        for i, a in enumerate(unit_effect):
            p_treat = 1 / (1 + math.exp(-1.5 * a))
            for t, g in enumerate(period_effect):
                d = 1 if rng.random() < p_treat else 0
                x1 = rng.gauss(0, 1) + 0.5 * a
                y = a + g + effect * d + 0.5 * x1 + rng.gauss(0, 1)
                writer.writerow([f"u{i:04d}", t, f"{y:.6f}", d, f"{x1:.6f}"])
    return path


def rd_sample(
    path: str | Path,
    *,
    seed: int = 1,
    n: int = 5000,
    jump: float = 0.5,
    cutoff: float = 0.0,
    bunching: float = 0.0,
    covariate_jump: float = 0.0,
    noise: float = 0.2,
) -> Path:
    """Write a sharp regression discontinuity sample with a known jump at ``cutoff``.

    The running variable x is uniform on [cutoff - 1, cutoff + 1]. With r = x - cutoff,
    y = 0.3 + 0.8 r - 0.6 r^2 + 0.4 r^3 below the cutoff and 0.3 + jump + 0.4 r - 0.3 r^2
    above it, plus e ~ N(0, noise): smooth on each side, different slopes, a jump of ``jump``.

    ``bunching``: the share of units just below the cutoff (r in [-0.1, 0)) that move to the
    mirror point just above it, as when people sort to get treated. The density test should
    reject. ``covariate_jump``: how much the covariate w jumps at the cutoff (0 = smooth).
    z is a smooth covariate that never jumps; g is a cluster of 25 units. Columns: unit, g, x,
    y, z, w.
    """
    rng = random.Random(seed)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["unit", "g", "x", "y", "z", "w"])
        for i in range(n):
            r = rng.uniform(-1, 1)
            if -0.1 <= r < 0 and rng.random() < bunching:
                r = -r
            above = r >= 0
            if above:
                y = 0.3 + jump + 0.4 * r - 0.3 * r**2
            else:
                y = 0.3 + 0.8 * r - 0.6 * r**2 + 0.4 * r**3
            y += rng.gauss(0, noise)
            z = 1 + 0.5 * r + 0.2 * r**2 + rng.gauss(0, noise)
            w = 2 - 0.3 * r + covariate_jump * above + rng.gauss(0, noise)
            row = [
                f"i{i:05d}",
                f"g{i // 25:04d}",
                f"{cutoff + r:.6f}",
                f"{y:.6f}",
                f"{z:.6f}",
                f"{w:.6f}",
            ]
            writer.writerow(row)
    return path


# How the RD golden tests and the rd skill register rd_sample (rain data add). The running
# variable has the role treatment: it assigns it.
RD_DATASET = {
    "id": "synthetic_rd",
    "path": "data/raw/rd.csv",
    "roles": {"outcome": ["y"], "treatment": ["x"], "covariate": ["z", "w"], "id": ["unit", "g"]},
    "predetermined": ["z", "w"],
}


# How `rain example` registers the quickstart panel (rain data add).
EXAMPLE_DATASET = {
    "id": "synthetic_panel",
    "path": "data/raw/panel.csv",
    "roles": {"outcome": ["y"], "treatment": ["d"], "covariate": ["x1"], "id": ["unit", "period"]},
}

# The quickstart specification; examples/synthetic-panel/spec.toml must match it (a test checks).
EXAMPLE_SPEC = """# A Rain specification: one regression, recorded before it runs.
# Kill rules are set here, before any outcome is read, and applied by code to results.json.

[spec]
estimator = "fe"                      # linear regression with fixed effects (fixest::feols)
outcome = "y"
treatment = "d"
controls = ["x1"]
fixed_effects = ["unit", "period"]
cluster = "unit"
label = "exploratory"                 # exploratory | main | confirmatory

[data]
dataset = "synthetic_panel"           # a registered dataset (rain data list); data arrive as a view

[[kill_rules]]
id = "k1"
field = "estimates.d.se"
op = ">"
value = 0.5
says = "The design cannot tell an effect of 1 from zero: the standard error is above 0.5."
reads_outcome = true

[[kill_rules]]
id = "k2"
field = "n_obs"
op = "<"
value = 1000
says = "Fewer than 1,000 unit-periods are usable."
reads_outcome = false
"""


def write_example(folder: str | Path, seed: int = 1) -> list[Path]:
    """Write data/raw/panel.csv and spec.toml into ``folder``; never overwrites a file."""
    folder = Path(folder)
    written = []
    data = folder / "data" / "raw" / "panel.csv"
    if not data.exists():
        written.append(fe_panel(data, seed=seed))
    spec_path = folder / "spec.toml"
    if not spec_path.exists():
        spec_path.write_text(EXAMPLE_SPEC, encoding="utf-8")
        written.append(spec_path)
    return written
