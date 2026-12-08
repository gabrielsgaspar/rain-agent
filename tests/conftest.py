"""Shared fixtures. Tests never call the network or a model."""

import os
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
def project_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A fresh Rain project in a given credibility mode, in its own Git repository."""
    monkeypatch.setenv("RAIN_ACTOR_KIND", "human")
    monkeypatch.setenv("RAIN_ACTOR_NAME", "test")

    def _make(mode: str) -> Path:
        root = tmp_path / mode
        root.mkdir()
        _git(root, "init", "-q")
        init(root, f"{mode}-project", mode)
        return root

    return _make


@pytest.fixture
def panel():
    """Write the quickstart panel into a project and register it, as `rain example` does."""
    from rain.data import add_dataset
    from rain.synthetic import EXAMPLE_DATASET, fe_panel

    def _panel(root: Path, seed: int = 1) -> Path:
        path = fe_panel(root / EXAMPLE_DATASET["path"], seed=seed)
        add_dataset(
            EXAMPLE_DATASET["id"],
            path,
            use_restriction="public",
            roles=EXAMPLE_DATASET["roles"],
            root=root,
        )
        return path

    return _panel


@pytest.fixture
def commit():
    def _commit(root: Path, message: str = "commit") -> None:
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", message)

    return _commit


def pytest_collection_modifyitems(config, items):
    if r_available():
        return
    if os.environ.get("RAIN_REQUIRE_R"):  # CI sets this, so a missing R is a failure
        raise pytest.UsageError(
            "RAIN_REQUIRE_R is set, but Rscript or one of the R packages jsonlite, fixest, "
            "rdrobust, rddensity is missing"
        )
    skip = pytest.mark.skip(
        reason="needs Rscript with the R packages jsonlite, fixest, rdrobust and rddensity"
    )
    for item in items:
        if "needs_r" in item.keywords:
            item.add_marker(skip)
