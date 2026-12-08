"""Estimator backends: specification + data in, ``results.json`` out (ADR 0001, section 2).

v0 ships the R backend only (decision A2). Python and Stata adapters come later and must
pass the same golden tests before they are offered.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from importlib import resources
from pathlib import Path
from typing import Any

R_SCRIPTS = {"fe": "fe.R", "rd": "rd.R"}
ALL_R_PACKAGES = ("jsonlite", "fixest", "rdrobust", "rddensity")


class BackendError(RuntimeError):
    """The backend is missing or failed. The message states the real cause."""


def _version_key(folder: Path) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", folder.name))


def _windows_rscript() -> str | None:
    """The newest ``C:\\Program Files\\R\\R-*\\bin\\Rscript.exe``, where R's installer puts it."""
    base = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "R"
    installs = sorted(base.glob("R-*"), key=_version_key, reverse=True)
    found = [i / "bin" / "Rscript.exe" for i in installs if (i / "bin" / "Rscript.exe").is_file()]
    return str(found[0]) if found else None


def rscript() -> str:
    """Find Rscript: ``RAIN_RSCRIPT``, then PATH, then (Windows only) the newest R install."""
    chosen = os.environ.get("RAIN_RSCRIPT")
    if chosen:
        if not Path(chosen).is_file():
            raise BackendError(
                f"RAIN_RSCRIPT is set to {chosen!r}, but no file is there. Set it to the full "
                "path of Rscript (on Windows, for example C:\\Program Files\\R\\R-4.4.1\\bin\\"
                "Rscript.exe), or remove the variable."
            )
        return chosen
    found = shutil.which("Rscript") or (_windows_rscript() if sys.platform == "win32" else None)
    if not found:
        raise BackendError(
            "Rscript was not found: not in RAIN_RSCRIPT, not on PATH"
            + (r", and not in C:\Program Files\R\R-*\bin" if sys.platform == "win32" else "")
            + ". Install R 4.3 or newer, then either add its bin folder to PATH or set "
            "RAIN_RSCRIPT to the full path of Rscript. Then install the R packages: "
            "Rscript -e \"install.packages(c('jsonlite', 'fixest', 'rdrobust', 'rddensity'), "
            "repos = 'https://cloud.r-project.org')\""
        )
    return found


def r_available(packages: tuple[str, ...] = ALL_R_PACKAGES) -> bool:
    """True if Rscript exists and every package in ``packages`` loads."""
    try:
        script = rscript()
    except BackendError:
        return False
    names = ", ".join(f'"{p}"' for p in packages)
    check = f"quit(status = !all(sapply(c({names}), requireNamespace, quietly = TRUE)))"
    result = subprocess.run([script, "-e", check], capture_output=True, text=True)
    return result.returncode == 0


def install_help(packages: list[str] | tuple[str, ...], script: str = "Rscript") -> str:
    """Exactly how to install R packages, on Windows, macOS and Linux."""
    names = ", ".join(f"'{p}'" for p in packages)
    command = (
        f'"{script}" -e "lib <- Sys.getenv(\'R_LIBS_USER\'); dir.create(lib, recursive = TRUE, '
        f"showWarnings = FALSE); install.packages(c({names}), lib = lib, "
        "repos = 'https://cloud.r-project.org')\""
    )
    return (
        f"the R packages {', '.join(packages)} are missing. Install them with this one command "
        "(the same on Windows, macOS and Linux; it installs into your own R library; in "
        "PowerShell, put & and a space before it):\n"
        f"  {command}\n"
        "Windows and macOS (R from cloud.r-project.org): nothing else is needed. "
        "Linux: R builds packages from source, so install a compiler first: "
        "sudo apt-get install -y r-base-dev (Debian, Ubuntu) or sudo dnf install -y R-devel "
        "(Fedora). Then run rain estimate again."
    )


def run_r(
    estimator: str,
    spec: dict[str, Any],
    data_path: Path,
    timeout_s: int = 3600,
    *,
    draws: bool = False,
) -> dict:
    """Run an R estimator and return its parsed results.

    With ``draws``, run it once per ``.rain_draw_<k>`` column of the data through
    ``draws.R`` (power simulations) and return ``{"se": [...], "estimate": [...], ...}``.
    """
    if estimator not in R_SCRIPTS:
        raise BackendError(
            f"the R backend has no estimator {estimator!r} yet; available: {sorted(R_SCRIPTS)}"
        )
    folder = resources.files("rain.backends").joinpath("r")
    with (
        tempfile.TemporaryDirectory(prefix="rain-") as tmp,
        resources.as_file(folder) as scripts,
    ):
        spec_path = Path(tmp) / "spec.json"
        out_path = Path(tmp) / "results.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        script = [str(scripts / R_SCRIPTS[estimator])]
        if draws:
            script.insert(0, str(scripts / "draws.R"))
        done = subprocess.run(
            [
                rscript(),
                "--no-save",
                "--no-restore",
                *script,
                str(spec_path),
                str(data_path),
                str(out_path),
            ],
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        missing = re.search(r"RAIN_MISSING_R_PACKAGES: (\S+)", done.stderr or "")
        if missing:
            raise BackendError(install_help(missing.group(1).split(","), rscript()))
        if done.returncode != 0 or not out_path.exists():
            last = (done.stderr or done.stdout).strip().splitlines()[-5:]
            raise BackendError("R backend failed: " + " | ".join(last))
        return json.loads(out_path.read_text(encoding="utf-8"))
