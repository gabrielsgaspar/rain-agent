---
name: campaign
description: Draft, run and close a Rain campaign (rain campaign draft, run, fork, step-done, close) - an approved plan of power checks, specifications and data tasks for one idea, with kill rules set in advance and a budget. Use in a Rain project when asked to plan or run the work on an idea, to continue a campaign, or to write its close-out.
---

# Campaigns with Rain

A campaign is one file, `campaigns/<slug>.toml`: the idea, ordered steps (power check,
estimate, or a data task in words), kill rules per step, a budget, and a fork envelope.
A person approves it; Rain runs it, stops where the rules say, and records everything.

Evidence status: unit tests on synthetic data with a fake backend
(`tests/unit/test_campaigns.py`) and an end-to-end example with R
(`examples/campaign-fe-rd/`). Not yet compared against a plain prompt.

## Which request is which

- **"Run this spec", "make this plot", one step**: not a campaign. Use `rain estimate`,
  `rain power` or the plot code; it is recorded as usual.
- **"Work on this idea", several steps, or anything unattended**: a campaign.

## Draft (any agent may)

1. `rain idea show <id>`: the question, SESOI and source, kill rules, datasets. If the idea
   has no SESOI with a source, ask the researcher; never pick one.
2. `rain campaign draft <id> [--slug <slug>]` writes the template, filled with what the
   ledger knows (earlier specs on the outcome, earlier "next time" items). It never
   overwrites a file.
3. Edit the file with the researcher: the steps in order, each kill rule's threshold and
   where it comes from, the budget, and the fork envelope. **Thresholds come from the
   researcher, a power calculation, or a published number, never from a result.**
   Estimate rules read the backend's results (`estimates.<term>.se`, `rows.out`, `n_obs`);
   power rules read `power.*` and must have `reads_outcome = false`.
4. Tell the researcher what to run: `rain campaign approve campaigns/<slug>.toml`.
   **You cannot approve.** Rain refuses an agent, and an approved file cannot be edited:
   any change needs a new approval.

## Run (explorer)

- `rain campaign run <slug>` runs the steps in order from where the campaign stands. Exit
  code 0: every step done; 3: waiting for a data task; 2: stopped.
- **A data task** is not run by Rain. Do it (or ask the researcher), then
  `rain campaign step-done <slug> <step> --note "what was done, where it is"`, and run again.
- **A stop** is final when a kill rule is met (`design`), a rule cannot be read, the kernel
  refused the step, or the budget ran out (`spec`). Report it; do not work around it. A
  `plumbing` stop (R missing, backend failed) can be retried after the fix.
- **A fork** varies a step that has run, inside the envelope only:
  `rain campaign fork <slug> <step> --set controls='["x1"]'`. It inherits the step's
  rules, counts against the budget, and never stops the plan. Outside the envelope it is
  refused: put the idea in the close-out's "next time" instead.
- `--unattended` needs `unattended.enabled = true` in rain.toml and the approved file
  unchanged. An unattended run cannot add steps, change rules, add ideas or start another
  campaign (floor rule 5).
- `autonomy.level` 0: `run` is refused; only draft. Level 2: `--commit` commits the new
  ledger entries and outputs, on an `explore/...` branch only.

## Close

`rain campaign close <slug> --next-time "..." [--next-time ...] [--decision "..."] [--meaning "..."]`

- `--next-time` (required): what the next campaign on this question must try or avoid.
  Later drafts and proposals read it back, so be specific: a column, a window, a design.
- `--decision`: at most five, most important first; Rain appends its own (idea status,
  unexplained differences, steps not run, referee review) up to five.
- The report (`campaigns/<slug>-report.md`) copies every number from the ledger. Do not
  rewrite or round its numbers. Two runs that disagree are listed as unexplained
  differences, never averaged.

Then ask for the referee: it reviews the report before any idea is proposed.

## Do not

- Do not edit an approved campaign file, a ledger file, or a generated step file in
  `outputs/rain/campaigns/`.
- Do not rerun a campaign under a new slug to get past a stop.
- Do not move the idea's status yourself after a close-out; it is in "decisions for you".
