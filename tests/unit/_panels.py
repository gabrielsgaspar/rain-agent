"""Small synthetic panels for data-layer tests: units in strata, two outcomes."""

import csv
import random
from pathlib import Path

ROLES = {
    "outcome": ["y", "z"],
    "treatment": ["d"],
    "covariate": ["x1", "state", "band", "tiny"],
    "id": ["unit", "period"],
}
PREDETERMINED = ["state", "band", "tiny"]


def write_panel(path: Path, *, n_units: int = 40, n_periods: int = 3, seed: int = 1) -> Path:
    """Columns: unit, period, state (3 values), band (2), tiny (one per unit), y, z, d, x1."""
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["unit", "period", "state", "band", "tiny", "y", "z", "d", "x1"])
        for i in range(n_units):
            state, band = rng.choice("ABC"), rng.choice(["small", "large"])
            for t in range(n_periods):
                row = [
                    f"u{i:04d}",
                    t,
                    state,
                    band,
                    f"t{i}",
                    rng.gauss(0, 1),
                    rng.random(),
                    rng.randint(0, 1),
                    rng.gauss(0, 1),
                ]
                writer.writerow(row)
    return path


def units_in(path: Path) -> set[str]:
    with open(path, encoding="utf-8", newline="") as handle:
        return {row["unit"] for row in csv.DictReader(handle)}


def fake_backend(estimator, spec, data_path):
    """Stands in for R: reads the view and returns a valid results.json."""
    with open(data_path, encoding="utf-8", newline="") as handle:
        n = sum(1 for _ in csv.DictReader(handle))
    term = spec.get("treatment") or spec["controls"][0]
    return {
        "estimator": estimator,
        "backend": "fake",
        "estimates": {term: {"estimate": 1.0, "se": 0.1, "ci_low": 0.8, "ci_high": 1.2}},
        "n_obs": n,
        "rows": {"in": n, "out": n, "dropped": {}},
    }
