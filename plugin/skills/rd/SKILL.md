---
name: rd
description: Estimate a sharp regression discontinuity through Rain (R, rdrobust and rddensity), with the density test, covariate balance, other bandwidths and placebo cutoffs built in, and the specification recorded before it runs. Use in a Rain project when asked for a regression discontinuity, an RD or RDD, a close-election design, or an effect at a cutoff or threshold.
---

# Regression discontinuity with Rain

Evidence status: golden tests pass (`tests/golden/test_rd_golden.py`; synthetic data from
`rain.synthetic.rd_sample`, n = 5,000, 5 seeds): it recovers a jump of 0.5 within 0.1 and
4 robust SEs; the density test passes a uniform running variable and rejects bunching;
balance passes a smooth covariate and flags one that jumps by 0.5; placebo cutoffs find no
jump. Not yet compared against a plain prompt, and not yet run on real data.

## Steps

1. **Check what was tried.** `rain count --dataset <id> --outcome <column>`. Tell the
   researcher how many specifications already used this outcome on these rows.
2. **Check the registry** (`rain data list`). The running variable needs a role (use
   `treatment`: it assigns treatment). Every column in `predetermined` must be registered as
   predetermined (`rain data add ... --predetermined z,w`); lagged outcomes count, the
   outcome itself never does. If a role is missing, ask the researcher; never guess.
3. **Agree the design before any run.** Ask the researcher for the cutoff, whether the
   bandwidth is fixed in advance (and from what source) or chosen by rdrobust, any donut,
   the placebo cutoffs, the predetermined columns and the kill rules. Terrain's decision
   0017 asks for the bandwidth and the robustness bandwidths to be stated before any data
   of the design is read; a fixed `bandwidth` does that, the default does not.
4. **Write a spec file**, for example `specs/<short-name>.toml`:

```toml
[spec]
estimator = "rd"
outcome = "y"
running_variable = "x"
cutoff = 0                    # default 0
covariates = []               # optional, for precision only
# cluster = "municipality"    # optional
# bandwidth = 0.25            # optional fixed h; without it, MSE-optimal (mserd)
# donut = 0.01                # optional: drop |x - cutoff| < donut
placebo_cutoffs = [-0.5, 0.5] # each estimated on its own side of the real cutoff only
predetermined = ["z", "w"]    # balance checks
label = "exploratory"         # main and confirmatory are set by a human

[data]
dataset = "<id in the data registry>"

[[kill_rules]]
id = "k1"
field = "diagnostics.density.p_value"
op = "<"
value = 0.05
says = "The running variable bunches at the cutoff: units may sort around it."
reads_outcome = false
```

5. **Run it:** `rain estimate specs/<short-name>.toml`. Exit code 0 means ok, 2 means
   killed, stopped or failed.

## What each diagnostic means, in plain words

These never use the outcome, so the learner may see them.

- `diagnostics.density`: are there more units just on one side of the cutoff than the
  other? If so (small `p_value`), people may have sorted to get treated, and the two sides
  are not comparable. Test: rddensity.
- `diagnostics.balance.<column>`: does a column fixed before treatment jump at the cutoff?
  It should not. `flagged` is true when its robust p-value is below 0.05. With many columns,
  some flags come by chance (1 in 20 each); report them all, do not drop one.
- `diagnostics.near_cutoff`: how many units lie close to the cutoff on each side, in the
  spec's fixed bandwidth or, without one, in the density test's bandwidth (never the one
  chosen from the outcome).
- `diagnostics.donut`: how many units the donut dropped, and their share.

These use the outcome (they are results, hidden from the learner):

- `estimates.rd`: the jump. `estimate` is the conventional estimate; `se`, `ci_low`,
  `ci_high` and `p_value` are robust bias-corrected (Calonico, Cattaneo and Titiunik 2014).
  `h_left`, `h_right` are the bandwidth; `n_left`, `n_right` the units inside it.
- `estimates.robustness.bandwidth_half` and `bandwidth_double`: the same model at half and
  twice the chosen bandwidth. A result that holds at one bandwidth only is fragile.
- `estimates.robustness.placebo_<n>`: the model at a cutoff where nothing should happen,
  using only units on that side of the real cutoff. A clear jump there is a warning.

## What to report

`rain estimate` prints the main lines; every number is in `rain show <run id>`.

The estimate with its robust interval and p-value, the bandwidth and units on each side,
the density test, every balance check, both other bandwidths, every placebo, rows used and
dropped (missing values, donut), each kill rule's verdict, the run id, the "specification N
of M" line, and whether the kernel labelled the spec post hoc. Report a failed or killed run
as plainly as a good one.

## Do not

- Do not pick the bandwidth, the donut or the cutoff after seeing an estimate. Each change
  is a new specification and is counted.
- Do not drop a predetermined column because it failed balance.
- Do not read a placebo or a robustness bandwidth as the main result.
- Do not use this for a fuzzy design (treatment take-up below 100% at the cutoff) or a
  discrete running variable with few values: this alpha estimates sharp RD only. Say so.
- Do not use randomisation inference p-values from here: there are none yet.
- Do not edit the R script or the results file, and do not read the data file directly.
