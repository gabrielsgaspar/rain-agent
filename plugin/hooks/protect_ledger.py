"""PreToolUse hook: refuse direct edits to Rain ledger entries (a backstop, not the guarantee).

Reads the hook payload on stdin. Exit code 2 blocks the tool call and shows the reason to
Claude. Writes through Bash are not seen by this hook; `rain verify` catches those.
"""

import json
import sys

try:
    payload = json.load(sys.stdin)
except (json.JSONDecodeError, ValueError):
    sys.exit(0)
tool_input = payload.get("tool_input") or {}
path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
normalised = path.replace("\\", "/")
if "/ledger/entries/" in normalised or normalised.startswith("ledger/entries/"):
    print(
        "Rain ledger entries are append-only and written only by the `rain` command. "
        "To correct an entry, write a new one with `rain log <type> --body <file> "
        "--supersedes <id>`.",
        file=sys.stderr,
    )
    sys.exit(2)
sys.exit(0)
