import pytest

from rain.ledger import Ledger
from rain.project import init


def test_init_creates_template_and_first_entry(tmp_path):
    report = init(tmp_path, "study", "split")
    assert "rain.toml" in report.created
    assert (tmp_path / ".rain" / ".gitignore").read_text() == "*\n"
    entries = list(Ledger(tmp_path).entries())
    assert [e["type"] for e in entries] == ["decision"]
    assert 'credibility_mode = "split"' in (tmp_path / "rain.toml").read_text()


def test_init_never_changes_existing_files(tmp_path):
    (tmp_path / "AGENTS.md").write_text("my own rules\n", encoding="utf-8")
    (tmp_path / "data" / "raw").mkdir(parents=True)
    (tmp_path / "data" / "raw" / "important.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    report = init(tmp_path, "study", "look_logging")
    assert "AGENTS.md" in report.skipped
    for path, content in before.items():
        assert path.read_bytes() == content


def test_second_init_adds_no_second_entry(tmp_path):
    init(tmp_path, "study", "split")
    init(tmp_path, "study", "split")
    assert len(list(Ledger(tmp_path).entries("decision"))) == 1


def test_bad_mode_is_refused(tmp_path):
    with pytest.raises(ValueError):
        init(tmp_path, "study", "explore_freely")
