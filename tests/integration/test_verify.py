import json
import subprocess

from rain.ledger import Ledger
from rain.ledger.verify import verify


def test_clean_ledger_verifies(project, commit):
    Ledger(project).add("decision", {"what": "x", "by": "y"})
    commit(project)
    assert verify(Ledger(project)) == []


def test_edit_after_commit_is_caught_by_hash_and_git(project, commit):
    ledger = Ledger(project)
    entry = ledger.add(
        "run",
        {"status": "ok", "kernel_mediated": True, "estimates": {"d": {"estimate": 0.1, "se": 0.2}}},
    )
    commit(project, "add run")
    path = ledger.path_for(entry)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["body"]["estimates"]["d"]["estimate"] = 0.9  # a "better" result
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    problems = verify(ledger)
    assert any("body_sha256" in p for p in problems)
    assert any("uncommitted changes" in p for p in problems)
    commit(project, "tamper")
    assert any("Git history" in p for p in verify(ledger))


def test_edit_that_also_fixes_the_hash_is_still_caught_by_git(project, commit):
    from rain.ledger.envelope import body_sha256

    ledger = Ledger(project)
    entry = ledger.add("decision", {"what": "kill rule k1 set at 0.2", "by": "gabriel"})
    commit(project)
    path = ledger.path_for(entry)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["body"]["what"] = "kill rule k1 set at 0.5"
    data["body_sha256"] = body_sha256(data["body"])
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    commit(project, "quiet edit")
    problems = verify(ledger)
    assert problems and all("body_sha256" not in p for p in problems)
    assert any("Git history" in p for p in problems)


def test_deleted_entry_is_caught(project, commit):
    ledger = Ledger(project)
    entry = ledger.add("decision", {"what": "x", "by": "y"})
    commit(project)
    ledger.path_for(entry).unlink()
    assert any("(D)" in p for p in verify(ledger))
    commit(project, "delete")
    assert any("Git history" in p for p in verify(ledger))


def test_checkout_with_autocrlf_does_not_look_like_a_modified_entry(project, commit):
    """A Windows checkout (core.autocrlf=true) must keep entries LF and verify clean."""
    _git = lambda *a: subprocess.run(["git", *a], cwd=project, check=True, capture_output=True)  # noqa: E731
    _git("config", "core.autocrlf", "true")
    ledger = Ledger(project)
    entry = ledger.add("decision", {"what": "x", "by": "y"})
    commit(project)
    path = ledger.path_for(entry)
    path.unlink()
    _git("checkout", "--", ".")  # what a fresh checkout does
    assert path.is_file() and b"\r" not in path.read_bytes()
    assert verify(Ledger(project)) == []
    assert "ledger/entries/** text eol=lf" in (project / ".gitattributes").read_text("utf-8")
