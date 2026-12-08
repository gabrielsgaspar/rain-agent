"""Read and write the ledger: one JSON file per entry (ADR 0002, sections 1 and 2)."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from rain.ledger.envelope import make_entry
from rain.ledger.schema import validate_entry

CONFIG_NAME = "rain.toml"
ENTRIES_DIR = Path("ledger") / "entries"


class LedgerError(RuntimeError):
    """The ledger could not be found or written. The action that needed it must stop."""


def find_root(start: Path | None = None) -> Path:
    """The nearest folder at or above ``start`` that holds ``rain.toml``."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / CONFIG_NAME).is_file():
            return folder
    raise LedgerError(
        f"no {CONFIG_NAME} found in {here} or any folder above it. Run `rain init` first."
    )


class Ledger:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.entries_dir = root / ENTRIES_DIR

    @classmethod
    def find(cls, start: Path | None = None) -> Ledger:
        return cls(find_root(start))

    def path_for(self, entry: dict[str, Any]) -> Path:
        year, month = entry["created_at"][:4], entry["created_at"][5:7]
        return self.entries_dir / year / month / f"{entry['id']}.json"

    def write(self, entry: dict[str, Any]) -> Path:
        """Validate and write a new entry. Never opens an existing file for writing."""
        try:
            validate_entry(entry)
        except Exception as error:  # schema problems stop the action
            raise LedgerError(f"entry not written: {error}") from error
        target = self.path_for(entry)
        target.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(entry, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.link(tmp_name, target)  # fails if the target exists: append-only
        except FileExistsError as error:
            raise LedgerError(f"refusing to overwrite existing entry {target}") from error
        except OSError as error:
            raise LedgerError(f"entry not written to {target}: {error}") from error
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return target

    def add(self, entry_type: str, body: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        """Build an entry and write it. Returns the entry."""
        entry = make_entry(entry_type, body, root=self.root, **kwargs)
        self.write(entry)
        return entry

    def files(self) -> list[Path]:
        if not self.entries_dir.exists():
            return []
        return sorted(p for p in self.entries_dir.rglob("*.json") if not p.name.startswith("."))

    def entries(self, entry_type: str | None = None) -> Iterator[dict[str, Any]]:
        """All entries, oldest first (ULIDs sort by time)."""
        for path in sorted(self.files(), key=lambda p: p.stem):
            with open(path, encoding="utf-8") as handle:
                entry = json.load(handle)
            if entry_type is None or entry.get("type") == entry_type:
                yield entry

    def get(self, entry_id: str) -> dict[str, Any]:
        matches = [p for p in self.files() if p.stem == entry_id]
        if not matches:
            raise LedgerError(f"no entry with id {entry_id}")
        with open(matches[0], encoding="utf-8") as handle:
            return json.load(handle)
