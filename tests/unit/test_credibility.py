"""Credibility modes, post-hoc labels and specification counts (M3)."""

import pytest

import rain
from rain.cli.main import main
from rain.credibility import count, overlaps
from rain.data import DataError, add_dataset, draw_split, view
from rain.estimate import SpecError, run_spec
from rain.ledger import Ledger
from tests.unit._panels import PREDETERMINED, ROLES, fake_backend, write_panel

RULE = {"id": "k1", "field": "estimates.d.se", "op": ">", "value": 0.5, "says": "Too noisy."}


@pytest.fixture
def clock(monkeypatch):
    """Fixed, increasing timestamps for every entry the kernel writes."""
    times = iter(f"2026-12-08T10:{m:02d}:00.000000Z" for m in range(1, 60))
    monkeypatch.setattr("rain.ledger.store.now_utc", lambda: next(times))


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr("rain.estimate.run_r", fake_backend)


def _register(root, dataset="panel"):
    path = write_panel(root / "data" / f"{dataset}.csv")
    add_dataset(
        dataset, path, use_restriction="public", roles=ROLES, predetermined=PREDETERMINED, root=root
    )


def _idea(root, outcome="y", rules=(RULE,), **body):
    body = {"question": "Does d move y?", "outcome": outcome, "datasets": ["panel"]} | body
    return Ledger(root).get(rain.log("idea", body | {"kill_rules": list(rules)}, root=root))


def _spec(root, outcome="y", rules=(RULE,), links=None, **body):
    body = {
        "estimator": "fe",
        "backend": "r",
        "outcome": outcome,
        "treatment": "d",
        "datasets": [{"id": "panel"}],
        "label": "exploratory",
        "kill_rules": list(rules),
    } | body
    return Ledger(root).get(rain.log("spec", body, links=links, root=root))


def _spec_file(root, label="exploratory", data='dataset = "panel"', idea=None):
    text = f"""[spec]
estimator = "fe"
outcome = "y"
treatment = "d"
controls = ["x1"]
fixed_effects = ["unit", "period"]
label = "{label}"
{f'idea = "{idea}"' if idea else ""}

[data]
{data}
"""
    path = root / "spec.toml"
    path.write_text(text, encoding="utf-8")
    return path


# --- Post-hoc labels (fixed timestamps) ---------------------------------------------------


def test_a_kill_rule_set_after_a_read_of_the_same_outcome_is_post_hoc(project, clock):
    _register(project)  # 10:01
    view("panel", ["y"], "estimate", root=project)  # read at 10:02
    idea = _idea(project)  # 10:03
    assert idea["body"]["post_hoc"] is True
    rule = idea["body"]["kill_rules"][0]
    assert rule["post_hoc"] is True and rule["set_at"] == "2026-12-08T10:03:00.000000Z"


def test_a_kill_rule_set_before_the_read_is_not_post_hoc(project, clock):
    _register(project)  # 10:01
    idea = _idea(project)  # 10:02
    assert idea["body"]["post_hoc"] is False
    assert idea["body"]["kill_rules"][0]["post_hoc"] is False
    view("panel", ["y"], "estimate", root=project)  # read at 10:03
    spec = _spec(project, links={"idea": idea["id"]})  # carries k1 over, at 10:04
    assert spec["body"]["post_hoc"] is True  # the spec itself came after the look
    rule = spec["body"]["kill_rules"][0]
    assert rule["post_hoc"] is False and rule["set_at"] == "2026-12-08T10:02:00.000000Z"
    changed = _spec(project, links={"idea": idea["id"]}, rules=[RULE | {"value": 0.9}])
    assert changed["body"]["kill_rules"][0]["post_hoc"] is True  # a changed rule is a new rule


def test_a_read_of_a_different_outcome_does_not_count(project, clock):
    _register(project)
    view("panel", ["z", "d"], "estimate", root=project)
    assert _idea(project)["body"]["post_hoc"] is False
    assert _spec(project)["body"]["post_hoc"] is False
    assert _spec(project, outcome="z")["body"]["post_hoc"] is True


def test_a_read_of_another_dataset_does_not_count(project, clock):
    _register(project)
    _register(project, "other")
    view("other", ["y"], "estimate", root=project)
    assert _spec(project)["body"]["post_hoc"] is False


def test_disjoint_row_scopes_do_not_count(project, clock):
    _register(project)
    rain.log_read(
        dataset="panel",
        columns={"outcome": ["y"]},
        row_scope="confirmation",
        purpose="estimate",
        root=project,
    )
    assert _spec(project, row_scope="exploration")["body"]["post_hoc"] is False
    assert _spec(project, row_scope="all")["body"]["post_hoc"] is True
    assert not overlaps("exploration", "confirmation")
    assert overlaps("exploration", "all") and overlaps("registered", "exploration")


def test_labels_cannot_be_self_reported(project, clock):
    _register(project)
    view("panel", ["y"], "estimate", root=project)
    backdated = RULE | {"set_at": "2020-01-01T00:00:00Z", "post_hoc": False}
    idea = _idea(project, rules=[backdated], post_hoc=False)
    rule = idea["body"]["kill_rules"][0]
    assert idea["body"]["post_hoc"] is True
    assert rule["post_hoc"] is True and rule["set_at_claimed"] == "2020-01-01T00:00:00Z"
    # A writer may add a look the ledger did not see, though:
    assert _spec(project, outcome="z", post_hoc=True)["body"]["post_hoc"] is True


def test_an_idea_without_an_outcome_assumes_the_worst(project, clock):
    _register(project)
    view("panel", ["z"], "estimate", root=project)
    idea = rain.log("idea", {"question": "Something about panel?"}, root=project)
    assert Ledger(project).get(idea)["body"]["post_hoc"] is True


def test_post_hoc_is_never_null(project, backend):
    _register(project)
    run_spec(_spec_file(project), project)
    for entry in Ledger(project).entries():
        if entry["type"] in ("spec", "idea"):
            assert isinstance(entry["body"]["post_hoc"], bool)


# --- register_first -----------------------------------------------------------------------


def test_register_first_refuses_until_a_human_registers(project_in, monkeypatch):
    root = project_in("register_first")
    _register(root)
    idea = _idea(root)["id"]
    view("panel", ["d", "x1"], "balance", root=root)  # no outcome: no registration needed
    with pytest.raises(DataError, match="Pass the idea id"):
        view("panel", ["y"], "estimate", root=root)
    with pytest.raises(DataError, match=f"idea {idea} is not registered.*kind 'registration'"):
        view("panel", ["y"], "estimate", links={"idea": idea}, root=root)
    monkeypatch.setenv("RAIN_ACTOR_KIND", "agent")
    rain.log(
        "decision",
        {"kind": "registration", "what": "the plan", "by": "explorer"},
        links={"idea": idea},
        root=root,
    )
    with pytest.raises(DataError, match="written by an agent, not a human"):
        view("panel", ["y"], "estimate", links={"idea": idea}, root=root)
    reads_before = len(list(Ledger(root).entries("read")))
    monkeypatch.setenv("RAIN_ACTOR_KIND", "human")
    rain.log(
        "decision",
        {"kind": "registration", "what": "the plan", "by": "gabriel"},
        links={"idea": idea},
        root=root,
    )
    view("panel", ["y"], "estimate", links={"idea": idea}, root=root)
    reads = list(Ledger(root).entries("read"))
    assert len(reads) == reads_before + 1
    assert reads[-1]["body"]["columns"]["outcome"] == ["y"] and reads[-1]["links"]["idea"] == idea


def test_register_first_estimate_refuses_before_writing_anything(project_in, backend):
    root = project_in("register_first")
    _register(root)
    idea = _idea(root)["id"]
    with pytest.raises(SpecError, match="not registered"):
        run_spec(_spec_file(root, idea=idea), root)
    assert list(Ledger(root).entries("spec")) == []
    rain.log(
        "decision",
        {"kind": "registration", "what": "the plan", "by": "gabriel"},
        links={"idea": idea},
        root=root,
    )
    assert run_spec(_spec_file(root, idea=idea), root).status == "ok"


def test_register_first_needs_an_idea_that_exists(project_in):
    root = project_in("register_first")
    _register(root)
    with pytest.raises(DataError, match="no idea entry"):
        view("panel", ["y"], "estimate", links={"idea": "0" * 26}, root=root)


# --- Estimate routes and counts -----------------------------------------------------------


def test_estimate_in_split_mode_runs_on_exploration_rows_only(project_in, backend):
    root = project_in("split")
    _register(root)
    decision = draw_split("panel", unit="unit", strata=["state"], share=0.5, seed=4, root=root)
    result = run_spec(_spec_file(root), root)
    explored = decision["body"]["details"]["units"]["exploration"]
    assert result.results["n_obs"] == 3 * explored
    read = Ledger(root).get(result.read_id)
    assert read["body"]["row_scope"] == "exploration"
    assert Ledger(root).get(result.spec_id)["body"]["row_scope"] == "exploration"


@pytest.mark.parametrize(
    ("label", "data", "message"),
    [
        ("confirmatory", 'dataset = "panel"', "Confirmation runs come later"),
        ("exploratory", 'dataset = "panel"\npath = "data/panel.csv"', "path is not used"),
        ("exploratory", 'dataset = "panel"\nrows = "confirmation"', "takes only `dataset`"),
    ],
)
def test_estimate_routes_to_confirmation_rows_are_refused(
    project_in, backend, label, data, message
):
    root = project_in("split")
    _register(root)
    draw_split("panel", unit="unit", share=0.5, seed=4, root=root)
    with pytest.raises(SpecError, match=message):
        run_spec(_spec_file(root, label=label, data=data), root)
    assert list(Ledger(root).entries("spec")) == []


def test_estimate_in_split_mode_before_the_split_is_refused(project_in, backend):
    root = project_in("split")
    _register(root)
    with pytest.raises(SpecError, match="before its split"):
        run_spec(_spec_file(root), root)


def test_specification_counts(project, backend, monkeypatch, capsys):
    _register(project)
    monkeypatch.chdir(project)
    spec = _spec_file(project)
    assert main(["estimate", str(spec)]) == 0
    assert "This is specification 1 of 1 run on these rows." in capsys.readouterr().out
    assert main(["estimate", str(spec)]) == 0
    assert "This is specification 2 of 2 run on these rows." in capsys.readouterr().out
    view("panel", ["y"], "export", root=project)
    found = count(list(Ledger(project).entries()), "panel", "y")
    assert found["table"] == {("all", "exploratory"): [2, 2]}
    assert found["looks"] == {"all": 3}
    assert count(list(Ledger(project).entries()), "panel", "z")["table"] == {}
    assert main(["count", "--dataset", "panel", "--outcome", "y"]) == 0
    out = capsys.readouterr().out
    assert "exploratory" in out and "all 3" in out
