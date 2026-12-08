# AGENTS.md

Rules for every agent and every person who works on this repository. Read this file in full before you change anything.

## What this repository is

Rain is a research agent for empirical social science. This repository holds the **kernel** (a Python package and the `rain` command), the **R estimator backend**, the **Claude Code plugin** (skills, agent roles, hooks), the **project template** that `rain init` copies, and the docs. It is project-agnostic: a research project installs Rain and keeps its own ledger in its own repository.

Design decisions are in `docs/adr/`. Decisions taken at each gate are in `docs/decisions-log.md`. Read ADR 0001 and ADR 0002 before you change the kernel.

## Working rules

- Explain what you are doing in plain, simple language. Log only important things: decisions, major changes.
- Everything you claim about a repository must point to a file path (and a line, where useful). If you did not read it, say so.
- Be critical. If something in the docs or the code is a bad idea, say so and say why.
- Do not invent features of other projects. If unsure, check the source or mark it "unverified".
- Never commit secrets, data or credentials.
- Prefer small, boring, testable designs over clever ones.

## The floor

These hold in every version of the kernel, and no setting may turn them off (`docs/review/03-parameters.md`, decision K1):

1. Every specification, read and run that goes through the kernel is recorded. If the record cannot be written, the action fails.
2. Registering, unblinding, marking a specification as main, changing a kill rule after it is set, and promoting a skill need a human.
3. Agent writes to skills and memory are staged for approval.
4. The learner sees process fields only, never results.
5. Unattended runs cannot add ideas, change rules or start other jobs.
6. Unclassified data counts as restricted.
7. Literature claims need an identifier (DOI, OpenAlex id or Semantic Scholar id).

A change that weakens any of these needs a new ADR that Gabriel accepts.

## Commands

```bash
uv sync                          # install
uv run ruff check . && uv run ruff format --check .
uv run pytest                    # never touches the network or a model
uv run pytest -m needs_r         # golden tests; need Rscript and the R packages fixest, rdrobust, rddensity
```

Run ruff and pytest before you say a task is done.

## Code

- The kernel is the only code that writes ledger entries. Never write a ledger file by hand or from a skill.
- Ledger entries are never edited or deleted. A correction is a new entry with `supersedes`.
- Tests never call the network or a model. Golden tests use seeded synthetic data and pass for at least 5 seeds.
- Every text read and write names its encoding (`encoding="utf-8"`).
- Python 3.12+, standard library first. A new dependency needs a reason in the pull request.
- Logic lives in `src/rain/` with tests. Skills and hooks stay thin: they call the `rain` command.

## Writing

- Short sentences, everyday words, the point first. Numbers carry their units.
- A stop always states the real cause.
- Every message to Gabriel ends with "What happened:" and "What you do next:" (or "Nothing").
