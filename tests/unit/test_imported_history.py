"""Entries imported from an existing project's records (ADR 0002, changes of 2026-12-08)."""

import pytest

import rain
from rain.cli.main import main
from rain.ledger import Ledger, LedgerError
from rain.ledger.verify import verify

ORIGIN = {"path": "research/ideas/0007-gold.md", "date": "2026-11-10", "date_kind": "created"}


def test_imported_entry_keeps_its_origin_and_verifies(project, commit):
    entry_id = rain.log(
        "idea",
        {"question": "Does gold move the ballot?", "kill_criteria_text": ["Fewer than 300."]},
        origin=ORIGIN,
        root=project,
    )
    entry = Ledger(project).get(entry_id)
    assert entry["origin"] == ORIGIN
    assert entry["created_at"].startswith("20") and entry["created_at"] != ORIGIN["date"]
    commit(project)
    assert verify(Ledger(project)) == []


def test_entries_without_origin_have_no_origin_key(project):
    entry_id = rain.log("decision", {"what": "x", "by": "y"}, root=project)
    assert "origin" not in Ledger(project).get(entry_id)


def test_origin_with_an_unknown_key_is_refused(project):
    with pytest.raises(LedgerError, match="origin"):
        rain.log(
            "decision", {"what": "x", "by": "y"}, origin={"path": "a", "who": "b"}, root=project
        )


def test_log_run_for_a_past_run_reads_nothing_today(project):
    run_id = rain.log_run(
        script="explore/0007_gold_gate.py",  # not on disk: pinned by its commit
        script_commit="a" * 40,
        kind="estimate",
        origin={"path": "research/explore-runs/0007/41.json", "date": "2026-11-11T10:00:00Z"},
        root=project,
    )
    body = Ledger(project).get(run_id)["body"]
    assert body["script"] == {"path": "explore/0007_gold_gate.py", "commit": "a" * 40}
    assert "ended_at" not in body  # never stamped with the import time
    assert body["kind"] == "estimate"


def test_log_run_now_still_stamps_ended_at(project):
    run_id = rain.log_run(status="failed", kind="data", root=project)
    body = Ledger(project).get(run_id)["body"]
    assert body["ended_at"].startswith("20") and body["kind"] == "data"


def test_run_script_needs_a_hash_or_a_commit(project):
    with pytest.raises(LedgerError, match="script"):
        rain.log("run", {"status": "ok", "kernel_mediated": False, "script": {"path": "x.py"}},
                 root=project)  # fmt: skip


def test_agent_failure_role_is_optional(project):
    entry_id = rain.log("agent_failure", {"cause": "plumbing", "what": "a timeout"}, root=project)
    assert Ledger(project).get(entry_id)["body"]["cause"] == "plumbing"


def test_decision_still_needs_who_decided(project):
    with pytest.raises(LedgerError, match="by"):
        rain.log("decision", {"what": "no decider"}, root=project)


def test_list_shows_the_record_date_for_imported_entries(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    rain.log("idea", {"question": "Imported?"}, origin=ORIGIN, root=project)
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert "2026-11-10*" in out and "* imported" in out
