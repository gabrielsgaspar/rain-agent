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
    body = json.loads(text)
    entry = _ledger(args).add(
        args.type,
        body,
        links=_parse_links(args.link),
        parent_id=args.parent,
        supersedes=args.supersedes or None,
    )
    print(entry["id"])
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
        root=args.root,
    )
    units = entry["body"]["details"]["units"]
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
    p.add_argument("--share", required=True, help="exploration share, between 0 and 1")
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
