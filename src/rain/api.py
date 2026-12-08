"""The Python API for scripts that run outside ``rain estimate``.

Use it from your own analysis code so that every read and run is recorded even when the
kernel did not run the estimator. Entries written here carry ``kernel_mediated: false``,
so ``trace`` and reports can say which results the kernel saw happen and which were
self-reported (ADR 0001, section 2).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rain.ledger.envelope import file_sha256, now_utc
from rain.ledger.store import Ledger, project_path


def _ledger(root: str | Path | None) -> Ledger:
    return Ledger.find(Path(root) if root else None)


def log(
    entry_type: str,
    body: dict[str, Any],
    *,
    links: dict[str, Any] | None = None,
    parent_id: str | None = None,
    supersedes: list[str] | None = None,
    root: str | Path | None = None,
) -> str:
    """Write any entry type. Returns the new entry's id."""
    entry = _ledger(root).add(
        entry_type, body, links=links, parent_id=parent_id, supersedes=supersedes
    )
    return entry["id"]


def log_read(
    *,
    dataset: str,
    columns: dict[str, list[str]],
    row_scope: str,
    purpose: str,
    row_count: int | None = None,
    dataset_path: str | Path | None = None,
    links: dict[str, Any] | None = None,
    root: str | Path | None = None,
) -> str:
    """Record that a script read data.

    ``columns`` maps a role (outcome, treatment, covariate, id, other) to column names.
    ``row_scope`` is exploration, confirmation, all or registered.
    ``purpose`` is count, power, balance, estimate or export.
    """
    body: dict[str, Any] = {
        "dataset": dataset,
        "columns": columns,
        "row_scope": row_scope,
        "purpose": purpose,
        "kernel_mediated": False,
    }
    if row_count is not None:
        body["row_count"] = int(row_count)
    if dataset_path is not None:
        body["dataset_sha256"] = file_sha256(dataset_path)
    return log("read", body, links=links, root=root)


def log_run(
    *,
    script: str | Path | None = None,
    status: str = "ok",
    estimates: dict[str, dict[str, float | None]] | None = None,
    diagnostics: dict[str, Any] | None = None,
    rows: dict[str, Any] | None = None,
    kill_rules: list[dict[str, Any]] | None = None,
    outputs: list[str | Path] | None = None,
    seed: int | None = None,
    started_at: str | None = None,
    notes: str | None = None,
    links: dict[str, Any] | None = None,
    parent_id: str | None = None,
    root: str | Path | None = None,
) -> str:
    """Record a run that a script performed itself. Returns the entry id.

    ``estimates`` maps a term to {estimate, se, ci_low, ci_high, p_value}. ``diagnostics``
    must hold only checks that do not use the outcome (decision F2). ``rows`` is
    {in, out, dropped: {reason: count}}. ``kill_rules`` are evaluated rules as returned by
    :func:`rain.rules.evaluate_all`.
    """
    project = _ledger(root).root
    body: dict[str, Any] = {"status": status, "kernel_mediated": False, "ended_at": now_utc()}
    if script is not None:
        body["script"] = {"path": project_path(script, project), "sha256": file_sha256(script)}
    optional = {
        "estimates": estimates,
        "diagnostics": diagnostics,
        "rows": rows,
        "kill_rules": kill_rules,
        "seed": seed,
        "started_at": started_at,
        "notes": notes,
    }
    body.update({key: value for key, value in optional.items() if value is not None})
    if outputs:
        body["outputs"] = [
            {"path": project_path(p, project), "sha256": file_sha256(p)} for p in outputs
        ]
    return log("run", body, links=links, parent_id=parent_id, root=root)
