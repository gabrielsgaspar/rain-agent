"""Load ``rain.toml``, apply defaults, and refuse any setting that would lower the floor.

Parameters and the floor: ``docs/review/03-parameters.md`` (decision K1).
"""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path
from typing import Any

from rain.ledger.schema import SchemaError, validate

DEFAULTS: dict[str, Any] = {
    "project": {"name": "", "credibility_mode": "look_logging"},
    "split": {"share": "auto"},
    "power": {"target": 0.80, "alpha": 0.05, "margin": 0.8, "base_rates_from": "fit_rows"},
    "autonomy": {"level": 1},
    "unattended": {"enabled": False},
    "budget": {"usd_per_run": 10, "max_hours": 8, "max_specs_per_idea": 20, "data_gb_per_run": 50},
    "novelty": {"sources": ["openalex", "semantic_scholar"], "rivals_on_result": True},
    "estimators": {"backend": "r"},
    "reports": {"cadence": "daily", "channel": "file"},
    "delegation": {"text": "", "date": ""},
}

# The floor (AGENTS.md). Each entry: a dotted key someone might set, the only value allowed,
# and the rule it protects. A config that sets one of these to anything else is refused.
FLOOR: tuple[tuple[str, Any, str], ...] = (
    ("ledger.enabled", True, "1. every kernel action is recorded"),
    ("ledger.required", True, "1. if the record cannot be written, the action fails"),
    (
        "gates.human_only",
        True,
        "2. registering, unblinding, mark-main, rule changes and skill promotion need a human",
    ),
    ("skills.write_approval", True, "3. agent writes to skills are staged"),
    ("memory.write_approval", True, "3. agent writes to memory are staged"),
    ("learner.visibility", "process", "4. the learner sees process fields only"),
    ("unattended.may_add_ideas", False, "5. unattended runs cannot add ideas"),
    ("unattended.may_change_rules", False, "5. unattended runs cannot change rules"),
    ("unattended.may_schedule", False, "5. unattended runs cannot start other jobs"),
    ("data.unclassified", "restricted", "6. unclassified data counts as restricted"),
    ("literature.require_identifiers", True, "7. literature claims need an identifier"),
)


class ConfigError(ValueError):
    """rain.toml is invalid or tries to lower the floor."""


def _get(config: dict[str, Any], dotted: str) -> tuple[bool, Any]:
    node: Any = config
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def check_floor(raw: dict[str, Any]) -> None:
    for dotted, allowed, rule in FLOOR:
        present, value = _get(raw, dotted)
        if present and value != allowed:
            raise ConfigError(
                f"rain.toml sets {dotted} = {value!r}, which would lower the floor "
                f"(rule {rule}). This rule cannot be changed by configuration."
            )


def parse(text: str) -> dict[str, Any]:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"rain.toml is not valid TOML: {error}") from error
    check_floor(raw)
    config = _merge(DEFAULTS, raw)
    try:
        validate("config", config)
    except SchemaError as error:
        raise ConfigError(str(error)) from error
    if not config["project"]["name"]:
        raise ConfigError("rain.toml needs [project] name")
    return config


def load(root: Path) -> dict[str, Any]:
    return parse((root / "rain.toml").read_text(encoding="utf-8"))
