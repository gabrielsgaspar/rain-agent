# Using Rain with research-terrain (alpha)

research-terrain already has its own machinery: campaigns, run records, a sealed split.
In this alpha, Rain adds a ledger alongside it; it does not replace any of it.

## Set up (once)

From the terrain root, on a branch:

```bash
uv tool install git+https://github.com/gabrielsgaspar/rain-agent.git
rain init --mode split --name research-terrain
```

`rain init` never overwrites a file, so terrain's `AGENTS.md` stays as it is (listed as
"kept"). It adds `rain.toml`, `RESEARCH.md`, `ledger/entries/`, `outputs/.gitkeep`,
`paper/.gitkeep`, `data/raw/.gitkeep` and `.rain/.gitignore`.

Check before you commit:
- terrain has a test that fails if a data file is committed outside `data/fixtures/`. If it
  flags `data/raw/.gitkeep`, delete that file; Rain does not need it.
- `ledger/` and `rain.toml` are new paths for terrain's campaign gate; a person merges this
  PR.

## Recording terrain's work

- **Local sessions (the planner and workers):** add the `rain` plugin in Claude Code; the
  `ledger` skill tells agents to log every read and run.
- **Explore scripts:** the one place to hook in is `terrain.explore.write_results`
  (`src/terrain/explore.py:103`), which every explore script calls. One call there to
  `rain.log_run(...)` would record every explore run. Explore runs execute in GitHub
  Actions, so the entry is written on the runner and must travel in the run's record PR.
  That needs a change to `.github/workflows/explore-run.yml`, which only Gabriel changes,
  and access to this private repo from terrain's runners. Not done in the alpha.

## Not yet

- Rain's split mode is recorded, not enforced (M3). terrain's own `restrict()` still does
  the enforcement.
- Terrain's history (ideas, status lines, decisions, explore runs, kill-rule verdicts, the
  failure log) is imported by terrain's `scripts/rain_import.py` (research-terrain PR #1017).
  Its first import predates the envelope's `origin` field, so it keeps the source path and
  date in each body as `source_path` and `source_date`.
- terrain's lead designs are RD; Rain's alpha estimator is fixed effects only.
