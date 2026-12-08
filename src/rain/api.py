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
    origin: dict[str, str] | None = None,
    root: str | Path | None = None,
) -> str:
    """Write any entry type. Returns the new entry's id.

    ``origin`` marks an entry imported from an existing record: {path, date, date_kind,
    sha256}, with ``date`` as the record states it. A ``read`` cannot claim
    ``marginal_only``: only the kernel's marginal-moments function writes that, and post-hoc
    labels trust it. Nor can a ``run`` be of kind ``power``: the power gate trusts those.
    """
    if entry_type == "read" and "marginal_only" in body:
        raise ValueError(
            "a read written by hand or by a script cannot set marginal_only; only the kernel's "
            "power check does (rain power). Leave the field out: the read then counts as a look."
        )
    if entry_type == "run" and body.get("kind") == "power":
        raise ValueError(
            "a power check is recorded only by rain power, which computes it; a run of kind "
            "power cannot be written by hand or by a script, because it can open the power gate."
        )
    if entry_type == "campaign" or (
        entry_type == "decision" and str(body.get("kind", "")).startswith("campaign-")
    ):
        raise ValueError(
            "campaign records are written only by the rain campaign commands (approve, run, "
            "step-done, close), which check the file, the budget and the gates"
        )
    entry = _ledger(root).add(
        entry_type, body, links=links, parent_id=parent_id, supersedes=supersedes, origin=origin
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
    script_commit: str | None = None,
    status: str = "ok",
    kind: str | None = None,
    estimates: dict[str, dict[str, float | None]] | None = None,
    diagnostics: dict[str, Any] | None = None,
    rows: dict[str, Any] | None = None,
    kill_rules: list[dict[str, Any]] | None = None,
    outputs: list[str | Path] | None = None,
    seed: int | None = None,
    started_at: str | None = None,
    ended_at: str | None = None,
    notes: str | None = None,
    links: dict[str, Any] | None = None,
    parent_id: str | None = None,
    origin: dict[str, str] | None = None,
    root: str | Path | None = None,
) -> str:
    """Record a run that a script performed itself. Returns the entry id.

    ``estimates`` maps a term to {estimate, se, ci_low, ci_high, p_value}. ``diagnostics``
    must hold only checks that do not use the outcome (decision F2). ``rows`` is
    {in, out, dropped: {reason: count}}. ``kill_rules`` are evaluated rules as returned by
    :func:`rain.rules.evaluate_all`. ``kind`` is estimate (default) or data.

    For a run recorded earlier (``origin`` given), nothing is stamped with today's date or
    read from today's files: ``ended_at`` is left out unless passed, and ``script_commit``
    records the script by the commit it ran at instead of hashing the file as it is now.
    """
    project = _ledger(root).root
    body: dict[str, Any] = {"status": status, "kernel_mediated": False}
    if ended_at is not None or origin is None:
        body["ended_at"] = ended_at or now_utc()
    if script is not None and script_commit is not None:
        body["script"] = {"path": project_path(project / script, project), "commit": script_commit}
    elif script is not None:
        body["script"] = {"path": project_path(script, project), "sha256": file_sha256(script)}
    optional = {
        "kind": kind,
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
    return log("run", body, links=links, parent_id=parent_id, origin=origin, root=root)
