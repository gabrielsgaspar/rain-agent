"""The `rain` command."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from rain import __version__
from rain.config import FLOOR, ConfigError
from rain.config import load as load_config
from rain.ledger.store import Ledger, LedgerError


def _ledger(args: argparse.Namespace) -> Ledger:
    return Ledger.find(Path(args.root) if args.root else None)


def cmd_init(args: argparse.Namespace) -> int:
    from rain.project import init

    report = init(Path(args.path), args.name or Path(args.path).resolve().name, args.mode)
    print(f"Rain project at {report.root} ({args.mode} mode).")
    for rel in report.created:
        print(f"  created  {rel}")
    for rel in report.skipped:
        print(f"  kept     {rel} (already there; not changed)")
    if report.entry_id:
        print(f"First ledger entry: {report.entry_id}")
    print("Next: fill in RESEARCH.md, then commit the new files.")
    return 0


def _parse_links(pairs: list[str]) -> dict[str, Any]:
    links: dict[str, Any] = {}
    for pair in pairs:
        name, _, target = pair.partition("=")
        if not name or not target:
            raise SystemExit(f"--link must look like name=ID, not {pair!r}")
        links.setdefault(name, []).append(target)
    return {k: v[0] if len(v) == 1 else v for k, v in links.items()}


def cmd_log(args: argparse.Namespace) -> int:
    text = sys.stdin.read() if args.body == "-" else Path(args.body).read_text(encoding="utf-8")
    from rain.api import log

    print(
        log(
            args.type,
            json.loads(text),
            links=_parse_links(args.link),
            parent_id=args.parent,
            supersedes=args.supersedes or None,
            root=args.root,
        )
    )
    return 0


def _summary(entry: dict[str, Any]) -> str:
    body = entry["body"]
    if entry["type"] == "run":
        return f"{body.get('status')}{'' if body.get('kernel_mediated') else ' (self-reported)'}"
    if entry["type"] == "spec":
        return f"{body.get('estimator')}: {body.get('outcome')} ~ {body.get('treatment', '')}"
    if entry["type"] == "read":
        return f"{body.get('dataset')} [{body.get('row_scope')}] for {body.get('purpose')}"
    for key in ("what", "question", "reason", "dataset", "skill"):
        if body.get(key):
            return str(body[key])[:80]
    return ""


def cmd_list(args: argparse.Namespace) -> int:
    entries = list(_ledger(args).entries(args.type))
    if args.limit:
        entries = entries[-args.limit :]
    if args.json:
        print(json.dumps(entries, indent=2, ensure_ascii=False))
        return 0
    if not entries:
        print("No entries.")
        return 0
    print(f"{'id':26}  {'date (UTC)':19}  {'type':14}  {'actor':6}  summary")
    for e in entries:
        # An imported entry shows its record's own date, marked with *; others their creation.
        date = (
            f"{e['origin']['date'][:18]}*" if e.get("origin", {}).get("date") else e["created_at"]
        )
        print(
            f"{e['id']:26}  {date[:19]:19}  {e['type']:14}  {e['actor']['kind']:6}  {_summary(e)}"
        )
    if any(e.get("origin", {}).get("date") for e in entries):
        print("* imported: the date of the original record (`rain show <id>` gives its source)")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    print(json.dumps(_ledger(args).get(args.id), indent=2, ensure_ascii=False))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    from rain.ledger.verify import verify

    ledger = _ledger(args)
    problems = verify(ledger)
    if problems:
        print(f"The ledger has {len(problems)} problem(s):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"The ledger is intact: {len(ledger.files())} entries checked.")
    return 0


def cmd_index(args: argparse.Namespace) -> int:
    from rain.ledger.index import build_index

    print(f"Index written to {build_index(_ledger(args))}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    ledger = _ledger(args)
    config = load_config(ledger.root)
    counts = Counter(e["type"] for e in ledger.entries())
    print(
        f"{config['project']['name']}: {config['project']['credibility_mode']} mode, "
        f"{sum(counts.values())} ledger entries."
    )
    if counts:
        print("  " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    if not args.brief:
        print("The floor (cannot be changed by configuration):")
        for _, _, rule in FLOOR:
            print(f"  - {rule}")
    return 0


def _parse_roles(pairs: list[str]) -> dict[str, list[str]]:
    roles: dict[str, list[str]] = {}
    for pair in pairs:
        role, _, columns = pair.partition("=")
        if not role or not columns:
            raise SystemExit(f"--roles takes role=col1,col2, not {pair!r}")
        roles.setdefault(role, []).extend(c for c in columns.split(",") if c)
    return roles


def cmd_data_add(args: argparse.Namespace) -> int:
    from rain.data import add_dataset

    entry = add_dataset(
        args.id,
        args.path,
        use_restriction=args.use_restriction,
        roles=_parse_roles(args.roles),
        predetermined=[c for c in (args.predetermined or "").split(",") if c],
        root=args.root,
    )
    note = f" (supersedes {entry['supersedes'][0]})" if entry["supersedes"] else ""
    print(f"Registered {args.id}: entry {entry['id']}{note}")
    return 0


def cmd_data_list(args: argparse.Namespace) -> int:
    from rain.data import effective_restriction, registry

    entries = list(_ledger(args).entries("data_source"))
    current = {e["id"] for e in registry(entries).values()}
    if not entries:
        print("No datasets registered. Add one: rain data add <id> --path <csv> ...")
        return 0
    for e in reversed(entries):
        b = e["body"]
        if e["id"] not in current:
            print(f"  superseded  {b['dataset']}  entry {e['id']}  sha256 {b.get('sha256', '?')}")
            continue
        restriction = effective_restriction(e)
        if restriction != b["use_restriction"]:
            restriction += f" ({b['use_restriction']}: counts as restricted)"
        print(f"{b['dataset']}  {b.get('path', '(no path)')}  {restriction}  entry {e['id']}")
        print(f"  sha256 {b.get('sha256', '?')}")
        for role, cols in b.get("column_roles", {}).items():
            print(f"  {role:10} {', '.join(cols)}")
        if b.get("predetermined"):
            print(f"  predetermined: {', '.join(b['predetermined'])}")
    return 0


def cmd_split(args: argparse.Namespace) -> int:
    from rain.data import draw_split

    share = args.share if args.share == "auto" else float(args.share)
    entry = draw_split(
        args.dataset,
        unit=args.unit,
        strata=args.strata,
        share=share,
        seed=args.seed,
        idea=args.idea,
        root=args.root,
    )
    details = entry["body"]["details"]
    units = details["units"]
    if "share_from" in details:
        print(
            f"Share {details['share']:g}: the largest that keeps the confirmation part's MDE at "
            f"or below margin x SESOI (power run {details['share_from']['power_run']})."
        )
    print(
        f"Split {args.dataset}: {units['exploration']} units to exploration, "
        f"{units['confirmation']} sealed for confirmation. Decision {entry['id']}."
    )
    return 0


def cmd_view(args: argparse.Namespace) -> int:
    from rain.data import view

    print(
        view(
            args.dataset, args.columns, args.purpose, links=_parse_links(args.link), root=args.root
        )
    )
    return 0


def cmd_count(args: argparse.Namespace) -> int:
    from rain.credibility import count

    found = count(list(_ledger(args).entries()), args.dataset, args.outcome)
    print(f"Dataset {args.dataset}, outcome {args.outcome}:")
    if not found["table"]:
        print("  no specifications yet")
    else:
        print(f"  {'row scope':12}  {'label':12}  {'specs':>5}  {'runs':>5}")
        for (scope, label), (specs, runs) in sorted(found["table"].items()):
            print(f"  {scope:12}  {label:12}  {specs:>5}  {runs:>5}")
    looks = ", ".join(f"{k} {v}" for k, v in sorted(found["looks"].items())) or "none"
    print(f"Looks at {args.outcome} (reads that served it), by row scope: {looks}")
    return 0


def cmd_estimate(args: argparse.Namespace) -> int:
    from rain.estimate import run_spec

    result = run_spec(Path(args.spec), Path(args.root) if args.root else None)
    print(f"spec {result.spec_id}  read {result.read_id}  run {result.run_id}")
    print(f"status: {result.status}")
    print(f"This is specification {result.number[0]} of {result.number[1]} run on these rows.")
    if result.error:
        print(f"error: {result.error}")
    if result.results:
        print(f"{'term':24} {'estimate':>12} {'se':>10} {'95% CI':>25}")
        estimates = dict(result.results["estimates"])
        checks = estimates.pop("robustness", {})  # rd: other bandwidths and placebo cutoffs
        for term, est in [*estimates.items(), *((f"  {k}", v) for k, v in checks.items())]:
            ci = f"[{est.get('ci_low'):.4g}, {est.get('ci_high'):.4g}]"
            print(f"{term:24} {est['estimate']:>12.4g} {est['se']:>10.4g} {ci:>25}")
        diagnostics = result.results.get("diagnostics", {})
        if "density" in diagnostics:
            near = diagnostics["near_cutoff"]
            flagged = ", ".join(diagnostics["balance_flagged"]) or "none"
            print(
                f"density test p = {diagnostics['density']['p_value']:.3g}; balance flagged: "
                f"{flagged}; near the cutoff ({near['source']} bandwidth): "
                f"{near['n_left']} left, {near['n_right']} right; "
                f"donut dropped {diagnostics['donut']['dropped']}"
            )
        rows = result.results["rows"]
        print(f"rows in {rows['in']}, used {rows['out']}")
    for rule in result.kill_rules:
        state = {True: "MET", False: "not met", None: "COULD NOT BE READ"}[rule["met"]]
        print(
            f"kill rule {rule['id']} ({rule['field']} {rule['op']} {rule['value']}): "
            f"observed {rule['observed']}, {state}"
        )
    return 0 if result.status == "ok" else 2


def cmd_power(args: argparse.Namespace) -> int:
    from rain.power import run_power

    run = run_power(Path(args.spec), Path(args.root) if args.root else None)
    p = run["body"]["power"]
    print(f"power check {run['id']}: {p['method']} on {p['dataset']} ({p['row_scope']} rows)")
    print(
        f"MDE {p['mde']:.4g} (SE {p['se']:.4g} x {p['z']:.4f}: alpha {p['alpha']:g} two-sided, "
        f"power {p['target']:g})"
    )
    if "mde_exploration" in p:
        print(
            f"  judged on the confirmation part ({1 - p['split_share']:g} of units); "
            f"on the exploration rows the MDE is {p['mde_exploration']:.4g}"
        )
    sesoi = p["sesoi"]
    unit = f" {sesoi['unit']}" if sesoi.get("unit") else ""
    print(f"SESOI {sesoi['value']:g}{unit} (source: {sesoi['source']})")
    print(f"margin {p['margin']:g}, so the bar is {p['bar']:.4g}")
    print(
        "PASS: the MDE is at or below the bar" if p["passed"] else "FAIL: the MDE is above the bar"
    )
    print("inputs used:")
    for key, value in p["inputs"].items():
        print(f"  {key}: {value:.4g}" if isinstance(value, float) else f"  {key}: {value}")
    if "draws" in p:
        print(
            f"  simulation: {p['draws']} draws of the {p['estimator']} estimator, "
            f"seed {p['seed']}; SE median {p['se']:.4g}, "
            f"range {p['se_draws']['min']:.4g} to {p['se_draws']['max']:.4g}"
        )
    return 0 if p["passed"] else 2


def _kill_rules(path: str) -> list[dict[str, Any]]:
    import tomllib

    rules = tomllib.loads(Path(path).read_text(encoding="utf-8")).get("kill_rules")
    if not isinstance(rules, list) or not rules:
        raise SystemExit(f"{path} needs at least one [[kill_rules]] table")
    return [{"reads_outcome": True, **rule} for rule in rules]


def cmd_idea_add(args: argparse.Namespace) -> int:
    from rain.api import log

    ledger = _ledger(args)
    body: dict[str, Any] = {
        "question": args.question,
        "design_family": args.design,
        "credibility_mode": load_config(ledger.root)["project"]["credibility_mode"],
        "sesoi": {"value": args.sesoi, "source": args.sesoi_source}
        | ({"unit": args.sesoi_unit} if args.sesoi_unit else {}),
        "kill_rules": _kill_rules(args.kill_rules),
        "datasets": args.dataset,
    }
    for key in ("outcome", "claim", "prediction"):
        if getattr(args, key):
            body[key] = getattr(args, key)
    entry = ledger.get(log("idea", body, root=args.root))
    print(f"Idea {entry['id']} (proposed).")
    if entry["body"]["post_hoc"]:
        print("The kernel labelled it post hoc: its outcome was already read on these rows.")
    print(f'Next: a power check, rain power <spec.toml> with idea = "{entry["id"]}" in [spec].')
    return 0


def _ideas(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in entries if e["type"] == "idea"]


def cmd_idea_list(args: argparse.Namespace) -> int:
    from rain.power import current_status

    entries = list(_ledger(args).entries())
    ideas = _ideas(entries)
    if not ideas:
        print("No ideas. Add one: rain idea add --question ...")
        return 0
    print(f"{'id':26}  {'status':10}  {'design':12}  {'SESOI':>8}  question")
    for e in ideas:
        b = e["body"]
        sesoi = b.get("sesoi", {}).get("value", "")
        flag = " (post hoc)" if b.get("post_hoc") else ""
        print(
            f"{e['id']:26}  {current_status(entries, e['id']):10}  "
            f"{b.get('design_family', ''):12}  {sesoi!s:>8}  {b['question'][:60]}{flag}"
        )
    return 0


def cmd_idea_show(args: argparse.Namespace) -> int:
    from rain.credibility import linked
    from rain.power import OVERRIDE, current_status

    ledger = _ledger(args)
    entries = list(ledger.entries())
    idea = ledger.get(args.id)
    if idea["type"] != "idea":
        raise SystemExit(f"{args.id} is a {idea['type']} entry, not an idea")
    b = idea["body"]
    print(f"Idea {idea['id']}: {current_status(entries, idea['id'])}")
    print(json.dumps(b, indent=2, ensure_ascii=False))
    related = [e for e in entries if args.id in linked(e["links"], "idea")]
    print("Status history:")
    for e in entries:
        if e["type"] == "status_change" and e["body"]["target"] == args.id:
            c = e["body"]
            print(f"  {e['created_at'][:19]}  {c.get('from', '?')} -> {c['to']}: {c['reason']}")
    print("Power checks:")
    for e in related:
        if e["type"] == "run" and e["body"].get("kind") == "power":
            p = e["body"]["power"]
            verdict = "PASS" if p["passed"] else "FAIL"
            print(
                f"  {e['id']}  {p['method']:18}  basis {p['basis']:12}  "
                f"MDE {p['mde']:.4g}  bar {p['bar']:.4g}  {verdict}"
            )
        if e["type"] == "decision" and e["body"].get("kind") == OVERRIDE:
            print(
                f"  {e['id']}  override by {e['body']['by']} ({e['actor']['kind']}): "
                f"{e['body']['what']}"
            )
    return 0


def cmd_idea_status(args: argparse.Namespace) -> int:
    from rain.api import log
    from rain.ledger.envelope import detect_actor
    from rain.power import current_status

    ledger = _ledger(args)
    entries = list(ledger.entries())
    if not any(e["id"] == args.id and e["type"] == "idea" for e in entries):
        raise SystemExit(f"there is no idea entry with id {args.id}")
    actor = detect_actor()
    body = {
        "target": args.id,
        "from": current_status(entries, args.id),
        "to": args.status,
        "reason": args.reason,
        "triggered_by": actor.get("name") or actor["kind"],
    }
    entry_id = log("status_change", body, links={"idea": args.id}, root=args.root)
    print(f"Idea {args.id}: {body['from']} -> {args.status} (entry {entry_id}).")
    return 0


def cmd_example(args: argparse.Namespace) -> int:
    from rain.data import add_dataset, registry
    from rain.synthetic import EXAMPLE_DATASET, write_example

    written = write_example(Path(args.path), seed=args.seed)
    for path in written:
        print(f"  wrote {path}")
    if not written:
        print("Nothing written: data/raw/panel.csv and spec.toml already exist.")
    ledger = Ledger.find(Path(args.path))
    if EXAMPLE_DATASET["id"] not in registry(list(ledger.entries("data_source"))):
        entry = add_dataset(
            EXAMPLE_DATASET["id"],
            Path(args.path).resolve() / EXAMPLE_DATASET["path"],
            use_restriction="public",
            roles=EXAMPLE_DATASET["roles"],
            root=ledger.root,
        )
        print(f"  registered dataset {EXAMPLE_DATASET['id']} (entry {entry['id']})")
    print("True effect of d on y: 2.0. Next: rain estimate spec.toml")
    return 0


def cmd_hook(args: argparse.Namespace) -> int:
    """Commands for hooks.json. Same on every system; see ``rain.hooks``."""
    if args.hook == "protect-ledger":
        from rain.hooks import run_protect_ledger

        # UTF-8, and drop a BOM: Windows PowerShell 5.1 puts one in front of piped text, which
        # would make the payload unreadable and let the edit through.
        sys.stdin.reconfigure(encoding="utf-8-sig")
        return run_protect_ledger(sys.stdin, sys.stderr)
    # session-start: a short status line, and silence outside a Rain project
    try:
        args.brief = True
        cmd_status(args)
    except (LedgerError, ConfigError):
        pass
    return 0


def _set(pairs: list[str]) -> dict[str, Any]:
    """--set field=value: the value as a TOML literal (0.2, true, ["x1"]), else as text."""
    import tomllib

    out: dict[str, Any] = {}
    for pair in pairs:
        field, _, value = pair.partition("=")
        if not field or not value:
            raise SystemExit(f"--set takes field=value, not {pair!r}")
        try:
            out[field] = tomllib.loads(f"v = {value}")["v"]
        except tomllib.TOMLDecodeError:
            out[field] = value
    return out


def _root(args: argparse.Namespace) -> Path | None:
    return Path(args.root) if args.root else None


def cmd_campaign_draft(args: argparse.Namespace) -> int:
    from rain.campaigns import draft

    path = draft(args.idea, args.slug, _root(args))
    print(f"Drafted {path}. Edit it, then a person approves it: rain campaign approve {path}")
    return 0


def cmd_campaign_approve(args: argparse.Namespace) -> int:
    from rain.campaigns import approve

    entry = approve(Path(args.file), args.by, args.words, _root(args))
    b = entry["body"]
    print(
        f"Approved campaign {b['slug']}: entry {entry['id']}, SHA-256 {b['file']['sha256'][:12]}, "
        f"{len(b['steps'])} step(s), by {b['approved_by']}."
    )
    print(f"Next: rain campaign run {b['slug']}")
    return 0


def cmd_campaign_run(args: argparse.Namespace) -> int:
    from rain.campaigns import commit, exploration_branch, run
    from rain.ledger.store import Ledger

    ledger = Ledger.find(_root(args))
    if args.commit:
        exploration_branch(ledger.root)  # refuse before anything runs
    before = set(ledger.files())
    state = run(args.slug, ledger.root, unattended=args.unattended)
    if args.commit:
        new = sorted(set(ledger.files()) - before)
        outputs = ledger.root / "outputs" / "rain"
        if new:
            branch = commit(ledger.root, [*new, outputs], f"rain campaign run {args.slug}: {state}")
            print(f"Committed {len(new)} ledger entries and the outputs to {branch}.")
    return {"complete": 0, "waiting": 3}.get(state, 2)


def cmd_campaign_fork(args: argparse.Namespace) -> int:
    from rain.campaigns import fork

    run = fork(args.slug, args.step, _set(args.set), _root(args))
    print(f"Fork of {args.step}: {run['body']['status']}, run {run['id']}.")
    return 0 if run["body"]["status"] == "ok" else 2


def cmd_campaign_step_done(args: argparse.Namespace) -> int:
    from rain.campaigns import step_done

    entry = step_done(args.slug, args.step, args.note, _root(args))
    print(f"Step {args.step} done (decision {entry['id']}). Next: rain campaign run {args.slug}")
    return 0


def cmd_campaign_close(args: argparse.Namespace) -> int:
    from rain.campaigns.closeout import close

    path, entry = close(args.slug, args.next_time, args.decision, args.meaning, _root(args))
    print(f"Report: {path}. Close decision {entry['id']} ({entry['body']['details']['outcome']}).")
    print(f"Next: the referee reviews the report, then rain ideas digest {args.slug}")
    return 0


def cmd_ideas_digest(args: argparse.Namespace) -> int:
    from rain.ideas import digest

    print(digest(args.slug, _root(args)))
    return 0


def cmd_ideas_propose(args: argparse.Namespace) -> int:
    from rain.ideas import propose

    for e in propose(args.from_, Path(args.file), _root(args)):
        print(f"Idea {e['id']} (proposed, post hoc): {e['body']['question']}")
    print("Each needs a power check before it may explore: rain power <spec.toml>")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rain",
        description="Rain: agents do the work; the ledger proves it was done honestly.",
    )
    parser.add_argument("--version", action="version", version=f"rain {__version__}")
    parser.add_argument("--root", help="project folder (default: search upwards for rain.toml)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="set up a research project (never overwrites files)")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("--name", help="project name (default: the folder name)")
    p.add_argument(
        "--mode",
        required=True,
        choices=["split", "register_first", "look_logging"],
        help="credibility mode (decision B2)",
    )
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("log", help="write one ledger entry from a JSON body")
    p.add_argument("type", help="entry type, e.g. run, read, decision, idea")
    p.add_argument("--body", required=True, help="JSON file with the entry body, or - for stdin")
    p.add_argument("--link", action="append", default=[], help="name=ID, repeatable")
    p.add_argument("--parent", help="id of the entry this one varies")
    p.add_argument("--supersedes", action="append", help="id this entry corrects, repeatable")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("list", help="list ledger entries, oldest first")
    p.add_argument("--type")
    p.add_argument("--limit", type=int)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="print one entry")
    p.add_argument("id")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("verify", help="check that the ledger is intact")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("index", help="rebuild the SQLite query index in .rain/")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("status", help="project summary and the floor")
    p.add_argument("--brief", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("estimate", help="run one specification file and record it")
    p.add_argument("spec", help="specification file (TOML)")
    p.set_defaults(func=cmd_estimate)
    p = sub.add_parser("data", help="the dataset registry")
    data_sub = p.add_subparsers(dest="data_command", required=True)
    q = data_sub.add_parser("add", help="register a CSV with its hash and column roles")
    q.add_argument("id")
    q.add_argument("--path", required=True)
    q.add_argument(
        "--use-restriction",
        required=True,
        choices=["public", "licensed", "restricted", "unclassified"],
        help="unclassified counts as restricted (floor rule 6)",
    )
    q.add_argument(
        "--roles",
        nargs="+",
        required=True,
        help="role=col1,col2 ... (outcome, treatment, covariate, id, other)",
    )
    q.add_argument("--predetermined", help="col1,col2: columns fixed before treatment")
    q.set_defaults(func=cmd_data_add)
    q = data_sub.add_parser("list", help="the current registry, newest first")
    q.set_defaults(func=cmd_data_list)

    p = sub.add_parser("split", help="split a dataset's units once (split mode)")
    p.add_argument("--dataset", required=True)
    p.add_argument("--unit", required=True)
    p.add_argument("--strata", nargs="*", default=[])
    p.add_argument(
        "--share",
        required=True,
        help="exploration share, between 0 and 1, or auto (from --idea's power check)",
    )
    p.add_argument("--idea", help="with --share auto: the idea whose power check sets the share")
    p.add_argument("--seed", type=int, required=True)
    p.set_defaults(func=cmd_split)

    p = sub.add_parser("view", help="write a data view and print its path (records the read)")
    p.add_argument("dataset")
    p.add_argument("--columns", nargs="+", required=True)
    p.add_argument(
        "--purpose", required=True, choices=["estimate", "count", "power", "balance", "export"]
    )
    p.add_argument("--link", action="append", default=[], help="name=ID, e.g. idea=<id>")
    p.set_defaults(func=cmd_view)

    p = sub.add_parser("count", help="specifications and looks on one outcome")
    p.add_argument("--dataset", required=True)
    p.add_argument("--outcome", required=True)
    p.set_defaults(func=cmd_count)

    p = sub.add_parser("power", help="run and record the power check of a spec file")
    p.add_argument("spec", help="specification file (TOML) with a [power] table")
    p.set_defaults(func=cmd_power)

    p = sub.add_parser("idea", help="research ideas and their status")
    idea_sub = p.add_subparsers(dest="idea_command", required=True)
    q = idea_sub.add_parser("add", help="record a new idea (status proposed)")
    q.add_argument("--question", required=True)
    q.add_argument(
        "--design", required=True, choices=["rct", "fe", "did", "event_study", "rd", "iv", "other"]
    )
    q.add_argument("--sesoi", type=float, required=True, help="smallest effect size of interest")
    q.add_argument("--sesoi-source", required=True, help="where the SESOI comes from")
    q.add_argument("--sesoi-unit")
    q.add_argument(
        "--kill-rules", required=True, help="TOML file with [[kill_rules]] tables, as in a spec"
    )
    q.add_argument("--dataset", action="append", default=[], help="registered dataset id")
    q.add_argument("--outcome", help="the outcome column the idea is about")
    q.add_argument("--claim")
    q.add_argument("--prediction", help="the predicted sign and size")
    q.set_defaults(func=cmd_idea_add)
    q = idea_sub.add_parser("list", help="every idea with its current status")
    q.set_defaults(func=cmd_idea_list)
    q = idea_sub.add_parser("show", help="one idea, its status history and power checks")
    q.add_argument("id")
    q.set_defaults(func=cmd_idea_show)
    q = idea_sub.add_parser("status", help="move an idea to a new status")
    q.add_argument("id")
    q.add_argument(
        "status",
        choices=[
            "proposed",
            "exploring",
            "promising",
            "parked",
            "dead",
            "registered",
            "confirmed",
            "rejected",
        ],
    )
    q.add_argument("--reason", required=True)
    q.set_defaults(func=cmd_idea_status)

    p = sub.add_parser("campaign", help="campaigns: an approved plan of steps for one idea")
    camp_sub = p.add_subparsers(dest="campaign_command", required=True)
    q = camp_sub.add_parser("draft", help="write campaigns/<slug>.toml from the template")
    q.add_argument("idea", help="the idea's ledger id")
    q.add_argument("--slug", help="file name (default: from the idea's question)")
    q.set_defaults(func=cmd_campaign_draft)
    q = camp_sub.add_parser("approve", help="a person approves a campaign file (human gate)")
    q.add_argument("file")
    q.add_argument("--by", help="who approves (default: RAIN_ACTOR_NAME)")
    q.add_argument("--words", help="the approver's own words, if any")
    q.set_defaults(func=cmd_campaign_approve)
    q = camp_sub.add_parser("run", help="run an approved campaign's steps in order")
    q.add_argument("slug")
    q.add_argument(
        "--unattended", action="store_true", help="needs unattended.enabled in rain.toml"
    )
    q.add_argument(
        "--commit", action="store_true", help="autonomy level 2: commit to an explore/ branch"
    )
    q.set_defaults(func=cmd_campaign_run)
    q = camp_sub.add_parser("fork", help="run a variant of a step inside the fork envelope")
    q.add_argument("slug")
    q.add_argument("step")
    q.add_argument("--set", action="append", default=[], help="field=value, repeatable")
    q.set_defaults(func=cmd_campaign_fork)
    q = camp_sub.add_parser("step-done", help="mark a data task done so the run can go on")
    q.add_argument("slug")
    q.add_argument("step")
    q.add_argument("--note", required=True, help="what was done and where it is")
    q.set_defaults(func=cmd_campaign_step_done)
    q = camp_sub.add_parser("close", help="write the close-out report and record the close")
    q.add_argument("slug")
    q.add_argument(
        "--next-time", action="append", default=[], help="what the next campaign must try or avoid"
    )
    q.add_argument("--decision", action="append", default=[], help="a decision for the researcher")
    q.add_argument("--meaning", help="what the results mean, in words")
    q.set_defaults(func=cmd_campaign_close)

    p = sub.add_parser("ideas", help="ideas mode: propose follow-up ideas from a campaign")
    ideas_sub = p.add_subparsers(dest="ideas_command", required=True)
    q = ideas_sub.add_parser("digest", help="what a closed campaign found, for proposals")
    q.add_argument("slug")
    q.set_defaults(func=cmd_ideas_digest)
    q = ideas_sub.add_parser("propose", help="record up to 5 proposals as post-hoc ideas")
    q.add_argument("--from", dest="from_", required=True, help="the closed campaign's slug")
    q.add_argument("--file", required=True, help="TOML file with [[proposals]] tables")
    q.set_defaults(func=cmd_ideas_propose)

    p = sub.add_parser("hook", help="commands that Claude Code hooks call (plugin/hooks)")
    p.add_argument("hook", choices=["protect-ledger", "session-start"])
    p.set_defaults(func=cmd_hook)
    p = sub.add_parser("example", help="write the quickstart's synthetic panel and spec")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("--seed", type=int, default=1)
    p.set_defaults(func=cmd_example)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (LedgerError, ConfigError, ValueError, FileNotFoundError) as error:
        print(f"rain: {error}", file=sys.stderr)
        return 1
    except Exception as error:  # the real cause, in one line
        print(f"rain: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
