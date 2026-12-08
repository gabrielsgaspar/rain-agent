# Phase 2 review: reference patterns

Date: 2026-12-08. Reviewer: Claude. Scope set at Gate 1 (C2): the four reference repositories in the kickoff, the Claude Code plugin documentation, and two economics pipelines, HLER and Schwartz, Andrews and Shapiro.

## How this review was done, and its limits

- Repositories: shallow clones of `main` on 2026-12-08: Hermes Agent at `75f6e9c2`, Pi at `902cd68`, Matt Pocock's skills at `b2fb441`, gstack at `494c06d`, HLER working papers at the default branch. Paths below are relative to each repository root.
- I read documentation and selected source files. I ran none of their code. When a claim rests on a project's own documentation and not on code I read, I say "per its docs".
- gstack's performance numbers (for example "review caught 78.9% of planted bugs") are the project's own published evals. I did not check them.
- The Claude Code plugin pages were read on the web on 2026-12-08. The hooks page was long, and I read only its first 100,000 characters.
- Research has different risks from coding. Throughout, I judge each pattern against three of them: **specification searching** (an agent tries variants until one "works"), **hallucinated citations**, and **restricted data** reaching a model it should not.

---

## 1. Hermes Agent (Nous Research)

**Problem it solves.** A general personal agent that remembers you, turns what it worked out into reusable skills, and runs on a schedule and over chat apps. Its design goal is an agent that gets better at *your* tasks with use, without you curating anything.

### 1.1 How skills are created and revised from experience

- **Who writes.** The agent creates, patches and deletes its own skills with a `skill_manage` tool (`website/docs/user-guide/features/skills.md:607-668`). Skills follow the agentskills.io standard and live in `~/.hermes/skills/`.
- **When.** A background review forks the agent after a turn and asks "should any skill or memory be saved or updated?" (`agent/background_review.py:1-6`). The skill nudge interval defaults to 10 (`agent/agent_init.py:1196-1198`, config key `skills.creation_nudge_interval`).
- **What it is told.** The review prompt says: "Be ACTIVE — most sessions produce at least one skill update... A pass that does nothing is a missed learning opportunity" (`agent/background_review.py:532-535`). Its trigger signals include the user correcting style or workflow, and frustration such as "just give me the answer" (`:540-549`). It is told to patch any loaded skill that "turned out to be wrong" (`:550-551`), whoever wrote it, unless the user locked it.
- **Shape of a skill.** "Lessons, not logs": no incident narration, no PR numbers, no dates; the rule must stand without the story (`skills.md`, "What a skill entry looks like"; `background_review.py:477` onwards). A linter warns about incident-log shape but never blocks.
- **Gate.** `skills.write_approval` defaults to `false` (write freely). When `true`, every write is staged under `~/.hermes/pending/skills/` and reviewed with `/skills pending`, `/skills diff`, `/skills approve` (`skills.md:669-702`). The gate does not cover edits made through the generic file tools or the terminal. A user can lock a single skill (`curator.md`, "Locking a skill").
- **Curator.** A maintenance pass runs after 7 days and 2 idle hours: deterministic `active → stale → archived` transitions by use count, plus an optional LLM consolidation pass that is **off by default** (`website/docs/user-guide/features/curator.md:17-47`). Every skill mutation is appended to a JSONL ledger with actor (`curator`, `agent`, `user`), action, evidence, and before/after file hashes, with single-entry rollback (`curator.md:156-186`). The ledger "is telemetry, never a gate": if writing it fails, the change still goes through.

### 1.2 How memory is curated

- Two small files injected into every session as a frozen snapshot: `MEMORY.md` (2,200 characters) and `USER.md` (1,375 characters) (`website/docs/user-guide/features/memory.md:11-58`). A full store returns an error, and the agent must consolidate before it writes again. There is no silent dropping.
- Everything else is recall, not memory: all sessions are stored in SQLite with full-text search, and `session_search` returns raw messages with no summarising (`memory.md:235-262`).
- `memory.write_approval` defaults to `false`; when `true`, background saves are staged for `/memory approve` (`memory.md:329-370`). A staged patch is pinned to the exact entry it targets and is refused if that entry changed.

### 1.3 How scheduling works

- Cron jobs run in isolated agent sessions, ticked every 60 seconds by a gateway daemon (`website/docs/user-guide/features/cron.md:439-455`).
- By default a scheduled agent **cannot** create, edit or remove jobs; `cron.allow_agent_scheduling` opts in (`cron.md:402-437`).
- A recurring job that fails 3 times in a row gets a review nudge to fix, pause or remove it (`cron.md:532-548`).

### 1.4 How each should change when the thing learned could be a p-hacking habit

The core problem: Hermes learns from **what the user reacted to**. In research, the strongest reaction comes from the result. "Drop the controls, the estimate becomes significant, the user is pleased" looks exactly like a workflow correction to Hermes's review prompt. A learning loop that is told inaction is a failure will learn that.

| Hermes mechanism | Merton change | Why |
| --- | --- | --- |
| Writes freely by default; "be active" | **Propose only, always staged.** No setting turns the gate off. "No change" is a normal outcome of a review. | Research habits can be p-hacking habits (`BIG_IDEA.md` principle 5). The default must be the safe one. |
| Learns from the whole conversation | **The learner is blind to results.** It reads process records (stops, failures, row counts, fix rounds, data-source breaks), not estimates, p-values or which run "worked". | If the learner never sees outcomes, it cannot learn to chase them. This is the single most important change. |
| Any lesson can become a skill | Split proposals into two kinds. **Procedural** (how to clean TSE data, how to call an estimator) can become a skill after tests. **Inferential** (which sample, control, window, threshold or outcome) never becomes a skill; it becomes a draft decision record for the human. | Inferential defaults are exactly where specification searching lives. |
| "Lessons, not logs": no dates, no PR numbers | **The opposite.** Every rule in a skill cites the ledger entries that justify it and the date. | In research, provenance is the point. A rule with no evidence cannot be audited by a referee. |
| Patch a skill that "turned out wrong" mid-session | Method skills are **versioned**. Each run records the skill version it used. A revision made while an idea is active is flagged "post-result", and runs under the new version count as new specifications in the ledger. | Changing the method after seeing data is the forking-paths problem. |
| Promotion is immediate | Promotion needs a **golden test on synthetic data with a known effect**, 3 or more successful uses (`BIG_IDEA.md` section 7), and human approval. | A procedure that cannot recover a planted effect is not a method. |
| Always-on memory can hold anything | Memory holds **facts and decisions only**: never estimates, never anything from a sealed sample or restricted data. Results stay in the ledger, where they are queried, not injected. | Results in always-on memory prime every new idea toward the known answer, across sessions. |
| Mutation ledger is telemetry; fails open | The skill and memory ledger is **part of the gate**: if it cannot be written, the change is refused. | Honest records are the product. |
| Cron may let agents schedule agents | Unattended runs work through a **fixed, pre-approved list of ideas with a budget**. A scheduled agent cannot add ideas, change rules, schedule jobs or touch confirmation data. A stop pauses the job; it does not retry into a new variant. | Unattended scope growth is specification searching. |

**Adopt from Hermes:** staged writes with `pending / diff / approve` (as the only mode), the mutation ledger with actor and before/after hashes, bounded always-on memory with an explicit "full" error, raw full-text recall instead of summaries, per-item lock, the failure-streak nudge, and deterministic staleness before any LLM consolidation.

**Avoid:** the free-writing default and its "be active" prompt; learning from user frustration; "lessons, not logs"; LLM consolidation that rewrites method skills; agent-managed scheduling.

---

## 2. Pi (pi-mono)

**Problem it solves.** A minimal agent harness that you extend rather than configure. The core "skips features like sub-agents and plan mode" (`README.md`); everything else comes from extensions, skills and packages, across many model providers.

**Patterns worth adopting**

- **Blocking events in a small core.** Extensions subscribe to lifecycle events; `tool_call` fires before a tool runs and can return `{ block: true, reason }` or rewrite the tool's input (`packages/coding-agent/docs/extensions.md:973-1014`). This is the cleanest separation of "harness" and "policy" in the set.
- **Append-only JSONL sessions as a tree.** Every entry has `id`, `parentId` and `timestamp`, so a branch is a new child, not a new file (`packages/coding-agent/docs/session-format.md:1-62`). A specification history has the same shape: a fork of a specification is a child of the run it varies. I will use this in ADR 0002.
- **A machine-readable event stream.** `pi --mode json` writes strict JSONL to stdout and diagnostics to stderr (`packages/coding-agent/docs/json.md`). An unattended runner can be tested against the stream, not against a terminal.
- **Skills by the Agent Skills standard**, with warnings rather than failures for odd fields (`packages/coding-agent/docs/skills.md`).

**Avoid for our use case**

- Building on Pi as Merton's runtime in v0. It is TypeScript; most of our users write R, Stata and Python. Its user base among researchers is small. This is the Phase 3 question; I only note it here.
- "Ask Pi to build what you want": in research, a self-built harness feature is unreviewed method code.

---

## 3. Matt Pocock's skills

**Problem it solves.** Small, composable engineering skills that work in several agents, without a framework that "owns the process". It shows how to ship one skill set to Claude Code, Codex, Copilot and Gemini from one repository (`README.md`, installation section).

**Patterns worth adopting**

- **A per-repo setup skill.** `skills/engineering/setup-matt-pocock-skills/SKILL.md`: explore what exists, present findings, then one section and one answer at a time, recommended answer first, then write config files. `disable-model-invocation: true` means only the user starts it. This is the shape of `merton init`'s interview.
- **Hard versus soft dependencies on setup.** Skills that are wrong without config say so in one line; skills that are only less sharp degrade quietly (`.agents/adr/0001-explicit-setup-pointer-only-for-hard-dependencies.md`).
- **Recorded rejections.** `.out-of-scope/` holds one file per rejected idea and why, and `SCOPE.md` admits a change only with an "observed failure" from a real session. This is a project-level kill-criteria file; Merton's dead ideas can use the same shape.
- **Plugin packaging, with its sharp edges written down.** `.claude-plugin/plugin.json` lists each shipped skill by path; `.claude-plugin/marketplace.json` makes the repo its own marketplace. ADR `.agents/adr/0002-ship-as-a-claude-code-plugin.md` records that the Codex manifest accepted only one skills path (as of that ADR), and that symlinks were dropped on install. Merton should use a flat `skills/` folder of shipped skills from day one.
- **A frontmatter check in CI** with the same YAML parser the installer uses (`scripts/check-frontmatter.mjs`).

**Avoid for our use case**

- "Prompt-driven, not deterministic" setup for anything that sets credibility rules. The interview can be a skill; writing the split, the credibility mode and the data rules must be done by kernel code that the skill calls.

---

## 4. gstack (Garry Tan)

**Problem it solves.** Role-based workflow skills run in a fixed order (office hours, plan reviews, review, QA, ship) so agent-written code can be trusted. Its distinctive move is to test each skill against the same model with no skill, and delete skills that lose.

**How skills state prerequisites, outputs and stop conditions.** Mostly in frontmatter and prose:
- Order: descriptions say "Use before /plan-ceo-review or /plan-eng-review" (`office-hours/SKILL.md.tmpl`).
- Inputs from memory: frontmatter declares structured `context_queries` the skill runs first, such as prior sessions for this repo (`office-hours/SKILL.md.tmpl`, `gbrain:` block).
- Stop conditions: a "Hard gate" sentence at the top, such as "manage learnings only. Make no code changes" (`learn/SKILL.md.tmpl`).
- Tools: an `allowed-tools` list per skill; guard skills attach `PreToolUse` hooks in frontmatter (`careful/SKILL.md.tmpl`).
- Skill files are generated from `SKILL.md.tmpl` with shared preamble sections (`package.json`, `gen:skill-docs`).

**Patterns worth adopting**

- **Evidence status per skill, and delete what loses.** Each skill is marked helps, no difference, hurts, safety or untested (`docs/skills.md:45`); skills that lost to a plain prompt are removed and listed with their numbers (`docs/cut-skills.md`). For Merton: every estimator skill shows its golden-test status, and every workflow skill shows whether it beat a plain prompt.
- **Gate integrity.** `review/gate-integrity.md` and `bin/gstack-gate-diff` flag diffs that relax a test, a CI config, a snapshot or a golden file, and ask one question: does this relaxation silence the failure it was added for? The tool lists and tags; a person decides. Merton needs exactly this for kill rules, thresholds, sample filters and golden tests. It generalises terrain's rule that an instruction which loosens a kill rule always loses (terrain decision 0021).
- **Codify a successful procedure into tested code.** `skillify/SKILL.md.tmpl` turns a working flow into a script, a test and a fixture, runs the test in a temp folder, and asks before committing. This is the right promotion path for procedural skills.
- **Structured learnings with a source.** `bin/gstack-learnings-log` writes type, key, insight, confidence and source; across projects, only `user-stated` learnings appear (`learn/SKILL.md.tmpl:39-42`). Merton's memory should keep that split between what the researcher said and what an agent inferred.
- **Context cost is measured** (`docs/context-bill.md`): a small default set of skills is loaded, the rest on demand.

**Avoid for our use case**

- Crew-scale autonomy measured in merged PRs (`capy/`). In research, throughput of attempts is not a success measure; terrain's lessons say it produced nulls faster than papers.
- Auto-fixing findings during review. In research, a reviewer that "fixes" a specification is a second analyst making unlogged choices. The referee reports; it does not edit.
- Skill files generated from templates with large shared preambles: more moving parts than a part-time project should own.

---

## 5. Claude Code plugins (documentation)

**Problem it solves.** One installable unit for skills, subagents, hooks, MCP servers, executables and user configuration, distributed through marketplaces.

**Facts that matter for Merton** (from the docs pages, read 2026-12-08):
- Manifest at `.claude-plugin/plugin.json`; only `name` is required. Components: `skills/`, `agents/`, `hooks/hooks.json`, `.mcp.json`, `bin/` (put on the shell's PATH), monitors, `userConfig` (with `sensitive: true` stored in secure storage).
- `${CLAUDE_PLUGIN_DATA}` survives updates; the right place for a virtual environment or an R library.
- The docs say: "If a rule must hold every time... add it to the plugin as a hook rather than a skill."
- **But hooks are a backstop, not a guarantee.** Per the hooks reference: hooks fail open on error or timeout unless `"onFailure": "block"` is set; `disableAllHooks` turns them off; matchers are per tool, so a hook on `Edit|Write` does not see a file written through `Bash`. `PreToolUse` can deny (exit code 2 or `permissionDecision: "deny"`).
- A cloud session does not load the plugins from local settings; plugin monitors do not start under `-p`. claude.ai and Cowork do not install a plugin with a top-level `bin/`.

**Consequence.** BIG_IDEA principle 1 is right: the ledger must live in a library the analysis code calls, with hooks only as a second line. The docs confirm a hook cannot carry the integrity promise alone.

---

## 6. HLER (Zhu, Wang; Zhu, Wang and Zhang)

**Problem it solves.** A gated multi-agent pipeline for empirical economics (data audit, profiling, hypothesis generation, analysis, drafting, automated review) that keeps human judgement at fixed points.

**Evidence that matters for Merton** (arXiv 2603.07444; arXiv 2606.12848):
- Dataset-aware question generation gave feasible questions in 87% of cases against 41% unconstrained.
- In 200 main runs on four datasets with Claude Sonnet 4.6, critical failures fell from 72% (unconstrained) to 16% (HLER).
- The ablation (20 runs per cell, which the authors call exploratory): full HLER 0.20; without human gates 0.35; **without deterministic data processing 0.45**; without both 0.70. Deterministic data handling mattered more than the gates.
- The most common unconstrained failures were hallucinated references and fabrications (21 of 72), then interpretation inconsistencies, infeasible questions and identification failures. The taxonomy has **no specification-search category**, so it cannot say whether gates reduce it.
- Identification remains the hardest dimension: 35% of constrained runs still fail it.

**Code.** The released repository (`github.com/maxwell2732/hler-working-papers`) holds 33 generated working papers (PDF and Markdown) and 15 R scripts, which the paper describes as sample construction and estimation code. I found no pipeline code to reuse.

**Adopt:** dataset-aware feasibility before ideation; deterministic data processing as a first-class layer; "a research harness rather than an autonomous AI scientist" as framing.
**Avoid:** generating full manuscripts; it is out of scope for the MVP and it is where fabricated references concentrate.

---

## 7. Schwartz, Andrews and Shapiro (NBER w35782)

**Problem it solves.** An LLM workflow that reproduces, improves and extends published economics articles from their replication packages, at scale.

**Evidence and design** (NBER page; the authors' PDF dated 23 September 2026):
- 4,452 replication packages from five journals; discrepancies flagged in 3,460 articles or appendices; more than tenfold speed-ups in 496; extensions in 923.
- Each discrepancy goes to an **adversarial agent tasked with overturning it**, and is re-run in the original software where possible.
- Sensitivity: the 5 most influential units (by a linear-influence approximation) are removed one at a time and the estimate recomputed.
- Extensions must add no assumption beyond the original article; an adversarial agent hunts for unstated assumptions; a second one argues the extension is not useful. The paper describes no guard against searching across many candidate extensions.

**Code.** The paper calls the workflow open source but gives no repository; the authors' PDF says it will be released. Code: unverified.

**Adopt:** the adversarial "overturn this" referee for every flagged result; influence-based drop-k sensitivity as a standard diagnostic in estimator skills; "no new assumptions" as a rule for any agent-proposed extension.
**Avoid:** treating an extension count as success. In Merton every candidate extension is a specification and is counted in the ledger.

**Note for the strategy memo.** The memo says to "adopt as components" the open pipelines. Today neither HLER nor this workflow has reusable pipeline code public. They are evidence and design references, not components.

---

## 8. Summary across references

| Theme | Best reference | Merton version |
| --- | --- | --- |
| Gated learning | Hermes `write_approval` + curator ledger; songs weekly learner | Always staged, learner blind to results, ledger as part of the gate |
| Promotion of a learned procedure | gstack `skillify` | Script + golden test + fixture, run, then human approval |
| Proof that a skill helps | gstack evidence status, cut list | Golden-test status per estimator; plain-prompt eval per workflow skill |
| Stopping agents from loosening checks | gstack gate integrity | Gate diff on kill rules, thresholds, filters, golden files |
| Enforcement | Pi blocking events; Claude Code hooks | Library first; hooks only as a backstop |
| Specification history | Pi JSONL session tree | Ledger entries with `id` / `parent_id` |
| Setup interview | Pocock setup skill | `merton init`: skill interviews, kernel writes |
| Recorded rejections | Pocock `.out-of-scope/` | Dead ideas with their kill rule and evidence |
| Feasibility and data | HLER | Dataset-aware feasibility before any idea is ranked |
| Adversarial checking | Schwartz–Andrews–Shapiro | A referee that tries to overturn each result; drop-k sensitivity |
