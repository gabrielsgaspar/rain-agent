# ADR 0002: The ledger — entry schema, storage, append-only rules and `trace`

- Status: **accepted** 2026-12-08 (Gate 3: H1, I1, J1, K1, L1)
- Date: 2026-12-08
- Depends on: ADR 0001 (the kernel is the only writer); decisions B2 (credibility modes), E1, F2 (learner visibility)

## Context

Phase 1 found the "ledger" spread over at least eight formats in terrain and songs, with no shared ids, and with "has this been tried?" answered by a keyword search (`01-our-repos.md`, I1). The best working parts were terrain's run records and campaign ledgers (a kill rule, its field, the observed value) and songs' run records (rows dropped by reason, written only by code).

The ledger must also support three things neither repo had:
1. **Which outcomes were read, on which rows** (B2). Without this, post-hoc labels are self-reported and look-logging mode cannot count looks.
2. **A results-blind view** for the learner (F2).
3. **`trace`** from a number in the paper back to code, data version and entry.

## Decision

### 1. Storage

- **One JSON file per entry**: `ledger/entries/<YYYY>/<MM>/<id>.json`, committed to the project's Git repository. One file per entry merges cleanly when two branches or two workers add entries at once. A single JSONL file would conflict.
- **Ids are ULIDs**: sortable by time, unique without coordination.
- **Canonical form**: UTF-8, keys sorted, no trailing spaces. The entry carries `body_sha256`, the hash of its canonical body.
- **No data in the ledger**: only dataset ids, content hashes, column names and counts. Never rows, never values from restricted data, never anything from a sealed sample beyond counts.
- **Large outputs** (tables, figures, full results files) stay in the project's `outputs/` folder; the ledger stores their path and SHA-256.
- **A query index** (SQLite or DuckDB) is built from the files by `rain index`. It is ignored by Git and can always be rebuilt. The files are the record; the index is a cache.
- **JSON Schemas** for every entry type ship in the kernel (`rain/schemas/`). `rain verify` validates every entry.

### 2. Append-only rules

1. The kernel never opens an existing entry file for writing. Corrections are new entries with `supersedes: [<id>]`.
2. `rain verify` (run in CI and by a pre-commit hook) fails if any file under `ledger/entries/` was modified or deleted after its first commit, using `git log --diff-filter=MD`, or if any `body_sha256` does not match. Git history is the tamper evidence; no custom hash chain is needed.
3. Superseded entries stay visible. `list` and `trace` show the latest version and say that earlier ones exist.
4. If the ledger cannot be written, the action that needed it is refused (the opposite of Hermes's "telemetry, never a gate").

### 3. The envelope (every entry)

```json
{
  "schema": "rain.ledger/1",
  "id": "01JF3Q8Z5T9V2K7M4N6P1R3S5W",
  "type": "run",
  "created_at": "2026-12-08T10:15:02Z",
  "actor": {"kind": "agent", "name": "explorer", "runtime": "claude-code", "model": "claude-opus-5-5", "session": "..."},
  "project_commit": "c212199...",
  "kernel_version": "0.1.0",
  "parent_id": "01JF3Q...",
  "supersedes": [],
  "links": {"idea": "01JF2...", "spec": "01JF3..."},
  "visibility": "process",
  "body": { },
  "body_sha256": "..."
}
```

- `actor.kind` is `human`, `agent` or `kernel`. A human decision records the person's words where they matter (terrain's delegation pattern).
- `parent_id` gives lineage, as in Pi's session tree: a variant of a specification is a child of the specification it varies, so forks form a tree you can count.
- `visibility` is `process` or `outcome`. Any entry or field that holds an estimate, a standard error, a p-value or a statement about which way a result went is `outcome`. The learner's view drops every `outcome` field (F2). The schema marks those fields, so this is not left to the writer.
- `origin` (optional) marks an entry imported from a record that existed before the ledger: `{path, date, date_kind, sha256}`. `created_at` stays the time of writing; `origin.date` is the record's own date, as the record states it. `rain list` shows that date, marked `*`.

### 4. Entry types

v0 means the type ships in the MVP.

| Type | v0 | What it records (main body fields) |
| --- | --- | --- |
| `idea` | yes | question; claim; prediction with sign; design family (DiD, FE, event study, RD, IV); credibility mode; `sesoi` (smallest effect size of interest) with its source; `kill_rules` (list of rules, below); `kill_criteria_text` (prose criteria from an imported record; never applied by code); datasets; closest papers (literature-check ids) |
| `status_change` | yes | target id; from; to (`proposed`, `exploring`, `promising`, `parked`, `dead`, `registered`, `confirmed`, `rejected`); reason; `triggered_by` (a rule id or a human) |
| `spec` | yes | idea id; estimator; backend and version; skill version; outcome, treatment, controls, fixed effects, clustering; sample filters (only on fields declared predetermined); dataset ids and hashes; `label` (`exploratory`, `main`, `confirmatory`); `post_hoc` (set by the kernel, see 5); kill rules in force, each with the time it was set |
| `read` | yes | dataset id and hash; columns read, each with its role (`outcome`, `treatment`, `covariate`, `id`, `other`) from the dataset registry; row scope (`exploration`, `confirmation`, `all`, `registered`); row count; purpose (`count`, `power`, `balance`, `estimate`, `export`); the spec or run it served. **Written only by the data-access layer.** |
| `run` | yes | spec id; `kind` (`estimate`, the default, or `data`); script path with its file hash, or with the commit it ran at; start and end; status (`ok`, `failed`, `killed`); seed; environment-lock hash; rows in, rows out and rows dropped by reason; diagnostics that do not use the outcome (`process`); estimates, standard errors and intervals (`outcome`); each kill rule as field, operator, value, observed value and met (yes or no); outputs with hashes; cost |
| `data_source` | yes | dataset id; origin (URL or DOI); version or download date; content hash; licence; `use_restriction` (`public`, `licensed`, `restricted`; unclassified counts as restricted); allowed model destinations; column roles; known problems |
| `data_issue` | yes | dataset id; what broke (truncation, wrong crosswalk, changed codes); how it was found; rows affected; fix or workaround |
| `agent_failure` | yes | role (optional); cause category (`plumbing`, `agent`, `spec`, `design`: terrain's four); what happened, in one line; how it was caught; whether it repeated (links to earlier entries with the same cause) |
| `decision` | yes | what was decided (registration, unblinding, marking a spec as main, a rule change, a delegation); by whom; quoted words; what it supersedes |
| `literature_check` | yes | idea id; queries run and sources (OpenAlex, Semantic Scholar); retrieved works **with identifiers only** (DOI, OpenAlex id or Semantic Scholar id) and retrieval time; verdict per part of the idea (`explored`, `partly`, `new`); a rival-explanations list. A claim without an identifier cannot be stored. |
| `artifact` | yes | a table, figure or single number used in the paper; file path and hash; the run ids that produced it; for a number, the key used in the paper |
| `skill_change` | yes | proposal, approval or rejection of a skill or memory change; kind (`procedural` or `inferential`; inferential ones become `decision` drafts, never skills); before and after hashes; evidence (entry ids); golden-test result |
| `registration` | v0.2 | the pre-analysis plan and spec hashes, frozen code commit, the shuffled-run result, the unblinding decision |

**A kill rule** (inside `idea` and `spec`), from terrain's format:

```json
{"id": "k3", "field": "power.mde", "op": ">", "value": 0.20,
 "says": "The design cannot detect a swing of 0.20.",
 "set_at": "2026-12-08T09:00:00Z", "set_by": {"kind": "human", "name": "gabriel"},
 "reads_outcome": false}
```

`reads_outcome` separates gate rules (power, balance, counts: allowed before any outcome is read) from reading rules (compare the interval with the bar). That keeps lesson 4's split between the gate and the reading.

### 5. Rules the kernel applies from the entries

- **Automatic post-hoc label.** A spec, a kill rule or a SESOI is `post_hoc: true` if it was created after a `read` of the same outcome column on overlapping rows. People do not self-report this.
- **Specification count.** For each idea and outcome, the kernel counts specs and runs by label and by row scope. In look-logging mode, every estimate is shown with "1 of N specifications run on these rows".
- **Gate integrity** (Gate 2, adopt 4). A spec or rule that loosens an earlier kill rule's threshold, widens a sample filter or drops a golden test is flagged for a human, and cannot reach `main` without a `decision` entry.
- **Learner view.** `rain ledger --view learner` returns `process` fields only.

### 6. `trace`

1. Every table, figure or paper number is written through the kernel (`rain export`), which records an `artifact` entry. Numbers go to a generated macro file (for LaTeX, `\newcommand{\mNumKey}{0.143}`; a plain CSV of keys and values for Word users). The paper cites the key, never a typed number.
2. `rain trace <key | file | hash>` walks back: artifact → run → spec → reads → data sources → idea. For each step it prints the code commit, the data hash, the label, the post-hoc flag, the row scope, the specification count, and any `supersedes`. It warns if any link is post hoc, exploratory, superseded or from a data source with an open `data_issue`.
3. `rain check-paper` finds decimal numbers in the paper's source that are not macro keys, so typed numbers are found automatically (terrain kept this as prose only; Phase 1, I9).

### 7. What the MVP CLI exposes

`rain log` (for researchers' own scripts; it writes a `run` with `actor.kind = human` and marks it as not kernel-mediated), `rain list`, `rain mark-main` (a `decision`; needs a human), `rain kill` (a `status_change` with a reason), `rain trace`, `rain verify`, `rain index`.

## Consequences

- Plain files in the repo (BIG_IDEA principle 6). Readable without Rain, diffable, portable.
- The `read` entry is the new idea, and the one most likely to be wrong in practice. It only covers data that goes through the kernel. Its coverage must be shown, not assumed (ADR 0001, Consequences).
- Many small files. A project like terrain (about 180 run records, plus specs and reads) would have perhaps 1,000 to 3,000 entries; that is fine for Git. songs-scale collection records (2,725 so far) suggest data runs might need batching later.
- Schema changes need a version bump and a migration that writes new entries rather than editing old ones.

## Changes after acceptance

**2026-12-08, from the research-terrain import** (research-terrain PR #1017). Every change is additive or loosens a requirement no floor rule rests on, so every existing entry stays valid: the schema stays `rain.ledger/1` and no migration is needed.

1. Envelope: optional `origin`, so imported history keeps its own path and date outside the body.
2. `agent_failure.role` is optional: terrain's failure log names a cause, not a role.
3. `run.script` needs `path` and either `sha256` or `commit`: a past run is pinned by the commit it ran at, not by hashing today's file. `rain.log_run` takes `script_commit`, `ended_at` and `origin`; with `origin` it stamps no `ended_at` of its own.
4. `run.kind`: `estimate` (default) or `data`, so acquire and build runs have a home.
5. `idea.kill_criteria_text`: prose kill criteria, kept apart from `kill_rules`, which code applies.

**2026-12-08, from milestone M3.** All additive; the schema stays `rain.ledger/1`.

6. `read.purpose` adds `split`: the read `rain split` makes of the unit and strata columns.
7. `spec.row_scope`: the rows a spec runs on. Specs written before M3 have none and ran on all rows.
8. `idea.outcome` and `idea.post_hoc`. An idea with no outcome is labelled against any outcome read (the kernel assumes the worst).
9. Kill rules gain `post_hoc`, set by the kernel. A rule's `set_at` is when the kernel first recorded it (in this entry or a related earlier idea or spec); a different time the writer gave is kept as `set_at_claimed`. Without this, a writer could backdate a rule past a read.
10. `data_source.path` and `data_source.predetermined`; `column_roles` maps each role to its columns.
11. A split is a `decision` of kind `split` (ADR 0003).

**2026-12-08, from the hardening pass (`hardening-1`).** Additive; the schema stays `rain.ledger/1` and no migration is needed.

12. Envelope: optional `entry_sha256`, the SHA-256 of the canonical JSON of the whole entry without `body_sha256` and `entry_sha256`. `body_sha256` covers only the body, so `actor`, `created_at`, `links`, `parent_id`, `supersedes`, `visibility` and `origin` were protected only by Git history. New entries carry `entry_sha256`; `rain verify` checks it when present. Entries written earlier have none and stay valid (their envelope is still protected by Git history only). Like `body_sha256`, it is detection, not proof: someone who edits an entry and recomputes both hashes is caught only by the Git-history check in section 2.

**2026-12-08, from milestone M4 (the power gate).** Additive; the schema stays `rain.ledger/1` and no migration is needed.

13. `run.kind` adds `power`: a power check from `rain power`. Its body has a `power` object (method, inputs used, SE, MDE, SESOI, margin, the bar `margin x SESOI`, `passed`, and `basis`: the rows the MDE describes). Its one kill rule, `power.mde > bar`, has `reads_outcome: false`. Only `rain power` writes one: `rain log` and `rain.log` refuse a run of kind `power`, because such a run can open the gate. The power check reads no treatment-outcome contrast, so the `power` object is `process`; the entry as a whole is still marked `outcome`, because `run.kill_rules` is (see "anything wrong" in the M4 pull request).
14. `read.marginal_only`: only the outcome's marginal moments (mean, variance, share of zeros) on the rows the model fits left the kernel. Only `rain.data.marginal_moments` writes it; `rain log` and `rain.log` refuse a read that sets it. Post-hoc labels (section 5) ignore a read that is both `marginal_only` and `kernel_mediated`; look counts and `rain count` keep it. In `register_first` mode such reads are refused.
15. `decision` of kind `power_override`, linked to an idea: a human lets the idea explore without a passed power check. The kernel refuses one written by an agent or the kernel.
16. A `status_change` to `exploring` is refused by the writer (`Ledger.add`, so every route) unless the idea's latest eligible power check passed or a human override exists. In split mode only checks run after the split count: they judge the confirmation part.
17. A split's `decision.details` gains `share_from` when `rain split --share auto` chose the share: the idea and the power run it came from.

Not changed: `decision.by` stays required. Registering, unblinding and marking a spec as main need a named human (floor rule 2), and a decision with no decider cannot show that. An importer that cannot name one writes `unrecorded` and says so in its report.

**2026-12-08, from the regression discontinuity estimator (`rd-estimator`).** Additive; the schema stays `rain.ledger/1` and no migration is needed.

18. `spec` gains optional `running_variable`, `cutoff`, `bandwidth`, `donut`, `placebo_cutoffs` and `predetermined`, written for `estimator = "rd"`. RD covariates are stored in `controls`.
19. The backend results schema (`rain.results/1`) allows `estimates.robustness`, an object of checks that use the outcome and are not a term. The run entry's `estimates` stays `outcome`, so robustness is hidden from the learner with it; RD diagnostics stay `process` and never use the outcome.

**2026-12-08, from campaigns and ideas mode (`campaigns-and-ideas`).** Additive; the schema stays `rain.ledger/1` and no migration is needed. (Items 18 and 19 were numbered 13 and 14 when the M4 and RD branches merged; only the numbers changed.)

20. New entry type `campaign`, written by `rain campaign approve` when a person approves `campaigns/<slug>.toml`: the slug, the file's path and SHA-256, the idea id, the steps (each a power check, an estimate spec or a data task in words, with its kill rules), the budget (`max_steps`, `max_specs`, `max_forks_per_step`, `max_hours`), the fork envelope, and who approved it. `Ledger.add` refuses one whose writer is not a human (every route), and `rain log` and `rain.log` refuse the type outright. A changed file needs a new approval: a new `campaign` entry that supersedes the old one and starts the campaign afresh.
21. Spec, read and run entries written by a campaign carry `links.campaign`, the campaign entry's id. A run also gets `campaign` in its body: `{slug, step, fork}`, where `fork` holds the spec fields a fork changed. A forked spec's `parent_id` is the spec of the step it varies.
22. A kill rule's `set_at` also looks at the linked campaign entry: a rule first recorded in an approved campaign keeps the approval time, so the post-hoc label compares it with reads made before the approval.
23. `decision` kinds `campaign-stop` (written by the kernel: `details` holds the step, the cause, one of plumbing, agent, spec, design, whether the stop is final, and the rule ids, never their observed values), `campaign-step-done` (a data task done, with the note in `words`) and `campaign-close`. `rain log` and `rain.log` refuse any decision kind starting with `campaign-`.
24. `decision.next_time` (a list of text), written with kind `campaign-close`. It is marked `outcome`: the items are free text and may describe results, so the learner never sees them. The close's `details` hold the report's path and SHA-256, the outcome (`complete`, `stopped`, `incomplete`), each step's status, the decisions for the researcher, the `dataset/outcome` pairs and the stop counts by cause.
25. `idea` gains optional `identification` (`source`, `why`), `data_needed` (`name`, `registered`, the latter set by the kernel) and `proposed_from` (a campaign slug). `rain ideas propose` writes all three, with `post_hoc: true`, `parent_id` the campaign entry and `links.campaign`. While `RAIN_UNATTENDED` is set, `Ledger.add` refuses any `idea` (floor rule 5).
26. `rain power` now applies a spec file's `[[kill_rules]]` to the `power` object (they must have `reads_outcome = false`). `power.passed` stays the gate alone; the run's `status` reflects every rule.

## Open points for Gabriel

1. Should `idea` entries replace idea Markdown files, or should the Markdown stay as the human-facing page, generated from entries? I recommend generated pages: one source of truth.
2. Is the macro-key approach acceptable for Word or Overleaf users, or do we need a second route in v0?
