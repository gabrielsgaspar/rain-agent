# Example: two campaigns, from draft to proposals

One campaign on the synthetic fixed-effects panel (true effect of `d` on `y`: 2.0) and one
on the synthetic regression discontinuity sample (true jump at `x = 0`: 0.5). The script
plays both parts: the agent drafts, runs and closes; the researcher edits and approves.
It needs R with `fixest`, `rdrobust` and `rddensity`.

```bash
uv run python examples/campaign-fe-rd/run_example.py demo-campaigns
```

What it does, in order (every line is a real `rain` command, printed as it runs):

1. `rain init`, registers both datasets, and records two ideas, each with a SESOI and a source.
2. `rain campaign draft <idea> --slug fe-panel` (the agent) writes the template; the
   researcher replaces it with the edited plan: a power check, a data task, an estimate, and
   a fork envelope (`controls` may be `[]` or `["x1"]`).
3. `rain campaign approve` is refused for the agent and accepted for the researcher.
4. `rain campaign run fe-panel` runs the power check, then waits at the data task (exit 3);
   `rain campaign step-done ... --note ...`; the run finishes the estimate.
5. A fork inside the envelope (`--set controls=[]`) runs; one outside it (`cluster`) is refused.
6. `rain campaign close fe-panel --next-time ...` writes `campaigns/fe-panel-report.md`.
7. The RD campaign: a local-linear power check and an RD estimate with a density-test rule
   and a SESOI rule, run in one go and closed.
8. `rain ideas digest rd-jump`, then `rain ideas propose --from rd-jump --file proposals.toml`:
   two ideas, each labelled post hoc, linked to the campaign, with the data marked
   registered or not.

Expected: both campaigns complete with no kill rule met; the FE estimate is near 2.0 and the
RD jump near 0.5; two proposed ideas; `rain verify` passes. In the real workflow the
referee reviews each report before the proposals.

`tests/integration/test_campaign_example.py` runs this script and checks the reports
against the ledger.
