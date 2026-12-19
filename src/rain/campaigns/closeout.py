"""Close a campaign: ``campaigns/<slug>-report.md`` in a fixed shape, and a ``decision`` of
kind ``campaign-close`` whose ``next_time`` items later drafts and proposals read back
(research-songs' ``next_time``, Phase 1 K14).

Every number in the report is copied from a ledger entry, never computed: estimates, SEs,
intervals, row counts, MDEs and observed rule values are printed as stored. When two runs
disagree on the same quantity (the same term of the same outcome, with intervals that do not
overlap or estimates of opposite sign), the report lists the pair as an unexplained
difference and does not average it (research-terrain decision 0021).
"""

from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path
from typing import Any

from rain.campaigns import (
    CAUSES,
    CLOSE,
    CampaignError,
    guard_unattended,
    latest,
    outcome_keys,
    progress,
    step_status,
)
from rain.credibility import linked
from rain.ledger.envelope import detect_actor, file_sha256
from rain.ledger.store import Ledger, project_path
from rain.power import current_status

MAX_DECISIONS = 5


def num(value: Any) -> str:
    """A number exactly as the ledger stores it."""
    return repr(value) if isinstance(value, float) else str(value)


def _rules(run: dict[str, Any], says: dict[str, str]) -> list[str]:
    state = {True: "met", False: "not met", None: "could not be read"}
    return [
        f"  - rule {r['id']} ({says.get(r['id'], 'the power gate')}): `{r['field']} {r['op']} "
        f"{num(r['value'])}`, observed {num(r['observed'])}, {state[r['met']]}"
        for r in run["body"].get("kill_rules", [])
    ]


def _numbers(run: dict[str, Any]) -> list[str]:
    b = run["body"]
    if b.get("kind") == "power":
        p = b["power"]
        return [
            f"  - power ({p['method']}, {p['basis']} rows): MDE {num(p['mde'])}, SE "
            f"{num(p['se'])}, bar {num(p['bar'])} (SESOI {num(p['sesoi']['value'])}), "
            f"{'passed' if p['passed'] else 'failed'}"
        ]
    lines = []
    for term, est in b.get("estimates", {}).items():
        if term == "robustness":
            continue
        lines.append(
            f"  - {term}: estimate {num(est['estimate'])}, SE {num(est['se'])}, 95% CI "
            f"[{num(est.get('ci_low'))}, {num(est.get('ci_high'))}]"
        )
    if b.get("rows"):
        lines.append(f"  - rows in {num(b['rows']['in'])}, used {num(b['rows']['out'])}")
    return lines


def _run_lines(label: str, run: dict[str, Any], says: dict[str, str]) -> list[str]:
    head = f"- {label}: {run['body']['status']}, run {run['id']}"
    if run["links"].get("spec"):
        head += f" (spec {run['links']['spec']})"
    if run["body"].get("error"):
        head += f". Error: {run['body']['error']}"
    return [head, *_numbers(run), *_rules(run, says)]


def differences(runs: list[dict[str, Any]], specs: dict[str, dict]) -> list[str]:
    """Pairs of runs that disagree on the same quantity. Never averaged."""
    seen: dict[tuple[str, str], list[tuple[dict, dict]]] = {}
    for run in runs:
        spec = specs.get(run["links"].get("spec", ""))
        for outcome in sorted(outcome_keys(spec)) if spec else []:  # dataset/outcome
            for term, est in run["body"].get("estimates", {}).items():
                if term != "robustness":
                    seen.setdefault((outcome, term), []).append((run, est))
    out = []
    for (outcome, term), found in seen.items():
        for (r1, a), (r2, b) in combinations(found, 2):
            apart = (
                a.get("ci_high") is not None
                and b.get("ci_high") is not None
                and (a["ci_high"] < b["ci_low"] or b["ci_high"] < a["ci_low"])
            )
            if apart or a["estimate"] * b["estimate"] < 0:
                out.append(
                    f"- `{term}` on `{outcome}`: run {r1['id']} has {num(a['estimate'])} "
                    f"[{num(a.get('ci_low'))}, {num(a.get('ci_high'))}]; run {r2['id']} has "
                    f"{num(b['estimate'])} [{num(b.get('ci_low'))}, {num(b.get('ci_high'))}]. "
                    "Not averaged; the records do not say which part of the difference in "
                    "specification explains it."
                )
    return out


def report(
    entries: list[dict[str, Any]],
    camp: dict[str, Any],
    next_time: list[str],
    decisions: list[str],
    meaning: str | None,
    mode: str,
) -> tuple[str, dict[str, Any]]:
    """The report text, and the facts the close decision records."""
    c = camp["body"]
    state = progress(entries, camp)
    idea = next(e for e in entries if e["id"] == c["idea"])
    specs = {e["id"]: e for e in entries if e["type"] == "spec"}
    statuses = {s["id"]: step_status(state, s) for s in c["steps"]}
    final = state["final_stop"]

    tested = [
        f"Idea {c['idea']}: {idea['body']['question']}",
        "",
        f"Campaign file `{c['file']['path']}` (SHA-256 {c['file']['sha256']}), approved by "
        f"{c['approved_by']} in entry {camp['id']} on {camp['created_at'][:10]}. "
        f"Budget: {', '.join(f'{k} {num(v)}' for k, v in c['budget'].items())}. Fork envelope: "
        + (", ".join(f"{k} in {json.dumps(v)}" for k, v in c["forks"].items()) or "none")
        + ".",
        "",
    ]
    for s in c["steps"]:
        what = s.get("task") or (
            f"{s['spec'].get('estimator')} on `{s['spec'].get('outcome')}` "
            f"({s.get('data', {}).get('dataset')})"
        )
        tested.append(f"- {s['id']} ({s['kind']}): {what}")

    happened: list[str] = []
    for s in c["steps"]:
        says = {r["id"]: r["says"] for r in s.get("kill_rules", [])}
        if s["kind"] == "data":
            done = state["done"].get(s["id"])
            happened.append(
                f"- {s['id']} (data task): done, decision {done['id']}: {done['body']['words']}"
                if done
                else f"- {s['id']} (data task): not done"
            )
        for k, run in enumerate(state["plan"].get(s["id"], [])):
            label = f"{s['id']} ({s['kind']})" + (f", attempt {k + 1}" if k else "")
            happened += _run_lines(label, run, says)
        for run in state["forks"].get(s["id"], []):
            fork = run["body"]["campaign"]["fork"]
            changed = ", ".join(f"{f} = {json.dumps(v)}" for f, v in fork.items())
            happened += _run_lines(f"{s['id']} fork ({changed})", run, says)
        if s["kind"] != "data" and not state["plan"].get(s["id"]):
            happened.append(f"- {s['id']} ({s['kind']}): not run")
    diffs = differences(state["runs"], specs)

    if final:
        verdict = (
            f"The plan stopped at step {final['body']['details']['step']}: "
            + final["body"]["details"]["reason"]
            + "."
        )
        outcome = "stopped"
    elif all(v in ("ok", "done") for v in statuses.values()):
        verdict = "Every step ran and no kill rule was met."
        outcome = "complete"
    else:
        left = [k for k, v in statuses.items() if v not in ("ok", "done")]
        verdict = f"The campaign was closed before steps {', '.join(left)} finished."
        outcome = "incomplete"
    rows = {
        "split": "These are exploration rows: nothing here is a finding until the sealed "
        "confirmation rows say so.",
        "register_first": "Runs before registration are exploration: nothing here is a "
        "finding until the registered analysis runs.",
        "look_logging": "Every estimate here is one of the specifications run on these rows "
        "(rain count): nothing here is a finding.",
    }[mode]
    means = [verdict, rows] + ([meaning.strip()] if meaning and meaning.strip() else [])

    stops = []
    counts = dict.fromkeys(CAUSES, 0)
    for d in state["stops"]:
        det = d["body"]["details"]
        counts[det["cause"]] += 1
        kind = "final" if det["final"] else "can be retried"
        stops.append(
            f"- {det['step']}: {det['cause']} ({kind}), decision {d['id']}: {det['reason']}"
        )
    for e in entries:
        if e["type"] == "agent_failure" and camp["id"] in linked(e["links"], "campaign"):
            counts[e["body"]["cause"]] = counts.get(e["body"]["cause"], 0) + 1
            stops.append(f"- {e['body']['cause']}, agent failure {e['id']}: {e['body']['what']}")
    stops.append("Counts: " + ", ".join(f"{k} {v}" for k, v in counts.items()) + ".")

    status = current_status(entries, c["idea"])
    kernel = [
        f"Set the status of idea {c['idea']} (now {status}) from this report: rain idea status "
        f"{c['idea']} <promising|parked|dead> --reason ..."
    ]
    if diffs:
        kernel.append(
            f"Decide how to explain the {len(diffs)} unexplained difference(s); they are not "
            "averaged."
        )
    left = [k for k, v in statuses.items() if v not in ("ok", "done")]
    if left:
        kernel.append(
            f"Steps {', '.join(left)} did not finish; a new campaign is needed to run them."
        )
    kernel.append(
        f"Have the referee review this report, then ask for follow-up ideas: rain ideas digest "
        f"{c['slug']}."
    )
    ordered = (decisions + kernel)[:MAX_DECISIONS]

    parts = [
        f"# Campaign {c['slug']} report: {c['title'] or idea['body']['question']}",
        "",
        "## What we tested",
        "",
        *tested,
        "",
        "## What happened",
        "",
        "Numbers are copied from the ledger entries named on each line.",
        "",
        *happened,
        "",
        "### Unexplained differences",
        "",
        *(diffs or ["None: no two runs disagree on the same term of the same outcome."]),
        "",
        "## What it means",
        "",
        *[line for m in means for line in (m, "")][:-1],
        "",
        "## Stops and their causes",
        "",
        *(stops[:-1] or ["No stops."]),
        "",
        stops[-1],
        "",
        "## Next time",
        "",
        *(f"- {t}" for t in next_time),
        "",
        "## Decisions for you",
        "",
        *(f"{k}. {d}" for k, d in enumerate(ordered, 1)),
        "",
    ]
    outcomes = sorted(
        f"{s['data']['dataset']}/{s['spec']['outcome']}" for s in c["steps"] if s.get("spec")
    )
    facts = {
        "outcome": outcome,
        "steps": statuses,
        "decisions_for_you": ordered,
        "outcomes": outcomes,
        "unexplained_differences": len(diffs),
        "stop_causes": counts,
    }
    return "\n".join(parts), facts


def close(
    slug: str,
    next_time: list[str],
    decisions: list[str] | None = None,
    meaning: str | None = None,
    root: Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Write the report and the ``campaign-close`` decision. Returns (report path, entry)."""
    from rain.config import load as load_config

    guard_unattended("rain campaign close", slug)
    ledger = Ledger.find(root)
    entries = list(ledger.entries())
    camp = latest(entries, slug)
    if progress(entries, camp)["closed"]:
        raise CampaignError(f"campaign {slug} is already closed")
    items = [t.strip() for t in next_time if t.strip()]
    if not items:
        raise CampaignError(
            "--next-time is empty: say what the next campaign on this question must try or "
            "avoid, or why no more work is useful. Later drafts and proposals read it."
        )
    decisions = [d.strip() for d in decisions or [] if d.strip()]
    if len(decisions) > MAX_DECISIONS:
        raise CampaignError(f"at most {MAX_DECISIONS} decisions for the researcher, in order")
    mode = load_config(ledger.root)["project"]["credibility_mode"]
    text, facts = report(entries, camp, items, decisions, meaning, mode)
    path = ledger.root / "campaigns" / f"{slug}-report.md"
    with open(path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    actor = detect_actor()
    try:
        entry = _record(ledger, camp, slug, path, facts, items, actor)
    except Exception:
        path.unlink()  # no record, no report (floor rule 1)
        raise
    return path, entry


def _record(ledger, camp, slug, path, facts, items, actor) -> dict[str, Any]:
    return ledger.add(
        "decision",
        {
            "kind": CLOSE,
            "what": f"Closed campaign {slug} ({facts['outcome']})",
            "by": actor.get("name") or actor["kind"],
            "details": {
                "campaign": slug,
                "campaign_entry": camp["id"],
                "report": {"path": project_path(path, ledger.root), "sha256": file_sha256(path)},
                **facts,
            },
            "next_time": items,
        },
        actor=actor,
        links={"campaign": camp["id"], "idea": camp["body"]["idea"]},
    )
