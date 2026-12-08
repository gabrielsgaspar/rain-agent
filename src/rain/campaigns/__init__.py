"""Campaigns: an agreed plan of power checks, specifications and data tasks for one idea,
with kill rules set in advance and a budget, run by the kernel (Gate 5, "campaigns").

A campaign is one TOML file, ``campaigns/<slug>.toml`` in the research project:

- ``[campaign]``: the idea id and a title;
- ``[budget]``: ``max_steps`` (plan steps, forks and finished data tasks, all counted),
  ``max_specs`` (estimate specs), ``max_forks_per_step`` and ``max_hours`` (hours of running,
  summed over the campaign's runs);
- ``[forks]``: the fork envelope, a spec field and the values a fork may give it;
- ``[[steps]]``, in order: a power check (``kind = "power"``: ``[steps.spec]``,
  ``[steps.data]``, ``[steps.power]``), an estimate (``kind = "estimate"``: ``[steps.spec]``,
  ``[steps.data]``), or a data task in words (``kind = "data"``, ``task``). Power and estimate
  steps carry ``[[steps.kill_rules]]``: id, field, op, value, says, reads_outcome.

Every part sits in the one file, so its SHA-256 pins all of it. ``rain campaign approve``
(a human) records a ``campaign`` entry with that hash; ``rain campaign run`` refuses a file
whose hash differs from the latest approval. Steps run through the kernel (``run_power``,
``run_spec``), so the usual spec, read and run entries are written, each linked to the
campaign. Kill rules are applied by that same code: estimate rules read the backend's
results (``estimates.d.se``, ``rows.out``, ...), power rules read the power object
(``power.mde``, ``power.se``, ...). The run stops at the first step that was killed, has a
rule that could not be read, failed, or was refused, and at the budget; each stop is a
``decision`` of kind ``campaign-stop`` with its cause (terrain's four: plumbing, agent,
spec, design). A plumbing stop can be retried; the others end the run for good.
"""

from __future__ import annotations

import json
import os
import re
import string
import subprocess
import tomllib
from collections.abc import Callable
from datetime import datetime
from importlib import resources
from pathlib import Path
from typing import Any

from rain.config import load as load_config
from rain.credibility import linked
from rain.ledger.envelope import detect_actor, file_sha256
from rain.ledger.store import Ledger, LedgerError, project_path
from rain.rules import OPS

STEP_KINDS = ("power", "estimate", "data")
BUDGET_KEYS = ("max_steps", "max_specs", "max_forks_per_step", "max_hours")
RULE_KEYS = ("id", "field", "op", "value", "says", "reads_outcome")
STOP, DONE, CLOSE = "campaign-stop", "campaign-step-done", "campaign-close"
CAUSES = ("plumbing", "agent", "spec", "design")
# A fork may not change these: the idea is the question itself, and marking a spec main
# needs a human (floor rule 2).
NO_FORK = ("idea", "label")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
STEP_ID = re.compile(r"^[A-Za-z0-9_-]+$")
UNATTENDED_VAR = "RAIN_UNATTENDED"
KERNEL = {"kind": "kernel", "name": "rain campaign"}


class CampaignError(ValueError):
    """A campaign command is refused. The message says why and what to do."""


Say = Callable[[str], None]


# --- The file -------------------------------------------------------------------------------


def campaign_file(root: Path, slug: str) -> Path:
    return root / "campaigns" / f"{slug}.toml"


def parse(path: Path) -> dict[str, Any]:
    """Read and check a campaign file. Returns {slug, title, idea, steps, budget, forks}."""
    from rain.estimate import SpecError, check_spec

    slug = path.stem
    if not SLUG.match(slug):
        raise CampaignError(f"{path.name}: the file name is the slug: lowercase letters, digits, -")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise CampaignError(f"{path} is not valid TOML: {error}") from error
    head = raw.get("campaign", {})
    if not isinstance(head.get("idea"), str) or not head["idea"]:
        raise CampaignError(f"{path}: [campaign] needs `idea`, the idea's ledger id")
    budget = raw.get("budget", {})
    for key in BUDGET_KEYS:
        value = budget.get(key)
        if not isinstance(value, int | float) or isinstance(value, bool) or value < 0:
            raise CampaignError(f"{path}: [budget] needs `{key}`, a number of at least 0")
    if budget["max_steps"] < 1 or budget["max_hours"] <= 0:
        raise CampaignError(f"{path}: [budget] max_steps must be at least 1, max_hours above 0")
    budget = {k: budget[k] for k in BUDGET_KEYS}
    forks = raw.get("forks", {})
    for field, values in forks.items():
        if field in NO_FORK:
            raise CampaignError(f"{path}: a fork may not change `{field}`")
        if not isinstance(values, list) or not values:
            raise CampaignError(f"{path}: [forks] {field} must be a list of allowed values")
    steps = raw.get("steps")
    if not isinstance(steps, list) or not steps:
        raise CampaignError(f"{path}: a campaign needs at least one [[steps]]")
    seen: set[str] = set()
    for step in steps:
        sid = step.get("id")
        where = f"{path}: step {sid!r}"
        if not isinstance(sid, str) or not STEP_ID.match(sid) or sid in seen:
            raise CampaignError(f"{where}: each step needs a unique `id` (letters, digits, -, _)")
        seen.add(sid)
        if step.get("kind") not in STEP_KINDS:
            raise CampaignError(f"{where}: `kind` must be one of {STEP_KINDS}")
        if step["kind"] == "data":
            if not isinstance(step.get("task"), str) or not step["task"].strip():
                raise CampaignError(f"{where}: a data step needs `task`, the work in words")
            if set(step) - {"id", "kind", "task"}:
                raise CampaignError(f"{where}: a data step takes only id, kind and task")
            continue
        rules = step.get("kill_rules", [])
        ids = [r.get("id") for r in rules]
        if len(set(ids)) != len(ids):
            raise CampaignError(f"{where}: kill rule ids must be unique")
        for rule in rules:
            missing = [k for k in RULE_KEYS if k not in rule]
            if missing:
                raise CampaignError(f"{where}: kill rule {rule.get('id')!r} needs {missing}")
            if rule["op"] not in OPS:
                raise CampaignError(f"{where}: kill rule op must be one of {sorted(OPS)}")
            if not isinstance(rule["reads_outcome"], bool):
                raise CampaignError(f"{where}: reads_outcome must be true or false")
            if step["kind"] == "power" and rule["reads_outcome"]:
                raise CampaignError(f"{where}: a power check reads no outcome contrast")
        spec_idea = step.get("spec", {}).get("idea")
        if spec_idea not in (None, head["idea"]):
            raise CampaignError(f"{where}: [steps.spec] idea differs from [campaign] idea")
        if (step["kind"] == "power") != ("power" in step):
            raise CampaignError(f"{where}: a power step, and only a power step, has [steps.power]")
        try:
            check_spec(tomllib.loads(step_toml(step, head["idea"])), where)
        except (SpecError, tomllib.TOMLDecodeError) as error:
            raise CampaignError(f"{where}: {error}") from error
    return {
        "slug": slug,
        "title": str(head.get("title", "")),
        "idea": head["idea"],
        "steps": steps,
        "budget": budget,
        "forks": forks,
    }


def _toml(value: Any) -> str:
    # JSON strings, numbers, booleans and arrays of them are also valid TOML.
    if isinstance(value, dict):
        raise CampaignError(f"a nested table is not allowed in a step spec: {value!r}")
    return json.dumps(value, ensure_ascii=False)


def step_toml(step: dict[str, Any], idea: str, changes: dict[str, Any] | None = None) -> str:
    """The spec file a step runs as, in the format ``rain estimate`` and ``rain power`` take."""
    spec = {"idea": idea, **step.get("spec", {}), **(changes or {})}
    lines = ["# Written by rain campaign from an approved campaign file; rewritten on each run."]
    for name, table in (
        ("spec", spec),
        ("data", step.get("data", {})),
        ("power", step.get("power")),
    ):
        if table is None:
            continue
        lines.append(f"[{name}]")
        lines += [f"{key} = {_toml(value)}" for key, value in table.items() if value is not None]
    for rule in step.get("kill_rules", []):
        lines.append("[[kill_rules]]")
        lines += [f"{key} = {_toml(value)}" for key, value in rule.items() if value is not None]
    return "\n".join(lines) + "\n"


# --- Guards ---------------------------------------------------------------------------------


def unattended_slug() -> str | None:
    """The campaign an unattended run is bound to (``RAIN_UNATTENDED``), or None."""
    return os.environ.get(UNATTENDED_VAR) or None


def guard_unattended(action: str, slug: str | None = None) -> None:
    """Floor rule 5: an unattended run works on its own approved campaign only."""
    bound = unattended_slug()
    if bound is None:
        return
    if slug is None or slug != bound:
        raise CampaignError(
            f"refused: this is an unattended run of campaign {bound!r}, and unattended runs "
            f"cannot add ideas, change rules or start other jobs (floor rule 5). `{action}` "
            "needs a session a person runs."
        )


def _level(root: Path, action: str) -> dict[str, Any]:
    config = load_config(root)
    if config["autonomy"]["level"] == 0:
        raise CampaignError(
            f"autonomy.level is 0 in rain.toml: Rain only drafts and suggests, so `{action}` is "
            "refused. Run the steps yourself, or raise the level to 1."
        )
    return config


# --- State from the ledger ------------------------------------------------------------------


def outcome_keys(entry: dict[str, Any]) -> set[str]:
    """``dataset/outcome`` pairs an entry is about: a spec, an idea, or a campaign close.
    Two datasets may both have a column ``y``; only the pair names the same quantity."""
    b = entry["body"]
    if entry["type"] == "decision":
        return set(b.get("details", {}).get("outcomes", []))
    datasets = (
        [d.get("id") for d in b.get("datasets", [])]
        if entry["type"] == "spec"
        else (b.get("datasets") or [])
    )
    return {f"{d}/{b['outcome']}" for d in datasets if b.get("outcome")}


def approvals(entries: list[dict[str, Any]], slug: str) -> list[dict[str, Any]]:
    return [e for e in entries if e["type"] == "campaign" and e["body"]["slug"] == slug]


def latest(entries: list[dict[str, Any]], slug: str) -> dict[str, Any]:
    found = approvals(entries, slug)
    if not found:
        raise CampaignError(
            f"campaign {slug!r} is not approved. A person approves it: "
            f"rain campaign approve campaigns/{slug}.toml"
        )
    return found[-1]


def _of(entries: list[dict[str, Any]], campaign_id: str) -> list[dict[str, Any]]:
    return [e for e in entries if campaign_id in linked(e["links"], "campaign")]


def _hours(run: dict[str, Any]) -> float:
    b = run["body"]
    if not b.get("started_at") or not b.get("ended_at"):
        return 0.0
    start, end = (
        datetime.fromisoformat(b[k].replace("Z", "+00:00")) for k in ("started_at", "ended_at")
    )
    return max((end - start).total_seconds(), 0.0) / 3600


def progress(entries: list[dict[str, Any]], camp: dict[str, Any]) -> dict[str, Any]:
    """What the ledger says about an approved campaign: per-step runs, forks, data tasks
    done, stops, the close, and the budget used."""
    mine = _of(entries, camp["id"])
    runs = [e for e in mine if e["type"] == "run" and "campaign" in e["body"]]
    decisions = [e for e in mine if e["type"] == "decision"]
    plan = {
        s["id"]: [
            r
            for r in runs
            if r["body"]["campaign"]["step"] == s["id"] and "fork" not in r["body"]["campaign"]
        ]
        for s in camp["body"]["steps"]
    }
    forks = {
        s["id"]: [
            r
            for r in runs
            if r["body"]["campaign"]["step"] == s["id"] and "fork" in r["body"]["campaign"]
        ]
        for s in camp["body"]["steps"]
    }
    done = {d["body"]["details"]["step"]: d for d in decisions if d["body"].get("kind") == DONE}
    stops = [d for d in decisions if d["body"].get("kind") == STOP]
    closes = [d for d in decisions if d["body"].get("kind") == CLOSE]
    return {
        "runs": runs,
        "plan": plan,
        "forks": forks,
        "done": done,
        "stops": stops,
        "final_stop": next((d for d in stops if d["body"]["details"]["final"]), None),
        "closed": closes[-1] if closes else None,
        "used": {
            "max_steps": len(runs) + len(done),
            "max_specs": sum(1 for e in mine if e["type"] == "spec"),
            "max_hours": sum(_hours(r) for r in runs),
        },
    }


def step_status(state: dict[str, Any], step: dict[str, Any]) -> str:
    if step["kind"] == "data":
        return "done" if step["id"] in state["done"] else "waiting"
    runs = state["plan"][step["id"]]
    return runs[-1]["body"]["status"] if runs else "not run"


def _budget_problem(state: dict[str, Any], budget: dict[str, Any], kind: str) -> str | None:
    used = state["used"]
    if used["max_steps"] >= budget["max_steps"]:
        return f"the budget's max_steps ({budget['max_steps']}) is used up"
    if kind == "estimate" and used["max_specs"] >= budget["max_specs"]:
        return f"the budget's max_specs ({budget['max_specs']}) is used up"
    if used["max_hours"] >= budget["max_hours"]:
        return (
            f"the budget's max_hours ({budget['max_hours']}) is used up ({used['max_hours']:.3g} h)"
        )
    return None


def current(ledger: Ledger, slug: str, *, unattended: bool = False) -> dict[str, Any]:
    """The latest approval of ``slug``, if the file on disk is still the approved file."""
    path = campaign_file(ledger.root, slug)
    if not path.is_file():
        raise CampaignError(f"there is no campaign file {project_path(path, ledger.root)}")
    entries = list(ledger.entries())
    camp = latest(entries, slug)
    sha = file_sha256(path)
    if sha != camp["body"]["file"]["sha256"]:
        if unattended:
            try:
                now = {s["id"] for s in parse(path)["steps"]}
            except CampaignError:
                now = set()
            added = sorted(now - {s["id"] for s in camp["body"]["steps"]})
            what = f"it adds steps {added}" if added else "its steps, rules or budget changed"
            raise CampaignError(
                f"refused: campaigns/{slug}.toml changed since its approval ({what}). Unattended "
                "runs cannot add steps or change rules (floor rule 5)."
            )
        raise CampaignError(
            f"campaigns/{slug}.toml changed since it was approved (approved SHA-256 "
            f"{camp['body']['file']['sha256'][:12]}, now {sha[:12]}). An approved campaign "
            f"cannot be edited: a person approves the new file (rain campaign approve), which "
            "starts it as a new campaign."
        )
    return camp


# --- Draft and approve ----------------------------------------------------------------------


def _slugify(text: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return words[:48].rstrip("-") or "campaign"


def _comment(text: str) -> str:
    return " ".join(str(text).split())


def draft(idea_id: str, slug: str | None = None, root: Path | None = None) -> Path:
    """Write ``campaigns/<slug>.toml`` from the shipped template, filled in from the ledger.

    Never overwrites a file. Anyone may draft; only a person approves.
    """
    guard_unattended("rain campaign draft")
    ledger = Ledger.find(root)
    entries = list(ledger.entries())
    idea = next((e for e in entries if e["id"] == idea_id and e["type"] == "idea"), None)
    if idea is None:
        raise CampaignError(f"there is no idea entry with id {idea_id}")
    b = idea["body"]
    slug = slug or _slugify(b["question"])
    if not SLUG.match(slug):
        raise CampaignError(f"slug {slug!r}: use lowercase letters, digits and -")
    path = campaign_file(ledger.root, slug)
    if path.exists():
        raise CampaignError(f"{project_path(path, ledger.root)} already exists; not overwritten")
    outcome = b.get("outcome", "<outcome column>")
    dataset = (b.get("datasets") or ["<registered dataset id>"])[0]
    rd = b.get("design_family") == "rd"
    if rd:
        spec = (
            f'estimator = "rd"\noutcome = "{outcome}"\nrunning_variable = "<running variable>"\n'
            "cutoff = 0\n"
        )
        power = (
            'method = "rd_local_linear"\nrunning = "<running variable>"\n'
            "cutoff = 0\nbandwidth = 0.2\n"
        )
    else:
        spec = (
            f'estimator = "fe"\noutcome = "{outcome}"\ntreatment = "<treatment column>"\n'
            "fixed_effects = []\n"
        )
        power = 'method = "diff_means"\n'
    sesoi = b.get("sesoi", {})
    known = [
        f"# - kill rule {r['id']} of the idea: {r['field']} {r['op']} {r['value']!r}: "
        f"{_comment(r.get('says', ''))}"
        for r in b.get("kill_rules", [])
    ]
    outcomes = outcome_keys(idea)
    tried = [
        e
        for e in entries
        if e["type"] == "spec"
        and (outcome_keys(e) & outcomes or idea_id in linked(e["links"], "idea"))
    ]
    if tried:
        known.append(
            f"# - {len(tried)} spec(s) already in the ledger on this idea or outcome "
            "(rain count --dataset ... --outcome ...)"
        )
    for e in entries:
        if (
            e["type"] == "decision"
            and e["body"].get("kind") == CLOSE
            and (e["links"].get("idea") == idea_id or outcomes & outcome_keys(e))
        ):
            known += [
                f"# - next time ({e['body']['details']['campaign']}): {_comment(t)}"
                for t in e["body"].get("next_time", [])
            ]
    text = string.Template(
        resources.files("rain.campaigns").joinpath("template.toml").read_text("utf-8")
    ).substitute(
        slug=slug,
        idea=idea_id,
        title=_comment(b["question"]).replace('"', "'"),
        design=b.get("design_family", "?"),
        sesoi=f"{sesoi.get('value', '?')} {sesoi.get('unit', '')}".strip(),
        sesoi_source=_comment(sesoi.get("source", "?")),
        known="\n".join(known) or "# - nothing yet",
        spec=spec,
        dataset=dataset,
        power=power,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def approve(
    file: Path, by: str | None = None, words: str | None = None, root: Path | None = None
) -> dict[str, Any]:
    """A person approves a campaign file: a ``campaign`` entry with its SHA-256."""
    actor = detect_actor()
    if actor["kind"] != "human":
        raise CampaignError(
            f"approving a campaign is a human gate; this writer's kind is {actor['kind']} "
            "(as Rain detects it). An agent drafts; the researcher runs "
            f"rain campaign approve {Path(file).as_posix()} in their own terminal."
        )
    guard_unattended("rain campaign approve")
    ledger = Ledger.find(root or Path(file).resolve().parent)
    file = Path(file).resolve()
    if file != campaign_file(ledger.root, file.stem).resolve():
        raise CampaignError(
            f"a campaign file lives in {ledger.root / 'campaigns'}, named <slug>.toml"
        )
    parsed = parse(file)
    entries = list(ledger.entries())
    if not any(e["id"] == parsed["idea"] and e["type"] == "idea" for e in entries):
        raise CampaignError(f"there is no idea entry with id {parsed['idea']}")
    sha = file_sha256(file)
    before = approvals(entries, parsed["slug"])
    if before and before[-1]["body"]["file"]["sha256"] == sha:
        raise CampaignError(f"this file is already approved: entry {before[-1]['id']}")
    if before and any(d["body"].get("kind") == CLOSE for d in _of(entries, before[-1]["id"])):
        raise CampaignError(
            f"campaign {parsed['slug']!r} is closed; draft a new one with a new slug"
        )
    name = by or actor.get("name")
    if not name:
        raise CampaignError("name the person who approves: --by <name> (floor rule 2)")
    body = {
        "slug": parsed["slug"],
        "title": parsed["title"],
        "file": {"path": project_path(file, ledger.root), "sha256": sha},
        "idea": parsed["idea"],
        "steps": parsed["steps"],
        "budget": parsed["budget"],
        "forks": parsed["forks"],
        "approved_by": name,
    }
    if words:
        body["words"] = words
    return ledger.add(
        "campaign",
        body,
        actor=actor,
        links={"idea": parsed["idea"]},
        supersedes=[before[-1]["id"]] if before else None,
    )


# --- Run --------------------------------------------------------------------------------------


def _execute(
    ledger: Ledger,
    camp: dict[str, Any],
    step: dict[str, Any],
    changes: dict[str, Any] | None = None,
    parent_spec: str | None = None,
) -> tuple[str, dict[str, Any] | None, str | None]:
    """Run one step (or a fork of it) through the kernel. Returns (status, run, error);
    status ``refused`` means the kernel refused before any run was written."""
    from rain.backends import BackendError
    from rain.data import DataError
    from rain.estimate import SpecError, run_spec
    from rain.power import PowerError, run_power

    slug = camp["body"]["slug"]
    name = step["id"]
    if changes:
        n = len(progress(list(ledger.entries()), camp)["forks"][step["id"]]) + 1
        name = f"{step['id']}-fork{n}"
    folder = ledger.root / "outputs" / "rain" / "campaigns" / slug
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.toml"
    path.write_text(step_toml(step, camp["body"]["idea"], changes), encoding="utf-8", newline="\n")
    marker: dict[str, Any] = {"slug": slug, "step": step["id"]}
    if changes:
        marker["fork"] = changes
    links = {"campaign": camp["id"]}
    try:
        if step["kind"] == "power":
            run = run_power(path, ledger.root, links=links, campaign=marker)
        else:
            result = run_spec(
                path, ledger.root, links=links, campaign=marker, parent_id=parent_spec
            )
            run = ledger.get(result.run_id)
    except BackendError as error:
        return "plumbing", None, str(error)
    except (SpecError, PowerError, DataError, LedgerError) as error:
        return "refused", None, str(error)
    return run["body"]["status"], run, run["body"].get("error")


CAUSE = {
    "killed": "design",
    "stopped": "spec",
    "failed": "plumbing",
    "plumbing": "plumbing",
    "refused": "spec",
    "budget": "spec",
}


def _stop(
    ledger: Ledger, camp: dict[str, Any], step: str, status: str, why: str, run: dict | None
) -> dict[str, Any]:
    cause = CAUSE[status]
    final = cause != "plumbing"
    details: dict[str, Any] = {
        "campaign": camp["body"]["slug"],
        "step": step,
        "cause": cause,
        "final": final,
        "reason": why,
    }
    if run is not None:
        details["run"] = run["id"]
    return ledger.add(
        "decision",
        {
            "kind": STOP,
            "what": f"Campaign {camp['body']['slug']} stopped at step {step}: {why}",
            "by": "kernel (rain campaign run)",
            "details": details,
        },
        actor=KERNEL,
        links={"campaign": camp["id"]},
    )


def _rules_why(run: dict[str, Any], status: str) -> str:
    """Which rules stopped a run, without their observed values (those are outcome fields)."""
    rules = run["body"].get("kill_rules", [])
    if status == "killed":
        met = [r["id"] for r in rules if r["met"]]
        return f"kill rule(s) {', '.join(met)} met (run {run['id']})"
    if status == "stopped":
        unread = [f"{r['id']} ({r['field']})" for r in rules if r["met"] is None]
        return f"kill rule(s) {', '.join(unread)} could not be read (run {run['id']})"
    return f"the run failed (run {run['id']}): {run['body'].get('error', 'no error recorded')}"


def run(slug: str, root: Path | None = None, *, unattended: bool = False, say: Say = print) -> str:
    """Run an approved campaign's steps in order, from where it stands. Returns the state:
    ``complete``, ``waiting`` (a data task), or ``stopped``.

    ``unattended`` needs ``unattended.enabled`` in rain.toml, and binds this process to the
    campaign (``RAIN_UNATTENDED``), so nothing it writes can add an idea or start another job.
    """
    ledger = Ledger.find(root)
    config = _level(ledger.root, "rain campaign run")
    guard_unattended("rain campaign run", slug)
    if not unattended:
        return _run(ledger, slug, unattended_slug() is not None, say)
    if not config["unattended"]["enabled"]:
        raise CampaignError(
            "--unattended needs unattended.enabled = true in rain.toml; it is false"
        )
    before = os.environ.get(UNATTENDED_VAR)
    os.environ[UNATTENDED_VAR] = slug
    try:
        return _run(ledger, slug, True, say)
    finally:
        if before is None:
            os.environ.pop(UNATTENDED_VAR, None)
        else:
            os.environ[UNATTENDED_VAR] = before


def _run(ledger: Ledger, slug: str, unattended: bool, say: Say) -> str:
    camp = current(ledger, slug, unattended=unattended)
    state = progress(list(ledger.entries()), camp)
    if state["closed"]:
        raise CampaignError(f"campaign {slug} is closed ({state['closed']['id']})")
    if state["final_stop"]:
        raise CampaignError(
            f"campaign {slug} stopped for good: {state['final_stop']['body']['what']}. "
            f"Close it: rain campaign close {slug} --next-time ..."
        )
    budget = camp["body"]["budget"]
    for step in camp["body"]["steps"]:
        status = step_status(state, step)
        if status in ("ok", "done"):
            say(f"{step['id']} ({step['kind']}): {status}, already")
            continue
        if step["kind"] == "data":
            say(
                f"{step['id']} (data task): waiting. The task: {step['task']}\n"
                f'When it is done: rain campaign step-done {slug} {step["id"]} --note "..."'
            )
            return "waiting"
        problem = _budget_problem(state, budget, step["kind"])
        if problem:
            entry = _stop(ledger, camp, step["id"], "budget", problem, None)
            say(f"{step['id']}: stopped before it ran: {problem} (decision {entry['id']})")
            return "stopped"
        status, run_entry, error = _execute(ledger, camp, step)
        if status == "ok":
            say(f"{step['id']} ({step['kind']}): ok, run {run_entry['id']}")
            state = progress(list(ledger.entries()), camp)
            continue
        why = _rules_why(run_entry, status) if run_entry else f"{status}: {error}"
        entry = _stop(ledger, camp, step["id"], status, why, run_entry)
        say(f"{step['id']} ({step['kind']}): {status}. {why}. Decision {entry['id']}.")
        return "stopped"
    say(f"Every step of {slug} is done. Close it: rain campaign close {slug} --next-time ...")
    return "complete"


def fork(
    slug: str, step_id: str, changes: dict[str, Any], root: Path | None = None
) -> dict[str, Any]:
    """Run a variant of a step that has run, inside the approved fork envelope."""
    ledger = Ledger.find(root)
    _level(ledger.root, "rain campaign fork")
    guard_unattended("rain campaign fork", slug)
    camp = current(ledger, slug, unattended=unattended_slug() is not None)
    state = progress(list(ledger.entries()), camp)
    if state["closed"]:
        raise CampaignError(f"campaign {slug} is closed")
    step = next((s for s in camp["body"]["steps"] if s["id"] == step_id), None)
    if step is None or step["kind"] == "data":
        raise CampaignError(f"{slug} has no power or estimate step {step_id!r} to fork")
    if not state["plan"][step_id]:
        raise CampaignError(f"step {step_id} has not run yet; a fork varies a step that has run")
    envelope = camp["body"]["forks"]
    if not changes:
        raise CampaignError("a fork changes at least one field: --set field=value")
    for field, value in changes.items():
        if field not in envelope:
            raise CampaignError(
                f"refused: {field!r} is outside the fork envelope; it allows {sorted(envelope)}"
            )
        if value not in envelope[field]:
            raise CampaignError(
                f"refused: {field} = {value!r} is outside the fork envelope; allowed: "
                f"{envelope[field]}"
            )
    if all(step["spec"].get(f) == v for f, v in changes.items()):
        raise CampaignError("this fork changes nothing: the step already has these values")
    for old in state["forks"][step_id]:
        if old["body"]["campaign"]["fork"] == changes:
            raise CampaignError(f"this fork already ran: run {old['id']}")
    budget = camp["body"]["budget"]
    if len(state["forks"][step_id]) >= budget["max_forks_per_step"]:
        raise CampaignError(
            f"refused: step {step_id} has used its {budget['max_forks_per_step']} fork(s)"
        )
    problem = _budget_problem(state, budget, step["kind"])
    if problem:
        raise CampaignError(f"refused: {problem}")
    parent = state["plan"][step_id][-1]["links"].get("spec")
    status, run_entry, error = _execute(ledger, camp, step, changes, parent)
    if run_entry is None:
        raise CampaignError(f"the fork was not run ({status}): {error}")
    return run_entry


def step_done(slug: str, step_id: str, note: str, root: Path | None = None) -> dict[str, Any]:
    """Record that a data task was done outside the kernel, so the run can go on."""
    ledger = Ledger.find(root)
    guard_unattended("rain campaign step-done", slug)
    camp = current(ledger, slug, unattended=unattended_slug() is not None)
    state = progress(list(ledger.entries()), camp)
    if state["closed"]:
        raise CampaignError(f"campaign {slug} is closed")
    step = next((s for s in camp["body"]["steps"] if s["id"] == step_id), None)
    if step is None or step["kind"] != "data":
        raise CampaignError(f"{slug} has no data step {step_id!r}")
    if step_id in state["done"]:
        raise CampaignError(f"step {step_id} is already done ({state['done'][step_id]['id']})")
    if not note.strip():
        raise CampaignError("--note is empty: say what was done and where it is")
    actor = detect_actor()
    return ledger.add(
        "decision",
        {
            "kind": DONE,
            "what": f"Data task {step_id} of campaign {slug} is done",
            "by": actor.get("name") or actor["kind"],
            "words": note.strip(),
            "details": {"campaign": slug, "step": step_id},
        },
        actor=actor,
        links={"campaign": camp["id"]},
    )


def exploration_branch(root: Path) -> str:
    """The branch ``--commit`` will commit to; refuses unless level 2 and ``explore/...``."""
    config = load_config(root)
    if config["autonomy"]["level"] < 2:
        raise CampaignError("--commit needs autonomy.level = 2 in rain.toml")
    branch = subprocess.run(
        ["git", "branch", "--show-current"], cwd=root, capture_output=True, text=True
    ).stdout.strip()
    if not branch.startswith("explore/"):
        raise CampaignError(
            f"--commit works only on an exploration branch (explore/...); this is {branch!r}. "
            "Switch first: git switch -c explore/<slug>"
        )
    return branch


def commit(root: Path, paths: list[Path], message: str) -> str:
    """Autonomy level 2: commit new ledger entries and outputs to an exploration branch.

    Only on a branch named ``explore/...``: Rain never commits to any other branch.
    """
    branch = exploration_branch(root)
    rel = [project_path(p, root) for p in paths]
    subprocess.run(["git", "add", "--", *rel], cwd=root, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", message, "--", *rel],
        cwd=root,
        check=True,
        capture_output=True,
    )
    return branch
