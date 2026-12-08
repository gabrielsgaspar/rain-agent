import json
import subprocess
import sys
from pathlib import Path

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
    assert {p.parent.name for p in skills} == {"setup-interview", "ledger", "fe-panel"}
    for path in skills:
        fields = _frontmatter(path)
        assert fields.get("name") == path.parent.name
        assert len(fields.get("description", "")) > 40


def _hook(path: str) -> int:
    payload = json.dumps({"tool_input": {"file_path": path}})
    done = subprocess.run(
        [sys.executable, str(PLUGIN / "hooks" / "protect_ledger.py")],
        input=payload,
        text=True,
        capture_output=True,
    )
    return done.returncode


def test_hook_blocks_ledger_edits_and_allows_others():
    assert _hook("/home/me/study/ledger/entries/2026/12/X.json") == 2
    assert _hook("C:\\study\\ledger\\entries\\2026\\12\\X.json") == 2
    assert _hook("/home/me/study/analysis/model.py") == 0
