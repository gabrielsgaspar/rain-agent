# Rain

**Agents do the work; the ledger proves it was done honestly.**

Rain is a research agent for empirical social scientists. It keeps an append-only ledger of everything tried in a research project: ideas, specifications, which outcomes were read on which rows, runs, dead ends and decisions. Rain is named in homage to Gabriel's father.

Rain is project-agnostic. You install it once and use it in any research repository: `rain init` sets the project up, and the project keeps its own ledger in its own Git history.

> **Status: alpha (0.1.0a1).** Built on 2026-12-08 as the first vertical slice of the plan in `docs/plan/mvp.md`. Expect breaking changes.

## What works today

| Part | State |
| --- | --- |
| `rain init`: project set-up that never overwrites existing files | Works |
| The ledger: one JSON file per entry, schemas for all 13 entry types, `log`, `list`, `show`, `verify` (against Git history), `index` | Works |
| `rain.toml` with defaults and **the floor** (seven rules no setting can lower) | Works |
| Python API for your own scripts: `rain.log_read`, `rain.log_run`, `rain.log` | Works |
| `rain estimate`: fixed-effects regression in R (`fixest`), with spec, read and run entries and kill rules applied by code | Works, with a golden test |
| Claude Code plugin: setup interview, ledger and fixed-effects skills; a referee agent; a hook that blocks edits to ledger files | Works (backstop only, see ADR 0001) |
| Data views that enforce a sample split before any count; automatic post-hoc labels | Not yet (milestone M3) |
| Power gate, DiD and event-study estimators, `trace`, novelty check, unattended runs, learner | Not yet (M4 to M9) |

## Install (about 2 minutes)

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/) and Git. For `rain estimate` you also need R 4.3 or newer with the packages `jsonlite` and `fixest`.

```bash
uv tool install git+https://github.com/gabrielsgaspar/rain-agent.git
Rscript -e 'install.packages(c("jsonlite", "fixest"))'   # only for rain estimate
rain --version
```

The repository is private for now, so the first command needs Git access to it.

To use the Claude Code plugin, run `/plugin marketplace add gabrielsgaspar/rain-agent` inside Claude Code, then `/plugin install rain@rain`.

## Quickstart (about 10 minutes)

```bash
mkdir my-study && cd my-study && git init
rain init --mode look_logging --name my-study
rain status
```

Make a small synthetic panel with a known effect of 2.0 and estimate it:

```bash
rain example            # writes data/raw/panel.csv and spec.toml; never overwrites
rain estimate spec.toml
rain list
rain verify
git add -A && git commit -m "First Rain entries"
```

`rain estimate` writes three entries: the specification (before anything runs), the read (which outcome, treatment and covariate columns, on which rows) and the run (estimates, rows used and dropped, kill rules). The results file is saved under `outputs/rain/runs/`.

From your own Python analysis code:

```python
import rain

rain.log_read(
    dataset="panel",
    columns={"outcome": ["y"], "treatment": ["d"]},
    row_scope="exploration",
    row_count=2000,
    purpose="estimate",
)
rain.log_run(
    script=__file__,
    estimates={"d": {"estimate": 2.01, "se": 0.05}},
    rows={"in": 2000, "out": 2000, "dropped": {}},
)
```

Entries written this way are marked `kernel_mediated: false`, so reports can tell what Rain saw happen from what a script reported about itself.

## Credibility modes

Chosen at `rain init` (decision B2):

- `split`: units are split once into an exploration part and a sealed confirmation part. A finding exists only after a registered analysis runs once on the sealed part.
- `register_first`: the analysis is registered before any outcome is read.
- `look_logging`: every look at an outcome is logged, and each estimate is reported with the number of specifications tried on the same rows.

In this alpha the mode is recorded but not yet enforced on the data (M3).

## The floor

No setting in `rain.toml` can turn these off (`AGENTS.md`, decision K1):

1. Every kernel action is recorded; if the record cannot be written, the action fails.
2. Registering, unblinding, marking a specification as main, changing a kill rule after it is set, and promoting a skill need a human.
3. Agent writes to skills and memory are staged for approval.
4. The learner sees process fields only, never results.
5. Unattended runs cannot add ideas, change rules or start other jobs.
6. Unclassified data counts as restricted.
7. Literature claims need an identifier.

## Repository layout

```text
src/rain/        the kernel: ledger, config and floor, init, estimate, backends (R scripts in backends/r)
plugin/          the Claude Code plugin: skills, agents, hooks
r/               the future R package (the alpha ships its R code inside the Python package)
tests/           unit, integration and golden tests; synthetic data generators
examples/        a worked example on synthetic data
docs/            ADRs, the decisions log, the reviews behind the design, the MVP plan
```

## Design documents

- `docs/adr/0001-form-factor.md`: why a Python kernel owns the loop and the data, with a Claude Code plugin as the first front end.
- `docs/adr/0002-ledger-schema.md`: the ledger's entries, storage, append-only rules and `trace`.
- `docs/decisions-log.md`: what was decided at each gate.
- `docs/review/`: the reviews of research-terrain, research-songs and the reference projects behind the design. They use the working name Merton.

## Licence

Apache 2.0. See `LICENSE`.
