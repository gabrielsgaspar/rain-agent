# Phase 3: review of the parameter table (`BIG_IDEA.md` section 7)

Date: 2026-12-08. Applies decisions A2, B2, E1, F2 and G1 and ADRs 0001 and 0002.

## The main change: a floor that no config can lower

The table treats everything as a setting with a "safe default". Some things must not be settings in v0, because a config that turns them off makes the ledger's promise false while the ledger still looks honest. I propose a **floor**: a short list that is fixed in v0 and printed by `rain status`.

| Fixed in v0 | Why |
| --- | --- |
| Every specification, read and run that goes through the kernel is recorded; if the record cannot be written, the action fails | ADR 0002, append-only rule 4 |
| Registering, unblinding, marking a spec as main, changing a kill rule after it is set, and promoting a skill need a human | `BIG_IDEA.md` principle 2 |
| Agent writes to skills and memory are staged for approval | Gate 2, E1 |
| The learner sees process fields only | F2 |
| Unattended runs cannot add ideas, change rules or start other jobs | Gate 2, reject 3 |
| Unclassified data counts as restricted | `BIG_IDEA.md` principle 8 |
| Literature claims need an identifier | `BIG_IDEA.md` principle 4 |

## Parameter by parameter

| Parameter (BIG_IDEA) | Verdict | Change and reason |
| --- | --- | --- |
| `autonomy.level` (0–3) | **Change** | Keep 0 (suggest), 1 (run in sandbox) and 2 (commit to an exploration branch). **Cut 3** (edit main or paper): writing the paper is outside the MVP, and "never unattended" is already a floor rule. Make unattended running a separate switch, `unattended.enabled`, so "level 2 while I watch" and "level 2 overnight" are different choices. |
| `budget.usd_per_run`, `budget.max_hours`, `budget.max_specs_per_idea` | **Keep, and add two** | Add `budget.model_usage` (a weekly cap on model calls; terrain lost 9 hours to a weekly limit) and `budget.data_gb_per_run` (terrain's BigQuery and bucket caps). `max_specs_per_idea` is the most important of these: it bounds specification searching and feeds the "1 of N" count. Suggested default: 20, with forks counted. |
| `samples.exploration_share`, `samples.holdout_sealed` | **Replace** | Replace with `credibility.mode` = `split`, `register_first` or `look_logging` (B2), plus `split.unit`, `split.strata` and `split.share` for split mode. **Do not default to 70/30.** The confirmation half is where a finding becomes real, and its MDE grows as 1/√share: 1.41× the full-sample MDE at 50%, 1.83× at 30%. Going from 50/50 to 70/30 makes the confirmation MDE 29% larger. Instead, `init` computes the confirmation-half MDE from non-outcome inputs and proposes the largest exploration share that keeps it at or below 0.8 × SESOI. If none does, it says split mode does not fit and suggests `register_first`. |
| `ideas.kill_criteria` | **Keep, and tighten** | Required before exploration, in the machine format of ADR 0002 (field, operator, value, "says", time set, `reads_outcome`). **Add `ideas.sesoi`**, the smallest effect size of interest, with its source. It is required; R-POWER showed nothing else works without it. |
| *(new)* `power.*` | **Add** | `power.target` 0.80, `power.alpha` 0.05, `power.margin` 0.8 (MDE at most 0.8 × SESOI, lesson 1), `power.base_rates_from` = `fit_rows` (base rates from the rows the model fits, lesson 1). The power check is a gate before any data build. |
| `novelty.sources`, `novelty.min_papers_screened`, `novelty.window_years` | **Change** | Keep `sources` (OpenAlex, Semantic Scholar). **Cut `min_papers_screened`**: screening 30 loosely related papers is easy and proves nothing. Lesson 9's failure was not too few papers; it was not searching for *rival explanations*. Add `novelty.rivals_on_result = true`, which re-runs a rival-explanations scan when an idea reaches `promising`. Keep `window_years`, defaulting to none. |
| `data.registry` | **Keep, and add** | Each dataset must also declare **column roles** (`outcome`, `treatment`, `covariate`, `id`, predetermined or not). `read` entries and the post-hoc label depend on them. |
| `models.routing` | **Defer** | One runtime in v0, and agent files already pin a model. Keep a single `models.referee` (a strong model for the referee role). Full routing comes with the second adapter. |
| `skills.promotion_rule` | **Keep, and narrow** | ≥ 3 successful uses + golden test + human approval, as written, plus **procedural only**: inferential lessons become `decision` drafts (E1, F2). Add `skills.evidence_status` to each skill (golden-test status in v0; a plain-prompt comparison by v1, G1). |
| `memory.write_policy` | **Fix, not configure** | In v0: facts and decisions only, no results, no data, staged. A looser policy is a v1 question. |
| `reports.cadence`, `reports.channel` | **Change** | Keep `cadence`. Keep the **file** channel only in v0. Email and Telegram send research content to third parties, which is a data-governance decision. Defer them until the data registry can say what may leave the machine. |
| `repro.env_lock`, `repro.seed` | **Keep, and add** | Add `estimators.backend` (`r` by default; `python` and `stata` once they pass golden tests, per A2), `estimators.stata_path` (optional, auto-detected), and `repro.r_lock` (an `renv` lockfile). |
| *(new)* `delegation` | **Add** | A dated text block of the researcher's own words saying what agents may decide alone, as in terrain's `AGENTS.md`. The planner records "decided under the delegation of <date>". |
| *(new)* `hard_limits` | **Add** | Spending and data caps that no task or skill can override: terrain's hard-limits list, made a config section. |
| *(new)* `trace.paper_source` | **Add** | The folder of the paper's source, for `rain check-paper` (ADR 0002, section 6). |

## Sketch of `rain.toml` for v0

```toml
[project]
name = "example"
credibility_mode = "split"          # split | register_first | look_logging

[split]                              # only in split mode
unit = "municipality_id"
strata = ["state", "population_band"]
share = "auto"                       # chosen at init from the confirmation-half MDE

[power]
target = 0.80
alpha = 0.05
margin = 0.8
base_rates_from = "fit_rows"

[autonomy]
level = 1                            # 0 suggest, 1 sandbox, 2 exploration branch

[unattended]
enabled = false

[budget]
usd_per_run = 10
max_hours = 8
max_specs_per_idea = 20
model_usage_per_week = "plan default"
data_gb_per_run = 50

[novelty]
sources = ["openalex", "semantic_scholar"]
rivals_on_result = true

[estimators]
backend = "r"

[reports]
cadence = "daily"
channel = "file"

[delegation]
text = ""
date = ""
```

The dollar and gigabyte figures above are placeholders for discussion, not researched values.
