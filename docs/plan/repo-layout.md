# Repository layout (proposed for Gate 4)

Follows ADR 0001 (a Python kernel that owns the loop and data access; R estimator backend; a Claude Code plugin as the first front end) and ADR 0002 (ledger). One line per folder.

```text
<repo>/
├── README.md                     what it is, who it is for, the 10-minute quickstart
├── LICENSE                       chosen at Gate 4 (see open decisions)
├── AGENTS.md                     rules for every agent and person working on this repo (the kickoff's working rules)
├── CLAUDE.md                     one line: read AGENTS.md
├── pyproject.toml, uv.lock       the kernel's Python package and pinned dependencies
├── .claude-plugin/               marketplace.json: makes this repo its own plugin marketplace, pointing at plugin/
│
├── src/rain/                   the kernel: the only code that writes the ledger or opens project data
│   ├── cli/                      command-line entry points (init, log, list, mark-main, kill, trace, verify, index, estimate, run, export, check-paper)
│   ├── config/                   loads rain.toml, applies defaults, refuses any setting that would lower the floor
│   ├── schemas/                  JSON Schemas: every ledger entry type, rain.toml, results.json, kill rules
│   ├── ledger/                   entry envelope, writer (never overwrites), verify against Git, index builder, trace
│   ├── project/                  init: copies the template, runs checks, writes the first entries
│   ├── data/                     dataset registry with column roles, data views, read recording
│   ├── credibility/              split, register_first and look_logging modes; post-hoc labels; specification counts
│   ├── power/                    MDE from non-outcome inputs (ported from terrain's power.py), margin rule
│   ├── rules/                    kill-rule evaluation and the gate-integrity diff
│   ├── estimate/                 the backend interface: spec + data view in, results.json out; dispatch and validation
│   ├── backends/                 backend adapters: r (v0); python and stata later
│   ├── runtime/                  agent runtime adapters: claude_code (v0); start-up self-check
│   ├── run/                      the unattended loop: approved queue, budgets, stops, morning report
│   ├── literature/               OpenAlex and Semantic Scholar clients; identifier checks
│   └── learn/                    learner view (process fields only), skill-change proposals
│
├── r/                    small R package: estimator functions the R backend calls through Rscript, and a log helper for researchers' own scripts
│
├── plugin/                       the Claude Code plugin
│   ├── .claude-plugin/           plugin.json: name, version, the explicit list of shipped skills
│   ├── skills/                   flat: one folder per shipped skill (setup-interview, did-staggered, fe-panel, event-study, novelty-check, morning-report, propose-skill, ledger, trace)
│   ├── agents/                   role definitions: planner, explorer, referee, librarian
│   └── hooks/                    hooks.json and scripts: session-start context, bypass warnings, protected-path denials (backstop only)
│
├── template/                     the project skeleton that init copies: RESEARCH.md, AGENTS.md, rain.toml, data/raw (read-only), ledger/, outputs/, paper/
│
├── tests/
│   ├── unit/                     kernel tests; never touch the network, a model or real data
│   ├── integration/              CLI end to end in temporary Git repositories
│   ├── golden/                   estimator golden tests: synthetic data with known effects, several seeds, every backend
│   ├── synthetic/                seeded data generators (panels, staggered adoption, heterogeneous effects) and tiny fixtures
│   └── plugin/                   plugin manifest and skill frontmatter checks
│
├── docs/
│   ├── adr/                      architecture decision records (0001 form factor, 0002 ledger, ...)
│   ├── decisions-log.md          decisions taken at each gate, newest last
│   ├── review/                   the Phase 1-3 reviews
│   ├── plan/                     this layout and the MVP plan
│   └── guide/                    user guide: quickstart, credibility modes, what is and is not logged
│
├── examples/
│   └── synthetic-panel/          a complete worked project on synthetic data: init, ideas, power gate, estimates, trace
│
└── .github/workflows/            CI: ruff, type check, pytest, R checks and golden tests, claude plugin validate, schema check
```

## Choices in this layout, and why

- **The plugin lives in `plugin/`, not at the root.** The root marketplace file points at it. That keeps the Python package and the plugin separate, so a Codex or Hermes package can point at `plugin/skills/` later without the restructuring Pocock's ADR 0002 describes.
- **No `bin/` in the plugin.** The CLI comes from the Python package. claude.ai and Cowork refuse plugins with a top-level `bin/` (plugin docs).
- **`r/` is a real R package**, so its functions can have `testthat` tests and an `renv` lock. It is installed by `rain doctor --install-r`, not from CRAN, in v0.
- **No `legacy/`, no domain packs in v0.** Brazil-specific contracts and RD validity checklists come later, as packs.

## Changes made while building the alpha (2026-12-08)

- **The project template moved into the package** (`src/rain/project/template/`), so
  `uv tool install` ships it. There is no top-level `template/` folder.
- **The R estimator code ships inside the package** (`src/rain/backends/r/`), so one install
  gives everything. `r/` holds only a README until there is more than one estimator.
- **`src/rain/synthetic.py`** holds the seeded data generators, so the golden tests and the
  quickstart (`rain example`) use the same code. `tests/synthetic/` was dropped.
- **Hooks call `rain hook ...`, not a script.** `python3` often does not exist on Windows.
  The ledger guard is `rain hook protect-ledger` (`src/rain/hooks.py`). It is set to
  `"onFailure": "block"` (Claude Code 2.1.295 or later; field documented on the hook handler
  in the hooks reference). If `rain` is not on PATH, edits are blocked until it is.
