---
name: setup-interview
description: Set up a research project for Rain. Interviews the researcher (question, data, design, credibility mode, what would kill the idea), then runs `rain init` and fills RESEARCH.md. Use when someone wants to start using Rain in a project, says "set up rain", "rain init" or "start a new study".
disable-model-invocation: true
---

# Set up a project with Rain

You interview; the `rain` command writes. Never create ledger files, `rain.toml` or the
project folders yourself.

## 1. Look before you ask

Check, silently:
- Is `rain` installed? Run `rain --version`. If not, stop and say: install it with
  `uv tool install git+https://github.com/gabrielsgaspar/rain-agent.git`.
- Is there already a `rain.toml` here or above? If yes, run `rain status` and stop: the
  project is set up.
- Is this a Git repository? If not, say that Rain's append-only check needs Git, and offer
  `git init`.
- What is already in the folder: README, data folders, analysis code, an AGENTS.md.

## 2. Ask, one question at a time, recommended answer first

1. **The question.** What is the economic question, and why would economists care? Ask
   for one or two sentences.
2. **The data.** Which datasets, where they come from, and whether any are licensed or
   restricted. Unclassified data counts as restricted.
3. **The design.** What is compared with what, and why that comparison is credible.
4. **The credibility mode.** Explain the three in plain words and recommend one:
   - `split` if there are many exchangeable units (for example thousands of
     municipalities) and the confirmation part would still have enough power;
   - `register_first` if the analysis can be fixed before any outcome is read;
   - `look_logging` if neither fits (one country panel, one policy shock).
5. **What would kill the idea.** One or two results that would make it dead. Say that the
   machine-readable kill rules come later, before any outcome is read.

## 3. Write

Run, with the answers:

```bash
rain init --mode <mode> --name <short-name>
```

Then put the answers to questions 1, 2, 3 and 5 into `RESEARCH.md` under its headings.
Facts and decisions only: no results. Show the researcher the result of `rain status` and
suggest they commit the new files.

## Stop conditions

- Never choose the credibility mode for the researcher. Recommend; they decide.
- Never write under `ledger/`.
