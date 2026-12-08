"""`rain index`: a SQLite cache of the ledger for queries (ADR 0002, section 1).

The JSON files are the record; this index can always be deleted and rebuilt. It lives in
``.rain/index.sqlite``, which ``rain init`` keeps out of Git.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from rain.ledger.store import Ledger


def build_index(ledger: Ledger) -> Path:
    target = ledger.root / ".rain" / "index.sqlite"
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        target.unlink()
    with sqlite3.connect(target) as db:
        db.execute(
            "CREATE TABLE entries (id TEXT PRIMARY KEY, type TEXT, created_at TEXT,"
            " actor_kind TEXT, visibility TEXT, parent_id TEXT, entry JSON)"
        )
        db.execute("CREATE TABLE links (id TEXT, name TEXT, target TEXT)")
        for entry in ledger.entries():
            db.execute(
                "INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    entry["id"],
                    entry["type"],
                    entry["created_at"],
                    entry["actor"]["kind"],
                    entry["visibility"],
                    entry.get("parent_id"),
                    json.dumps(entry),
                ),
            )
            for name, targets in (entry.get("links") or {}).items():
                for linked in targets if isinstance(targets, list) else [targets]:
                    db.execute("INSERT INTO links VALUES (?, ?, ?)", (entry["id"], name, linked))
    return target
