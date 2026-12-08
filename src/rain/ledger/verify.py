"""`rain verify`: check that the ledger is intact (ADR 0002, section 2).

Checks, for every entry file:
1. it parses and matches the envelope and body schemas;
2. its ``body_sha256`` matches its body, and its ``entry_sha256`` (when it has one; entries
   written before it existed do not) matches the whole entry without the two hash fields;
3. its file name and folder match its id and date;
and, when the project is a Git repository:
4. no entry file was modified or deleted after its first commit (Git history is the tamper
   evidence; no custom hash chain);
5. no committed entry file has uncommitted changes or deletions.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from rain.ledger.envelope import body_sha256, entry_sha256
from rain.ledger.schema import validate_entry
from rain.ledger.store import ENTRIES_DIR, Ledger


def _git(root: Path, *args: str) -> str | None:
    try:
        return subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def verify(ledger: Ledger) -> list[str]:
    """Return a list of problems; an empty list means the ledger is intact."""
    problems: list[str] = []
    for path in ledger.files():
        rel = path.relative_to(ledger.root)
        try:
            with open(path, encoding="utf-8") as handle:
                entry = json.load(handle)
        except (OSError, json.JSONDecodeError) as error:
            problems.append(f"{rel}: cannot be read as JSON ({error})")
            continue
        try:
            validate_entry(entry)
        except Exception as error:
            problems.append(f"{rel}: {error}")
            continue
        if body_sha256(entry["body"]) != entry["body_sha256"]:
            problems.append(f"{rel}: body does not match body_sha256 (the entry was edited)")
        if "entry_sha256" in entry and entry_sha256(entry) != entry["entry_sha256"]:
            problems.append(f"{rel}: entry does not match entry_sha256 (the entry was edited)")
        if path != ledger.path_for(entry):
            problems.append(f"{rel}: file name or folder does not match the entry's id and date")

    inside = _git(ledger.root, "rev-parse", "--is-inside-work-tree")
    if inside and inside.strip() == "true":
        entries = ENTRIES_DIR.as_posix()
        changed = _git(
            ledger.root, "log", "--diff-filter=MD", "--name-only", "--format=", "--", entries
        )
        for name in sorted({n for n in (changed or "").splitlines() if n.strip()}):
            problems.append(f"{name}: modified or deleted in Git history after its first commit")
        status = _git(ledger.root, "status", "--porcelain", "--", entries) or ""
        for line in status.splitlines():
            code, name = line[:2], line[3:]
            if "M" in code or "D" in code:
                problems.append(f"{name}: committed entry has uncommitted changes ({code.strip()})")
    return problems
