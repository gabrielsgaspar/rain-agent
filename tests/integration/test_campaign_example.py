"""The campaign example under examples/campaign-fe-rd, end to end with R."""

import importlib.util
import re
from pathlib import Path

import pytest

from rain.ledger import Ledger

SCRIPT = Path(__file__).resolve().parents[2] / "examples" / "campaign-fe-rd" / "run_example.py"


@pytest.mark.needs_r
def test_the_campaign_example_runs_end_to_end(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RAIN_ACTOR_KIND", "agent")
    monkeypatch.delenv("RAIN_UNATTENDED", raising=False)
    spec = importlib.util.spec_from_file_location("run_example", SCRIPT)
    example = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(example)
    root = tmp_path / "demo"
    example.build(root)

    entries = list(Ledger(root).entries())
    by_id = {e["id"]: e for e in entries}
    camps = [e for e in entries if e["type"] == "campaign"]
    assert [c["actor"]["kind"] for c in camps] == ["human", "human"]
    for camp in camps:
        slug = camp["body"]["slug"]
        text = (root / "campaigns" / f"{slug}-report.md").read_text(encoding="utf-8")
        assert "Every step ran and no kill rule was met." in text
        for run_id in re.findall(r"run ([0-9A-Z]{26})", text):
            assert camp["id"] == by_id[run_id]["links"]["campaign"]
        for term, number in re.findall(r"- (\w+): estimate (\S+),", text):
            assert any(
                repr(e["body"].get("estimates", {}).get(term, {}).get("estimate")) == number
                for e in entries
            )
    fe = next(e for e in entries if e["type"] == "run" and "d" in e["body"].get("estimates", {}))
    assert abs(fe["body"]["estimates"]["d"]["estimate"] - 2.0) < 0.2
    rd = next(e for e in entries if e["type"] == "run" and "rd" in e["body"].get("estimates", {}))
    assert abs(rd["body"]["estimates"]["rd"]["estimate"] - 0.5) < 0.15
    proposed = [e for e in entries if e["type"] == "idea" and e.get("parent_id")]
    assert len(proposed) == 2 and all(p["body"]["post_hoc"] for p in proposed)
    assert {p["parent_id"] for p in proposed} == {camps[1]["id"]}
