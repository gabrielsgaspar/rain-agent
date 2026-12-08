"""Estimator backends: specification + data in, ``results.json`` out (ADR 0001, section 2).

v0 ships the R backend only (decision A2). Python and Stata adapters come later and must
pass the same golden tests before they are offered.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from importlib import resources
from pathlib import Path
from typing import Any

R_SCRIPTS = {"fe": "fe.R"}


class BackendError(RuntimeError):
    """The backend is missing or failed. The message states the real cause."""


def rscript() -> str:
    found = shutil.which("Rscript")
    if not found:
        raise BackendError(
            "Rscript was not found on PATH. Install R 4.3 or newer, then the R packages "
            'jsonlite and fixest: Rscript -e \'install.packages(c("jsonlite", "fixest"))\''
        )
    return found


def r_available(packages: tuple[str, ...] = ("jsonlite", "fixest")) -> bool:
    """True if Rscript exists and every package in ``packages`` loads."""
    if not shutil.which("Rscript"):
        return False
    names = ", ".join(f'"{p}"' for p in packages)
    check = f"quit(status = !all(sapply(c({names}), requireNamespace, quietly = TRUE)))"
    result = subprocess.run([rscript(), "-e", check], capture_output=True, text=True)
    return result.returncode == 0


def run_r(estimator: str, spec: dict[str, Any], data_path: Path, timeout_s: int = 3600) -> dict:
    """Run an R estimator and return its parsed results."""
    if estimator not in R_SCRIPTS:
        raise BackendError(
            f"the R backend has no estimator {estimator!r} yet; available: {sorted(R_SCRIPTS)}"
        )
    script = resources.files("rain.backends").joinpath("r", R_SCRIPTS[estimator])
    with tempfile.TemporaryDirectory(prefix="rain-") as tmp, resources.as_file(script) as path:
        spec_path = Path(tmp) / "spec.json"
        out_path = Path(tmp) / "results.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        done = subprocess.run(
            [
                rscript(),
                "--no-save",
                "--no-restore",
                str(path),
                str(spec_path),
                str(data_path),
                str(out_path),
            ],
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        if done.returncode != 0 or not out_path.exists():
            last = (done.stderr or done.stdout).strip().splitlines()[-5:]
            raise BackendError("R backend failed: " + " | ".join(last))
        return json.loads(out_path.read_text(encoding="utf-8"))
