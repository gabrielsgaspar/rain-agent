"""Read and write the ledger: one JSON file per entry (ADR 0002, sections 1 and 2)."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from rain.ledger.envelope import detect_actor, make_entry, now_utc
from rain.ledger.schema import validate_entry

CONFIG_NAME = "rain.toml"
ENTRIES_DIR = Path("ledger") / "entries"


class LedgerError(RuntimeError):
    """The ledger could not be found or written. The action that needed it must stop."""


def _create_exclusive(target: Path, text: str) -> None:
    """Create ``target`` only if it does not exist. A half-written new file is removed."""
    with open(target, "x", encoding="utf-8", newline="\n") as handle:
        try:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            os.unlink(target)
            raise


def project_path(path: str | Path, root: Path) -> str:
    """How a path is stored in a ledger entry: relative to the project root, with "/".

    A path outside the project (a script elsewhere on disk) is stored absolute, with "/".
    """
    full = Path(path).resolve()
    try:
        return full.relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return full.as_posix()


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
            # newline="\n": entries are LF on every system, so Git and `rain verify` agree.
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(tmp_name, target)  # fails if the target exists: append-only
            except FileExistsError:
                raise
            except (OSError, NotImplementedError):
                # No hard links here (exFAT, some network drives). Exclusive creation also
                # fails if the target exists. Never os.replace: on Windows it overwrites.
                _create_exclusive(target, text)
        except FileExistsError as error:
            raise LedgerError(f"refusing to overwrite existing entry {target}") from error
        except OSError as error:
            raise LedgerError(f"entry not written to {target}: {error}") from error
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return target

    def add(self, entry_type: str, body: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        """Build an entry and write it. Returns the entry.

        Specs and ideas get their post-hoc labels here, from the reads already in the ledger,
        so every route that writes one (``rain log``, ``rain.log``, ``rain estimate``) is
        labelled the same way (ADR 0002, section 5).
        """
        created_at = now_utc()
        actor = kwargs.pop("actor", None) or detect_actor()
        if entry_type in ("status_change", "decision", "campaign", "idea"):
            self._check_gates(entry_type, body, actor)
        if entry_type in ("spec", "idea"):
            from rain.credibility import label_post_hoc

            body = label_post_hoc(
                list(self.entries()),
                entry_type,
                body,
                kwargs.get("links"),
                kwargs.get("supersedes"),
                created_at,
            )
        entry = make_entry(
            entry_type, body, root=self.root, actor=actor, created_at=created_at, **kwargs
        )
        self.write(entry)
        return entry

    def _check_gates(self, entry_type: str, body: dict[str, Any], actor: dict[str, str]) -> None:
        """Gates every route that writes an entry passes (``rain log``, the API, the CLI).

        An idea moves to ``exploring`` only past the power gate; only a human may override
        that gate (M4). Raises :class:`rain.power.PowerError`.
        """
        from rain.power import OVERRIDE, PowerError, gate_problem

        if entry_type == "campaign" and actor["kind"] != "human":
            raise LedgerError(
                f"approving a campaign needs a human; this writer's kind is {actor['kind']}. "
                "Ask the researcher to run rain campaign approve."
            )
        bound = os.environ.get("RAIN_UNATTENDED")
        if entry_type == "idea" and bound:
            raise LedgerError(
                f"this is an unattended run of campaign {bound!r}: it cannot add ideas "
                "(floor rule 5)"
            )
        if entry_type == "decision" and body.get("kind") == OVERRIDE and actor["kind"] != "human":
            raise PowerError(
                f"a power_override decision needs a human; this writer's kind is "
                f"{actor['kind']}. Ask the researcher to write it."
            )
        if entry_type == "status_change" and body.get("to") == "exploring":
            from rain.config import load as load_config

            mode = load_config(self.root)["project"]["credibility_mode"]
            problem = gate_problem(list(self.entries()), body.get("target", ""), mode)
            if problem:
                raise PowerError(f"power gate: {problem}")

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
