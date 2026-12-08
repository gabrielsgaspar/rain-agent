"""Golden tests for the R fixed-effects backend (decision G1).

The synthetic panel has a true effect of 2.0. Treatment is correlated with the unit effect,
so a model without unit fixed effects is biased; the fixed-effects model must recover 2.0.
"""

from pathlib import Path

import pytest

from rain.estimate import run_spec
from rain.ledger import Ledger
from rain.synthetic import EXAMPLE_SPEC

pytestmark = pytest.mark.needs_r
TRUE_EFFECT = 2.0


def _spec(project: Path, text: str = EXAMPLE_SPEC) -> Path:
    path = project / "spec.toml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_fe_recovers_the_true_effect(project, panel, seed):
    panel(project, seed=seed)
    result = run_spec(_spec(project), project)
    assert result.status == "ok", result.error
    d = result.results["estimates"]["d"]
    assert abs(d["estimate"] - TRUE_EFFECT) < 4 * d["se"]
    assert abs(d["estimate"] - TRUE_EFFECT) < 0.2
    assert (
        d["ci_low"] < TRUE_EFFECT < d["ci_high"] or abs(d["estimate"] - TRUE_EFFECT) < 3 * d["se"]
    )
    assert result.results["rows"] == {"in": 2000, "out": 2000, "dropped": {}}


def test_dgp_check_without_unit_effects_the_estimate_is_biased(project, panel):
    """Not a test of Rain: a check that the golden data really needs fixed effects."""
    panel(project)
    text = EXAMPLE_SPEC.replace('fixed_effects = ["unit", "period"]', "fixed_effects = []")
    result = run_spec(_spec(project, text), project)
    assert result.status == "ok", result.error
    assert result.results["estimates"]["d"]["estimate"] - TRUE_EFFECT > 0.3


def test_estimate_writes_spec_read_and_run_entries(project, panel):
    panel(project)
    result = run_spec(_spec(project), project)
    ledger = Ledger(project)
    spec, read, run = (ledger.get(i) for i in (result.spec_id, result.read_id, result.run_id))
    assert spec["type"] == "spec" and spec["body"]["post_hoc"] is False
    assert spec["body"]["row_scope"] == "all"
    assert all("set_at" in r and r["post_hoc"] is False for r in spec["body"]["kill_rules"])
    assert read["body"]["columns"]["outcome"] == ["y"]
    assert read["body"]["columns"]["id"] == ["unit", "period"]
    assert read["links"]["spec"] == spec["id"]
    assert result.number == (1, 1)
    assert not list((project / ".rain" / "views").iterdir())  # the view is deleted after the run
    assert read["body"]["kernel_mediated"] is True and read["body"]["row_count"] == 2000
    assert run["parent_id"] == spec["id"] and run["visibility"] == "outcome"
    assert run["body"]["backend"]["versions"]["fixest"]
    assert (project / run["body"]["outputs"][0]["path"]).is_file()


def test_the_second_spec_is_post_hoc_and_counted(project, panel):
    """Golden data through views in look_logging mode: spec 2 comes after a look at y."""
    panel(project)
    run_spec(_spec(project), project)
    second = run_spec(_spec(project), project)
    spec = Ledger(project).get(second.spec_id)
    assert second.status == "ok" and second.number == (2, 2)
    assert spec["body"]["post_hoc"] is True
    assert [r["post_hoc"] for r in spec["body"]["kill_rules"]] == [False, False]  # carried over


def test_a_met_kill_rule_kills_the_run(project, panel):
    panel(project)
    text = EXAMPLE_SPEC.replace("value = 1000", "value = 5000")
    result = run_spec(_spec(project, text), project)
    assert result.status == "killed"
    assert [r["met"] for r in result.kill_rules] == [False, True]


def test_a_rule_that_cannot_be_read_stops_the_run(project, panel):
    panel(project)
    text = EXAMPLE_SPEC.replace('field = "estimates.d.se"', 'field = "estimates.treated.se"')
    result = run_spec(_spec(project, text), project)
    assert result.status == "stopped"
