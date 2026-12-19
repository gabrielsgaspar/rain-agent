---
name: power-check
description: Run and report Rain's power gate (rain power) for an idea before it starts exploring. Use in a Rain project when an idea is proposed, when asked whether a design has enough power, what effect it can detect, or which split share to use, and before moving any idea to exploring.
---

# Power check with Rain

Evidence status: golden tests pass (80% ± 5% power over 1,000 simulated draws for a
difference in means, a clustered difference in means and an FE panel; closed form and
simulation within 10%; `tests/unit/test_power.py`, `tests/golden/test_power_golden.py`).
Not yet compared against a plain prompt.

## When to run it

- **After `rain idea add`, before anything reads the idea's outcome.** An idea cannot move
  to `exploring` without a passed check (`rain idea status <id> exploring` is refused).
- **In split mode, twice:** once before the split, so `rain split --share auto --idea <id>`
  can pick the share; then again after it, because only a check made after the split judges
  the sealed confirmation part, and only that one opens `exploring`.
- **When the design changes** (other clusters, bandwidth, sample): run it again. The latest
  check decides.

## What it may read

Only these, and nothing joint with treatment:

- counts and non-outcome columns (treatment, running variable, clusters, covariates), which
  the kernel reads through a view;
- a variance, base rate or ICC the researcher states **with its source** (`sd` and
  `sd_source`, `icc` and `icc_source`);
- a published standard error (`method = "published_se"`, `se`, `se_source`);
- except in register_first mode, the outcome's marginal mean, variance and share of zeros on
  the rows the model fits. Leave out `sd` and the kernel reads them itself. Never compute
  them yourself, and never compute anything by treatment group.

Never take an SD, a base rate or an SE from an estimate you or anyone ran on this outcome
and these rows. If the researcher has no stated value and the mode is register_first, ask
for one with its source; do not invent it.

## Steps

1. **The idea needs a SESOI with a source.** `rain idea show <id>`. If it has none, ask the
   researcher for the smallest effect worth knowing and where it comes from (a policy
   threshold, a cost-benefit bar, a published effect). Never pick it yourself.
2. **Write the spec** the idea will run with (as for `rain estimate`), with
   `idea = "<id>"` in `[spec]` and a `[power]` table:

```toml
[power]
method = "simulation"   # diff_means | cluster_diff_means | rd_local_linear | published_se | simulation
sd = 1.2                # optional; with sd_source. Without it the kernel reads marginal moments.
sd_source = "pre-period SD, 2015-2018"
# icc = 0.05            # clustered designs; with icc_source
# running = "margin"    # rd_local_linear: running, cutoff, bandwidth, kernel
# cutoff = 0.0
# bandwidth = 0.1
draws = 50              # simulation: runs of the real estimator on noise outcomes
seed = 1
```

   Use `simulation` for any estimator Rain has (it runs the real estimator on the real
   design); use a closed form when the design is that simple, or to cross-check. In a
   fixed-effects panel the marginal variance includes what the fixed effects absorb, so the
   MDE comes out conservative; say so in the report. A stated `icc` (with its source) at the
   level of `cluster` puts that share of the variance in a part the unit effects absorb.
3. **Run it:** `rain power <spec.toml>`. Exit code 0 means pass, 2 means fail.

## How to report it

Give, in this order: the MDE and the bar (margin x SESOI), PASS or FAIL, the SESOI with its
source, the method, the rows it describes (all rows, or the confirmation part in split
mode), and every input used, saying which were stated (with sources) and which the kernel
read. Give the run id. A failed check is a result: report it as plainly as a pass, and say
the options (a larger sample, a different design, parking the idea).

## Do not

- Do not move an idea to `exploring` after a failed check by any route. Only a human can
  override the gate (a `decision` of kind `power_override`); you cannot write one, and you
  must not suggest a SESOI, SD or ICC chosen to make the check pass.
- Do not rerun the check with tweaked inputs until it passes. Every check is recorded.
- Do not read the data file or run an estimate to "get the SD".
