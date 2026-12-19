"""Data access: the dataset registry, the split, and data views (ADR 0001, section 1).

Analysis code never opens project data itself. It asks for a view::

    import rain
    path = rain.view("panel", columns=["y", "d", "unit"], purpose="estimate")

The kernel checks the credibility mode, streams only the requested columns and only the
allowed rows (exploration rows in split mode; all rows otherwise) to a temporary CSV under
``.rain/views/``, writes the ``read`` entry, and only then returns the path. If the read
cannot be recorded, the view is deleted and the call fails (floor rule 1).

- The registry is the latest ``data_source`` entry per dataset (``rain data add``); there
  is no hand-edited registry file (decision J1).
- The split is a ``decision`` entry of kind ``split``. The assignment is never stored: it is
  re-derived from the data and checked against the hash in that entry (ADR 0003).
- No public function returns a confirmation row. Confirmation runs come later, behind a
  human gate.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from rain.config import load as load_config
from rain.credibility import outcome_reads, registration_problem
from rain.ids import new_id
from rain.ledger.envelope import detect_actor, file_sha256
from rain.ledger.store import Ledger, project_path

__all__ = ["DataError", "add_dataset", "draw_split", "marginal_moments", "registry", "view"]

ROLES = ("outcome", "treatment", "covariate", "id", "other")
RESTRICTIONS = ("public", "licensed", "restricted", "unclassified")
PURPOSES = ("estimate", "count", "power", "balance", "export")
SPLIT_ALGORITHM = "rain.split/1"


class DataError(ValueError):
    """A dataset cannot be registered, split or served. The message says why."""


def _ledger(root: str | Path | None) -> Ledger:
    return Ledger.find(Path(root) if root else None)


def _rows(path: Path) -> Iterator[tuple[list[str], list[str], int]]:
    """Stream a CSV: (header, row, line number) for each non-empty row. Never loads the file."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise DataError(
                    f"{path.name} line {reader.line_num}: {len(row)} fields, but the header "
                    f"has {len(header)}"
                )
            yield header, row, reader.line_num


def _header(path: Path) -> list[str]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return next(csv.reader(handle), [])


# --- Registry -----------------------------------------------------------------------------


def registry(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The current registry: the latest ``data_source`` entry for each dataset id."""
    return {e["body"]["dataset"]: e for e in entries if e["type"] == "data_source"}


def effective_restriction(source: dict[str, Any]) -> str:
    restriction = source["body"]["use_restriction"]
    return "restricted" if restriction == "unclassified" else restriction  # floor rule 6


def _source(entries: list[dict[str, Any]], dataset: str) -> dict[str, Any]:
    source = registry(entries).get(dataset)
    if source is None:
        raise DataError(
            f"dataset {dataset!r} is not registered. Register it first: rain data add "
            f"{dataset} --path <csv> --use-restriction <...> --roles outcome=<...> ..."
        )
    if not source["body"].get("path") or not source["body"].get("sha256"):
        raise DataError(
            f"dataset {dataset!r} was registered without a path or hash (entry {source['id']}). "
            "Register it again with rain data add."
        )
    return source


def _roles(source: dict[str, Any]) -> dict[str, str]:
    """Column name -> role, from a registry entry."""
    return {
        column: role
        for role, columns in source["body"].get("column_roles", {}).items()
        for column in columns
    }


def add_dataset(
    dataset: str,
    path: str | Path,
    *,
    use_restriction: str,
    roles: dict[str, list[str]],
    predetermined: list[str] | None = None,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Register a CSV file with its hash and column roles. Returns the ``data_source`` entry.

    Registering an id again writes a new entry that supersedes the last one.
    """
    ledger = _ledger(root)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", dataset):
        raise DataError(f"dataset id {dataset!r}: use letters, digits, '_', '.' or '-' only")
    if use_restriction not in RESTRICTIONS:
        raise DataError(f"use restriction must be one of {RESTRICTIONS}, not {use_restriction!r}")
    full = (ledger.root / path).resolve()
    if not full.is_file():
        raise DataError(f"data file not found: {full}")
    if not any(roles.values()):
        raise DataError("a dataset needs column roles: --roles outcome=y treatment=d ...")
    header = set(_header(full))
    seen: dict[str, str] = {}
    for role, columns in roles.items():
        if role not in ROLES:
            raise DataError(f"unknown role {role!r}; roles are {ROLES}")
        for column in columns:
            if column not in header:
                raise DataError(f"column {column!r} is not in the header of {full.name}")
            if column in seen:
                raise DataError(f"column {column!r} has two roles: {seen[column]} and {role}")
            seen[column] = role
    predetermined = list(predetermined or [])
    for column in predetermined:
        if column not in seen:
            raise DataError(f"predetermined column {column!r} has no role; give it one")
        if seen[column] == "outcome":
            raise DataError(f"column {column!r} is an outcome, so it cannot be predetermined")
    previous = registry(list(ledger.entries())).get(dataset)
    body = {
        "dataset": dataset,
        "path": project_path(full, ledger.root),
        "sha256": file_sha256(full),
        "use_restriction": use_restriction,
        "column_roles": {role: list(cols) for role, cols in roles.items() if cols},
        "predetermined": predetermined,
    }
    return ledger.add("data_source", body, supersedes=[previous["id"]] if previous else None)


# --- Split (ADR 0003) ---------------------------------------------------------------------


def split_entry(entries: list[dict[str, Any]], dataset: str) -> dict[str, Any] | None:
    for e in entries:
        if (
            e["type"] == "decision"
            and e["body"].get("kind") == "split"
            and e["body"].get("details", {}).get("dataset") == dataset
        ):
            return e
    return None


def _units(path: Path, unit: str, strata: list[str]) -> tuple[dict[str, tuple[str, ...]], int]:
    """Each unit's stratum, and the number of rows. Memory grows with units, not rows."""
    units: dict[str, tuple[str, ...]] = {}
    n_rows = 0
    index: tuple[int, list[int]] | None = None
    for header, row, line in _rows(path):
        if index is None:
            index = (header.index(unit), [header.index(s) for s in strata])
        stratum = tuple(row[i] for i in index[1])
        # No unit id in the message: ids can be people, and messages reach models.
        if units.setdefault(row[index[0]], stratum) != stratum:
            raise DataError(f"{path.name} line {line}: a unit's strata change between its rows")
        n_rows += 1
    return units, n_rows


def _draw(seed: int, text: str) -> int:
    return int(hashlib.sha256(f"{SPLIT_ALGORITHM}|{seed}|{text}".encode()).hexdigest(), 16)


def _assign(units: dict[str, tuple[str, ...]], share: float, seed: int) -> dict[str, str]:
    """rain.split/1: within each stratum, order units by a SHA-256 draw and send the first
    floor(share x n) to exploration, plus one more with probability equal to the remainder.
    SHA-256 only, so the answer is the same on every Python version and system."""
    groups: dict[tuple[str, ...], list[str]] = {}
    for u, stratum in units.items():
        groups.setdefault(stratum, []).append(u)
    parts: dict[str, str] = {}
    for stratum, members in groups.items():
        members.sort(key=lambda u: _draw(seed, json.dumps(u)))
        exact = share * len(members)
        k = math.floor(exact)
        if _draw(seed, json.dumps(list(stratum))) / 2**256 < exact - k:
            k += 1
        for i, u in enumerate(members):
            parts[u] = "exploration" if i < k else "confirmation"
    return parts


def _assignment_sha256(parts: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for u in sorted(parts):
        digest.update(f"{json.dumps(u, ensure_ascii=False)},{parts[u]}\n".encode())
    return digest.hexdigest()


def _exploration_units(path: Path, split: dict[str, Any]) -> set[str]:
    """Re-derive the split from the data and check it against the ledger's hash."""
    d = split["body"]["details"]
    if d.get("algorithm") != SPLIT_ALGORITHM:
        raise DataError(f"split {split['id']} uses {d.get('algorithm')!r}, unknown to this kernel")
    units, _ = _units(path, d["unit"], d["strata"])
    parts = _assign(units, d["share"], d["seed"])
    if _assignment_sha256(parts) != d["assignment_sha256"]:
        raise DataError(
            f"the units or strata of {d['dataset']} changed since the split (entry {split['id']}), "
            "so the split no longer holds and no view is served. A human must decide what to "
            "do: record a data_issue and a decision."
        )
    return {u for u, part in parts.items() if part == "exploration"}


def draw_split(
    dataset: str,
    *,
    unit: str,
    strata: list[str] | None = None,
    share: float | str,
    seed: int,
    idea: str | None = None,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Split the units of ``dataset`` once, stratified. Returns the ``decision`` entry.

    ``share="auto"`` takes the largest exploration share that keeps the confirmation part's
    MDE at or below margin x SESOI, from ``idea``'s power check on all rows
    (:func:`rain.power.auto_share`).
    """
    from rain.power import auto_share

    ledger = _ledger(root)
    mode = load_config(ledger.root)["project"]["credibility_mode"]
    if mode != "split":
        raise DataError(f"the project is in {mode} mode; a split is drawn only in split mode")
    basis: dict[str, Any] = {}
    if share == "auto":
        if not idea:
            raise DataError("--share auto needs --idea: the share comes from its power check")
        share, power_run = auto_share(list(ledger.entries()), idea, dataset)
        basis = {"share_from": {"rule": "auto", "idea": idea, "power_run": power_run}}
    share = float(share)
    if not 0 < share < 1:
        raise DataError(f"the exploration share must be between 0 and 1, not {share}")
    strata = list(strata or [])
    entries = list(ledger.entries())
    source = _source(entries, dataset)
    earlier = split_entry(entries, dataset)
    if earlier:
        raise DataError(f"{dataset} already has a split (entry {earlier['id']}); it is drawn once")
    looked = list(outcome_reads(entries, dataset))
    if looked:
        raise DataError(
            f"an outcome column of {dataset} was already read ({len(looked)} read entries, "
            f"the first {looked[0]['id']}). A split drawn after a look is not clean. "
            "Use register_first or look_logging mode for this dataset."
        )
    roles = _roles(source)
    if roles.get(unit) != "id":
        raise DataError(f"the split unit {unit!r} must have the role id in the registry")
    predetermined = source["body"].get("predetermined", [])
    bad = [s for s in strata if s not in predetermined]
    if bad:
        raise DataError(f"strata must be columns registered as predetermined; not: {bad}")
    full = ledger.root / source["body"]["path"]
    sha = file_sha256(full)
    if sha != source["body"]["sha256"]:
        raise DataError(f"{full.name} changed since it was registered; register it again")
    units, n_rows = _units(full, unit, strata)
    parts = _assign(units, share, seed)
    sizes = {p: sum(1 for v in parts.values() if v == p) for p in ("exploration", "confirmation")}
    if not all(sizes.values()):
        raise DataError(f"share {share} leaves a part empty: {sizes} units")
    columns = {r: [c for c in [unit, *strata] if roles[c] == r] for r in ROLES}
    read = ledger.add(
        "read",
        {
            "dataset": dataset,
            "dataset_sha256": sha,
            "columns": columns,
            "row_scope": "all",
            "row_count": n_rows,
            "purpose": "split",
            "kernel_mediated": True,
        },
        links={"data_source": source["id"]},
    )
    actor = detect_actor()
    return ledger.add(
        "decision",
        {
            "kind": "split",
            "what": f"Split the units of {dataset}: {share:g} to exploration, stratified by "
            f"{', '.join(strata) or 'nothing'}.",
            "by": actor.get("name") or actor["kind"],
            "details": {
                "dataset": dataset,
                "dataset_sha256": sha,
                "unit": unit,
                "strata": strata,
                "share": share,
                "seed": seed,
                "algorithm": SPLIT_ALGORITHM,
                "assignment_sha256": _assignment_sha256(parts),
                "units": sizes,
                **basis,
            },
        },
        links={"read": read["id"], "data_source": source["id"]}
        | ({"idea": idea, "run": basis["share_from"]["power_run"]} if basis else {}),
    )


# --- Views --------------------------------------------------------------------------------


def plan_view(
    entries: list[dict[str, Any]],
    mode: str,
    dataset: str,
    columns: list[str],
    purpose: str,
    links: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Check that a view may be served, without reading data. Raises :class:`DataError`."""
    if purpose not in PURPOSES:
        raise DataError(f"purpose must be one of {PURPOSES}, not {purpose!r}")
    if not columns:
        raise DataError("a view needs at least one column")
    source = _source(entries, dataset)
    roles = _roles(source)
    unknown = [c for c in columns if c not in roles]
    if unknown:
        raise DataError(
            f"columns without a role in the registry of {dataset}: {unknown}. Every column "
            "served needs a role, so outcome reads cannot slip through as something else."
        )
    outcomes = [c for c in columns if roles[c] == "outcome"]
    split = split_entry(entries, dataset) if mode == "split" else None
    if mode == "split" and outcomes and split is None:
        raise DataError(
            f"split mode: no outcome column of {dataset} is served before its split is drawn "
            f"(rain split --dataset {dataset} ...)."
        )
    if mode == "register_first" and outcomes:
        problem = registration_problem(entries, ((links or {}).get("idea")))
        if problem:
            raise DataError(problem)
    return {
        "source": source,
        "roles": roles,
        "split": split,
        "row_scope": "exploration" if split else "all",
    }


def _served_file(
    ledger: Ledger, plan: dict[str, Any], dataset: str
) -> tuple[Path, str, set[str] | None, str | None]:
    """The registered file (checked against its hash), the exploration units in split mode,
    and the unit column."""
    source, split = plan["source"], plan["split"]
    full = ledger.root / source["body"]["path"]
    sha = file_sha256(full)
    if sha != source["body"]["sha256"]:
        raise DataError(
            f"{full.name} changed since it was registered (entry {source['id']}); "
            f"register it again with rain data add {dataset} ..."
        )
    keep = _exploration_units(full, split) if split else None
    unit = split["body"]["details"]["unit"] if split else None
    return full, sha, keep, unit


def open_view(
    dataset: str,
    columns: list[str],
    purpose: str,
    *,
    links: dict[str, Any] | None = None,
    root: str | Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Like :func:`view`, and also return the ``read`` entry."""
    ledger = _ledger(root)
    mode = load_config(ledger.root)["project"]["credibility_mode"]
    columns = list(dict.fromkeys(columns))
    plan = plan_view(list(ledger.entries()), mode, dataset, columns, purpose, links)
    source, roles, split = plan["source"], plan["roles"], plan["split"]
    full, sha, keep, unit = _served_file(ledger, plan, dataset)

    views = ledger.root / ".rain" / "views"
    views.mkdir(parents=True, exist_ok=True)
    ignore = ledger.root / ".rain" / ".gitignore"
    if not ignore.exists():  # views hold data: never let Git pick them up
        ignore.write_text("*\n", encoding="utf-8")
    out = views / f"{new_id()}.csv"
    n_rows = 0
    try:
        with open(out, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(columns)
            picks: list[int] = []
            at_unit = 0
            for header, row, _ in _rows(full):
                if not picks:
                    picks = [header.index(c) for c in columns]
                    at_unit = header.index(unit) if unit else 0
                if keep is not None and row[at_unit] not in keep:
                    continue
                writer.writerow([row[i] for i in picks])
                n_rows += 1
        read = ledger.add(
            "read",
            {
                "dataset": dataset,
                "dataset_sha256": sha,
                "columns": {r: [c for c in columns if roles[c] == r] for r in ROLES},
                "row_scope": plan["row_scope"],
                "row_count": n_rows,
                "purpose": purpose,
                "kernel_mediated": True,
            },
            links={**(links or {}), "data_source": source["id"]}
            | ({"split": split["id"]} if split else {}),
        )
    except BaseException:
        out.unlink(missing_ok=True)  # no record, no data (floor rule 1)
        raise
    return out, read


def view(
    dataset: str,
    columns: list[str],
    purpose: str = "estimate",
    *,
    links: dict[str, Any] | None = None,
    root: str | Path | None = None,
) -> Path:
    """A temporary CSV with only ``columns`` and only the rows the credibility mode allows.

    ``purpose`` is estimate, count, power, balance or export. ``links`` ties the read to
    other entries (spec, run, idea); in register_first mode an outcome needs ``idea``.
    The ``read`` entry is written before the path is returned. Delete the file when done.
    """
    return open_view(dataset, columns, purpose, links=links, root=root)[0]


# --- Marginal outcome moments for power checks (M4) ----------------------------------------

MISSING = ("", "NA")  # what R's read.csv reads as missing


def marginal_moments(
    dataset: str,
    outcome: str,
    *,
    fit_columns: list[str] | None = None,
    window: tuple[str, float, float] | None = None,
    links: dict[str, Any] | None = None,
    root: str | Path | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """The outcome's marginal moments on the rows the model will fit, and the ``read`` entry.

    Returns ``{"n", "mean", "variance", "share_zero"}`` and nothing else: no value, and no
    statistic by group. This is the only function through which a power check sees outcome
    values. The rows are the ones the credibility mode allows (exploration rows in split
    mode), where the outcome and every column in ``fit_columns`` are present, and, for an RD,
    inside ``window`` = (running column, cutoff, bandwidth). Other columns only decide whether
    a row counts, by being present; their values never split the statistic, so it never
    conditions on treatment.

    Writes a ``read`` with purpose ``power`` and ``marginal_only: true``. Post-hoc labels
    ignore such a read; look counts keep it. Refused in register_first mode: state the
    outcome's moments with a source instead.
    """
    ledger = _ledger(root)
    mode = load_config(ledger.root)["project"]["credibility_mode"]
    if mode == "register_first":
        raise DataError(
            "register_first mode: a power check reads no outcome values, not even their mean "
            "or variance. State them with a source in the power spec: [power] sd and sd_source."
        )
    running = [window[0]] if window else []
    columns = list(dict.fromkeys([outcome, *(fit_columns or []), *running]))
    plan = plan_view(list(ledger.entries()), mode, dataset, columns, "power", links)
    roles = plan["roles"]
    if roles[outcome] != "outcome":
        raise DataError(f"{outcome!r} has the role {roles[outcome]}, not outcome, in {dataset}")
    full, sha, keep, unit = _served_file(ledger, plan, dataset)
    n, mean, m2, zeros = 0, 0.0, 0.0, 0
    for header, row, line in _rows(full):
        if keep is not None and row[header.index(unit)] not in keep:
            continue
        if any(row[header.index(c)] in MISSING for c in columns):
            continue
        if window and abs(float(row[header.index(window[0])]) - window[1]) > window[2]:
            continue
        try:
            y = float(row[header.index(outcome)])
        except ValueError:
            # No value in the message: it would leave the kernel.
            raise DataError(f"{full.name} line {line}: {outcome} is not a number") from None
        n += 1
        delta = y - mean  # Welford: stable in one pass
        mean += delta / n
        m2 += delta * (y - mean)
        zeros += y == 0
    if n < 2:
        raise DataError(f"{dataset}: fewer than 2 rows to fit, so no outcome moments")
    stats = {"n": n, "mean": mean, "variance": m2 / (n - 1), "share_zero": zeros / n}
    read = ledger.add(
        "read",
        {
            "dataset": dataset,
            "dataset_sha256": sha,
            "columns": {r: [c for c in columns if roles[c] == r] for r in ROLES},
            "row_scope": plan["row_scope"],
            "row_count": n,
            "purpose": "power",
            "marginal_only": True,
            "kernel_mediated": True,
        },
        links={**(links or {}), "data_source": plan["source"]["id"]}
        | ({"split": plan["split"]["id"]} if plan["split"] else {}),
    )
    return stats, read
