# Rain

**Agents do the work; the ledger proves it was done honestly.**

Rain is a research agent for empirical social scientists. It keeps an append-only ledger of everything tried in a research project: ideas, specifications, which outcomes were read on which rows, runs, dead ends and decisions. Rain is named in homage to Gabriel's father.

Rain is project-agnostic. You install it once and use it in any research repository: `rain init` sets the project up, and the project keeps its own ledger in its own Git history.

> **Status: alpha (0.1.0a1).** Built on 2026-12-08 as the first vertical slice of the plan in `docs/plan/mvp.md`. Expect breaking changes.

## What works today

| Part | State |
| --- | --- |
| `rain init`: project set-up that never overwrites existing files | Works |
| The ledger: one JSON file per entry, schemas for all 14 entry types, `log`, `list`, `show`, `verify` (against Git history), `index` | Works |
| `rain.toml` with defaults and **the floor** (seven rules no setting can lower) | Works |
| Python API for your own scripts: `rain.log_read`, `rain.log_run`, `rain.log` | Works |
| Dataset registry from ledger entries: `rain data add` (file hash, column roles, predetermined columns), `rain data list` | Works |
| Data views: `rain.view(...)` and `rain view` serve only the requested columns and allowed rows, and write the `read` entry first | Works; streams files of 1 million rows |
| Credibility modes enforced on the data: `rain split` (stratified, sealed by hash, ADR 0003), `register_first`, `look_logging` | Works; `--share auto` takes the share from the idea's power check |
| Automatic post-hoc labels on specs, ideas and kill rules; `rain count` and "specification N of M" | Works |
| `rain estimate`: fixed-effects regression in R (`fixest`) through a data view, with spec, read and run entries and kill rules applied by code | Works, with a golden test |
| `rain estimate` with `estimator = "rd"`: sharp regression discontinuity in R (`rdrobust`), robust bias-corrected inference; density test (`rddensity`), covariate balance, near-cutoff counts and donut share as process diagnostics; half and double bandwidths and placebo cutoffs as hidden results | Works, with golden tests on synthetic data; no randomisation inference yet |
| Claude Code plugin: setup interview, ledger, fixed-effects, regression discontinuity, power-check, campaign and ideas skills; planner, explorer and referee agents; a hook that blocks edits to ledger files | Works (backstop only, see ADR 0001) |
| Ideas: `rain idea add`, `list`, `show`, `status`. An idea moves to `exploring` only after a passed power check or a human override | Works |
| Power gate: `rain power <spec.toml>`, the MDE from non-outcome inputs by closed form (difference in means, clustered, local-linear RD, a published SE) or by simulating the real estimator on the real design; SESOI with a source; MDE at most 0.8 x SESOI | Works, with golden tests (80% power over 1,000 draws on 3 designs) |
| Campaigns: `rain campaign draft` (any agent), `approve` (a person only; the file's SHA-256 is recorded and an edited file is refused), `run` (steps in order through `rain power` and `rain estimate`, kill rules by code, budget), `fork` (inside an approved envelope), `step-done` (data tasks), `close` (a report whose numbers come only from the ledger, with "next time" items) | Works, with unit tests and an end-to-end example (`examples/campaign-fe-rd/`) |
| Ideas mode: `rain ideas digest` and `rain ideas propose` (at most five per campaign; each post hoc, linked to the campaign, with its variation, data and SESOI) | Works; the proposing is done by an agent with the `ideas` skill |
| Autonomy dial: level 0 refuses `campaign run`; level 2 commits to an `explore/` branch; `--unattended` needs `unattended.enabled` and cannot add steps, rules or ideas | Works; the headless runtime adapter (M8) is not built |
| DiD and event-study estimators, `trace`, novelty check, the runtime adapter for unattended runs, learner | Not yet (`docs/plan/mvp.md`) |

## Install (about 2 minutes)

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/) and Git. For `rain estimate` you also need R 4.3 or newer with the packages `jsonlite`, `fixest`, `rdrobust` and `rddensity`. If one is missing, `rain estimate` prints the exact command to install it.

```bash
uv tool install git+https://github.com/gabrielsgaspar/rain-agent.git
Rscript -e 'install.packages(c("jsonlite", "fixest", "rdrobust", "rddensity"), repos = "https://cloud.r-project.org")'   # only for rain estimate
rain --version
```

The repository is private for now, so the first command needs Git access to it.

### Windows (PowerShell)

Rain runs natively on Windows. It was run on Windows 11 with Windows PowerShell 5.1, Git 2.55, uv 0.13 and R 4.6.1.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), [Git for Windows](https://git-scm.com/download/win) and [R from CRAN](https://cran.r-project.org/bin/windows/base/) with the default settings. R does not need to be on your PATH.
2. In a new PowerShell window, install Rain:

   ```powershell
   uv tool install git+https://github.com/gabrielsgaspar/rain-agent.git
   rain --version
   ```

3. Install the R packages (once). Use the full path if `Rscript` is not on your PATH:

   ```powershell
   & "C:\Program Files\R\R-4.6.1\bin\Rscript.exe" -e "install.packages(c('jsonlite', 'fixest', 'rdrobust', 'rddensity'), repos = 'https://cloud.r-project.org')"
   ```

**How Rain finds Rscript**, in this order:

1. The environment variable `RAIN_RSCRIPT`, if set. It must be the full path of `Rscript.exe`. If the file is not there, Rain stops and says so; it does not try the next place.
2. `Rscript` on your PATH.
3. On Windows, the newest `C:\Program Files\R\R-*\bin\Rscript.exe`.

To pin one R version, set `RAIN_RSCRIPT` to its full path, for example `setx RAIN_RSCRIPT "C:\Program Files\R\R-4.6.1\bin\Rscript.exe"`, then open a new window.

On this machine R was not on PATH, and `rain estimate` found it by rule 3. Not run here: the `git+https` install line (I installed from a local copy with `uv tool install --from <folder> rain-agent`), the uv, Git and R installers, and the `install.packages` line (jsonlite and fixest were already installed). Windows 10, PowerShell 7 and other R versions are untested.

To use the Claude Code plugin, **install the Python package first** (the `uv tool install` line above), check that `rain --version` works in a new terminal, and only then run `/plugin marketplace add gabrielsgaspar/rain-agent` inside Claude Code, then `/plugin install rain@rain`. It needs Claude Code 2.1.295 or later, and a POSIX shell for hooks (Git Bash on Windows, which Claude Code already uses).

If `rain` is not on PATH when Claude Code starts, the plugin does not break your other work. A warning appears at session start, edits to files under `ledger/entries/` are blocked (the guard cannot run, so it refuses), and every other Edit and Write works. Install the package and restart Claude Code. Observed on Claude Code 2.1.335.

## Quickstart (about 10 minutes)

```bash
# PowerShell: the same commands work; use `mkdir my-study; cd my-study; git init`
mkdir my-study && cd my-study && git init
rain init --mode look_logging --name my-study
rain status
```

Make a small synthetic panel with a known effect of 2.0 and estimate it:

```bash
rain example            # writes data/raw/panel.csv and spec.toml (never overwrites), registers the panel
rain estimate spec.toml
rain list
rain verify
git add -A && git commit -m "First Rain entries"
```

`rain estimate` writes three entries: the specification (before anything runs), the read (which outcome, treatment and covariate columns, on which rows) and the run (estimates, rows used and dropped, kill rules). The results file is saved under `outputs/rain/runs/`. It also prints "This is specification N of M run on these rows."; `rain count --dataset synthetic_panel --outcome y` shows the full count.

Register your own data before any analysis reads it. Every column served needs a role:

```bash
rain data add panel --path data/raw/panel.csv --use-restriction public --roles outcome=y treatment=d covariate=x1,state id=unit,period --predetermined state
rain data list
```

In your own analysis code, get data through a view. It holds only the columns you ask for and only the rows your credibility mode allows, and the read is recorded before you get the path:

```python
import rain

path = rain.view("panel", columns=["y", "d", "unit"], purpose="estimate")
```

R scripts use `rain view panel --columns y d unit --purpose estimate`, which prints the path.

If a script reads data some other way, record it yourself:

```python
import rain

rain.log_read(
    dataset="panel",
    columns={"outcome": ["y"], "treatment": ["d"]},
    row_scope="exploration",
    row_count=2000,
    purpose="estimate",
)
rain.log_run(
    script=__file__,
    estimates={"d": {"estimate": 2.01, "se": 0.05}},
    rows={"in": 2000, "out": 2000, "dropped": {}},
)
```

Entries written this way are marked `kernel_mediated: false`, so reports can tell what Rain saw happen from what a script reported about itself.

## Credibility modes

Chosen at `rain init` (decision B2):

- `split`: units are split once into an exploration part and a sealed confirmation part. A finding exists only after a registered analysis runs once on the sealed part.
- `register_first`: the analysis is registered before any outcome is read.
- `look_logging`: every look at an outcome is logged, and each estimate is reported with the number of specifications tried on the same rows.

How the kernel enforces each mode on the data:

- `split`: `rain split --dataset panel --unit unit --strata state --share 0.5 --seed 7` assigns units once, stratified. It is refused after any outcome read and refused a second time. Before the split, no outcome column is served; after it, every view holds exploration rows only. No unit ids are stored: the ledger keeps the seed and the assignment's hash, and every view re-derives and checks it (ADR 0003). `--share auto --idea <id>` takes the largest exploration share that keeps the confirmation part's MDE at or below 0.8 x SESOI, from the idea's power check on all rows; if no share works, it refuses and says register_first is the alternative.
- `register_first`: an outcome column is served only for an idea with a `decision` of kind `registration` written by a human.
- `look_logging`: every outcome column served is a `read` entry, so every look is counted.

In every mode, a spec, an idea or a kill rule written after a read of the same outcome on overlapping rows is labelled `post_hoc: true` by the kernel.

What this does not cover: a script that opens the data file directly. The views control only what goes through the kernel.

## Ideas and the power gate

No idea starts exploring until a power check shows the design could detect the smallest effect worth knowing (SESOI). The check never reads a contrast between treatment and outcome.

```bash
rain idea add --question "Does d move y?" --design fe --sesoi 0.5 --sesoi-source "Smith (2020), table 2" --kill-rules rules.toml --dataset synthetic_panel --outcome y
rain power power.toml          # prints MDE, SESOI, margin, PASS or FAIL, and the inputs used
rain idea status <id> exploring --reason "power check passed"
```

`rules.toml` holds `[[kill_rules]]` tables, as in a spec file. `power.toml` is the spec file `rain estimate` takes, with `idea = "<id>"` in `[spec]` and a `[power]` table:

```toml
[power]
method = "simulation"   # or diff_means, cluster_diff_means, rd_local_linear, published_se
sd = 1.2                # optional: the outcome's SD, stated with its source
sd_source = "pre-period SD, 2015-2018"
draws = 50              # simulation only: runs of the real estimator on noise outcomes
```

- **What a power check may use:** counts and non-outcome columns (treatment, running variable, clusters, covariates), a variance or base rate stated with a source, a published SE (`se`, `se_source`), and, except in register_first mode, the outcome's marginal mean, variance and share of zeros on the rows the model fits. Leave out `sd` and the kernel reads those three numbers itself, recorded as a `read` with `marginal_only: true`. That read is still a look, but it does not make later kill rules post hoc.
- **The gate:** MDE = (z for alpha/2 + z for power) x SE, with alpha 0.05, power 0.80 and margin 0.8 from `rain.toml` `[power]`. It passes when MDE <= 0.8 x SESOI. Each check is a `run` entry of kind `power`.
- **Overrides:** only a human can let an idea explore without a passed check: `rain log decision --body d.json --link idea=<id>`, where `d.json` is `{"kind": "power_override", "what": "<why>", "by": "<your name>"}`. The kernel refuses one written by an agent.
- **Split mode:** run the check before the split, then `rain split --share auto --idea <id> ...`, then run it again: only a check made after the split counts for `exploring`, because it judges the sealed confirmation part.

## The floor

No setting in `rain.toml` can turn these off (`AGENTS.md`, decision K1):

1. Every kernel action is recorded; if the record cannot be written, the action fails.
2. Registering, unblinding, marking a specification as main, changing a kill rule after it is set, and promoting a skill need a human.
3. Agent writes to skills and memory are staged for approval.
4. The learner sees process fields only, never results.
5. Unattended runs cannot add ideas, change rules or start other jobs.
6. Unclassified data counts as restricted.
7. Literature claims need an identifier.

## Repository layout

```text
src/rain/        the kernel: ledger, config and floor, init, estimate, backends (R scripts in backends/r)
plugin/          the Claude Code plugin: skills, agents, hooks
r/               the future R package (the alpha ships its R code inside the Python package)
tests/           unit, integration and golden tests; synthetic data generators
examples/        a worked example on synthetic data
docs/            ADRs, the decisions log, the reviews behind the design, the MVP plan
```

## Design documents

- `docs/adr/0001-form-factor.md`: why a Python kernel owns the loop and the data, with a Claude Code plugin as the first front end.
- `docs/adr/0002-ledger-schema.md`: the ledger's entries, storage, append-only rules and `trace`.
- `docs/decisions-log.md`: what was decided at each gate.
- `docs/review/`: the reviews of research-terrain, research-songs and the reference projects behind the design. They use the working name Merton.

## Licence

Apache 2.0. See `LICENSE`.
