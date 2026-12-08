"""Validate entries against the JSON Schemas shipped in ``rain/schemas``."""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator


class SchemaError(ValueError):
    """An entry, a config or a results file does not match its schema."""


@cache
def load_schema(name: str) -> dict[str, Any]:
    text = resources.files("rain.schemas").joinpath(f"{name}.schema.json").read_text("utf-8")
    return json.loads(text)


def _errors(schema_name: str, value: Any) -> list[str]:
    validator = Draft202012Validator(load_schema(schema_name))
    return [
        f"{'/'.join(str(p) for p in error.absolute_path) or '(top)'}: {error.message}"
        for error in sorted(validator.iter_errors(value), key=lambda e: list(e.absolute_path))
    ]


def validate(schema_name: str, value: Any) -> None:
    problems = _errors(schema_name, value)
    if problems:
        raise SchemaError(f"{schema_name}: " + "; ".join(problems))


def validate_entry(entry: dict[str, Any]) -> None:
    """Check the envelope, then the body against its type's schema."""
    validate("envelope", entry)
    validate(entry["type"], entry["body"])


def outcome_fields(entry_type: str) -> list[str]:
    """Body fields the schema marks as results (``x-rain-visibility: outcome``)."""
    props = load_schema(entry_type).get("properties", {})
    return [name for name, spec in props.items() if spec.get("x-rain-visibility") == "outcome"]
