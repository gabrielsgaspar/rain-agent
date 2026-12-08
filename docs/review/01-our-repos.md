# Phase 1 review: research-terrain and research-songs

Date: 2026-12-08. Reviewer: Claude (founding-engineer role, per `KICKOFF_PROMPT.md`).

## How this review was done, and its limits

- I cloned both repositories at their current `main`: research-terrain at `c212199` (2026-12-08 08:25 UTC) and research-songs at `bf73546` (2026-12-08 07:57 UTC). Every path below is relative to the repository root it names. "terrain" means research-terrain and "songs" means research-songs.
- I read the files and the git history. I did **not** read GitHub issues, pull-request text or Actions logs. This session has no GitHub API access, and the request to add it was refused. So claims that depend on issue text (for example the 6-day review stall, or what PR #836 contains) are marked "not verified".
- I did not run either test suite. All counts come from `git log`, `wc` and `grep` on the checked-out trees.
- terrain's local planner files live in `_local/`, which `.gitignore:55` excludes. I could not read the planner prompt, its launch script or its queue for Gabriel.
- I also read the strategy memo that `BIG_IDEA.md` links (the "co-founder strategy memo" Claude Doc). Where it bears on a finding, I say so.

---

## 1. Inventory

### 1.1 research-terrain

Scale: 1,643 commits from 2026-11-01 to 2026-12-08, 775 merged pull requests, 1,530 tracked files.

| Area | Where | What it is | Size or count |
| --- | --- | --- | --- |
| Agent rules | `AGENTS.md` (428 lines), `CLAUDE.md` | One rule set for every agent: scope, data, credibility, code, secrets, campaigns, the delegation and its hard limits, writing for Gabriel | 428 lines |
| Agent roles | `harness/roles/` (`planner.md`, `builder.md`, `reviewer.md`, `ideation.md`, `README.md`) | Prompt, model and turn limit per role; owned by Gabriel | 5 files |
| Agent chain on GitHub | `.github/workflows/agent-plan.yml`, `agent-build.yml`, `agent-review.yml` | Plan, then build (offline, file list enforced), then verify, publish, review. `agent-build.yml` alone is 1,917 lines | 14 workflows, 5,748 lines in total |
| Campaign engine | `src/terrain/campaigns/` (`tick.py`, `gate.py`, `rules.py`, `forks.py`, `closeout.py`, `repair.py`, `contradiction.py`, `limits.py`, `spec.py` and others) | Runs pre-approved campaigns: files steps, applies kill rules, merges when the gate passes, writes ledgers and close-outs. `tick.py` is 2,916 lines | 17 modules, 10,103 lines |
| Campaign records | `research/campaigns/NNNN-slug/` (`campaign.md`, `ledger.md`, `report.md`, `drafts/`, `forks/`), `TEMPLATE.md`, `DRAFT_TEMPLATE.md`, `kill-rule-library.yaml` | One folder per campaign, ids up to 0041 with gaps | 37 campaign folders |
| Campaign-design skill | `.claude/skills/campaign-design/` (`SKILL.md`, `references/novelty-check.md`, `scripts/novelty_scan.py`, `scripts/budget.py`) | Interviews Gabriel, runs a three-tier novelty check, writes the campaign files | 358-line skill, 2 scripts |
| Ideas | `research/ideas/NNNN-*.md`, `TEMPLATE.md` | Front matter (status, datasets, kill criteria as prose), claim, prediction, design, status log | 42 ideas: 15 dead, 18 parked, 7 promising, 2 exploring |
| Decisions | `research/decisions/0001`–`0022`, `TEMPLATE.md` | Why each rule exists | 22 decisions |
| Exploration run records | `research/explore-runs/<idea>/<run id>.md` and `.json` | Script commit, run URL, sample, numbers; written by the `explore-run` workflow | 89 JSON + 90 Markdown records across 33 ideas |
| Research notebook | `research/lessons.md`, `research/questions.md`, `research/papers/`, `research/references/` | Dated prose lessons; paper drafts; synced Zotero notes | `lessons.md` is 1,184 lines |
| Agent advice | `research/agent-notes.md` | At most 30 one-line notes per role, plus a scoreboard per campaign | 27 notes, 29 scoreboard rows |
| Harness records | `harness/failure-log.md`, `harness/LESSONS.md`, `harness/AUTONOMY_LOG.md`, `harness/BUILD_PLAN.md`, `harness/reports/` | Plumbing stops by cause; pipeline lessons; autonomous-run logs | about 1,570 lines |
| Confirmation | `confirm/README.md`, `confirm/pap/`, `confirm/specs/`, `confirm/ledger/`, `confirm/split.sha256`; `src/terrain/confirm.py`; `src/terrain/registered/r0001`, `r0012`, `r0018`; `.github/workflows/confirm-run.yml`, `unblind.yml` | Sealed half, registered specs, shuffled run, unblind, append-only ledger | 1 pre-analysis plan on main (0018), 3 registered analyses, **0 ledger entries** |
| Sample split | `src/terrain/split.py`, `scripts/seal_split.py`, `src/terrain/explore.py` (`exploration_municipalities`, `restrict`) | Population-stratified split of municipalities, sealed by hash | 121 + 113 lines |
| Power | `src/terrain/power.py` | MDE helpers: difference in means, design effect, regression slope, local-linear RD, published SE | 182 lines, first commit 2026-12-05 |
| Data layer | `data/catalog.yaml`, `data/contracts/`, `data/manifests/`, `data/fixtures/`, `pipeline/acquire/`, `pipeline/build/`, `src/terrain/builds/` (46 builders), `src/terrain/storage.py`, `manifest.py` | Catalog, contracts, write-once raw, content-addressed builds, manifests written only by the pipeline | builders 24,566 lines |
| Exploration code | `explore/` | One script per question; forks named `*_fN.py` | 88 scripts (20 forks), 40,713 lines |
| Tests | `tests/` | Repository rules, builders, campaign engine, explore scripts | 195 files, 79,376 lines |
| Limits and settings | `ops/limits.yaml`, `.claude/settings.json` | Nine tick limits; sandbox on, `gh pr merge` denied | |
| Other | `legacy/`, `methods/`, `figures/`, `paper/figures/`, `scripts/` | Original paper code (read-only), simulations, figures, one-off scripts | |

### 1.2 research-songs

Scale: 559 commits from 2026-11-11 to 2026-12-08, 250 merged pull requests, 6,070 tracked files (most are run records).

| Area | Where | What it is | Size or count |
| --- | --- | --- | --- |
| Agent rules | `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md` | Rules for agents and people; ASD-STE100 writing; "a comment enforces nothing" | |
| Rules-to-checks map | `resources/rules.toml`, `src/songs/common/rules.py`, generated `docs/standards/rules.md` | Each rule in `AGENTS.md` linked to the test that fails when it breaks | 56 rules: 8 checked, 24 partly checked, 24 not checked |
| Weekly learner | `.github/workflows/weekly-learner.yml`, `prompts/roles/learner.md`, `src/songs/common/weekly_learner.py`, `docs/decisions/0013-weekly-learner.md` | Once a week: fix stale docs, add at most 5 rules, each with a test; a ratchet on checked rules; a person merges | 3 learner PRs merged |
| Agent roles and chain | `prompts/roles/` (planner, builder, reviewer, learner), `.github/workflows/agent-*.yml`, `.github/actions/claude-sandbox/` | Same plan, build, review chain as terrain, started by labels | 5 workflows |
| Estimator skills | `.claude/skills/reg-did`, `reg-fe`, `reg-lp`, `reg-var`, `.claude/skills/README.md` | YAML-config runners for R estimators (`did`, `fixest`, `didimputation`, `DIDmultiplegtDYN`, local projections, VARs) | about 3,600 lines of R (plus a small Python installer); one commit (`d8ac73e`, 2026-11-11), never changed |
| Run records | `countries/<ISO3>/runs/*.json`, written by `src/songs/common/run_records.py` (`record_run`) | Per collection run: route, source, limits, code commit, rows added, rows rejected by reason, known gaps | 2,725 records, 226 countries |
| Campaign records | `countries/<ISO3>/campaigns/*_open.json`, `*_close.json`, `src/songs/common/campaigns.py` | A goal per country; at close, `next_time`: what the next campaign must try | 1,755 records |
| Scoring records | `countries/<ISO3>/scoring/`, `prompts/scoring/`, `docs/decisions/0012-scoring-run-records.md` | Paid LLM topic scoring; only a person submits | 740 records |
| Pipeline code | `src/songs/stage_00_ingest`, `stage_10_clean`, `stage_30_topics`, `stage_50_analysis`, `src/songs/common/` | Collect, clean, score, panel, release | |
| Standards | `docs/standards/` (`data_layout.md`, `data_sources.md`, `figures.md`, `topics.md`, `lyric_sources.md`, `rules.md`), `resources/data_sources.toml` | Generated from code where possible; one canonical source per concept | |
| Decisions | `docs/decisions/0001`–`0018` (no 0015) | | 17 decisions |
| Status pages | `docs/status/` | Generated coverage and scoring pages | 3 pages |

---

## 2. Keep

Patterns that earned their place, with evidence. "Caught real problems" means the record shows the pattern stopping something.

| # | Pattern | Evidence | Did it catch real problems? |
| --- | --- | --- | --- |
| K1 | **Kill rules as data.** Each rule is a dotted field, an operator, a value and a plain "says" sentence, applied by code to the run's `results.json`. A rule that cannot be read stops the step; it never passes. | terrain `AGENTS.md` ("Kill rules are applied by code"), `src/terrain/campaigns/rules.py`, `research/campaigns/kill-rule-library.yaml`, `research/campaigns/0014-incumbency-curse/ledger.md` (each rule printed with the observed value) | Yes. 15 ideas are dead and 18 parked, most by rules set in advance, for example `research/campaigns/0041-pix-buys-visible-works/campaign.md:339-345` (three different kills, each with its reason). |
| K2 | **Run records written by code, not by the model.** Commit, run URL, sample, design fixed in advance, numbers, row counts. | terrain `research/explore-runs/0012/45246860634.md`; songs `countries/BRA/runs/20261125T224831Z_dump_name_genius.json` (rows rejected by 13 named reasons), `src/songs/common/run_records.py` | Yes, at scale: 89 explore records and 2,725 collection records, none hand-written. songs `AGENTS.md:87` forbids writing one by hand. |
| K3 | **Rows in, rows out, rows left out by reason.** A result with no row counts is not finished. | songs `AGENTS.md:100`; the run record above | Yes: it makes silent data loss visible (for example `not_roster: 4,968,390` of 5,053,001 attempted songs). |
| K4 | **Sealed split, hashed, with a shuffled run before a human unblinds.** | terrain `confirm/split.sha256`, `src/terrain/split.py`, `src/terrain/confirm.py:218` (`shuffle_seed` from the spec hash), `:307-320` (coin flips), `:641` (`check_unblind`), `.github/workflows/unblind.yml` | **Not yet.** `confirm/ledger/` holds only `.gitkeep`: no confirmation run has ever happened. Keep the design, but treat it as unproven (see I4). |
| K5 | **Rules set before the numbers they read; post-hoc labelling.** | terrain `AGENTS.md:284` (R-POSTHOC), `:289` (R-RULES), and idea `research/ideas/0012-incumbency-curse.md` ("When and why this idea was formed") | Yes: idea 0012, the strongest result, is labelled post hoc in its own file and can only become a finding on the sealed half. |
| K6 | **Power from non-outcome inputs, before any build.** | terrain `AGENTS.md:277` (R-POWER), `src/terrain/power.py` | Partly: it arrived on day 35 (first commit 2026-12-05), after more than 30 campaigns had already run without a shared power check. |
| K7 | **Rules-to-checks map, and "the same mistake twice becomes a check".** A generated page says, for each rule, which test fails when it is broken. Agent workflows and automatic merges are not allowed while more than half the rules have no check. | songs `AGENTS.md:143-144`, `resources/rules.toml`, `docs/standards/rules.md` (8 checked, 24 partly, 24 not) | Yes as a control: it makes the weak rules visible. It is the fix for lesson 5, already built. |
| K8 | **Gated self-improvement with a ratchet.** The learner may add at most 5 rules a week, each with a test; the number of checked rules never goes down; a separate check enforces this before push; a person merges. | songs `docs/decisions/0013-weekly-learner.md` points 3-6, `src/songs/common/weekly_learner.py` | **Unproven as learning.** Its 3 merged PRs (`5ebfbae`, `81f93db`, `df5f09d`) changed only `README.md` and `docs/standards/data_layout.md`, 2 to 8 lines each. It has added zero rules. |
| K9 | **Stops attributed to a cause; plumbing kept out of agent advice.** | terrain `src/terrain/campaigns/closeout.py` (`STOP_CAUSES`), `harness/failure-log.md`, scoreboard in `research/agent-notes.md` | Yes: the harness fixes it drove (decisions 0014, 0016, 0019, 0020, 0021) coincide with the median campaign time falling from 24.8 h (first 10 scoreboard rows) to 3.2 h (last 10), and stops for Gabriel from 19 to 5. Later campaigns were also smaller (4-6 steps against up to 23), so this is not a clean comparison. |
| K10 | **An explicit autonomy contract.** Delegation quoted in Gabriel's words and dated; a hard-limits list that wins over every skill or file; a queue of what only he can do. | terrain `AGENTS.md:258-310` | Yes: it is what let the planner run without asking. The queue itself is in `_local/` and not visible. |
| K11 | **Agents change only the files their plan names; protected paths; plan, build, review split.** | terrain `AGENTS.md` ("Plans list every file they change"), songs `AGENTS.md` (same rule), both `.github/CODEOWNERS` | Yes: verify and the gate enforce it in code. |
| K12 | **Decision records with a template.** | terrain `research/decisions/TEMPLATE.md` (22 decisions); songs `docs/decisions/` (17) | Yes: rule changes are traceable to a reason and a date. |
| K13 | **Data rules: catalog first, write-once raw, content-addressed builds, contracts, one canonical source per concept.** | terrain `AGENTS.md` ("Data"), `data/catalog.yaml`, `data/contracts/`; songs `resources/data_sources.toml`, `AGENTS.md` ("External data") | Yes: "never build twice" and "a fix gives a new path" stop silent overwrites. |
| K14 | **"What to try next" stored at the close of every campaign.** | songs `countries/BRA/campaigns/*_close.json` (`next_time` field), `uv run songs lyrics plan <ISO3>` reads it back | Yes: it is the only place in either repo where memory is structured and is read back by code before the next run. This is the seed of "has this been tried?". |
| K15 | **Writing rules for the human.** Short sentences; every message ends with "What happened:" and "What you do next:"; one command, no placeholders. | terrain `AGENTS.md` ("Writing for Gabriel"); songs `AGENTS.md` ("Writing") | Not measurable, but it shapes every report. |

---

## 3. Improve

Things that worked but are fragile, manual, duplicated or tied to one project.

| # | What | Problem | Evidence |
| --- | --- | --- | --- |
| I1 | **The "ledger" is spread over at least eight places.** | Explore-run records, campaign `ledger.md` files, idea status logs, `research/lessons.md` (1,184 lines of prose), `confirm/ledger/` (empty), agent notes, the failure log, and in songs the run and campaign records. They have different formats and no shared id. "Has this been tried, and why did it fail?" needs `novelty_scan.py`, a keyword grep. | terrain `.claude/skills/campaign-design/scripts/novelty_scan.py` (`GLOBS`, 11 patterns) |
| I2 | **Logging is deterministic only inside one workflow.** | A record exists only when a script runs through `explore-run`. Anything a local or planner session computes is not recorded. This is the gap behind lesson 8. | terrain `AGENTS.md` ("runs only through the `explore-run` workflow") |
| I3 | **The split is enforced after loading, by convention.** | `restrict()` filters a data frame the script has already loaded with both halves in it. A test checks that each explore script calls it, but nothing stops a count on the full file first. | terrain `src/terrain/explore.py:78-84` |
| I4 | **The confirmation path has never run end to end.** | 0018 was registered on 2026-12-04 without any outcome read (`confirm/pap/0018-flood-blame.md`); 0012's plan is on branch `owner/register-0012-pap`, not on main; `confirm/ledger/` is empty. `confirm/README.md` still says the `confirm-run` workflow is "to be added", though `.github/workflows/confirm-run.yml` exists. | as listed |
| I5 | **No shared estimator layer in terrain.** | 88 explore scripts, 40,713 lines, each with its own `fit`, `power`, `summarize` and `build_results`. Forks load their parent by file path with `importlib`. RD, randomisation inference and Poisson are re-implemented per script (only `terrain.poisson.fepois` is shared). | `explore/0042_mayor_main.py:19-42`; `grep '^def '` across `explore/` |
| I6 | **Kill criteria live in two shapes.** | Idea files hold them as prose strings in front matter; campaigns hold them as machine rules. Nothing checks that the two agree. | `research/ideas/0012-incumbency-curse.md` front matter vs `research/campaigns/0014-incumbency-curse/ledger.md` |
| I7 | **The novelty check is shallow and optional.** | Tier 1 is a keyword grep of the repo; tier 3 is model web search, labelled "unverified"; nothing requires identifiers. It ran at campaign-design time. The post-hoc idea that became the main result (0012, created 2026-11-22) had no rival-theory scan until 2026-12-07. | `.claude/skills/campaign-design/references/novelty-check.md`; Schiumerini 2025 first appears in `research/ideas/0037-fiscal-cycle-curse.md` (first commit 2026-12-07) |
| I8 | **Power checks lack the margins the lessons ask for.** | `power.py` has no "MDE at most 0.8 x the smallest effect" margin and no check that base rates come from the rows the model fits. | `src/terrain/power.py:152` (`mde_report`) |
| I9 | **"Numbers only from records" is prose, not a check.** | The paper draft cites run records 28 times but has about 300 decimal numbers; no test links them. `trace` does not exist. | `research/papers/paper1-stage1-draft.md` |
| I10 | **Docs drift in terrain.** | `README.md` "What exists" is dated 2026-11-07 and describes idea 0001 as the lead design. songs already guards this with `tests/test_docs_commands.py` and the learner. | terrain `README.md` |
| I11 | **The campaign engine is coupled to one stack.** | GitHub Actions, the GitHub App, GCS, Workload Identity and herdr. It is good engineering for terrain, but none of it moves to another researcher's laptop. | `src/terrain/campaigns/github.py` (899 lines), `.github/workflows/` |

---

## 4. Drop

Things that should not move into Merton.

| # | What | Why |
| --- | --- | --- |
| D1 | **songs' four R estimator skills, as they are.** | Added in one commit and never changed. `.claude/skills/README.md:14` says the R code is untested and "was not run when these skills were added". songs then decided the next day to run regressions in Python with pyfixest (`docs/decisions/0008-analysis-code-shape.md`, 2026-11-12), and its README says there is "no estimation code" yet. The "diagnostics" are sample counts (`reg-did/scripts/save_outputs.R:112-116`); TWFE gets a warning string, not a refusal (`estimator_twfe_dynamic.R:66`). `BIG_IDEA.md` section 2 calls them proven reusable skills; the repo does not support that. |
| D2 | **Free-text agent notes as the learning mechanism.** | The same builder note was added four times (N019, N021, N024, N027 in `research/agent-notes.md:41-49`), and fix rounds kept happening after it (campaigns 0034: 3, 0036: 5, 0040: 3 in the scoreboard). Replace with K7 and K8. |
| D3 | **The campaign engine and workflow code (about 16,000 lines).** | Too large, too coupled (I11) and too specific to port. Keep its rules (K1, K5, K9, circuit breaker, limits with bounds), and re-derive a small state machine. |
| D4 | **GitHub Actions as the required runtime.** | It made Gabriel the merge bottleneck (lesson 6) and tied research to CI quirks (lessons table, section 4). It can be an optional runner later. |
| D5 | **Prose lessons as memory.** | `research/lessons.md` is 1,184 lines that only a grep can search. Keep the habit (dead ends are results), drop the format. |
| D6 | **Project-specific code.** | `legacy/`, the 46 builders, TSE and IBGE contracts, the RD validity checklist in decision 0017, election coding rules: domain-pack material, not core. |
| D7 | **History files.** | `harness/issue-drafts/`, `BUILD_PLAN.md`, `AUTONOMY_LOG.md`, `harness/reports/`: useful as case-study material for docs, not as product. |
| D8 | **herdr panes and the local planner setup.** | Tied to one machine and one terminal multiplexer, and not in git (`_local/`). |

---

## 5. Lessons cross-check

Status: **confirmed** (the code or records show it), **partly** (true with a correction), **contradicted**, **not visible** (the evidence would be in issues, logs or `_local/`, which I could not read).

### Section 0: the numbers

| Claim | Status | Evidence |
| --- | --- | --- |
| About 1,640 commits, about 700 merged PRs | Confirmed | 1,643 commits; 775 merge commits on main |
| 41 campaigns, 42 ideas, 22 decisions | Partly | 37 campaign folders with ids up to 0041 (gaps at 0021, 0025, 0029, 0031); 42 ideas; 22 decisions |
| 14 dead, 18 parked, 7 promising, 3 exploring | Confirmed (one moved since) | Now 15 dead, 18 parked, 7 promising, 2 exploring |
| "No confirmed finding yet: the first real registration (PR #836) is still waiting" | Partly | No confirmation run ever ran (`confirm/ledger/` is empty), so "no confirmed finding" holds. But idea 0018 **is** registered on main (`confirm/pap/0018-flood-blame.md`, `confirm/specs/0018-flood-blame.yaml`, `src/terrain/registered/r0018/`, commits `b188bf5` and `429ff3b` on 2026-12-04), and the plan calls itself the first registration. 0012's plan is on branch `owner/register-0012-pap`; that this is PR #836 is not verified. |

### Section 1: the ten lessons

| # | Lesson | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Power is the binding constraint; pre-check first | Confirmed | R-POWER at `AGENTS.md:277`; `power.py` first commit 2026-12-05, day 35. The 0.8 margin and the "base rates from the fitted rows" check are recommendations; neither is in code. |
| 2 | Mechanisms are where papers die | Confirmed, with a nuance | Mechanism ideas: 0031, 0040 and 0042 dead; 0014, 0032 and 0037 parked; 0041 exploring; 0013 and 0038 are marked promising. No design-search step exists in code. |
| 3 | Post-hoc drift is the default | Confirmed | R-POSTHOC (`AGENTS.md:284`) and R-RULES (`:289`) exist but are self-reported. Nothing records which outcomes were read on which rows. |
| 4 | Separate the gate from the reading | Confirmed | Campaign 0041 has a realised-MDE kill rule at the main run (`research/campaigns/0041-pix-buys-visible-works/campaign.md:70`, `:339`). That its interval was "far above the bar" is not visible: the campaign has no `report.md` yet. |
| 5 | Advice notes do not change behaviour; code checks do | Confirmed | N019, N021, N024, N027 (`research/agent-notes.md:41-49`); 17 campaigns closed after N019 was added; 7 of them still had fix rounds, 16 in total (scoreboard). songs already built the fix (K7, K8). |
| 6 | The human is the bottleneck | Confirmed | Campaign 0015 took 187.2 hours (scoreboard). Delegation text at `AGENTS.md:258`. The "at most five things" report shape is in `_local/`: not visible. |
| 7 | Permissions break autonomy | Partly visible | `.claude/settings.json` denies `gh pr merge`; `AGENTS.md` says the planner is "launched without project settings". The launch script and self-check are in `_local/`: not visible. |
| 8 | Enforce integrity before counting | Confirmed in design; incident not visible | `restrict()` runs after loading (`src/terrain/explore.py:78-84`). The breach itself is not recorded in any tracked file I found; the lines of `harness/AUTONOMY_LOG.md` that mention `sealed/` all say it was not read. |
| 9 | Literature comes first, not last | Partly contradicted | A literature step existed from 2026-11-07 (the campaign-design novelty check), and campaign 0007's novelty table cited Novaes and Schiumerini (2022) on mayors' incumbency on 2026-11-11 (`research/campaigns/0007-gold-and-the-ballot/campaign.md:339`). The real failure is narrower: the step was optional, searched for "has this been done?" and not for "what else explains this fact?", and was not re-run when the result appeared. Schiumerini 2025 first enters on 2026-12-07. |
| 10 | Human and chat-assistant design errors | Partly visible | Idea 0042's placebo was set and amended on the same day because the reference year fell in a general-election year (`research/ideas/0042-money-for-mayors-who-can-run.md:16`). The other examples are in issues: not visible. |

### Sections 2 to 7: selected claims

| Claim | Status | Evidence |
| --- | --- | --- |
| A fixed RD validity checklist as a decision | Confirmed | `research/decisions/0017-rd-validity.md` |
| The federation coding threat was flagged and not checked | Not visible | Idea 0012 mentions mergers and federations (`research/ideas/0012-incumbency-curse.md:110`); no owner or deadline field exists anywhere. |
| Forks with an envelope; contradiction rule | Confirmed | decisions 0015 and 0021; `src/terrain/campaigns/forks.py` (1,207 lines), `contradiction.py` |
| Registrations pile up; give agents a drafting area | Partly | `harness/drafts/pap-draft.md` and `harness/drafts/specs/` already exist; the register-0012 branches show the pile-up. |
| Run records; numbers only from records | Records confirmed; rule not enforced | See K2 and I9. |
| Stop causes and a separate plumbing log | Confirmed | `closeout.py` `STOP_CAUSES`; `harness/failure-log.md` |
| Spending caps in the hard limits | Confirmed | `AGENTS.md:296` onwards |
| While main is red, nothing merges | Confirmed | `AGENTS.md` ("While `test` fails on main, nothing merges") |
| Data contracts, content-addressed builds | Confirmed | `data/contracts/`, `AGENTS.md` ("Every build's output path hashes...") |

---

## 6. Generalisation map

For each Keep item: is it general already, and what would make it general?

| Keep item | Today | What it takes to make it general |
| --- | --- | --- |
| K1 Kill rules as data | General in shape, specific in field names | A small schema (field, operator, value, says, set_at, confirmed_by) and an evaluator that reads any JSON result. Ship a starter rule library per design family. |
| K2 Run records | General | One record schema for both an estimation run and a data run (terrain's explore record plus songs' row accounting). Written by the library on every call, in any runtime, not only in CI. |
| K3 Row accounting | General | Make it a required field of every record; the library refuses to write a record without it. |
| K4 Sealed split | **Specific**: needs many exchangeable units (5,570 municipalities). | Becomes one of several credibility modes: (a) split sample, where units allow it; (b) registration before any outcome read, as 0018 did; (c) look-logging with a count of specifications tried, for designs that cannot split (one country panel, one shock). The mode is chosen at `init` and recorded. |
| K5 Rules before numbers; post-hoc labels | General as a rule, self-reported today | The data-access layer records which outcome columns were read on which rows. A rule or idea dated after that read is labelled post hoc by code. |
| K6 Power pre-check | Partly general (`power.py` formulas are generic) | Add DiD, event study, IV and FE panel cases; the 0.8 margin; a check that base rates come from the fitted rows. Make it a gate before any build. |
| K7 Rules-to-checks map | General | Ship it with the project template: every project rule names its check or is marked "not checked". |
| K8 Gated learner | General in design, unproven | Keep the ratchet; feed it the ledger's agent-failure entries, not only last week's PRs; measure whether it adds rules. |
| K9 Stop causes | General | Four categories (plumbing, agent, spec, design) are field-independent. |
| K10 Autonomy contract | General | A template: delegation text, hard limits, a human queue, a start-up self-check. Values are per project. |
| K11 Plan names files; protected paths | General for Git projects | Needs a runtime that can enforce it (hooks or a wrapper), not only a prompt. |
| K12 Decision records | General | Template only. |
| K13 Data rules | General in shape | Catalog plus contracts plus a use-restriction field (which models may see the data). Recipes per source are domain packs. |
| K14 "Next time" memory | General | Make it a field of every closed idea and campaign, read back by code before any new proposal on the same question. |
| K15 Writing rules | General | Template text. |

---

## 7. What this means for Merton, in one paragraph

The repositories prove that the **discipline** works: rules set in advance and applied by code, records written by code, cause-attributed stops. They do **not** yet prove three things `BIG_IDEA.md` treats as already built: reusable estimator skills (songs' are untested R), a working confirmation path (never run), and a ledger (spread over eight formats, with logging only inside one workflow). The best pieces to lift are small and general: terrain's kill-rule format and run records, songs' row accounting, rules-to-checks map, ratcheted learner and "next time" field. The large pieces (campaign engine, workflows, builders) should stay behind.
