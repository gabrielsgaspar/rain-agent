import json
from pathlib import Path

from rain.cli.main import main
from rain.ledger import Ledger


def test_cli_init_log_list_verify(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RAIN_ACTOR_KIND", "human")
    monkeypatch.chdir(tmp_path)
    assert main(["init", "--mode", "register_first", "--name", "cli"]) == 0
    body = tmp_path / "body.json"
    body.write_text(json.dumps({"what": "chose the outcome", "by": "gabriel"}), encoding="utf-8")
    assert main(["log", "decision", "--body", str(body)]) == 0
    new_id = capsys.readouterr().out.strip().splitlines()[-1]
    assert Ledger(tmp_path).get(new_id)["body"]["what"] == "chose the outcome"
    assert main(["list"]) == 0
    assert "chose the outcome" in capsys.readouterr().out
    assert main(["verify"]) == 0
    assert main(["status", "--brief"]) == 0


def test_cli_outside_a_project_says_what_to_do(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["list"]) == 1
    assert "rain init" in capsys.readouterr().err


def test_cli_refuses_a_config_that_lowers_the_floor(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    with open(project / "rain.toml", "a", encoding="utf-8") as handle:
        handle.write('\n[learner]\nvisibility = "everything"\n')
    assert main(["status"]) == 1
    assert "floor" in capsys.readouterr().err


def test_cli_data_split_view_and_count(project_in, monkeypatch, capsys):
    from tests.unit._panels import units_in, write_panel

    root = project_in("split")
    monkeypatch.chdir(root)
    write_panel(root / "data" / "p.csv")
    add = ["data", "add", "p", "--path", "data/p.csv", "--use-restriction", "unclassified"]
    roles = ["--roles", "outcome=y,z", "treatment=d", "covariate=x1,state", "id=unit,period"]
    assert main([*add, *roles, "--predetermined", "state"]) == 0
    assert main([*add, *roles, "--predetermined", "state"]) == 0  # registered again
    assert main(["data", "list"]) == 0
    out = capsys.readouterr().out
    assert "superseded" in out and "unclassified: counts as restricted" in out
    view = ["view", "p", "--columns", "unit", "y", "--purpose", "estimate"]
    assert main(view) == 1
    assert "before its split" in capsys.readouterr().err
    split = ["split", "--dataset", "p", "--unit", "unit", "--strata", "state", "--seed", "5"]
    assert main([*split, "--share", "auto"]) == 1
    assert "needs the power gate (M4)" in capsys.readouterr().err
    assert main([*split, "--share", "0.5"]) == 0
    assert "sealed for confirmation" in capsys.readouterr().out
    assert main([*split, "--share", "0.5"]) == 1
    assert "drawn once" in capsys.readouterr().err
    assert main(view) == 0
    path = Path(capsys.readouterr().out.strip())
    decision = next(e for e in Ledger(root).entries("decision") if e["body"]["kind"] == "split")
    assert len(units_in(path)) == decision["body"]["details"]["units"]["exploration"]
    assert main(["count", "--dataset", "p", "--outcome", "y"]) == 0
    assert "exploration 1" in capsys.readouterr().out


def test_cli_example_registers_its_dataset(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    assert main(["example"]) == 0
    assert "registered dataset synthetic_panel" in capsys.readouterr().out
    assert main(["example"]) == 0
    assert "registered" not in capsys.readouterr().out
    assert main(["data", "list"]) == 0
    assert "synthetic_panel  data/raw/panel.csv  public" in capsys.readouterr().out
