"""Shared fixtures. Tests never call the network or a model."""

import subprocess
from pathlib import Path

import pytest

from rain.backends import r_available
from rain.project import init


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fresh Rain project in its own Git repository, with a human actor."""
    monkeypatch.setenv("RAIN_ACTOR_KIND", "human")
    monkeypatch.setenv("RAIN_ACTOR_NAME", "test")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "test@example.org")
    _git(tmp_path, "config", "user.name", "Test")
    init(tmp_path, "test-project", "look_logging")
    return tmp_path


@pytest.fixture
def commit():
    def _commit(root: Path, message: str = "commit") -> None:
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", message)

    return _commit


def pytest_collection_modifyitems(config, items):
    if r_available():
        return
    skip = pytest.mark.skip(reason="needs Rscript with the R packages jsonlite and fixest")
    for item in items:
        if "needs_r" in item.keywords:
            item.add_marker(skip)
