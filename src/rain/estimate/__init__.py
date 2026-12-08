"""`rain estimate`: run one specification and record it (ADR 0001, section 1).

The kernel, not the backend, writes the record, so it holds for any analysis language:

1. read and check the specification (a TOML file);
2. write a ``spec`` entry before anything runs, with the kill rules and when they were set;
3. write a ``read`` entry for the data the backend will see;
4. call the backend (R in v0) and check its ``results.json`` against the schema;
5. apply the kill rules by code;
6. write a ``run`` entry, and save the results file under ``outputs/rain/runs/``.

Not yet in this alpha: data views that enforce the split before the backend sees the data,
and the automatic post-hoc label (milestone M3). Until then the ``read`` entry says
``row_scope: "all"`` and the spec says ``post_hoc: null`` (not checked).
"""

from __future__ import annotations

import csv
import json
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rain.backends import BackendError, run_r
from rain.config import load as load_config
from rain.ledger.envelope import file_sha256, now_utc
from rain.ledger.schema import SchemaError, validate
from rain.ledger.store import Ledger, project_path
from rain.rules import evaluate_all, verdict

ESTIMATORS = {"fe": "Linear regression with fixed effects (fixest::feols)"}


class SpecError(ValueError):
    """The specification file is incomplete or inconsistent."""


@dataclass
class EstimateResult:
    spec_id: str
    read_id: str
    run_id: str
    status: str
    results: dict[str, Any] | None
    kill_rules: list[dict[str, Any]]
    results_path: Path | None
    error: str | None = None


def load_spec(path: Path) -> dict[str, Any]:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise SpecError(f"{path} is not valid TOML: {error}") from error
    spec = raw.get("spec")
    data = raw.get("data")
    if not isinstance(spec, dict) or not isinstance(data, dict):
        raise SpecError(f"{path} needs a [spec] table and a [data] table")
    for key in ("estimator", "outcome"):
        if not spec.get(key):
            raise SpecError(f"[spec] needs `{key}`")
    if spec["estimator"] not in ESTIMATORS:
        raise SpecError(f"unknown estimator {spec['estimator']!r}; available: {sorted(ESTIMATORS)}")
    if not spec.get("treatment") and not spec.get("controls"):
        raise SpecError("[spec] needs a `treatment` or at least one control")
    for key in ("path", "dataset"):
        if not data.get(key):
            raise SpecError(f"[data] needs `{key}`")
    spec.setdefault("controls", [])
    spec.setdefault("fixed_effects", [])
    spec.setdefault("cluster", None)
    spec.setdefault("label", "exploratory")
    return {"spec": spec, "data": data, "kill_rules": raw.get("kill_rules", [])}


def _csv_shape(path: Path) -> tuple[list[str], int]:
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        rows = sum(1 for _ in reader)
    return header, rows


def run_spec(spec_path: Path, root: Path | None = None) -> EstimateResult:
    ledger = Ledger.find(root or spec_path.parent)
    config = load_config(ledger.root)
    loaded = load_spec(spec_path)
    spec, data, rules = loaded["spec"], loaded["data"], loaded["kill_rules"]

    backend = config["estimators"]["backend"]
    if backend != "r":
        raise BackendError(f"backend {backend!r} is not available in this alpha; use r")

    data_path = (ledger.root / data["path"]).resolve()
    if not data_path.is_file():
        raise SpecError(f"data file not found: {data_path}")
    header, n_rows = _csv_shape(data_path)
    needed = [
        spec["outcome"],
        *([spec["treatment"]] if spec.get("treatment") else []),
        *spec["controls"],
        *spec["fixed_effects"],
        *([spec["cluster"]] if spec.get("cluster") else []),
    ]
    missing = [c for c in needed if c not in header]
    if missing:
        raise SpecError(f"columns not in {data['path']}: {missing}")
    data_sha = file_sha256(data_path)

    stamped_rules = []
    for rule in rules:
        rule = dict(rule)
        rule.setdefault("set_at", now_utc())
        rule.setdefault("reads_outcome", True)
        stamped_rules.append(rule)

    links = {"idea": spec["idea"]} if spec.get("idea") else None
    spec_entry = ledger.add(
        "spec",
        {
            "estimator": spec["estimator"],
            "backend": backend,
            "outcome": spec["outcome"],
            "treatment": spec.get("treatment", ""),
            "controls": spec["controls"],
            "fixed_effects": spec["fixed_effects"],
            "cluster": spec["cluster"],
            "sample_filters": [],
            "datasets": [
                {
                    "id": data["dataset"],
                    "path": project_path(data_path, ledger.root),
                    "sha256": data_sha,
                }
            ],
            "label": spec["label"],
            "post_hoc": None,
            "kill_rules": stamped_rules,
        },
        links=links,
    )
    read_entry = ledger.add(
        "read",
        {
            "dataset": data["dataset"],
            "dataset_sha256": data_sha,
            "columns": {
                "outcome": [spec["outcome"]],
                "treatment": [spec["treatment"]] if spec.get("treatment") else [],
                "covariate": list(spec["controls"]),
                "id": sorted(
                    {*spec["fixed_effects"], *([spec["cluster"]] if spec["cluster"] else [])}
                ),
            },
            "row_scope": "all",
            "row_count": n_rows,
            "purpose": "estimate",
            "kernel_mediated": True,
        },
        links={"spec": spec_entry["id"]},
    )

    started = now_utc()
    results: dict[str, Any] | None = None
    error: str | None = None
    try:
        results = run_r(spec["estimator"], spec, data_path)
        validate("results", results)
    except (BackendError, SchemaError) as failure:
        error = str(failure)
        results = None

    evaluated = evaluate_all(stamped_rules, results or {})
    status = "failed" if results is None else verdict(evaluated)

    results_path = None
    body: dict[str, Any] = {
        "status": status,
        "kernel_mediated": True,
        "started_at": started,
        "ended_at": now_utc(),
    }
    if results is not None:
        out_dir = ledger.root / "outputs" / "rain" / "runs" / spec_entry["id"]
        out_dir.mkdir(parents=True, exist_ok=True)
        results_path = out_dir / "results.json"
        # LF on every system: the run entry stores this file's hash.
        results_path.write_text(
            json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        body.update(
            {
                "estimates": results["estimates"],
                "rows": results["rows"],
                "diagnostics": results.get("diagnostics", {}),
                "backend": {
                    "name": backend,
                    "versions": results.get("backend_versions", {}),
                    "formula": results.get("formula"),
                    "vcov": results.get("vcov"),
                },
                "outputs": [
                    {
                        "path": project_path(results_path, ledger.root),
                        "sha256": file_sha256(results_path),
                    }
                ],
            }
        )
    if evaluated:
        body["kill_rules"] = evaluated
    if error:
        body["error"] = error
    run_entry = ledger.add(
        "run",
        body,
        links={"spec": spec_entry["id"], "read": read_entry["id"]},
        parent_id=spec_entry["id"],
    )
    return EstimateResult(
        spec_entry["id"],
        read_entry["id"],
        run_entry["id"],
        status,
        results,
        evaluated,
        results_path,
        error,
    )
