import pytest

from rain.config import DEFAULTS, FLOOR, ConfigError, parse

BASE = '[project]\nname = "p"\ncredibility_mode = "split"\n'


def test_defaults_fill_in():
    config = parse(BASE)
    assert config["power"] == DEFAULTS["power"]
    assert config["estimators"]["backend"] == "r"


@pytest.mark.parametrize(("dotted", "allowed", "rule"), FLOOR)
def test_floor_cannot_be_lowered(dotted, allowed, rule):
    table, _, key = dotted.rpartition(".")
    bad = {True: "false", False: "true"}.get(allowed, '"something-else"')
    text = BASE + f"\n[{table}]\n{key} = {bad}\n"
    with pytest.raises(ConfigError, match="lower the floor"):
        parse(text)


@pytest.mark.parametrize(("dotted", "allowed", "rule"), FLOOR)
def test_floor_value_itself_is_accepted(dotted, allowed, rule):
    table, _, key = dotted.rpartition(".")
    value = {True: "true", False: "false"}.get(allowed, f'"{allowed}"')
    parse(BASE + f"\n[{table}]\n{key} = {value}\n")


def test_unknown_mode_is_refused():
    with pytest.raises(ConfigError):
        parse('[project]\nname = "p"\ncredibility_mode = "anything_goes"\n')


def test_level_three_is_cut():
    with pytest.raises(ConfigError):
        parse(BASE + "\n[autonomy]\nlevel = 3\n")


def test_reports_stay_local_in_v0():
    with pytest.raises(ConfigError):
        parse(BASE + '\n[reports]\nchannel = "telegram"\n')
