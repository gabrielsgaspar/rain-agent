import json

import pytest

from rain.ledger import Ledger, LedgerError
from rain.ledger.envelope import body_sha256, make_entry


def test_write_and_read_back(project):
    ledger = Ledger(project)
    entry = ledger.add("decision", {"what": "test", "by": "pytest"})
    assert ledger.get(entry["id"]) == entry
    assert entry["body_sha256"] == body_sha256(entry["body"])
    assert entry["actor"] == {"kind": "human", "name": "test"}


def test_writer_never_overwrites(project):
    ledger = Ledger(project)
    entry = ledger.add("decision", {"what": "first", "by": "pytest"})
    path = ledger.path_for(entry)
    before = path.read_bytes()
    with pytest.raises(LedgerError, match="refusing to overwrite"):
        ledger.write(entry)
    assert path.read_bytes() == before


def test_invalid_entry_is_refused_and_nothing_is_written(project):
    ledger = Ledger(project)
    count = len(ledger.files())
    entry = make_entry("decision", {"what": "missing 'by'"}, root=project)
    with pytest.raises(LedgerError, match="entry not written"):
        ledger.write(entry)
    assert len(ledger.files()) == count


def test_unknown_type_is_refused(project):
    with pytest.raises(ValueError, match="unknown entry type"):
        make_entry("result", {}, root=project)


def test_run_with_estimates_is_outcome_visibility(project):
    ledger = Ledger(project)
    process = ledger.add("run", {"status": "failed", "kernel_mediated": True})
    outcome = ledger.add(
        "run",
        {"status": "ok", "kernel_mediated": True, "estimates": {"d": {"estimate": 1.0, "se": 0.1}}},
    )
    assert process["visibility"] == "process"
    assert outcome["visibility"] == "outcome"


def test_files_are_canonical_json(project):
    ledger = Ledger(project)
    entry = ledger.add("decision", {"what": "x", "by": "y"})
    text = ledger.path_for(entry).read_text(encoding="utf-8")
    assert json.loads(text) == entry
    assert text.endswith("\n")


def test_literature_works_need_identifiers(project):
    ledger = Ledger(project)
    with pytest.raises(LedgerError):
        ledger.add(
            "literature_check",
            {
                "queries": [],
                "works": [{"identifier": "Smith (2020)", "retrieved_at": "2026-12-08"}],
            },
        )
    ledger.add(
        "literature_check",
        {
            "queries": [],
            "works": [{"identifier": "doi:10.1086/688443", "retrieved_at": "2026-12-08"}],
        },
    )
