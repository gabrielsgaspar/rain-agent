"""Campaigns and ideas mode: approve, run with kill rules and budget, forks, data tasks, the
autonomy dial, close-out and proposals. R is replaced by a fake backend."""

import csv
import re
import subprocess
from pathlib import Path

import pytest

import rain
from rain.campaigns import CampaignError, approve, draft, fork, progress, run, step_done
from rain.campaigns.closeout import close
from rain.cli.main import main
from rain.data import add_dataset
from rain.ideas import digest, propose
from rain.ledger import Ledger
from rain.ledger.store import LedgerError
from tests.unit._panels import PREDETERMINED, ROLES, write_panel


def fake_backend(estimator, spec, data_path):
    """Stands in for R. The estimate of d is 1.0, or -1.0 with controls (so forks disagree)."""
    with open(data_path, encoding="utf-8", newline="") as handle:
        n = sum(1 for _ in csv.DictReader(handle))
    est = -1.0 if spec.get("controls") else 1.0
    return {
        "estimator": estimator,
        "backend": "fake",
        "estimates": {
            "d": {"estimate": est, "se": 0.125, "ci_low": est - 0.245, "ci_high": est + 0.245}
        },
        "n_obs": n,
        "rows": {"in": n, "out": n, "dropped": {}},
    }


@pytest.fixture(autouse=True)
def backend(monkeypatch):
    monkeypatch.setattr("rain.estimate.run_r", fake_backend)
    monkeypatch.delenv("RAIN_UNATTENDED", raising=False)


@pytest.fixture
def idea(project):
    path = write_panel(project / "data" / "panel.csv", n_units=60)
    add_dataset(
        "panel",
        path,
        use_restriction="public",
        roles=ROLES,
        predetermined=PREDETERMINED,
        root=project,
    )
    body = {
        "question": "Does d move y?",
        "design_family": "fe",
        "outcome": "y",
        "datasets": ["panel"],
        "sesoi": {"value": 1.0, "source": "Smith (2020), table 2"},
    }
    return rain.log("idea", body, root=project)


POWER = """
[[steps]]
id = "p1"
kind = "power"
[steps.spec]
estimator = "fe"
outcome = "y"
treatment = "d"
[steps.data]
dataset = "panel"
[steps.power]
method = "diff_means"
sd = 1.0
sd_source = "pre-period SD, Smith (2020)"
[[steps.kill_rules]]
id = "k1"
field = "power.se"
op = ">"
value = 5
says = "The SE is absurd."
reads_outcome = false
"""

DATA = """
[[steps]]
id = "d1"
kind = "data"
task = "Build x2 from the census file."
"""


def estimate(sid="e1", field="estimates.d.se", op=">", value=0.5, controls=None):
    extra = f"controls = {controls!r}\n".replace("'", '"') if controls is not None else ""
    return f"""
[[steps]]
id = "{sid}"
kind = "estimate"
[steps.spec]
estimator = "fe"
outcome = "y"
treatment = "d"
{extra}[steps.data]
dataset = "panel"
[[steps.kill_rules]]
id = "k1"
field = "{field}"
op = "{op}"
value = {value}
says = "Rule on {field}."
reads_outcome = true
"""


def campaign(root, idea, steps, slug="c1", budget=None, forks='controls = [["x1"]]'):
    b = {"max_steps": 10, "max_specs": 10, "max_forks_per_step": 2, "max_hours": 5} | (budget or {})
    text = f'[campaign]\nidea = "{idea}"\ntitle = "Test campaign"\n\n[budget]\n'
    text += "".join(f"{k} = {v}\n" for k, v in b.items())
    text += f"\n[forks]\n{forks}\n" + "".join(steps)
    path = root / "campaigns" / f"{slug}.toml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def approved(root, idea, steps, **kwargs):
    path = campaign(root, idea, steps, **kwargs)
    approve(path, root=root)
    return path


def entries(root):
    return list(Ledger(root).entries())


def stops(root):
    return [
        e for e in entries(root) if e["type"] == "decision" and e["body"]["kind"] == "campaign-stop"
    ]


def set_config(root, old, new):
    path = root / "rain.toml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


# --- Approve ---------------------------------------------------------------------------------


def test_approve_is_refused_for_an_agent_and_works_for_a_human(project, idea, monkeypatch):
    path = campaign(project, idea, [POWER])
    monkeypatch.setenv("RAIN_ACTOR_KIND", "agent")
    with pytest.raises(CampaignError, match="human gate"):
        approve(path, root=project)
    assert not [e for e in entries(project) if e["type"] == "campaign"]
    monkeypatch.setenv("RAIN_ACTOR_KIND", "human")
    entry = approve(path, root=project)
    assert entry["body"]["approved_by"] == "test"
    assert entry["body"]["file"]["sha256"] == rain.ledger.envelope.file_sha256(path)
    assert entry["links"]["idea"] == idea


def test_no_route_lets_an_agent_write_a_campaign_entry(project, idea):
    body = {"slug": "x", "file": {}, "idea": idea, "steps": [], "budget": {}, "forks": {}}
    with pytest.raises(LedgerError, match="needs a human"):
        Ledger(project).add("campaign", body | {"approved_by": "me"}, actor={"kind": "agent"})
    with pytest.raises(ValueError, match="only by the rain campaign commands"):
        rain.log("campaign", body | {"approved_by": "me"}, root=project)
    stop = {"kind": "campaign-close", "what": "fake", "by": "me"}
    with pytest.raises(ValueError, match="only by the rain campaign commands"):
        rain.log("decision", stop, root=project)


def test_an_edited_approved_file_is_refused_at_run_time(project, idea):
    path = approved(project, idea, [estimate()])
    path.write_text(path.read_text(encoding="utf-8").replace("0.5", "5"), encoding="utf-8")
    with pytest.raises(CampaignError, match="changed since it was approved"):
        run("c1", project, say=lambda _: None)
    assert not [e for e in entries(project) if e["type"] == "run"]


def test_a_bad_file_is_refused_at_approval(project, idea):
    bad = estimate().replace("reads_outcome = true\n", "")
    with pytest.raises(CampaignError, match="reads_outcome"):
        approve(campaign(project, idea, [bad]), root=project)
    with pytest.raises(CampaignError, match="may not change `label`"):
        approve(campaign(project, idea, [POWER], forks='label = ["main"]'), root=project)
    power_reading_outcome = POWER.replace("reads_outcome = false", "reads_outcome = true")
    with pytest.raises(CampaignError, match="reads no outcome"):
        approve(campaign(project, idea, [power_reading_outcome]), root=project)


# --- Run -------------------------------------------------------------------------------------


def test_a_campaign_runs_every_step_and_links_every_entry(project, idea):
    approved(project, idea, [POWER, estimate()])
    assert run("c1", project, say=lambda _: None) == "complete"
    camp = next(e for e in entries(project) if e["type"] == "campaign")
    mine = [e for e in entries(project) if e["links"].get("campaign") == camp["id"]]
    assert sorted(e["type"] for e in mine) == ["read", "read", "run", "run", "spec"]
    spec = next(e for e in mine if e["type"] == "spec")
    # The rule was set when the campaign was approved, before any outcome was read.
    assert spec["body"]["kill_rules"][0]["set_at"] == camp["created_at"]
    assert spec["body"]["kill_rules"][0]["post_hoc"] is False


def test_the_run_stops_at_a_met_kill_rule(project, idea):
    approved(project, idea, [estimate(field="estimates.d.estimate", value=0.5), POWER])
    assert run("c1", project, say=lambda _: None) == "stopped"
    [stop] = stops(project)
    assert stop["body"]["details"]["cause"] == "design"
    assert "k1 met" in stop["body"]["details"]["reason"]
    assert stop["visibility"] == "process"
    assert not [e for e in entries(project) if e["body"].get("kind") == "power"]
    with pytest.raises(CampaignError, match="stopped for good"):
        run("c1", project, say=lambda _: None)


def test_the_run_stops_at_a_rule_that_cannot_be_read(project, idea):
    approved(project, idea, [estimate(field="estimates.nope.se"), POWER])
    assert run("c1", project, say=lambda _: None) == "stopped"
    [stop] = stops(project)
    assert stop["body"]["details"]["cause"] == "spec"
    assert "could not be read" in stop["body"]["details"]["reason"]


def test_a_failed_backend_is_a_plumbing_stop_that_can_be_retried(project, idea, monkeypatch):
    from rain.backends import BackendError

    def broken(*_):
        raise BackendError("Rscript was not found")

    approved(project, idea, [estimate()])
    monkeypatch.setattr("rain.estimate.run_r", broken)
    assert run("c1", project, say=lambda _: None) == "stopped"
    assert stops(project)[0]["body"]["details"] | {"reason": ""} == {
        "campaign": "c1",
        "step": "e1",
        "cause": "plumbing",
        "final": False,
        "reason": "",
        "run": stops(project)[0]["body"]["details"]["run"],
    }
    monkeypatch.setattr("rain.estimate.run_r", fake_backend)
    assert run("c1", project, say=lambda _: None) == "complete"


@pytest.mark.parametrize(
    ("budget", "says"),
    [
        ({"max_steps": 1}, "max_steps"),
        ({"max_specs": 1}, "max_specs"),
        ({"max_hours": 1e-9}, "max_hours"),
    ],
)
def test_budget_limits_stop_the_run(project, idea, budget, says):
    approved(project, idea, [estimate("e1"), estimate("e2")], budget=budget)
    assert run("c1", project, say=lambda _: None) == "stopped"
    [stop] = stops(project)
    assert stop["body"]["details"]["step"] == "e2"
    assert says in stop["body"]["details"]["reason"]
    assert len([e for e in entries(project) if e["type"] == "spec"]) == 1


def test_a_data_task_blocks_the_run_until_marked_done(project, idea):
    approved(project, idea, [POWER, DATA, estimate()])
    said = []
    assert run("c1", project, say=said.append) == "waiting"
    assert "Build x2" in said[-1]
    assert run("c1", project, say=said.append) == "waiting"
    assert not [e for e in entries(project) if e["type"] == "spec"]
    with pytest.raises(CampaignError, match="no data step"):
        step_done("c1", "e1", "done", project)
    step_done("c1", "d1", "Built x2 in data/x2.csv", project)
    assert run("c1", project, say=said.append) == "complete"
    with pytest.raises(CampaignError, match="already done"):
        step_done("c1", "d1", "again", project)


# --- Forks -----------------------------------------------------------------------------------


def test_forks_run_only_inside_the_envelope_and_count_against_the_budget(project, idea):
    envelope = 'controls = [["x1"], ["x1", "tiny"]]'
    approved(project, idea, [estimate()], budget={"max_forks_per_step": 1}, forks=envelope)
    with pytest.raises(CampaignError, match="has not run yet"):
        fork("c1", "e1", {"controls": ["x1"]}, project)
    run("c1", project, say=lambda _: None)
    with pytest.raises(CampaignError, match="outside the fork envelope"):
        fork("c1", "e1", {"cluster": "unit"}, project)
    with pytest.raises(CampaignError, match="outside the fork envelope"):
        fork("c1", "e1", {"controls": ["tiny"]}, project)
    forked = fork("c1", "e1", {"controls": ["x1"]}, project)
    assert forked["body"]["campaign"] == {"slug": "c1", "step": "e1", "fork": {"controls": ["x1"]}}
    spec = Ledger(project).get(forked["links"]["spec"])
    plan_spec = next(e for e in entries(project) if e["type"] == "spec")
    assert spec["parent_id"] == plan_spec["id"]
    with pytest.raises(CampaignError, match="already ran"):
        fork("c1", "e1", {"controls": ["x1"]}, project)
    with pytest.raises(CampaignError, match="used its 1 fork"):
        fork("c1", "e1", {"controls": ["x1", "tiny"]}, project)
    camp = next(e for e in entries(project) if e["type"] == "campaign")
    assert progress(entries(project), camp)["used"]["max_steps"] == 2


# --- The autonomy dial -----------------------------------------------------------------------


def test_autonomy_level_0_refuses_to_run_but_drafts(project, idea):
    approved(project, idea, [estimate()])
    set_config(project, "level = 1", "level = 0")
    with pytest.raises(CampaignError, match="autonomy.level is 0"):
        run("c1", project, say=lambda _: None)
    assert draft(idea, "c2", project).is_file()


def test_unattended_needs_the_setting(project, idea):
    approved(project, idea, [estimate()])
    with pytest.raises(CampaignError, match="unattended.enabled"):
        run("c1", project, unattended=True, say=lambda _: None)


def test_unattended_refuses_an_added_step(project, idea):
    set_config(project, "enabled = false", "enabled = true")
    path = approved(project, idea, [estimate()])
    path.write_text(path.read_text(encoding="utf-8") + estimate("e9"), encoding="utf-8")
    with pytest.raises(CampaignError, match=r"adds steps \['e9'\].*floor rule 5"):
        run("c1", project, unattended=True, say=lambda _: None)
    assert not [e for e in entries(project) if e["type"] == "run"]


def test_an_unattended_run_cannot_add_ideas_or_start_another_campaign(
    project, idea, monkeypatch, tmp_path
):
    set_config(project, "enabled = false", "enabled = true")
    approved(project, idea, [estimate()])
    approved(project, idea, [estimate()], slug="other")
    assert run("c1", project, unattended=True, say=lambda _: None) == "complete"
    monkeypatch.setenv("RAIN_UNATTENDED", "c1")
    with pytest.raises(CampaignError, match="floor rule 5"):
        run("other", project, say=lambda _: None)
    with pytest.raises(CampaignError, match="floor rule 5"):
        draft(idea, "c3", project)
    with pytest.raises(LedgerError, match="cannot add ideas"):
        rain.log("idea", {"question": "New?"}, root=project)


def test_level_2_commits_only_to_an_exploration_branch(project, idea, commit, capsys):
    root = ["--root", str(project), "campaign", "run", "c1", "--commit"]
    approved(project, idea, [estimate()])
    commit(project, "start")
    assert main(root) == 1
    assert "autonomy.level = 2" in capsys.readouterr().err
    set_config(project, "level = 1", "level = 2")
    assert main(root) == 1
    assert "exploration branch" in capsys.readouterr().err
    assert not [e for e in entries(project) if e["type"] == "run"]  # refused before running
    commit(project, "level 2")
    subprocess.run(["git", "switch", "-q", "-c", "explore/c1"], cwd=project, check=True)
    assert main(root) == 0
    [run_entry] = [e for e in entries(project) if e["type"] == "run"]
    tracked = subprocess.run(
        ["git", "ls-files", "ledger"], cwd=project, capture_output=True, text=True
    ).stdout
    assert run_entry["id"] in tracked


# --- Close-out -------------------------------------------------------------------------------


def _closed(project, idea, **kwargs):
    approved(project, idea, [POWER, estimate()], **kwargs)
    run("c1", project, say=lambda _: None)
    fork("c1", "e1", {"controls": ["x1"]}, project)
    return close("c1", ["Try the census controls."], ["Read the fork first."], None, project)


def test_close_out_numbers_match_the_ledger_entries(project, idea):
    path, entry = _closed(project, idea)
    text = path.read_text(encoding="utf-8")
    happened = text.split("## What happened")[1].split("### Unexplained")[0]
    by_id = {e["id"]: e for e in entries(project)}
    blocks = re.split(r"\n(?=- )", happened)
    checked = 0
    for block in blocks:
        run_id = re.search(r"run ([0-9A-Z]{26})", block)
        if not run_id:
            continue
        b = by_id[run_id.group(1)]["body"]
        for term, est in b.get("estimates", {}).items():
            line = f"{term}: estimate {est['estimate']!r}, SE {est['se']!r}, 95% CI "
            assert line + f"[{est['ci_low']!r}, {est['ci_high']!r}]" in block
            checked += 1
        if "power" in b:
            assert f"MDE {b['power']['mde']!r}, SE {b['power']['se']!r}" in block
            checked += 1
        for rule in b["kill_rules"]:
            assert f"observed {rule['observed']!r}" in block
        # Every number on these lines is one the entry holds.
        stored = repr(b)
        for number in re.findall(r"(?<![\w.])-?\d+\.\d+(?:e-?\d+)?", block):
            assert number in stored, number
    assert checked == 3  # the power check, the plan estimate and the fork
    assert entry["body"]["kind"] == "campaign-close"
    assert entry["body"]["next_time"] == ["Try the census controls."]
    assert entry["visibility"] == "outcome"  # next-time text may describe results
    for section in ("What we tested", "What it means", "Stops and their causes", "Next time"):
        assert f"## {section}" in text
    decisions = text.split("## Decisions for you")[1].strip().splitlines()
    assert decisions[0] == "1. Read the fork first." and len(decisions) <= 5


def test_disagreeing_runs_are_listed_and_not_averaged(project, idea):
    path, _ = _closed(project, idea)
    text = path.read_text(encoding="utf-8")
    diffs = text.split("### Unexplained differences")[1].split("## What it means")[0]
    assert (
        "`d` on `panel/y`" in diffs
        and "1.0" in diffs
        and "-1.0" in diffs
        and "Not averaged" in diffs
    )
    assert "0.0" not in diffs  # no average of 1.0 and -1.0


def test_close_needs_next_time_and_at_most_five_decisions(project, idea):
    approved(project, idea, [estimate()])
    with pytest.raises(CampaignError, match="next-time is empty"):
        close("c1", [" "], [], None, project)
    with pytest.raises(CampaignError, match="at most 5"):
        close("c1", ["x"], [f"d{k}" for k in range(6)], None, project)
    close("c1", ["x"], [], None, project)
    with pytest.raises(CampaignError, match="already closed"):
        close("c1", ["x"], [], None, project)
    with pytest.raises(CampaignError, match="is closed"):
        run("c1", project, say=lambda _: None)


# --- Ideas mode ------------------------------------------------------------------------------

PROPOSAL = """
[[proposals]]
question = "Does d move z?"
design_family = "fe"
outcome = "z"
variation_source = "The 2010 reform's staggered roll-out across states"
variation_why = "Roll-out order was set by a lottery (Decree 12/2009)"
data = ["panel", "reform roll-out dates"]
sesoi = 0.2
sesoi_source = "Smith (2020), table 3"
"""


def _proposals(tmp_path, n=1, text=PROPOSAL):
    path = tmp_path / "proposals.toml"
    path.write_text(text * n, encoding="utf-8")
    return path


def test_proposals_are_post_hoc_linked_to_the_campaign_and_capped(project, idea, tmp_path):
    with pytest.raises(CampaignError, match="not approved"):
        propose("c1", _proposals(tmp_path), project)
    approved(project, idea, [estimate()])
    run("c1", project, say=lambda _: None)
    with pytest.raises(CampaignError, match="not closed"):
        propose("c1", _proposals(tmp_path), project)
    _, closed = close("c1", ["Try z."], [], None, project)
    text = digest("c1", project)
    assert "Try z." in text and "e1 (estimate): ok" in text
    [new] = propose("c1", _proposals(tmp_path), project)
    camp = next(e for e in entries(project) if e["type"] == "campaign")
    assert new["parent_id"] == camp["id"] and new["links"]["campaign"] == camp["id"]
    assert new["body"]["post_hoc"] is True
    assert new["body"]["data_needed"] == [
        {"name": "panel", "registered": True},
        {"name": "reform roll-out dates", "registered": False},
    ]
    with pytest.raises(CampaignError, match="at most 5"):
        propose("c1", _proposals(tmp_path, 5), project)
    assert len(propose("c1", _proposals(tmp_path, 4), project)) == 4


@pytest.mark.parametrize(
    "field", ["question", "variation_source", "variation_why", "data", "sesoi", "sesoi_source"]
)
def test_a_proposal_missing_a_required_field_is_refused(project, idea, tmp_path, field):
    approved(project, idea, [estimate()])
    close("c1", ["x"], [], None, project)
    lines = [line for line in PROPOSAL.splitlines() if not line.startswith(f"{field} =")]
    path = _proposals(tmp_path, 2, "\n".join(lines) + "\n")
    with pytest.raises(CampaignError, match="nothing recorded"):
        propose("c1", path, project)
    assert [e for e in entries(project) if e["type"] == "idea"] == [Ledger(project).get(idea)]


def test_a_proposed_idea_still_needs_the_power_gate(project, idea, tmp_path):
    from rain.power import PowerError

    approved(project, idea, [estimate()])
    close("c1", ["x"], [], None, project)
    [new] = propose("c1", _proposals(tmp_path), project)
    with pytest.raises(PowerError, match="power gate"):
        rain.log(
            "status_change", {"target": new["id"], "to": "exploring", "reason": "go"}, root=project
        )


def test_draft_fills_the_template_from_the_ledger_and_never_overwrites(project, idea, monkeypatch):
    monkeypatch.setenv("RAIN_ACTOR_KIND", "agent")  # any agent may draft
    path = draft(idea, None, project)
    assert path.name == "does-d-move-y.toml"
    text = path.read_text(encoding="utf-8")
    assert f'idea = "{idea}"' in text and 'outcome = "y"' in text and 'dataset = "panel"' in text
    with pytest.raises(CampaignError, match="already exists"):
        draft(idea, None, project)
    path.write_text(text.replace("<treatment column>", "d"), encoding="utf-8")  # the edit
    monkeypatch.setenv("RAIN_ACTOR_KIND", "human")
    assert approve(path, root=project)["body"]["slug"] == "does-d-move-y"


def test_power_refuses_simulation_for_an_estimator_without_rain_fit(project, idea):
    from rain.power import PowerError, run_power

    path = project / "rd.toml"
    text = """[spec]
estimator = "rd"
outcome = "y"
running_variable = "x1"
[data]
dataset = "panel"
[power]
method = "simulation"
sesoi = 1.0
sesoi_source = "x"
"""
    path.write_text(text, encoding="utf-8")
    with pytest.raises(PowerError, match="rd_local_linear"):
        run_power(path, project)


def test_cli_end_to_end_without_r(project, idea, tmp_path, capsys):
    root = ["--root", str(project)]
    assert main([*root, "campaign", "draft", idea, "--slug", "d1"]) == 0
    path = campaign(project, idea, [POWER, DATA, estimate()])
    assert main([*root, "campaign", "approve", str(path)]) == 0
    assert main([*root, "campaign", "run", "c1"]) == 3  # waiting for the data task
    assert main([*root, "campaign", "step-done", "c1", "d1", "--note", "built"]) == 0
    assert main([*root, "campaign", "run", "c1"]) == 0
    assert main([*root, "campaign", "fork", "c1", "e1", "--set", 'controls=["x1"]']) == 0
    assert main([*root, "campaign", "close", "c1", "--next-time", "Try z."]) == 0
    assert main([*root, "ideas", "digest", "c1"]) == 0
    assert (
        main([*root, "ideas", "propose", "--from", "c1", "--file", str(_proposals(tmp_path))]) == 0
    )
    assert (project / "campaigns" / "c1-report.md").is_file()
    assert Path(project / "campaigns" / "d1.toml").is_file()
    assert "post hoc" in capsys.readouterr().out
