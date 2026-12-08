---
name: fe-panel
description: Estimate a linear regression with fixed effects through Rain (R, fixest::feols), with the specification and kill rules recorded before it runs. Use in a Rain project when asked to run a fixed-effects, two-way fixed-effects or panel regression.
---

# Fixed-effects regression with Rain

Evidence status: golden test passes (synthetic panel, true effect 2.0, 5 seeds;
`tests/golden/test_fe_golden.py`). Not yet compared against a plain prompt.

## Steps

1. **Check what was tried.** `rain list --type spec` and `rain list --type run`. Tell the
   researcher how many specifications already used the same outcome.
2. **Write a spec file** (TOML), for example `specs/<short-name>.toml`:

```toml
[spec]
estimator = "fe"
outcome = "y"
treatment = "d"
controls = ["x1"]
fixed_effects = ["unit", "period"]
cluster = "unit"
label = "exploratory"          # main and confirmatory are set by a human

[data]
dataset = "<name in the data registry>"
path = "data/derived/panel.csv"   # CSV, relative to the project root

[[kill_rules]]
id = "k1"
field = "estimates.d.se"
op = ">"
value = 0.5
says = "Plain-language meaning of the rule."
reads_outcome = true
```

3. **Kill rules come from the researcher**, before the run, never after seeing a number.
   If none were given, ask for them; do not invent thresholds.
4. **Run it:** `rain estimate specs/<short-name>.toml`. Exit code 0 means ok, 2 means
   killed, stopped (a rule could not be read) or failed.
5. **Report** the estimate, its standard error and interval, rows used and dropped, each
   kill rule's verdict, and the run id. Report a failed or killed run as plainly as a good
   one.

## Do not

- Do not run variants one after another to find one that "works". Each variant is a new
  specification and is counted. Propose variants to the researcher first.
- Do not use two-way fixed effects for a staggered treatment with effects that may vary by
  cohort: that design needs a DiD estimator (not in this alpha). Say so.
- Do not edit the R script or the results file.
