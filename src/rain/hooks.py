"""Claude Code hook commands (``rain hook ...``). Backstops only, never the guarantee.

Hooks call ``rain`` instead of a Python script, so they run the same on Windows, macOS and
Linux (``python3`` often does not exist on Windows).
"""

from __future__ import annotations

import json
from typing import TextIO

BLOCK_MESSAGE = (
    "Rain ledger entries are append-only and written only by the `rain` command. "
    "To correct an entry, write a new one with `rain log <type> --body <file> "
    "--supersedes <id>`."
)


def protect_ledger(payload_text: str) -> str | None:
    """The reason to block a tool call that edits a ledger entry, or None to allow it.

    ``payload_text`` is the PreToolUse payload. Writes through Bash are not seen here;
    ``rain verify`` catches those. A payload that is not JSON is allowed (backstop).
    """
    try:
        payload = json.loads(payload_text)
    except ValueError:
        return None
    tool_input = payload.get("tool_input") if isinstance(payload, dict) else None
    tool_input = tool_input or {}
    path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
    normalised = path.replace("\\", "/")
    if "/ledger/entries/" in normalised or normalised.startswith("ledger/entries/"):
        return BLOCK_MESSAGE
    return None


def run_protect_ledger(stdin: TextIO, stderr: TextIO) -> int:
    """Exit code for the hook: 2 blocks the tool call and shows the reason to Claude."""
    reason = protect_ledger(stdin.read())
    if reason:
        print(reason, file=stderr)
        return 2
    return 0
