"""Ideas mode: after a campaign closes, an agent proposes follow-up ideas; Rain checks and
records them. Rain never calls a model: the ``ideas`` skill does the proposing.

- ``digest``: what the closed campaign found, positive or negative, for the proposing agent:
  steps and outcomes, kill reasons, nulls, the close-out's "next time" items, and what was
  already tried on the same outcomes.
- ``propose``: records up to five proposals per campaign as ``idea`` entries (status
  ``proposed``, ``parent_id`` the campaign entry, ``post_hoc`` true: they were formed after
  the campaign read its outcomes). Each must state its question, where the as-good-as-random
  variation comes from and why (lesson 2's design search), the data it needs (Rain marks
  which is registered), and its SESOI with a source. A proposal still needs the power gate
  before it may explore.
"""

from __future__ import annotations

import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

from rain.campaigns import (
    CLOSE,
    CampaignError,
    guard_unattended,
    latest,
    outcome_keys,
    progress,
    step_status,
)
from rain.campaigns.closeout import num
from rain.config import load as load_config
from rain.data import registry
from rain.ledger.store import Ledger
from rain.power import current_status

MAX_PROPOSALS = 5
REQUIRED = ("question", "variation_source", "variation_why", "data", "sesoi", "sesoi_source")
OPTIONAL = ("design_family", "outcome", "claim", "prediction", "sesoi_unit")


def _closed(entries: list[dict[str, Any]], slug: str) -> tuple[dict, dict]:
    camp = latest(entries, slug)
    closed = progress(entries, camp)["closed"]
    if closed is None:
        raise CampaignError(
            f"campaign {slug} is not closed. Close it first (rain campaign close), and have the "
            "referee review the report: ideas come from a closed campaign."
        )
    return camp, closed


def digest(slug: str, root: Path | None = None) -> str:
    """A plain-text digest of a closed campaign, for the agent that proposes ideas."""
    ledger = Ledger.find(root)
    entries = list(ledger.entries())
    camp, closed = _closed(entries, slug)
    c = camp["body"]
    state = progress(entries, camp)
    idea = next(e for e in entries if e["id"] == c["idea"])
    out = [
        f"Campaign {slug} (entry {camp['id']}), closed {closed['body']['details']['outcome']} "
        f"in decision {closed['id']}. Report: {closed['body']['details']['report']['path']}",
        f"Idea {c['idea']} ({current_status(entries, c['idea'])}): {idea['body']['question']}",
        "",
        "Steps and outcomes:",
    ]
    nulls = []
    for s in c["steps"]:
        out.append(f"  {s['id']} ({s['kind']}): {step_status(state, s)}")
        if s["kind"] == "data":
            out.append(f"    task: {s['task']}")
        says = {r["id"]: r["says"] for r in s.get("kill_rules", [])}
        runs = state["plan"].get(s["id"], []) + state["forks"].get(s["id"], [])
        for run in runs:
            fork = run["body"]["campaign"].get("fork")
            label = f"fork {fork}" if fork else "plan"
            out.append(f"    {label}: run {run['id']} {run['body']['status']}")
            for r in run["body"].get("kill_rules", []):
                if r["met"] is not False:
                    why = "met" if r["met"] else "could not be read"
                    out.append(
                        f"      kill rule {r['id']} {why}: {r['field']} {r['op']} "
                        f"{num(r['value'])}, observed {num(r['observed'])}. "
                        f"{says.get(r['id'], 'The power gate.')}"
                    )
            for term, est in run["body"].get("estimates", {}).items():
                low, high = est.get("ci_low"), est.get("ci_high")
                if term != "robustness" and low is not None and low <= 0 <= high:
                    nulls.append(
                        f"  {term} (run {run['id']}): estimate {num(est['estimate'])}, 95% CI "
                        f"[{num(low)}, {num(high)}] includes 0"
                    )
    out += ["", "Nulls (95% interval includes 0):", *(nulls or ["  none"])]
    out += ["", "Next time (from the close-out):"]
    out += [f"  - {t}" for t in closed["body"].get("next_time", [])]
    outcomes = outcome_keys(closed)
    named = ", ".join(sorted(outcomes)) or "none named"
    out += ["", f"Already tried on the same dataset/outcome ({named}):"]
    tried: Counter[str] = Counter()
    for e in entries:
        b = e["body"]
        if e["type"] == "spec" and outcome_keys(e) & outcomes:
            design = b.get("treatment") or f"running variable {b.get('running_variable')}"
            key = (
                f"{b['estimator']} {b['outcome']} ~ {design}; controls {b.get('controls', [])}; "
                f"fixed effects {b.get('fixed_effects', [])}; rows {b.get('row_scope', 'all')}; "
                f"{b.get('label')}" + ("; post hoc" if b.get("post_hoc") else "")
            )
            tried[key] += 1
    out += [f"  {n} x {k}" for k, n in sorted(tried.items())] or ["  no specs"]
    for e in entries:
        if e["type"] == "idea" and e["id"] != c["idea"] and outcome_keys(e) & outcomes:
            out.append(
                f"  idea {e['id']} ({current_status(entries, e['id'])}): {e['body']['question']}"
            )
    for e in entries:
        if (
            e["type"] == "decision"
            and e["body"].get("kind") == CLOSE
            and e["id"] != closed["id"]
            and outcome_keys(e) & outcomes
        ):
            out += [
                f"  next time ({e['body']['details']['campaign']}): {t}"
                for t in e["body"].get("next_time", [])
            ]
    out += [
        "",
        f"Rules for proposals: at most {MAX_PROPOSALS} per campaign, each with question, "
        "variation_source, variation_why, data, sesoi and sesoi_source. Every proposal is "
        "recorded post hoc and needs a power check before it may explore.",
    ]
    return "\n".join(out)


def _check(item: Any, k: int) -> list[str]:
    if not isinstance(item, dict):
        return [f"proposal {k}: not a table"]
    problems = []
    for key in REQUIRED:
        value = item.get(key)
        if key == "sesoi":
            if not isinstance(value, int | float) or isinstance(value, bool) or value == 0:
                problems.append(f"proposal {k}: sesoi must be a nonzero number")
        elif key == "data":
            if (
                not isinstance(value, list)
                or not value
                or not all(isinstance(d, str) and d.strip() for d in value)
            ):
                problems.append(f"proposal {k}: data must list the data it needs")
        elif not isinstance(value, str) or not value.strip():
            problems.append(f"proposal {k}: {key} is missing or empty")
    unknown = sorted(set(item) - set(REQUIRED) - set(OPTIONAL))
    if unknown:
        problems.append(f"proposal {k}: unknown keys {unknown}")
    return problems


def propose(slug: str, file: Path, root: Path | None = None) -> list[dict[str, Any]]:
    """Check every proposal in ``file`` and record them all, or none."""
    guard_unattended("rain ideas propose")
    ledger = Ledger.find(root)
    entries = list(ledger.entries())
    camp, _ = _closed(entries, slug)
    try:
        raw = tomllib.loads(Path(file).read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise CampaignError(f"{file} is not valid TOML: {error}") from error
    items = raw.get("proposals")
    if not isinstance(items, list) or not items:
        raise CampaignError(f"{file} needs at least one [[proposals]] table")
    earlier = [e for e in entries if e["type"] == "idea" and e.get("parent_id") == camp["id"]]
    if len(earlier) + len(items) > MAX_PROPOSALS:
        raise CampaignError(
            f"at most {MAX_PROPOSALS} proposals per campaign: {len(earlier)} recorded already, "
            f"{len(items)} in {file}. Keep the best {MAX_PROPOSALS - len(earlier)}."
        )
    problems = [p for k, item in enumerate(items, 1) for p in _check(item, k)]
    if problems:
        raise CampaignError("nothing recorded: " + "; ".join(problems))
    known = registry(entries)
    mode = load_config(ledger.root)["project"]["credibility_mode"]
    written = []
    for item in items:
        needed = [{"name": d.strip(), "registered": d.strip() in known} for d in item["data"]]
        sesoi = {"value": item["sesoi"], "source": item["sesoi_source"]}
        if item.get("sesoi_unit"):
            sesoi["unit"] = item["sesoi_unit"]
        body = {
            "question": item["question"].strip(),
            "design_family": item.get("design_family", "other"),
            "credibility_mode": mode,
            "sesoi": sesoi,
            "identification": {"source": item["variation_source"], "why": item["variation_why"]},
            "data_needed": needed,
            "datasets": [d["name"] for d in needed if d["registered"]],
            "post_hoc": True,
            "proposed_from": slug,
        }
        body |= {k: item[k] for k in ("outcome", "claim", "prediction") if item.get(k)}
        written.append(
            ledger.add(
                "idea",
                body,
                links={"campaign": camp["id"], "from_idea": camp["body"]["idea"]},
                parent_id=camp["id"],
            )
        )
    return written


__all__ = ["digest", "propose"]
