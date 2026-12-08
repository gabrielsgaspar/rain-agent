"""Every text file is LF in the repository and in a checkout, with autocrlf on or off."""

import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8"
    )
    return done.stdout


def test_gitattributes_covers_every_text_file():
    lines = (REPO / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "* text=auto eol=lf" in lines


def test_no_tracked_file_has_crlf_in_the_index():
    eol = _git(REPO, "ls-files", "--eol")
    bad = [line for line in eol.splitlines() if line.split()[0] in ("i/crlf", "i/mixed")]
    assert bad == []


@pytest.mark.parametrize("autocrlf", ["true", "false"])
def test_checkout_is_lf_and_clean(tmp_path, autocrlf):
    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "-q")
    _git(source, "config", "user.email", "t@example.org")
    _git(source, "config", "user.name", "t")
    _git(source, "config", "core.autocrlf", "false")
    (source / ".gitattributes").write_bytes((REPO / ".gitattributes").read_bytes())
    # Files written with CRLF, as a Windows editor would, in types the old rules missed.
    for name in ("a.md", "b.py", "c.yml", "d.txt", "e.json"):
        (source / name).write_bytes(b"one\r\ntwo\r\n")
    _git(source, "add", ".")
    _git(source, "commit", "-q", "-m", "x")
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", "-c", f"core.autocrlf={autocrlf}", str(source), str(clone))
    assert _git(clone, "status", "--porcelain") == ""
    for name in ("a.md", "b.py", "c.yml", "d.txt", "e.json"):
        assert b"\r" not in (clone / name).read_bytes(), name
