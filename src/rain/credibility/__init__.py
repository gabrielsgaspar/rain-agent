"""Credibility rules the kernel applies from ledger entries (decision B2; ADR 0002, section 5).

- which reads count as a look at an outcome, and which row scopes overlap;
- register_first: serving an outcome needs a human registration linked to the idea;
- automatic post-hoc labels on specs, ideas and kill rules (people do not self-report them);
- specification counts.

These read only the ledger. The split itself reads data, so it lives in ``rain.data``.
"""

from __future__ import annotations

import copy
from collections import Counter
from collections.abc import Iterable, Iterator
from typing import Any

from rain.ledger.envelope import canonical_json


def overlaps(a: str, b: str) -> bool:
    """Do two row scopes share rows? Only exploration and confirmation are disjoint."""
    return {a, b} != {"exploration", "confirmation"}


def linked(entry_links: dict[str, Any] | None, name: str) -> list[str]:
    value = (entry_links or {}).get(name)
    return [] if value is None else [value] if isinstance(value, str) else list(value)


def outcome_reads(
    entries: Iterable[dict[str, Any]],
    dataset: str | None,
    outcomes: Iterable[str] | None = None,
    scope: str | None = None,
    before: str | None = None,
    skip_marginal: bool = False,
) -> Iterator[dict[str, Any]]:
    """Read entries that served an outcome column: a look.

    ``None`` for ``dataset`` or ``outcomes`` means any; ``scope`` keeps reads on overlapping
    rows; ``before`` keeps reads created strictly earlier. Self-reported reads count too.
    ``skip_marginal`` drops the kernel's marginal-moments reads for power checks (post-hoc
    labels ignore them; look counts keep them).
    """
    wanted = set(outcomes) if outcomes is not None else None
    for entry in entries:
        if entry["type"] != "read":
            continue
        body = entry["body"]
        served = set(body.get("columns", {}).get("outcome", []))
        if not served or (dataset is not None and body.get("dataset") != dataset):
            continue
        if wanted is not None and not served & wanted:
            continue
        if scope is not None and not overlaps(scope, body.get("row_scope", "all")):
            continue
        if before is not None and entry["created_at"] >= before:
            continue
        if skip_marginal and body.get("marginal_only") and body.get("kernel_mediated"):
            continue
        yield entry


def registration_problem(entries: list[dict[str, Any]], idea: str | None) -> str | None:
    """Why an outcome cannot be served in register_first mode, or None if it can."""
    if not idea:
        return (
            "register_first mode: an outcome column is served only for a registered idea. "
            "Pass the idea id (links={'idea': <id>}, or idea = <id> in the spec's [spec] table)."
        )
    if not any(e["id"] == idea and e["type"] == "idea" for e in entries):
        return f"register_first mode: there is no idea entry with id {idea}."
    regs = [
        e
        for e in entries
        if e["type"] == "decision"
        and e["body"].get("kind") == "registration"
        and idea in linked(e["links"], "idea")
    ]
    if any(e["actor"]["kind"] == "human" for e in regs):
        return None
    if regs:
        return (
            f"register_first mode: the registration for idea {idea} (entry {regs[-1]['id']}) was "
            f"written by a{'n' if regs[-1]['actor']['kind'] == 'agent' else ''} "
            f"{regs[-1]['actor']['kind']}, not a human. Registering needs a human (floor rule 2)."
        )
    return (
        f"register_first mode: idea {idea} is not registered. Missing: a decision entry of kind "
        f"'registration', written by a human, linked to the idea. A human runs: "
        f"rain log decision --body reg.json --link idea={idea}, where reg.json holds "
        '{"kind": "registration", "what": "<the registered analysis>", "by": "<your name>"}.'
    )


# --- Automatic post-hoc labels ------------------------------------------------------------


def _rule_key(rule: dict[str, Any]) -> str:
    return canonical_json([rule.get("id"), rule.get("field"), rule.get("op"), rule.get("value")])


def _related(
    entries: list[dict[str, Any]],
    entry_type: str,
    body: dict[str, Any],
    links: dict[str, Any] | None,
    supersedes: list[str] | None,
) -> Iterator[dict[str, Any]]:
    """Earlier ideas, specs and approved campaigns a kill rule may have been carried over from."""
    ideas = linked(links, "idea")
    for e in entries:
        if e["type"] == "campaign" and e["id"] in linked(links, "campaign"):
            yield e
        if e["type"] not in ("idea", "spec"):
            continue
        same_idea = set(ideas) & {e["id"], *linked(e["links"], "idea")}
        # A spec with no idea: earlier specs with no idea on the same outcome.
        same_outcome = (
            entry_type == "spec"
            and not ideas
            and e["type"] == "spec"
            and not linked(e["links"], "idea")
            and e["body"].get("outcome") == body.get("outcome")
        )
        if e["id"] in (supersedes or []) or same_idea or same_outcome:
            yield e


def _first_recorded(rule: dict[str, Any], related: list[dict[str, Any]]) -> str | None:
    """When the kernel first recorded this rule (same id, field, operator and value)."""
    key, times = _rule_key(rule), []
    for e in related:
        steps = e["body"].get("steps", [])  # a campaign holds its rules in its steps
        for old in e["body"].get("kill_rules", []) + [
            r for s in steps for r in s.get("kill_rules", [])
        ]:
            if _rule_key(old) == key:
                # A rule labelled by the kernel carries its first time; an older one, its entry's.
                times.append(old["set_at"] if "post_hoc" in old else e["created_at"])
    return min(times) if times else None


def label_post_hoc(
    entries: list[dict[str, Any]],
    entry_type: str,
    body: dict[str, Any],
    links: dict[str, Any] | None,
    supersedes: list[str] | None,
    now: str,
) -> dict[str, Any]:
    """A copy of a spec or idea body with ``post_hoc`` set on it and on each kill rule.

    Post hoc means: an earlier read served the same outcome column of the same dataset on
    overlapping rows. The kernel's marginal-moments reads for power checks do not count: they
    hold no contrast with treatment (``rain.data.marginal_moments``). A spec runs on its
    ``row_scope``; an idea on any rows. An idea that names no outcome (or no dataset) is
    checked against any outcome (or any dataset): when the kernel cannot tell, it assumes the
    worst. A caller may set ``post_hoc: true`` (a look outside the ledger), never ``false``.
    A kill rule's ``set_at`` is when the kernel first recorded it; a different time the
    caller gave is kept as ``set_at_claimed``.
    """
    body = copy.deepcopy(body)
    if entry_type == "spec":
        datasets = [d.get("id") for d in body.get("datasets", [])] or [None]
        outcomes = [body["outcome"]] if body.get("outcome") else None
        scope = body.get("row_scope", "all")
    else:
        datasets = list(body.get("datasets") or [None])
        outcomes = [body["outcome"]] if body.get("outcome") else None
        scope = "all"

    def looked(before: str | None) -> bool:
        return any(
            next(outcome_reads(entries, d, outcomes, scope, before, skip_marginal=True), None)
            for d in datasets
        )

    body["post_hoc"] = bool(body.get("post_hoc")) or looked(None)
    related = list(_related(entries, entry_type, body, links, supersedes))
    for rule in body.get("kill_rules", []):
        first = _first_recorded(rule, related)
        claimed = rule.get("set_at")
        rule["set_at"] = first or now
        if claimed and claimed != rule["set_at"]:
            rule["set_at_claimed"] = claimed
        rule["post_hoc"] = bool(rule.get("post_hoc")) or looked(first)
    return body


# --- Specification counts -----------------------------------------------------------------


def _specs_on(entries: list[dict[str, Any]], dataset: str, outcome: str) -> list[dict[str, Any]]:
    return [
        e
        for e in entries
        if e["type"] == "spec"
        and e["body"].get("outcome") == outcome
        and dataset in [d.get("id") for d in e["body"].get("datasets", [])]
    ]


def _scope(spec: dict[str, Any]) -> str:
    return spec["body"].get("row_scope", "all")  # specs before M3 always ran on all rows


def count(entries: list[dict[str, Any]], dataset: str, outcome: str) -> dict[str, Any]:
    """Specs and runs that touched ``outcome`` of ``dataset``, by row scope and label, plus
    the looks (reads that served the outcome) by row scope."""
    specs = _specs_on(entries, dataset, outcome)
    spec_ids = {s["id"]: s for s in specs}
    table: dict[tuple[str, str], list[int]] = {}
    for s in specs:
        table.setdefault((_scope(s), s["body"].get("label", "?")), [0, 0])[0] += 1
    for e in entries:
        if e["type"] == "run":
            for sid in linked(e["links"], "spec"):
                if sid in spec_ids:
                    s = spec_ids[sid]
                    table.setdefault((_scope(s), s["body"].get("label", "?")), [0, 0])[1] += 1
    reads = outcome_reads(entries, dataset, [outcome])
    looks = Counter(r["body"].get("row_scope", "all") for r in reads)
    return {"table": table, "looks": dict(looks)}


def spec_number(entries: list[dict[str, Any]], spec: dict[str, Any]) -> tuple[int, int]:
    """(N, M): ``spec`` is specification N of the M run so far on overlapping rows.

    ``spec`` must already have a run entry in ``entries``.
    """
    dataset = spec["body"]["datasets"][0]["id"]
    ran = {sid for e in entries if e["type"] == "run" for sid in linked(e["links"], "spec")}
    same = [
        s["id"]
        for s in _specs_on(entries, dataset, spec["body"]["outcome"])
        if s["id"] in ran and overlaps(_scope(s), _scope(spec))
    ]
    return same.index(spec["id"]) + 1, len(same)
