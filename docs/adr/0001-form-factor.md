# ADR 0001: Form factor — a research kernel that owns the loop, shipped first as a Claude Code plugin

- Status: **accepted** 2026-12-08 (Gate 3: H1, I1, J1, K1, L1)
- Date: 2026-12-08
- Inputs: `BIG_IDEA.md` section 8; `docs/review/01-our-repos.md`; `docs/review/02-reference-patterns.md`; decisions A2, B2, E1, F2, G1 (`decisions-log.md`)

## Context

Rain needs four things that are hard to get together:

1. **Honest records that do not depend on the model.** Phase 1 found that terrain logged deterministically only inside one GitHub workflow, and that the split was applied after loading (`01-our-repos.md`, I2 and I3). HLER's ablation says deterministic data handling mattered more than human gates (`02-reference-patterns.md`, section 6).
2. **Gated unattended runs.** Overnight exploration on an approved list, with a budget, that can never widen its own scope (Gate 2, reject 3).
3. **Several analysis languages.** R by default, with Python and a local Stata as options (A2).
4. **One part-time developer.**

The prior in `BIG_IDEA.md`: a Python kernel plus a Claude Code plugin first, no own agent loop in v0. The kickoff asks me to test it, not accept it.

## Options

Scores: ++ strong, + good, 0 neutral, − weak, −− very weak. The reasons follow the table.

| Criterion | A. Kernel + Claude Code plugin | B. Own agent CLI | C. Extensions on Pi | D. Skills + kernel in Hermes | **H. Hybrid: kernel owns the loop; Claude Code plugin is the first front end** |
| --- | --- | --- | --- | --- | --- |
| Build effort for one part-time developer | + | −− | − | 0 | + |
| Where researchers already are | + | − | −− | −− | + |
| Model neutrality | − | ++ | ++ | + | 0 now, + later |
| Gated unattended runs | 0 | + | + | − | ++ |
| Risk of being made obsolete by lab products | − | −− | 0 | − | 0 |
| Ease of testing | + | − | 0 | − | ++ |

**A. Kernel + Claude Code plugin (the prior).**
- For: least to build. Skills, subagents, hooks and a marketplace already exist (plugin docs, read 2026-12-08). Skills in the Agent Skills format also install in Codex and other agents (Pocock's repo ships to four).
- Against: "unattended runs through headless sessions" leaves open *who* holds the budget and the scope. If the agent session drives the loop, the agent is trusted to stop itself. Hooks cannot be the guarantee: they fail open on error or timeout, a setting turns them all off, and `claude --bare -p` skips them. The docs recommend `--bare` for scripted calls that do not need hooks, and say it will become the default for `-p` in a future release.

**B. Own agent CLI (Hermes-style).**
- For: full control and model neutrality.
- Against: it means building tool use, sandboxing, providers, sessions and context handling, the parts that labs improve every month. It competes with Claude Code and Codex instead of running on them. An agent loop is the hardest part of the system to test.

**C. Extensions on Pi.**
- For: the cleanest blocking events of the set (`tool_call` can return `block`), many providers, an append-only session tree.
- Against: TypeScript. With a Python kernel and R estimators, that is three languages for one developer. Pi's researcher user base is small, and it skips sub-agents by design, while terrain's planner, builder and reviewer split worked.

**D. Skills + kernel inside Hermes.**
- For: a scheduler, a messaging gateway (morning reports by chat) and a learning loop for free.
- Against: the learning loop is the part we rejected at Gate 2. Hermes writes freely by default and its review prompt pushes for changes. Making it safe means pinning settings (`write_approval: true`, locks) that a user or an update can switch back. It is a 30,000-file personal agent; researchers do not use it.

**H. Hybrid (recommended).** This is A with one change, which settles the unattended-run question: **the kernel, not an agent session, owns the loop, the budget and the data.**

## Decision

Choose **H**.

### 1. The kernel: a Python package and CLI (`rain`)

It owns everything that must hold even when the model forgets:

- **Project state and the ledger** (ADR 0002). The only writer of ledger entries.
- **The data-access layer.** Analysis code never opens project data directly. The kernel builds a view with only the rows the credibility mode allows (exploration rows in split mode), writes it to a temporary file, records a `read` entry (which columns, which rows, why), and passes only the view's path on. This enforces the split before any count, not after loading (lesson 8).
- **Gates.** Registering, unblinding, marking a specification as main, changing a kill rule after it is set, and promoting a skill all need a human command. An agent can prepare them but not complete them.
- **Budgets and the unattended loop.** `rain run --queue approved.yaml` takes ideas from a list a human approved. For each task it starts one headless agent call through a runtime adapter, with a time and money cap. It checks the budget between calls, applies kill rules to results with code, and writes the morning report. Agents cannot add to the queue.
- **Estimator dispatch.** `rain estimate spec.yaml` validates the specification, records it before the run, prepares the data view, calls the chosen backend, applies kill rules and records the run. Recording happens around the backend, not inside it, so it holds for any language.
- **A start-up self-check** (terrain lesson 7): before an unattended run, the adapter confirms the plugin loaded, using the `plugins` and `plugin_errors` fields of the headless session's `system/init` event, and that the permission mode and budget flags took effect. If anything is missing, the run stops loudly.

Why Python and not R: the kernel must run from agent shells, schedulers and CI, install with one command (`uv tool install rain-agent`), and match Gabriel's stack and the analysis libraries in both repos. R stays the estimator default.

### 2. Estimator backends (A2)

One interface: **specification plus data view in, `results.json` out**, with a fixed schema: estimates, standard errors, confidence intervals, N, diagnostics, and rows in, rows out and rows dropped by reason.

- **v0: R only**, through `Rscript`, built on maintained packages (`fixest`, `did`, `didimputation`), with golden tests (G1). songs' `reg-*` scripts are a starting point for the YAML-to-R mapping, not a base to keep (`01-our-repos.md`, D1).
- **Later: Python** (pyfixest and others) and **Stata**. The Stata adapter calls a local `stata-mp` or `stata-se` in batch mode with a do-file template, only if a licensed install is found. Each new backend must pass the same golden tests before it is offered.
- **Researchers' own scripts** outside `rain estimate` cannot be logged automatically. v0 offers a small R helper that calls `rain log` and a hook that warns when `Rscript` or `stata` runs without it. These are the backstop, and the docs and the onboarding should say plainly what is and is not covered.

### 3. The first front end: a Claude Code plugin

- **Skills:** setup interview (calls `rain init`), estimator skills (call `rain estimate`), novelty check, morning report, skill-promotion proposal, `ledger` and `trace` helpers. Kept in a flat `skills/` folder in the Agent Skills format, so a Codex package needs no restructuring.
- **Agents:** planner, explorer, referee (tries to overturn each result, as Schwartz–Andrews–Shapiro do) and librarian. Narrow jobs.
- **Hooks (backstop only):** load `RESEARCH.md` and a ledger summary at session start; warn on estimation commands that bypass the kernel; deny writes to ledger, registration and sealed-data paths. Set to block on failure (`"onFailure": "block"`), so a crashed hook stops the action.
- **No `bin/` folder.** The CLI comes from the Python package, because claude.ai and Cowork refuse plugins with a top-level `bin/`.

### 4. Runtime adapters

- **v0:** `claude -p` with `--plugin-dir`, `--settings`, `--output-format json` (which reports `total_cost_usd`), `--max-budget-usd`, `--permission-mode dontAsk` and `--permission-prompts none`. Not `--bare`, because the backstop hooks must load.
- **Later:** a Codex adapter and a Pi adapter. Their headless flags are unverified; I have not checked them.

## Consequences

**Good**
- The integrity promise rests on code we can unit-test without any model: ledger, data views, gates, budgets, kill rules.
- Lab improvements to agents help us. If Claude Science adds econometrics skills, the kernel and ledger still stand on their own (the strategy memo's first moat).
- Model neutrality grows by adding adapters, not by rewriting.

**Bad**
- **Users need Python and R** (and a Stata licence for that backend). Onboarding must install both or check for them.
- The kernel is more than a logging library. It is still much smaller than terrain's campaign engine (about 10,000 lines), which stays behind.
- **Analysis outside `rain estimate` is weakly covered.** In look-logging mode especially, a researcher who works around the kernel defeats the specification count. This is a social limit as much as a technical one. Look-logging results should show a "coverage" line (the share of estimation commands in the session that went through the kernel), not a promise.
- Dependence on Claude Code's headless flags. Adapters must be version-checked at start-up.

## What would change this decision

- If alpha users mostly run Codex or Positron rather than Claude Code, ship the Codex adapter before v0.2.
- If Hermes adds a gated, results-blind learning mode, revisit D for the scheduler and the chat reports only.
- If the R backend's golden tests cannot pass on Windows without heavy setup, reconsider the default language at alpha.
