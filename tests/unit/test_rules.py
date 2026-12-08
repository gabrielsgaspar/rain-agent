from rain.rules import evaluate, evaluate_all, verdict

RESULTS = {"estimates": {"d": {"estimate": 2.0, "se": 0.06}}, "n_obs": 2000}


def rule(field, op, value):
    return {"id": "k", "field": field, "op": op, "value": value, "says": "test"}


def test_rule_met_and_not_met():
    assert evaluate(rule("estimates.d.se", ">", 0.05), RESULTS)["met"] is True
    assert evaluate(rule("estimates.d.se", ">", 0.5), RESULTS)["met"] is False


def test_unreadable_rule_stops_never_passes():
    out = evaluate_all([rule("estimates.missing.se", ">", 0.5)], RESULTS)
    assert out[0]["met"] is None
    assert verdict(out) == "stopped"


def test_verdicts():
    assert verdict([]) == "ok"
    assert verdict(evaluate_all([rule("n_obs", "<", 3000)], RESULTS)) == "killed"
    assert verdict(evaluate_all([rule("n_obs", "<", 1000)], RESULTS)) == "ok"
