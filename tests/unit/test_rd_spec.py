"""The rd specification: checks that need no R, and what is recorded when it is refused."""

import pytest

from rain.backends import install_help
from rain.data import add_dataset
from rain.estimate import SpecError, load_spec, run_spec
from rain.ledger import Ledger
from rain.synthetic import RD_DATASET, rd_sample


def _never_run(*_args, **_kwargs):
    raise AssertionError("the backend must not run")


def _project(project, spec_body: str):
    path = rd_sample(project / RD_DATASET["path"], n=200)
    add_dataset(
        RD_DATASET["id"],
        path,
        use_restriction="public",
        roles=RD_DATASET["roles"],
        predetermined=["z"],
        root=project,
    )
    spec = project / "spec.toml"
    spec.write_text(
        f'[spec]\nestimator = "rd"\n{spec_body}\n[data]\ndataset = "synthetic_rd"\n',
        encoding="utf-8",
    )
    return spec


def test_a_missing_running_variable_is_a_failed_run_and_nothing_else(project, monkeypatch):
    monkeypatch.setattr("rain.estimate.run_r", _never_run)
    spec = _project(project, 'outcome = "y"\nrunning_variable = "score"')
    before = {e["id"] for e in Ledger(project).entries()}
    result = run_spec(spec, project)
    assert result.status == "failed" and result.results is None
    assert "running_variable 'score' is not a column of synthetic_rd" in result.error
    assert "Nothing was read or run" in result.error
    ledger = Ledger(project)
    assert [e["type"] for e in ledger.entries() if e["id"] not in before] == ["spec", "run"]
    run = next(ledger.entries("run"))
    assert run["body"]["status"] == "failed" and "read" not in run["links"]
    assert "estimates" not in run["body"] and run["visibility"] == "process"
    assert not (project / "outputs" / "rain" / "runs").exists()


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('outcome = "y"', "needs `running_variable`"),
        ('outcome = "y"\nrunning_variable = "x"\ntreatment = "d"', "does not use"),
        ('outcome = "y"\nrunning_variable = "x"\ncutoff = "0"', "cutoff must be a number"),
        ('outcome = "y"\nrunning_variable = "x"\nbandwidth = 0', "bandwidth must be above 0"),
        ('outcome = "y"\nrunning_variable = "x"\ndonut = -1', "donut must be a number"),
        ('outcome = "y"\nrunning_variable = "x"\nbandwidth = 0.1\ndonut = 0.2', "smaller than"),
        ('outcome = "y"\nrunning_variable = "x"\nplacebo_cutoffs = [0]', "must differ"),
        ('outcome = "y"\nrunning_variable = "x"\npredetermined = "z"', "list of column"),
    ],
)
def test_bad_rd_specs_are_refused(tmp_path, body, message):
    spec = tmp_path / "spec.toml"
    spec.write_text(f'[spec]\nestimator = "rd"\n{body}\n[data]\ndataset = "d"\n', encoding="utf-8")
    with pytest.raises(SpecError, match=message):
        load_spec(spec)


def test_rd_defaults(tmp_path):
    spec = tmp_path / "spec.toml"
    spec.write_text(
        '[spec]\nestimator = "rd"\noutcome = "y"\nrunning_variable = "x"\n[data]\ndataset = "d"\n',
        encoding="utf-8",
    )
    loaded = load_spec(spec)["spec"]
    assert loaded["cutoff"] == 0 and loaded["bandwidth"] is None and loaded["donut"] is None
    assert loaded["placebo_cutoffs"] == [] and loaded["predetermined"] == []


@pytest.mark.parametrize(
    ("body", "message"),
    [
        # Balance results are process fields the learner sees: only predetermined columns.
        ('outcome = "y"\nrunning_variable = "x"\npredetermined = ["w"]', "predetermined"),
        ('outcome = "w"\nrunning_variable = "y"', "is an outcome column"),
    ],
)
def test_outcomes_cannot_reach_the_diagnostics(project, monkeypatch, body, message):
    monkeypatch.setattr("rain.estimate.run_r", _never_run)
    spec = _project(project, body)
    with pytest.raises(SpecError, match=message):
        run_spec(spec, project)
    assert list(Ledger(project).entries("spec")) == []


def test_install_help_names_the_command_for_every_system():
    text = install_help(["rdrobust", "rddensity"], r"C:\Program Files\R\R-4.6.1\bin\Rscript.exe")
    assert "install.packages(c('rdrobust', 'rddensity')" in text
    assert '"C:\\Program Files\\R\\R-4.6.1\\bin\\Rscript.exe" -e' in text
    assert "R_LIBS_USER" in text and "cloud.r-project.org" in text
    assert "Windows and macOS" in text and "r-base-dev" in text and "R-devel" in text
    assert "PowerShell" in text
