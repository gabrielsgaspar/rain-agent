# ADR 0003: Where the split assignment lives

- Status: **proposed** 2026-12-08 (milestone M3; needs Gabriel's acceptance)
- Date: 2026-12-08
- Depends on: ADR 0001 (the kernel owns data access), ADR 0002 (no data in the ledger), decision B2 (split mode), floor rule 1

## Context

In split mode, `rain split` assigns every unit of a dataset to an exploration part or a sealed confirmation part, once. Every later data view in split mode must keep only exploration units. So the assignment must be:

1. **recoverable**: a lost laptop or a fresh clone must not lose the split, or the confirmation half is gone;
2. **verifiable by its hash**: the ledger holds the SHA-256 of the assignment, and every view checks it;
3. **out of Git as identifiers**: unit ids can be people (a CPF number, a patient id). ADR 0002 already says "no data in the ledger"; the assignment is a list of unit ids, so the same rule applies.

## Options

| | Recoverable | Verifiable | No identifiers in Git | Cost |
| --- | --- | --- | --- | --- |
| A. Assignment CSV committed to Git | ++ | ++ | −− | none |
| B. Committed, with unit ids replaced by a salted hash | + if the salt survives | ++ | + if the salt stays secret; −− for small id spaces without a salt | a secret to keep |
| C. Assignment CSV in `.rain/` (ignored by Git), hash in the ledger | −− (one disk) | ++ | ++ | none |
| D. **No stored file: the assignment is a pure function of the data, the seed and a versioned algorithm; the ledger holds the inputs and the hash** | + (needs the data, which the project needs anyway) | ++ | ++ | one extra pass over the file per view |
| E. Physically split the file: exploration rows in the project, confirmation rows sealed elsewhere (encrypted, or another machine) | depends on the seal | ++ | ++ | key management, a sealed store |

**A** puts identifiers in Git, the one thing the prompt rules out. **B** moves the problem to a salt: lose it and the split is unrecoverable; publish it and short ids (a 9-digit number) can be brute-forced. **C** is a single copy on one disk. **E** is the only option that stops someone who reads the raw file directly, but it needs a sealed store and a key, which is a v0.2 job with confirmation runs.

## Decision

Choose **D**.

- `rain split` writes a `decision` entry of kind `split` holding: the dataset id and the file hash at split time, the unit column, the strata columns, the share, the seed, the algorithm id (`rain.split/1`), the SHA-256 of the assignment, and the number of units in each part. No unit ids, no per-stratum counts.
- The algorithm uses only SHA-256, not Python's `random`, so it gives the same answer on every Python version and system: within each stratum, units are ordered by `sha256("rain.split/1|<seed>|<unit>")`; the first `floor(share × n)` go to exploration, plus one more if a stratum-level hash draw falls below the fractional part (unbiased rounding).
- Every view in split mode re-derives the assignment from the registered file and checks its hash against the decision entry. If the hash differs, the view is refused.
- The assignment depends on the set of units and their strata, not on the file's bytes. A corrected file (same units, same strata, a fixed value elsewhere) keeps the same split once it is registered again. A file that adds, drops or re-strata units no longer matches, and every view says so.

### Consequences

- Good: nothing to lose, nothing to leak, nothing in Git but a hash. Anyone with the data and the ledger can check the split.
- Good: the split survives a data correction that does not touch units or strata.
- Bad: each view in split mode reads the file twice (once to derive the units, once to stream rows), plus once to hash it. About three passes over a 1-million-row CSV; measured in the tests.
- Bad: memory grows with the number of units (not rows), because a stratified split needs every unit of a stratum before it can rank them.
- Bad: `rain.split/1` is frozen forever. Any change is `rain.split/2`, and old splits keep the old algorithm.

## What this does not protect against

**Someone who opens the raw CSV directly.** The data file holds both parts; the views only control what goes through the kernel. This is the same limit ADR 0001 states for analysis outside `rain estimate`. A known seed does not weaken the split further: anyone who can compute the assignment can also just read the file. Option E is the fix, and it belongs with confirmation runs.

## Open questions for Gabriel

1. **Sealing (option E).** When confirmation runs arrive, should the kernel move confirmation rows out of the project (to an encrypted file or a separate folder outside the repo) at split time? That would close the raw-file hole, at the cost of a key to manage.
2. **Data that changes the unit set.** A corrected file that adds or drops units breaks the split. Should the kernel offer a human-gated "extend the split" that assigns only new units (with a new seed) and keeps old ones where they were? Today it refuses and a human must decide.
3. **Restricted data and hashes.** The ledger holds the hash of the file and of the assignment. For restricted data, is a file hash itself acceptable in a Git repo that may become public? I think yes (a SHA-256 reveals nothing useful), but it is a data-governance call.
4. **Strata.** `rain split` accepts only strata declared predetermined in the registry, and refuses strata that vary within a unit. Is that too strict for panels where, say, population band changes over time? The alternative (stratify on the first period's value) needs a rule for "first".
