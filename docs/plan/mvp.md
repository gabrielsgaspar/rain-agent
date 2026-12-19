# MVP plan (v0.1)

- Status: accepted at Gate 4 (2026-12-08). First alpha: a thin slice, see the README.
- Date: 2026-12-08
- Scope: `BIG_IDEA.md` section 9, as changed by ADRs 0001 and 0002 and the Gate 1–3 decisions
- Success test (unchanged): five PhD students or postdocs use it on a live project for four weeks, and at least half still use the ledger weekly at the end

## Ordering principle

Dogfood as early as possible, on the smallest thing that is useful by itself. A ledger you can write to by hand is useful before any estimator exists. And the power gate comes before the estimators, because terrain's first lesson is that power, not estimation, decided which ideas lived.

Two dogfood points:
- **D1, after M2 (about week 3):** the dogfood project is initialised, its datasets are registered, and real analysis is logged with `rain log`.
- **D2, after M5 (about week 8):** real specifications run through `rain estimate` on the dogfood project.

## Milestones

Order after M3, set at Gate 5 (2026-12-08, `docs/decisions-log.md`): power gate (M4), RD estimator (M5), campaigns and ideas mode (M6), confirmation run (M7), unattended runs with a chat channel (M8), literature (M9), learner and cloud storage (M10). Milestones Gate 5 did not place follow, unchanged in scope (M11 to M13). Old numbers are noted where they changed.

Effort is in part-time weeks of about 10 hours, assuming agents write most of the code and Gabriel reviews it. These are estimates, not commitments.

### M0: skeleton and CI (0.5 week)
- **Delivers:** the layout in `repo-layout.md`; packaging (`uv`); `rain --version`; empty modules with docstrings; an R package skeleton; a plugin manifest; CI for ruff, type check, pytest, R checks and `claude plugin validate`.
- **Accept when:** CI passes on all three operating systems in the CI matrix; `uv tool install .` gives a working `rain` command.
- **Test:** `tests/integration/test_install.py` installs into a fresh virtual environment and runs `rain --version`.

### M1: ledger core (1 week)
- **Delivers:** the envelope, JSON Schemas for the v0 entry types, the writer, `verify`, `index`, `list`, `log`.
- **Accept when:** an entry can be written, listed and verified; a modified or deleted entry makes `verify` fail; a failed write refuses the action that needed it.
- **Tests:** a property test that the writer never opens an existing path; an integration test in a temporary Git repo that edits a committed entry and expects `verify` to fail; schema validation of every example entry.

### M2: init, template, config and floor (1 week)
- **Delivers:** `rain init` (scaffolds a new or existing folder without overwriting anything), the setup-interview skill that calls it, `rain.toml` with defaults, the dataset registry with column roles, the choice of credibility mode, and floor enforcement.
- **Accept when:** init on an existing project changes nothing that was there before; a config that tries to lower the floor is refused with a one-line reason; datasets cannot be registered without column roles.
- **Tests:** init on a fixture project and compare file hashes before and after; parametrised tests over each floor rule.
- **D1 starts here.**

### M3: data views, reads and credibility modes (1.5 weeks)
- **Status (2026-12-08): done** (PR #3). `--share auto` arrived with M4. Where the split assignment lives: ADR 0003 (accepted).
- **Delivers:** split mode (stratified, sealed by hash), register-first and look-logging modes; data views; `read` entries; automatic post-hoc labels; specification counts.
- **Accept when:** in split mode, no view in exploration ever holds a confirmation row; every outcome column served creates a `read` entry; a kill rule created after a read of the same outcome on overlapping rows is labelled post hoc by the kernel.
- **Tests:** synthetic panel tests for each mode; a test that tries to read confirmation rows by every public function and expects refusal; a post-hoc labelling test with fixed timestamps.

### M4: power gate (0.5 week)
- **Status (2026-12-08): in progress** (branch `m4-power-gate`).
- **Delivers:** `rain power <spec.toml>`: the MDE from non-outcome inputs by closed form (difference in means, clustered difference in means, local-linear RD, a published SE; ported from terrain's `power.py`) or by simulation through the real backend (any estimator Rain has); SESOI with a source; the 0.8 margin; outcome moments from the rows the model fits, read only as marginal moments; `rain idea add | list | show | status`; `rain split --share auto`.
- **Accept when:** an idea cannot reach `exploring` without a passed power gate or a human `decision` entry overriding it.
- **Test:** simulation check: for three designs, the predicted MDE gives 80% ± 5% power over 1,000 simulated draws.

### M5: regression discontinuity estimator (moved ahead of DiD at Gate 5)
- **Why here:** research-terrain's main designs are RD, and terrain is the dogfood project.
- **Delivers:** a local-linear RD estimator in the R backend, through `rain estimate`, with its skill and a golden test on synthetic data with a known jump. (Planned: it defines `rain_fit`, so `rain power` simulates it. Not yet: `rd.R` has no `rain_fit`, so `rain power` refuses `simulation` for rd and points to `rd_local_linear`.)
- **Accept when:** it recovers a known jump on synthetic data for 5 seeds; every run writes `spec`, `read` and `run` entries.
- **D2 starts here.**

### M6: campaigns and ideas mode
- **Status (2026-12-08): built** on branch `campaigns-and-ideas` (open pull request; it also carries M4). Idea pages generated from entries (J1) are not done; they move to M12 with the other generated pages.
- **Delivers:** `campaigns/<slug>.toml` from a template Rain ships; `rain campaign draft` (any agent), `approve` (a human only; the file's SHA-256 is recorded and a changed file is refused), `run` (steps in order through `rain power` and `rain estimate`, kill rules by code, stop at the first met or unreadable rule, a failed or refused step, or the budget), `fork` (inside the envelope, counted against the budget), `step-done` (data tasks are listed, never run), `close` (a report in a fixed shape whose numbers come only from ledger entries, unexplained differences never averaged, and a `campaign-close` decision with "next time" items); `rain ideas digest` and `rain ideas propose` (at most five proposals per campaign, each post hoc, linked to the campaign, with variation source and reason, data, and SESOI with a source); the autonomy dial (level 0 refuses `run`, level 2 allows `--commit` on an `explore/` branch, `--unattended` needs the setting and an unchanged approved file); the planner and explorer agents and the campaign and ideas skills. The circuit breaker is the stop rule: any stop but plumbing ends the run for good.
- **Accept when:** an agent cannot approve; an edited approved file is refused at run time; a run stops at a met rule, at an unreadable rule and at each budget limit, and records why; a fork outside the envelope is refused; level 0 refuses to run; `--unattended` refuses without the setting and refuses an added step; a data task blocks the run until marked done; close-out numbers match the ledger; proposals are post hoc, linked, capped at five and refused when a required field is missing.
- **Tests:** `tests/unit/test_campaigns.py` (fake backend, no R); `tests/integration/test_campaign_example.py` runs `examples/campaign-fe-rd/` with R on the synthetic FE panel and RD sample.

### M7: confirmation run
- **Delivers:** the registration entry, the run on the sealed confirmation part behind a human gate, the shuffled run, and the unblinding decision. ADR 0003's open question 1 (sealing the confirmation rows) is decided here.
- **Accept when:** to be set at the gate that starts it.

### M8: unattended runs with a chat channel (1.5 weeks, plus the channel)
- **Delivers:** `rain run --queue`; the `claude -p` adapter with the start-up self-check; budgets; stop-and-pause; the morning report in a fixed shape. The chat channel reuses Hermes or a thin bot that only queues requests (Gate 5); no Rain-built agent loop or Telegram gateway. Anything sent over chat respects the data registry.
- **Accept when:** a run stops when its budget is spent; an agent's attempt to add an idea or change a rule is refused and logged; a missing plugin or wrong permission mode stops the run before any task.
- **Tests:** a deterministic stub runtime adapter drives the loop in tests; one manual real run on the example project before release.

### M9: literature (novelty check) (1 week)
- **Delivers:** OpenAlex and Semantic Scholar clients; the novelty skill; `literature_check` entries; a rival-explanations list; refusal of any claim without an identifier.
- **Accept when:** the skill output for a known idea lists only works with identifiers, says "explored / partly / new" per part, and lists rivals.
- **Tests:** recorded API responses as fixtures (no network in tests); an identifier-less claim is rejected by the schema. A manual live smoke run is noted in the release checklist.

### M10: learner view, skill proposals, gate integrity; cloud storage (1 week, plus storage)
- **Delivers:** `rain ledger --view learner`; the propose-skill skill (procedural proposals staged, inferential ones turned into decision drafts); the gate-integrity diff.
- **Accept when:** the learner view has no `outcome` field for any entry type; a proposal never changes a skill until a human approves it; loosening a kill rule is flagged.
- **Tests:** a schema-driven test over every entry type; a staged-proposal test; a gate-diff test on a fixture change.
- **Cloud storage:** where data and the ledger live off the laptop; scope set at the gate that starts it.

**Not placed by Gate 5.** Gate 5 did not say where these go. They keep their scope and wait for a gate to place them.

### M11: DiD and event-study estimators (was part of M5)
- **Delivers:** R implementations of the event study and staggered DiD (`did` and `didimputation`); diagnostics: pre-trend test, TWFE flagged under staggered adoption, drop-k influence sensitivity; skills for each estimator. (`rain estimate`, the `results.json` schema, the FE panel and kill rules applied by code already ship.)
- **Accept when:** each estimator recovers a known effect on synthetic data; the DiD skill flags a biased TWFE estimate (the strategy memo's test).
- **Tests:** golden tests, 5 seeds each, effect within a stated tolerance; a heterogeneous-effects staggered design where TWFE is biased and must be flagged.

### M12: trace, artifacts and paper checks (1 week, was M6)
- **Delivers:** `rain export` (tables, figures, number keys), `trace`, `check-paper`, `mark-main` and `kill`. (Idea pages moved to M6.)
- **Accept when:** `trace` on a number key in the example project prints the chain to data hashes and flags post-hoc and superseded links; `check-paper` finds a typed number.
- **Tests:** end-to-end on `examples/synthetic-panel/`; a LaTeX fixture with one typed number.

### M13: alpha packaging (1 week, was M10)
- **Delivers:** README with the 10-minute quickstart, the user guide (credibility modes; what is and is not logged), `rain doctor` (checks Python, R, packages and the plugin), the worked example, the onboarding script for alpha users.
- **Accept when:** someone other than Gabriel installs from scratch on a clean machine and finishes the quickstart in under 15 minutes.
- **Test:** a CI job runs the quickstart script end to end on fresh Ubuntu and macOS runners.

## Effort, honestly

The milestones add up to about **12 part-time weeks**. That is about twice the strategy memo's 5–7 weeks, for two reasons. The kernel now owns data access and the loop (H1), not only logging. And v0 adds golden tests and power checks the memo did not count.

If 12 weeks is too long, the cleanest cut is **M8 and M10 to v0.2** (unattended runs and the learner), which gives about 9.5 weeks. The alpha would then run attended only. That still tests the success measure, which is about the ledger, not about overnight runs.

## Open decisions for Gabriel

| # | Decision | Options | My recommendation |
| --- | --- | --- | --- |
| 1 | **Name** | Decided at Gate 4: **Rain**, in homage to Gabriel's father. Package `rain-agent` (free on PyPI and npm on 2026-12-08), command `rain`. The working name Merton was dropped because `merton` on PyPI is a credit-risk package. | Done |
| 2 | **Licence** | Decided at Gate 4: Apache 2.0 | Done |
| 3 | **Employment IP check** | Decided at Gate 4: treated as checked | Done |
| 4 | **Dogfood project** | Decided at Gate 4: research-terrain. The repo itself stays project-agnostic. Note: terrain's main design is RD and its code is Python, so the Python logging API matters more for terrain than the R estimators. | Done |
| 5 | **Scope cut** | Full 12 weeks, or M8 and M10 moved to v0.2 | Move M8 and M10 to v0.2 if the alpha must start before spring. |
| 6 | **Versions and platforms** | Decided at Gate 4: Python 3.12+. R 4.3+ (4.3.3 is what Ubuntu 24.04 ships). macOS, Linux and WSL2 first. | Done |
| 7 | **Second runtime** | Codex adapter in v0.2 or later | Decide after the alpha interviews show which agent users run. |
| 8 | **Where Phase 5 puts the scaffold** | Decided at Gate 4: a private GitHub repo `rain-agent` | Done |
