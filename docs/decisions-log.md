# Rain decisions log

Decisions Gabriel made at each gate of the kickoff. Newest last. The working name was Merton until Gate 4; the reviews in `docs/review/` still use it.

## Gate 1 (2026-12-08)

- **A2: estimator language.** R is the default for estimator skills. Users may select other backends, including Python and a local Stata install where one is available. Define one backend interface in v0, implement and golden-test only R; Python and Stata adapters follow.
- **B2: credibility modes.** "Explore freely, confirm once" becomes one of three modes chosen at `init`: (1) split sample, (2) register before any outcome is read, (3) log every look and count specifications tried. The ledger must record which outcomes were read on which rows.
- **C2: Phase 2 scope.** Study the reference repos in the kickoff, plus HLER (arXiv 2603.07444, 2606.12848) and Schwartz, Andrews and Shapiro (NBER w35782).

## Gate 2 (2026-12-08)

- **E1: adopt and reject lists approved as written** (`docs/review/02-reference-patterns.md`). Adopt: staged writes with a mutation ledger that is part of the gate; a learner blind to results; codify procedures into tested code; gate-integrity diff on anything that loosens a check; one multi-runtime skill repo with a setup interview. Reject: Hermes's free-writing "be active" learning defaults; "lessons, not logs"; agents expanding their own scope.
- **F2: learner visibility.** The learner sees process records plus checks that never read the outcome (power, balance on predetermined covariates, row counts). It never sees estimates or which run "worked".
- **G1: proof before shipping.** v0 estimator skills need golden tests on synthetic data with known effects. Workflow skills must beat a plain prompt before v1, not v0.

## Gate 3 (2026-12-08)

- **H1: form factor.** Hybrid: a Python kernel owns the unattended loop, budgets and data access; the Claude Code plugin is the first front end. ADR 0001 accepted.
- **I1: ledger storage.** One JSON file per entry in Git, plus a rebuildable SQLite or DuckDB index. ADR 0002 accepted.
- **J1: idea pages** are generated from ledger entries; no hand-edited Markdown source.
- **K1: the v0 floor** (seven rules no config can switch off) and a power-based split share instead of a 70/30 default (`docs/review/03-parameters.md`).
- **L1: paper numbers** go through generated macro keys for LaTeX, plus a CSV of keys for Word users; `check-paper` flags typed numbers.

## Gate 4 (2026-12-08)

- **Name: Rain**, in homage to Gabriel's father. Package `rain-agent` (free on PyPI and npm on 2026-12-08; bare `rain` on PyPI is an old placeholder package), command `rain`.
- **Licence: Apache 2.0.**
- **Employment IP: treated as checked** (Gabriel's instruction).
- **First use: research-terrain**, but the repo stays project-agnostic, like Hermes: clone and use it for any project.
- **Alpha as soon as possible (today).** Scope for the first alpha: skeleton, ledger (`log`, `list`, `verify`), `init`, config with the floor, a Python API so terrain's Python scripts can log runs, the plugin with init and ledger skills, and one R estimator (fixed effects) with a golden test.
- **Location: a new private GitHub repo `rain-agent`** under Gabriel's account.
- **Python 3.12+.**
- **Goal stated by Gabriel:** write a paper describing the workflow, with examples of novel papers produced with the agent.

## M3 review (2026-12-08)

- **M1: split assignment.** ADR 0003 accepted as written ("Accept ADR 0003"): no assignment file; the ledger keeps the split's inputs and the assignment's SHA-256, and every view re-derives and checks it. Its four open questions stay open.

## Gate 5 (2026-12-08, delegated to Claude)

- **Order after M3:** power gate (M4), then a regression discontinuity estimator (moved ahead of DiD, because research-terrain's main designs are RD), then campaigns and ideas mode, then the confirmation run, then unattended runs with a chat channel, then literature, learner and cloud storage. Gabriel delegated these choices on 2026-12-08.
- **Chat:** no Rain-built agent loop or Telegram gateway; reuse Hermes or a thin bot that only queues requests, once unattended runs exist. Anything sent over chat must respect the data registry.
- **Campaigns and ideas mode (M6):** built on branch `campaigns-and-ideas` from the eight decisions Gabriel set in the task. The choices made inside them, with reasons, are in that pull request under "Decisions I made"; the schema changes are ADR 0002 items 20 to 26.
