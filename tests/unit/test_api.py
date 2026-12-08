import rain
from rain.ledger import Ledger


def test_log_read_and_run_are_self_reported(project):
    script = project / "analysis.py"
    script.write_text("print('hi')\n", encoding="utf-8")
    read_id = rain.log_read(
        dataset="panel",
        columns={"outcome": ["y"], "treatment": ["d"]},
        row_scope="exploration",
        purpose="estimate",
        row_count=10,
        root=project,
    )
    run_id = rain.log_run(
        script=script,
        estimates={"d": {"estimate": 1.0, "se": 0.2}},
        rows={"in": 10, "out": 9, "dropped": {"missing_y": 1}},
        links={"read": read_id},
        root=project,
    )
    ledger = Ledger(project)
    read, run = ledger.get(read_id), ledger.get(run_id)
    assert read["body"]["kernel_mediated"] is False
    assert run["body"]["kernel_mediated"] is False
    assert run["body"]["script"]["path"].endswith("analysis.py")
    assert len(run["body"]["script"]["sha256"]) == 64
    assert run["visibility"] == "outcome"
    assert run["links"] == {"read": read_id}


def test_log_finds_the_project_from_a_subfolder(project, monkeypatch):
    sub = project / "analysis" / "deep"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    entry_id = rain.log("decision", {"what": "from a subfolder", "by": "test"})
    assert Ledger(project).get(entry_id)["body"]["what"] == "from a subfolder"


def test_example_spec_in_repo_matches_the_packaged_one():
    from pathlib import Path

    from rain.synthetic import EXAMPLE_SPEC

    repo = Path(__file__).resolve().parents[2]
    text = (repo / "examples" / "synthetic-panel" / "spec.toml").read_text(encoding="utf-8")
    assert text == EXAMPLE_SPEC
