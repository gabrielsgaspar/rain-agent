import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "plugin"


def _frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} has no frontmatter"
    block = text.split("---\n", 2)[1]
    fields = {}
    for line in block.splitlines():
        if ":" in line and not line.startswith(" "):
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return fields


def test_manifests_parse():
    plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text("utf-8"))
    market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text("utf-8"))
    assert plugin["name"] == "rain"
    assert market["plugins"][0]["source"] == "./plugin"
    json.loads((PLUGIN / "hooks" / "hooks.json").read_text("utf-8"))


def test_every_skill_has_name_and_description():
    skills = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
    names = {"setup-interview", "ledger", "fe-panel", "rd", "power-check", "campaign", "ideas"}
    assert {p.parent.name for p in skills} == names
    for path in skills:
        fields = _frontmatter(path)
        assert fields.get("name") == path.parent.name
        assert len(fields.get("description", "")) > 40


def test_every_agent_has_name_and_description():
    agents = sorted((PLUGIN / "agents").glob("*.md"))
    assert {p.stem for p in agents} == {"referee", "planner", "explorer"}
    for path in agents:
        fields = _frontmatter(path)
        assert fields.get("name") == path.stem
        assert len(fields.get("description", "")) > 40
    planner = (PLUGIN / "agents" / "planner.md").read_text("utf-8")
    assert "never approve" in planner.lower()


def _hook(path: str) -> int:
    payload = json.dumps({"tool_input": {"file_path": path}})
    done = subprocess.run(
        [sys.executable, "-m", "rain.cli.main", "hook", "protect-ledger"],
        input=payload,
        text=True,
        capture_output=True,
    )
    return done.returncode


def test_hook_blocks_ledger_edits_and_allows_others():
    assert _hook("/home/me/study/ledger/entries/2026/12/X.json") == 2
    assert _hook(r"C:\study\ledger\entries\2026\12\X.json") == 2
    assert _hook("ledger/entries/2026/12/X.json") == 2
    assert _hook("/home/me/study/analysis/model.py") == 0


def test_hook_allows_a_payload_it_cannot_read():
    done = subprocess.run(
        [sys.executable, "-m", "rain.cli.main", "hook", "protect-ledger"],
        input="not json",
        text=True,
        capture_output=True,
    )
    assert done.returncode == 0


def test_hooks_json_calls_rain_not_python_and_blocks_on_failure():
    text = (PLUGIN / "hooks" / "hooks.json").read_text("utf-8")
    assert "python" not in text and "/dev/null" not in text
    hooks = json.loads(text)["hooks"]
    guard = hooks["PreToolUse"][0]["hooks"][0]
    assert guard["command"] == "rain hook protect-ledger"
    assert guard["onFailure"] == "block"  # needs Claude Code 2.1.295 or later


def test_hook_reads_a_payload_with_a_utf8_bom():
    """Windows PowerShell 5.1 prepends a BOM to piped text; the hook must still block."""
    body = json.dumps({"tool_input": {"file_path": "ledger/entries/x.json"}})
    payload = body.encode("utf-8-sig")
    done = subprocess.run(
        [sys.executable, "-m", "rain.cli.main", "hook", "protect-ledger"],
        input=payload,
        capture_output=True,
    )
    assert done.returncode == 2


def _hooks() -> dict:
    return json.loads((PLUGIN / "hooks" / "hooks.json").read_text("utf-8"))["hooks"]


def test_guard_runs_only_on_ledger_paths_and_blocks_on_failure():
    """With `rain` missing the guard fails, and onFailure blocks. The `if` limits that to ledger
    paths, so every other Edit and Write keeps working. Observed in Claude Code 2.1.335."""
    group = _hooks()["PreToolUse"][0]
    tools = group["matcher"].split("|")
    rules = set()
    for hook in group["hooks"]:
        assert hook["command"] == "rain hook protect-ledger"
        assert hook["onFailure"] == "block"
        assert "if" in hook, "a guard with no `if` blocks every edit when rain is missing"
        rules.add(hook["if"])
    # Relative to the project, and absolute (`//`): a path in another project is guarded too.
    assert rules == {f"{t}({p}/ledger/entries/**)" for t in tools for p in ("**", "//**")}


def _sh(command: str, path_dir: Path) -> subprocess.CompletedProcess:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("hooks run in a POSIX shell; none found")
    env = {"PATH": str(path_dir)}
    return subprocess.run([bash, "-c", command], env=env, capture_output=True, text=True)


def test_session_start_warns_loudly_when_rain_is_missing(tmp_path):
    command = _hooks()["SessionStart"][0]["hooks"][0]["command"]
    done = _sh(command, tmp_path)  # tmp_path is empty: no `rain`
    assert done.returncode == 0
    out = json.loads(done.stdout)
    assert "not installed or not on PATH" in out["systemMessage"]
    assert "install" in out["hookSpecificOutput"]["additionalContext"].lower()
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"


@pytest.mark.parametrize("code", [0, 3])
def test_session_start_passes_a_working_or_failing_rain_through(tmp_path, code):
    fake = tmp_path / "rain"
    fake.write_text(f"#!/bin/sh\necho status line\nexit {code}\n", encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    command = _hooks()["SessionStart"][0]["hooks"][0]["command"]
    done = _sh(command, tmp_path)
    assert done.returncode == code
    assert done.stdout.strip() == "status line"  # no warning when rain exists
