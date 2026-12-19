"""Golden tests for power simulations through the real R backend (decision G1, milestone M4).

1. On the fixed-effects panel, the MDE that `rain power` predicts by simulation gives 80%
   power (within 5 points) over 1,000 simulated draws with a true effect equal to the MDE.
2. Where a closed form exists (difference in means, clustered difference in means), the
   simulation through the backend agrees with it within 10%.
"""

import csv
import random
import statistics
from pathlib import Path

import pytest

from rain.backends import run_r
from rain.data import add_dataset
from rain.estimate import load_spec
from rain.power import run_power
from rain.synthetic import EXAMPLE_DATASET, fe_panel
from tests.unit.test_power import register

pytestmark = pytest.mark.needs_r
Z_CRIT = statistics.NormalDist().inv_cdf(0.975)


def _spec(root: Path, spec: str, power: str, dataset: str) -> Path:
    path = root / "power.toml"
    path.write_text(
        f'[spec]\nestimator = "fe"\n{spec}\n\n[data]\ndataset = "{dataset}"\n\n[power]\n{power}\n',
        encoding="utf-8",
    )
    return path


FE_SPEC = """outcome = "y"
treatment = "d"
fixed_effects = ["unit", "period"]
cluster = "unit"
"""
STATED = 'sd = 1.0\nsd_source = "the DGP"\nsesoi = 1.0\nsesoi_source = "test"\n'


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_fe_panel_simulated_mde_gives_80_percent_power(project, seed, tmp_path):
    data = fe_panel(project / EXAMPLE_DATASET["path"], seed=seed, n_units=100, n_periods=5)
    add_dataset(
        EXAMPLE_DATASET["id"],
        data,
        use_restriction="public",
        roles=EXAMPLE_DATASET["roles"],
        root=project,
    )
    power = STATED + f'method = "simulation"\nseed = {seed}\n'
    spec_path = _spec(project, FE_SPEC, power, EXAMPLE_DATASET["id"])
    run = run_power(spec_path, project)
    mde = run["body"]["power"]["mde"]
    assert run["body"]["power"]["draws"] == 50

    # 1,000 outcomes with a true effect equal to the MDE, through the same estimator.
    rng = random.Random(1000 + seed)
    with open(data, encoding="utf-8", newline="") as handle:
        design = [(r["unit"], r["period"], int(r["d"])) for r in csv.DictReader(handle)]
    draws = tmp_path / "draws.csv"
    with open(draws, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["unit", "period", "d", *(f".rain_draw_{k + 1}" for k in range(1000))])
        for unit, period, d in design:
            writer.writerow(
                [unit, period, d, *(f"{rng.gauss(mde * d, 1):.8g}" for _ in range(1000))]
            )
    out = run_r("fe", load_spec(spec_path)["spec"], draws, draws=True)
    rejected = sum(abs(e / s) > Z_CRIT for e, s in zip(out["estimate"], out["se"], strict=True))
    assert 0.75 <= rejected / 1000 <= 0.85


def _rate(root: Path, spec: str, power: str) -> float:
    return run_power(_spec(root, spec, power, "trial"), root)["body"]["power"]["se"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_closed_form_and_simulation_agree_for_diff_means(project, seed):
    register(project, n=600, seed=seed)
    spec = 'outcome = "y"\ntreatment = "d"\n'
    closed = _rate(project, spec, STATED + 'method = "diff_means"\n')
    simulated = _rate(project, spec, STATED + f'method = "simulation"\nseed = {seed}\n')
    assert simulated == pytest.approx(closed, rel=0.10)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_closed_form_and_simulation_agree_for_clustered_diff_means(project, seed):
    register(project, n=1200, seed=seed)  # 150 clusters of 8, treatment by cluster
    spec = 'outcome = "y"\ntreatment = "d"\ncluster = "cluster"\n'
    icc = 'icc = 0.1\nicc_source = "test"\n'
    closed = _rate(project, spec, STATED + icc + 'method = "cluster_diff_means"\n')
    simulated = _rate(project, spec, STATED + icc + f'method = "simulation"\nseed = {seed}\n')
    assert simulated == pytest.approx(closed, rel=0.10)
