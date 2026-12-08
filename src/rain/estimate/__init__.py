"""`rain estimate`: run one specification and record it (ADR 0001, section 1).

The kernel, not the backend, writes the record, so it holds for any analysis language:

1. read and check the specification (a TOML file);
2. check the credibility mode allows the view, before anything is written;
3. write a ``spec`` entry before anything runs (the ledger adds the post-hoc labels);
4. get a data view (``rain.data``), which writes the ``read`` entry: the backend only ever
   sees the view, never the registered file;
5. call the backend (R in v0) and check its ``results.json`` against the schema;
6. apply the kill rules by code;
7. write a ``run`` entry, and save the results file under ``outputs/rain/runs/``.

The spec's ``[data]`` table names a registered dataset id and nothing else.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rain.backends import BackendError, run_r
from rain.config import load as load_config
from rain.credibility import spec_number
from rain.data import DataError, open_view, plan_view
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
    read_id: str | None
    run_id: str
    status: str
    results: dict[str, Any] | None
    kill_rules: list[dict[str, Any]]
    results_path: Path | None
    error: str | None = None
    number: tuple[int, int] = (1, 1)  # specification N of M run on these rows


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
    if "path" in data:
        raise SpecError(
            "[data] path is not used: the backend sees data only through a view. Register the "
            "file with `rain data add <id> --path <csv> ...` and name it in [data] dataset."
        )
    extra = sorted(set(data) - {"dataset"})
    if extra:
        raise SpecError(f"[data] takes only `dataset`, not {extra}")
    if not data.get("dataset"):
        raise SpecError("[data] needs `dataset`, a registered dataset id")
    spec.setdefault("controls", [])
    spec.setdefault("fixed_effects", [])
    spec.setdefault("cluster", None)
    spec.setdefault("label", "exploratory")
    return {"spec": spec, "data": data, "kill_rules": raw.get("kill_rules", [])}


def run_spec(spec_path: Path, root: Path | None = None) -> EstimateResult:
    ledger = Ledger.find(root or spec_path.parent)
    config = load_config(ledger.root)
    loaded = load_spec(spec_path)
    spec, data, rules = loaded["spec"], loaded["data"], loaded["kill_rules"]

    backend = config["estimators"]["backend"]
    if backend != "r":
        raise BackendError(f"backend {backend!r} is not available in this alpha; use r")

    mode = config["project"]["credibility_mode"]
    if mode == "split" and spec["label"] == "confirmatory":
        raise SpecError(
            "label 'confirmatory' needs the sealed confirmation rows. Confirmation runs come "
            "later, behind a human gate; in split mode rain estimate runs on exploration rows."
        )
    needed = list(
        dict.fromkeys(
            [
                spec["outcome"],
                *([spec["treatment"]] if spec.get("treatment") else []),
                *spec["controls"],
                *spec["fixed_effects"],
                *([spec["cluster"]] if spec.get("cluster") else []),
            ]
        )
    )
    links = {"idea": spec["idea"]} if spec.get("idea") else None
    try:  # refuse before anything is written
        plan = plan_view(list(ledger.entries()), mode, data["dataset"], needed, "estimate", links)
    except DataError as error:
        raise SpecError(str(error)) from error
    source = plan["source"]["body"]

    stamped_rules = [{"reads_outcome": True, **rule} for rule in rules]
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
                {"id": data["dataset"], "path": source["path"], "sha256": source["sha256"]}
            ],
            "row_scope": plan["row_scope"],
            "label": spec["label"],
            "kill_rules": stamped_rules,
        },
        links=links,
    )
    stamped_rules = spec_entry["body"]["kill_rules"]

    started = now_utc()
    results: dict[str, Any] | None = None
    error: str | None = None
    read_entry: dict[str, Any] | None = None
    view_path: Path | None = None
    try:
        view_path, read_entry = open_view(
            data["dataset"],
            needed,
            "estimate",
            links={**(links or {}), "spec": spec_entry["id"]},
            root=ledger.root,
        )
        results = run_r(spec["estimator"], spec, view_path)
        validate("results", results)
    except (BackendError, SchemaError, DataError) as failure:
        error = str(failure)
        results = None
    finally:
        if view_path is not None:
            view_path.unlink(missing_ok=True)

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
        links={"spec": spec_entry["id"]} | ({"read": read_entry["id"]} if read_entry else {}),
        parent_id=spec_entry["id"],
    )
    return EstimateResult(
        spec_entry["id"],
        read_entry["id"] if read_entry else None,
        run_entry["id"],
        status,
        results,
        evaluated,
        results_path,
        error,
        spec_number(list(ledger.entries()), spec_entry),
    )
