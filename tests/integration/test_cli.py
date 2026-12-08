import json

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
