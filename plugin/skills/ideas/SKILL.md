---
name: ideas
description: Propose follow-up research ideas from a closed Rain campaign (rain ideas digest, rain ideas propose), positive or negative results alike. Use in a Rain project after a campaign close-out has been reviewed by the referee, or when asked what to try next on a question.
---

# Ideas mode with Rain

Rain never calls a model. You read the digest and propose; Rain checks each proposal and
records it as an idea labelled **post hoc** (it was formed after outcomes were read), linked
to the campaign. A proposed idea still needs a passed power check before it may explore.

## Steps

1. **The referee first.** The campaign must be closed (`rain campaign close`) and its report
   reviewed by the referee agent. If no referee review exists, ask for one and stop.
2. **Read the digest:** `rain ideas digest <slug>`. It lists the steps and their outcomes,
   kill reasons, nulls, the close-out's "next time" items, and what was already tried on the
   same outcomes. Read the report it names. A null or a kill is as informative as a
   positive result: ask what it rules out.
3. **Search for designs, not results.** For each candidate, start from the variation, not the
   outcome you hope to move (lesson 2): where does treatment vary as good as randomly, and
   why? A rule, a cutoff, a lottery, a staggered roll-out with a stated reason. If you cannot
   say why the variation is as good as random, drop the idea.
4. **Check it was not tried.** Compare with "already tried" in the digest and `rain idea
   list`. Do not propose a re-run of a killed spec with one control changed.
5. **Write `proposals.toml`, at most five per campaign, best first:**

```toml
[[proposals]]
question = "Does the 2010 reform move turnout?"
design_family = "did"           # rct | fe | did | event_study | rd | iv | other
outcome = "turnout"             # optional
variation_source = "The reform's staggered roll-out across states"
variation_why = "Roll-out order was set by a lottery (Decree 12/2009)"
data = ["election_panel", "reform roll-out dates by state"]   # registered ids or descriptions
sesoi = 0.02
sesoi_source = "Smith (2020), table 3: the smallest effect a policy would act on"
```

   Every field above except `design_family` and `outcome` is required; Rain refuses the
   whole file if any proposal misses one. The SESOI needs a real source: a policy bar, a
   cost-benefit threshold, a published effect. Never a number from this campaign's estimates.
6. **Record:** `rain ideas propose --from <slug> --file proposals.toml`. Rain marks which
   data are registered. Report the new idea ids, and that each needs `rain power` first.

## Do not

- Do not propose during an unattended run: Rain refuses (floor rule 5).
- Do not set a SESOI, a threshold or a kill rule from this campaign's results.
- Do not write idea entries any other way.
