"""`rain init`: set up a research project without breaking what is already there.

It copies the template, writes ``rain.toml``, keeps the query index out of Git, and records
the set-up as the ledger's first entry. Existing files are never overwritten: they are
listed as skipped. The setup-interview skill asks the questions and then calls this.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from rain.config import parse
from rain.ledger.store import Ledger

MODES = ("split", "register_first", "look_logging")


@dataclass
class InitReport:
    root: Path
    created: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    entry_id: str | None = None


def _template_files() -> list[tuple[str, str]]:
    base = resources.files("rain.project").joinpath("template")
    found: list[tuple[str, str]] = []

    def walk(node, prefix: str) -> None:
        for child in node.iterdir():
            rel = f"{prefix}{child.name}"
            if child.is_dir():
                walk(child, rel + "/")
            else:
                found.append((rel, child.read_text("utf-8")))

    walk(base, "")
    return sorted(found)


def init(target: Path, name: str, credibility_mode: str) -> InitReport:
    if credibility_mode not in MODES:
        raise ValueError(f"credibility mode must be one of {MODES}, not {credibility_mode!r}")
    target = target.resolve()
    target.mkdir(parents=True, exist_ok=True)
    report = InitReport(root=target)

    files = list(_template_files())
    files.append((".rain/.gitignore", "*\n"))
    for rel, text in files:
        out_rel = rel[: -len(".tmpl")] if rel.endswith(".tmpl") else rel
        text = text.replace("{name}", name).replace("{mode}", credibility_mode)
        if out_rel == "rain.toml":
            parse(text)  # never write a config that would not load
        path = target / out_rel
        if path.exists():
            report.skipped.append(out_rel)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        report.created.append(out_rel)

    ledger = Ledger(target)
    already = any(
        e["type"] == "decision" and e["body"].get("kind") == "init" for e in ledger.entries()
    )
    if not already:
        entry = ledger.add(
            "decision",
            {
                "kind": "init",
                "what": f"Project '{name}' set up with Rain in {credibility_mode} mode.",
                "by": "rain init",
                "details": {
                    "credibility_mode": credibility_mode,
                    "created": report.created,
                    "skipped": report.skipped,
                },
            },
        )
        report.entry_id = entry["id"]
    return report
