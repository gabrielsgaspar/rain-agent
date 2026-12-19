"""`rain estimate`: run one specification and record it (ADR 0001, section 1).

The kernel, not the backend, writes the record, so it holds for any analysis language:

1. read and check the specification (a TOML file);
2. check the credibility mode allows the view, before anything is written;
3. write a ``spec`` entry before anything runs (the ledger adds the post-hoc labels);
   a column the spec names but the dataset lacks ends here, as a ``failed`` run;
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
from rain.data import DataError, open_view, plan_view, registry
from rain.ledger.envelope import file_sha256, now_utc
from rain.ledger.schema import SchemaError, validate
from rain.ledger.store import Ledger, project_path
from rain.rules import evaluate_all, verdict

ESTIMATORS = {
    "fe": "Linear regression with fixed effects (fixest::feols)",
    "rd": "Sharp regression discontinuity (rdrobust, with rddensity and balance checks)",
}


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
    return check_spec(raw, path)


def check_spec(raw: dict[str, Any], path: Path | str) -> dict[str, Any]:
    """Check a parsed spec file and fill in its defaults (``load_spec`` without the file)."""
    spec = raw.get("spec")
    data = raw.get("data")
    if not isinstance(spec, dict) or not isinstance(data, dict):
        raise SpecError(f"{path} needs a [spec] table and a [data] table")
    for key in ("estimator", "outcome"):
        if not spec.get(key):
            raise SpecError(f"[spec] needs `{key}`")
    if spec["estimator"] not in ESTIMATORS:
        raise SpecError(f"unknown estimator {spec['estimator']!r}; available: {sorted(ESTIMATORS)}")
    if spec["estimator"] == "rd":
        _check_rd(spec)
    elif not spec.get("treatment") and not spec.get("controls"):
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
    if spec["estimator"] == "rd":
        for key, default in RD_DEFAULTS.items():
            spec.setdefault(key, default)
    else:
        spec.setdefault("controls", [])
        spec.setdefault("fixed_effects", [])
    spec.setdefault("cluster", None)
    spec.setdefault("label", "exploratory")
    return {"spec": spec, "data": data, "kill_rules": raw.get("kill_rules", [])}


RD_DEFAULTS: dict[str, Any] = {
    "cutoff": 0,
    "covariates": [],
    "bandwidth": None,
    "donut": None,
    "placebo_cutoffs": [],
    "predetermined": [],
}


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _check_rd(spec: dict[str, Any]) -> None:
    if not isinstance(spec.get("running_variable"), str) or not spec["running_variable"]:
        raise SpecError("[spec] needs `running_variable` for estimator rd")
    stray = sorted({"treatment", "controls", "fixed_effects"} & set(spec))
    if stray:
        raise SpecError(
            f"estimator rd does not use {stray}: treatment is being above the cutoff; put "
            "regressors added for precision in `covariates`"
        )
    cutoff = spec.get("cutoff", 0)
    if not _number(cutoff):
        raise SpecError("[spec] cutoff must be a number")
    for key in ("bandwidth", "donut"):
        if key in spec and not (_number(spec[key]) and spec[key] >= 0):
            raise SpecError(f"[spec] {key} must be a number of at least 0")
    if spec.get("bandwidth") == 0:
        raise SpecError("[spec] bandwidth must be above 0")
    if spec.get("bandwidth") and spec.get("donut", 0) >= spec["bandwidth"]:
        raise SpecError("[spec] the donut must be smaller than the bandwidth")
    for key in ("covariates", "predetermined"):
        value = spec.get(key, [])
        if not isinstance(value, list) or not all(isinstance(c, str) for c in value):
            raise SpecError(f"[spec] {key} must be a list of column names")
    placebos = spec.get("placebo_cutoffs", [])
    if not isinstance(placebos, list) or not all(_number(c) for c in placebos):
        raise SpecError("[spec] placebo_cutoffs must be a list of numbers")
    if cutoff in placebos:
        raise SpecError("[spec] a placebo cutoff must differ from the cutoff")


def _check_rd_roles(
    spec: dict[str, Any], roles: dict[str, str], predetermined: list[str], dataset: str
) -> None:
    """Diagnostics are process fields the learner sees (floor rule 4), so no outcome may
    reach them: the running variable and the balance columns must not be outcomes."""
    if roles.get(spec["running_variable"]) == "outcome":
        raise SpecError(f"the running variable {spec['running_variable']!r} is an outcome column")
    loose = [c for c in spec["predetermined"] if c in roles and c not in predetermined]
    if loose:
        raise SpecError(
            f"balance checks run only on columns registered as predetermined in {dataset}; "
            f"not: {loose}. Register them with --predetermined (rain data add), or drop them."
        )


def _columns(spec: dict[str, Any]) -> list[tuple[str, str]]:
    """(spec field, column) for every column the estimator reads."""
    if spec["estimator"] == "rd":
        first, many = "running_variable", ["covariates", "predetermined"]
    else:
        first, many = "treatment", ["controls", "fixed_effects"]
    pairs = [(key, spec[key]) for key in ("outcome", first) if spec.get(key)]
    pairs += [(key, column) for key in many for column in spec.get(key, [])]
    return pairs + ([("cluster", spec["cluster"])] if spec.get("cluster") else [])


def run_spec(
    spec_path: Path,
    root: Path | None = None,
    *,
    links: dict[str, Any] | None = None,
    campaign: dict[str, Any] | None = None,
    parent_id: str | None = None,
) -> EstimateResult:
    """Run one spec file and record it. ``links`` are added to the spec, read and run
    entries; ``campaign`` ({slug, step, fork}) marks the run as a campaign step; ``parent_id``
    makes the spec a variant (a fork) of an earlier spec."""
    extra_links = links or {}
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
    pairs = _columns(spec)
    needed = list(dict.fromkeys(column for _, column in pairs))
    links = ({"idea": spec["idea"]} if spec.get("idea") else {}) | extra_links or None
    entries = list(ledger.entries())
    # A column the dataset lacks is a failed run, recorded below; the gates in plan_view
    # (split, registration) still refuse before anything is written.
    registered = registry(entries).get(data["dataset"])
    roles = registered["body"].get("column_roles", {}) if registered else {}
    known = {c for cols in roles.values() for c in cols}
    missing = [(key, c) for key, c in pairs if registered and c not in known]
    served = [c for c in needed if c in known] or needed
    try:  # refuse before anything is written
        plan = plan_view(entries, mode, data["dataset"], served, "estimate", links)
    except DataError as error:
        raise SpecError(str(error)) from error
    source = plan["source"]["body"]
    if spec["estimator"] == "rd":
        _check_rd_roles(spec, plan["roles"], source.get("predetermined", []), data["dataset"])

    stamped_rules = [{"reads_outcome": True, **rule} for rule in rules]
    body = {
        "estimator": spec["estimator"],
        "backend": backend,
        "outcome": spec["outcome"],
        "treatment": spec.get("treatment", ""),
        "controls": spec.get("controls", spec.get("covariates", [])),
        "fixed_effects": spec.get("fixed_effects", []),
        "cluster": spec["cluster"],
        "sample_filters": [],
        "datasets": [{"id": data["dataset"], "path": source["path"], "sha256": source["sha256"]}],
        "row_scope": plan["row_scope"],
        "label": spec["label"],
        "kill_rules": stamped_rules,
    }
    if spec["estimator"] == "rd":
        body["running_variable"] = spec["running_variable"]
        body.update({key: spec[key] for key in RD_DEFAULTS if key != "covariates"})
    spec_entry = ledger.add("spec", body, links=links, parent_id=parent_id)
    stamped_rules = spec_entry["body"]["kill_rules"]

    started = now_utc()
    results: dict[str, Any] | None = None
    error: str | None = None
    read_entry: dict[str, Any] | None = None
    view_path: Path | None = None
    try:
        if missing:
            raise DataError(
                "; ".join(f"{key} {c!r} is not a column of {data['dataset']}" for key, c in missing)
                + f". Its registered columns are {sorted(known)}. Nothing was read or run; "
                "fix the spec, or register the column with a role (rain data add)."
            )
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
    if campaign:
        body["campaign"] = campaign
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
        links={"spec": spec_entry["id"]}
        | ({"read": read_entry["id"]} if read_entry else {})
        | extra_links,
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
