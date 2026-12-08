---
name: ledger
description: Record and query Rain's research ledger. Use whenever analysis code reads data or produces estimates in a Rain project (a folder with rain.toml), when asked what has been tried, to list or show entries, or to check the ledger is intact.
---

# Rain's ledger

The ledger is the project's record of everything tried: ideas, specifications, reads,
runs, dead ends and decisions. It lives in `ledger/entries/` as one JSON file per entry.
Only the `rain` command and the `rain` Python API write it.

## Rules

- **Never create, edit or delete files under `ledger/`.** A hook blocks it. A correction
  is a new entry: `rain log <type> --body body.json --supersedes <id>`.
- **Record every read and every run**, including the ones that failed or that you will not
  use. Dead ends are results.
- Prefer `rain estimate spec.toml` for estimates: the kernel then records the spec, the
  read and the run itself.
- **Get data through a view**, never by opening the file: `rain.view("<dataset>",
  columns=[...], purpose="estimate")` in Python, or `rain view <dataset> --columns ...
  --purpose estimate` from R or a shell. The view records the read and holds only the
  rows the credibility mode allows. A refusal is the mode working: report it.
- If a script must read data some other way, call the Python API inside the script, not
  afterwards from memory:

```python
import rain

rain.log_read(
    dataset="...",
    columns={"outcome": [...], "treatment": [...]},
    row_scope="exploration",
    row_count=n,
    purpose="estimate",
)
rain.log_run(
    script=__file__,
    estimates={...},
    rows={"in": n_in, "out": n_out, "dropped": {"reason": count}},
    diagnostics={...},
)
```

  `diagnostics` holds only checks that do not use the outcome (power, balance, counts).

## Queries

```bash
rain list                    # everything, oldest first
rain list --type run --limit 20
rain show <id>
rain status                  # counts and the floor
rain verify                  # schemas, hashes, and no edits in Git history
```

Before proposing a new specification or idea, run `rain list --type spec` and
`rain list --type run` and say what was already tried on the same outcome.

## When reporting results

Say how many specifications were run on the same outcome and rows
(`rain count --dataset <id> --outcome <column>`), whether the kernel labelled the spec
post hoc, and whether each run was `kernel_mediated` or self-reported.
