"""A campaign end to end, on the synthetic FE panel and the synthetic RD sample.

Usage: python run_example.py <empty folder>

It plays both parts: the agent drafts and runs, the researcher edits and approves. Every
command is the one a person or an agent would type; the script only sets RAIN_ACTOR_KIND so
the approval is recorded as a human's. Needs R with fixest, rdrobust and rddensity.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from rain.cli.main import main
from rain.ledger import Ledger
from rain.synthetic import EXAMPLE_DATASET, RD_DATASET, fe_panel, rd_sample

RULES = """[[kill_rules]]
id = "k0"
field = "estimates.d.se"
op = ">"
value = 0.5
says = "Too noisy to tell 1 from 0."
"""

# What the researcher makes of each drafted file (the drafts are in campaigns/*.toml first).
FE_CAMPAIGN = """[campaign]
idea = "{idea}"
title = "Does d move y in the panel? Unit and period effects"

[budget]
max_steps = 5
max_specs = 3
max_forks_per_step = 1
max_hours = 1

[forks]
controls = [[], ["x1"]]

[[steps]]
id = "s1"
kind = "power"
[steps.spec]
estimator = "fe"
outcome = "y"
treatment = "d"
[steps.data]
dataset = "synthetic_panel"
[steps.power]
method = "diff_means"
sd = 1.0
sd_source = "synthetic design: e ~ N(0, 1) (rain.synthetic.fe_panel)"
[[steps.kill_rules]]
id = "k1"
field = "power.se"
op = ">"
value = 0.2
says = "The SE of a difference in means is above 0.2: too few unit-periods."
reads_outcome = false

[[steps]]
id = "s2"
kind = "data"
task = "Check that every unit-period appears once in data/raw/panel.csv."

[[steps]]
id = "s3"
kind = "estimate"
[steps.spec]
estimator = "fe"
outcome = "y"
treatment = "d"
controls = ["x1"]
fixed_effects = ["unit", "period"]
cluster = "unit"
[steps.data]
dataset = "synthetic_panel"
[[steps.kill_rules]]
id = "k1"
field = "estimates.d.se"
op = ">"
value = 0.5
says = "The design cannot tell an effect of 1 from zero: the SE is above 0.5."
reads_outcome = true
[[steps.kill_rules]]
id = "k2"
field = "n_obs"
op = "<"
value = 1000
says = "Fewer than 1,000 unit-periods are usable."
reads_outcome = false
"""

RD_CAMPAIGN = """[campaign]
idea = "{idea}"
title = "Is there a jump in y at x = 0?"

[budget]
max_steps = 3
max_specs = 1
max_forks_per_step = 0
max_hours = 1

[forks]

[[steps]]
id = "s1"
kind = "power"
[steps.spec]
estimator = "rd"
outcome = "y"
running_variable = "x"
cutoff = 0
[steps.data]
dataset = "synthetic_rd"
[steps.power]
method = "rd_local_linear"
running = "x"
cutoff = 0
bandwidth = 0.3
[[steps.kill_rules]]
id = "k1"
field = "power.mde"
op = ">"
value = 0.25
says = "The design cannot detect a jump of 0.25."
reads_outcome = false

[[steps]]
id = "s2"
kind = "estimate"
[steps.spec]
estimator = "rd"
outcome = "y"
running_variable = "x"
cutoff = 0
predetermined = ["z", "w"]
[steps.data]
dataset = "synthetic_rd"
[[steps.kill_rules]]
id = "k1"
field = "diagnostics.density.p_value"
op = "<"
value = 0.05
says = "Units sort around the cutoff: the density test rejects."
reads_outcome = false
[[steps.kill_rules]]
id = "k2"
field = "estimates.rd.estimate"
op = "<"
value = 0.25
says = "The jump is smaller than the SESOI."
reads_outcome = true
"""

PROPOSALS = """[[proposals]]
question = "Does the jump at x = 0 differ between the two halves of the sample by w?"
design_family = "rd"
outcome = "y"
variation_source = "The same cutoff in x, compared across units with w above and below 2"
variation_why = "Assignment by the cutoff is as good as random near it; w is predetermined"
data = ["synthetic_rd"]
sesoi = 0.2
sesoi_source = "Half the planted jump of 0.5 (rain.synthetic.rd_sample)"

[[proposals]]
question = "Does d move y through x1?"
design_family = "fe"
outcome = "y"
variation_source = "Within-unit changes in d over periods"
variation_why = "Not as good as random: d follows the unit effect. A lottery would be needed."
data = ["synthetic_panel", "a lottery that assigns d"]
sesoi = 0.5
sesoi_source = "A quarter of the planted effect of 2.0 (rain.synthetic.fe_panel)"
"""


def rain(*args: str) -> int:
    print(f"\n$ rain {' '.join(args)}")
    return main(list(args))


def human(*args: str) -> int:
    """The researcher, in their own terminal."""
    os.environ["RAIN_ACTOR_KIND"] = "human"
    try:
        return rain(*args)
    finally:
        os.environ["RAIN_ACTOR_KIND"] = "agent"


def build(folder: Path) -> dict[str, str]:
    """Run the example in ``folder``; returns the campaign slugs by design."""
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=folder, check=True)
    os.chdir(folder)
    os.environ["RAIN_ACTOR_KIND"] = "agent"  # the agent's session
    assert rain("init", "--mode", "look_logging", "--name", "campaign-example") == 0
    fe_panel(folder / EXAMPLE_DATASET["path"], seed=1)
    rd_sample(folder / RD_DATASET["path"], seed=1, jump=0.5)
    for d in (EXAMPLE_DATASET, RD_DATASET):
        roles = [f"{role}={','.join(cols)}" for role, cols in d["roles"].items()]
        extra = ["--predetermined", ",".join(d["predetermined"])] if "predetermined" in d else []
        assert rain("data", "add", d["id"], "--path", d["path"], "--use-restriction",
                    "public", "--roles", *roles, *extra) == 0  # fmt: skip
    (folder / "rules.toml").write_text(RULES, encoding="utf-8")
    ideas = {}
    for design, question, dataset, sesoi in (
        ("fe", "Does d move y in the panel?", "synthetic_panel", "1.0"),
        ("rd", "Is there a jump in y at x = 0?", "synthetic_rd", "0.25"),
    ):
        assert rain("idea", "add", "--question", question, "--design", design, "--sesoi", sesoi,
                    "--sesoi-source", "synthetic design (rain.synthetic)", "--kill-rules",
                    "rules.toml", "--dataset", dataset, "--outcome", "y") == 0  # fmt: skip
        ideas[design] = list(Ledger(folder).entries("idea"))[-1]["id"]

    slugs = {"fe": "fe-panel", "rd": "rd-jump"}
    for design, text in (("fe", FE_CAMPAIGN), ("rd", RD_CAMPAIGN)):
        slug = slugs[design]
        assert rain("campaign", "draft", ideas[design], "--slug", slug) == 0  # the agent
        path = folder / "campaigns" / f"{slug}.toml"
        path.write_text(text.format(idea=ideas[design]), encoding="utf-8")  # the researcher
        assert rain("campaign", "approve", str(path)) == 1  # an agent cannot approve
        assert human("campaign", "approve", str(path), "--by", "researcher") == 0

    assert rain("campaign", "run", "fe-panel") == 3  # waits for the data task
    assert rain("campaign", "step-done", "fe-panel", "s2", "--note",
                "2,000 rows, 2,000 distinct unit-periods") == 0  # fmt: skip
    assert rain("campaign", "run", "fe-panel") == 0
    assert rain("campaign", "fork", "fe-panel", "s3", "--set", "controls=[]") == 0
    assert rain("campaign", "fork", "fe-panel", "s3", "--set", "cluster=period") == 1
    assert rain("campaign", "close", "fe-panel", "--next-time",
                "Unit fixed effects matter here; any follow-up must keep them.",
                "--next-time", "d follows the unit effect: look for as-good-as-random "
                "variation in d before reading y again.") == 0  # fmt: skip

    assert rain("campaign", "run", "rd-jump") == 0
    next_time = "Check the jump at other bandwidths only inside a new approved campaign."
    assert rain("campaign", "close", "rd-jump", "--next-time", next_time) == 0

    assert rain("ideas", "digest", "rd-jump") == 0
    (folder / "proposals.toml").write_text(PROPOSALS, encoding="utf-8")
    assert rain("ideas", "propose", "--from", "rd-jump", "--file", "proposals.toml") == 0
    assert rain("verify") == 0
    return slugs


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "campaign-example").resolve())
