"""Kill rules as data, applied by code (ADR 0002, section 4; terrain's campaign format).

A rule names a dotted field of a results object, an operator and a value. A rule that
cannot be read (the field is missing or not comparable) is reported with ``met: None``;
the caller must treat that as a stop, never as a pass.

Planned (M10): the gate-integrity diff that flags any change loosening a rule.
"""

from __future__ import annotations

import operator
from typing import Any

OPS = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
}


def lookup(results: dict[str, Any], dotted: str) -> tuple[bool, Any]:
    node: Any = results
    for part in dotted.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return False, None
    return True, node


def evaluate(rule: dict[str, Any], results: dict[str, Any]) -> dict[str, Any]:
    found, observed = lookup(results, rule["field"])
    out = {
        "id": rule["id"],
        "field": rule["field"],
        "op": rule["op"],
        "value": rule["value"],
        "observed": observed,
        "reads_outcome": bool(rule.get("reads_outcome", True)),
    }
    if not found or observed is None:
        out["met"] = None
        return out
    try:
        out["met"] = bool(OPS[rule["op"]](observed, rule["value"]))
    except TypeError:
        out["met"] = None
    return out


def evaluate_all(rules: list[dict[str, Any]], results: dict[str, Any]) -> list[dict[str, Any]]:
    return [evaluate(rule, results) for rule in rules]


def verdict(evaluated: list[dict[str, Any]]) -> str:
    """``killed`` if any rule is met, ``stopped`` if any could not be read, else ``ok``."""
    if any(r["met"] is None for r in evaluated):
        return "stopped"
    if any(r["met"] for r in evaluated):
        return "killed"
    return "ok"
