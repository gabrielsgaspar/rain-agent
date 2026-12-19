"""Build ledger entries: the envelope every entry shares (ADR 0002, section 3)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rain.ids import new_id

SCHEMA_ID = "rain.ledger/1"
ENTRY_TYPES = (
    "idea",
    "status_change",
    "spec",
    "read",
    "run",
    "data_source",
    "data_issue",
    "agent_failure",
    "decision",
    "literature_check",
    "artifact",
    "skill_change",
    "registration",
    "campaign",
)


def canonical_json(value: Any) -> str:
    """The one serialisation used for hashing: sorted keys, no spaces, UTF-8."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def body_sha256(body: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def entry_sha256(entry: dict[str, Any]) -> str:
    """Hash of the whole entry, envelope and body, without the two hash fields."""
    rest = {k: v for k, v in entry.items() if k not in ("body_sha256", "entry_sha256")}
    return hashlib.sha256(canonical_json(rest).encode("utf-8")).hexdigest()


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def detect_actor() -> dict[str, str]:
    """Who is writing. Set RAIN_ACTOR_KIND / RAIN_ACTOR_NAME to be explicit.

    Without them, a shell started by Claude Code (it sets CLAUDECODE=1) counts as an agent,
    and anything else as a human. This is a heuristic, so the runtime adapter (M8) sets the
    variables explicitly for unattended runs.
    """
    kind = os.environ.get("RAIN_ACTOR_KIND")
    actor: dict[str, str] = {}
    if kind in ("human", "agent", "kernel"):
        actor["kind"] = kind
    elif os.environ.get("CLAUDECODE") == "1":
        actor["kind"] = "agent"
        actor["runtime"] = "claude-code"
    else:
        actor["kind"] = "human"
    for key, var in (
        ("name", "RAIN_ACTOR_NAME"),
        ("model", "RAIN_MODEL"),
        ("session", "RAIN_SESSION"),
        ("runtime", "RAIN_RUNTIME"),
    ):
        if os.environ.get(var):
            actor[key] = os.environ[var]
    return actor


def git_state(root: Path) -> tuple[str | None, bool | None]:
    """The project's current commit and whether the working tree has changes."""
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=no"],
                cwd=root,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        )
        return commit, dirty
    except (OSError, subprocess.CalledProcessError):
        return None, None


def now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def make_entry(
    entry_type: str,
    body: dict[str, Any],
    *,
    root: Path,
    actor: dict[str, str] | None = None,
    links: dict[str, Any] | None = None,
    parent_id: str | None = None,
    supersedes: list[str] | None = None,
    origin: dict[str, str] | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Return a complete entry, ready for :meth:`rain.ledger.store.Ledger.write`.

    ``origin`` marks an entry imported from an existing record: {path, date, date_kind,
    sha256}. ``created_at`` stays the time of writing; ``origin.date`` is the record's own.
    """
    from rain import __version__
    from rain.ledger.schema import outcome_fields

    if entry_type not in ENTRY_TYPES:
        raise ValueError(f"unknown entry type {entry_type!r}; expected one of {ENTRY_TYPES}")
    commit, dirty = git_state(root)
    # Fields the schema marks as results make the entry "outcome" (ADR 0002; decision F2).
    outcome = any(body.get(field) for field in outcome_fields(entry_type))
    entry = {
        "schema": SCHEMA_ID,
        "id": new_id(),
        "type": entry_type,
        "created_at": created_at or now_utc(),
        "actor": actor or detect_actor(),
        "project_commit": commit,
        "project_dirty": dirty,
        "kernel_version": __version__,
        "parent_id": parent_id,
        "supersedes": supersedes or [],
        "links": links or {},
        "visibility": "outcome" if outcome else "process",
        "body": body,
        "body_sha256": body_sha256(body),
    }
    if origin is not None:
        entry["origin"] = origin
    entry["entry_sha256"] = entry_sha256(entry)
    return entry
