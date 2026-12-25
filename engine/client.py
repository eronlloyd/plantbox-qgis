"""Send a request to the ictdesign runner and read its answer: the half of the plugin that
runs inside QGIS. It imports nothing from QGIS, so it is tested without it.

ictdesign needs Python 3.14 or newer, which QGIS does not ship, so the runner
(``runner.py``) runs in a separate interpreter. ``find_python`` picks it: the path set in the
plugin's settings, else the ``ICTDESIGN_PYTHON`` environment variable, else
``python3.14`` (or newer) on the ``PATH``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

PROTOCOL = 1
ENV = "ICTDESIGN_PYTHON"
OLD_ENV = "PLANTBOX_ICTDESIGN_PYTHON"  # the name before the plugin was renamed
RUNNER = Path(__file__).with_name("runner.py")
CANDIDATES = ("python3.16", "python3.15", "python3.14")


class EngineError(Exception):
    """The runner could not be started, or answered with an error."""


def find_python(setting: str = "") -> str:
    """The interpreter that runs ictdesign: ``setting`` if given, else the environment
    variable, else the newest ``python3.14`` or later on the ``PATH``.

    Raises
    ------
    EngineError
        None is set or found.
    """
    for given in (setting, os.environ.get(ENV, ""), os.environ.get(OLD_ENV, "")):
        if given:
            if not Path(given).exists() and shutil.which(given) is None:
                raise EngineError(f"The ictdesign Python {given!r} does not exist.")
            return given
    for name in CANDIDATES:
        found = shutil.which(name)
        if found:
            return found
    raise EngineError(
        "No Python with ictdesign was found. Install Python 3.14 or newer with ictdesign, "
        "then set its path in Processing > Options > Providers > ictdesign, or in the "
        f"{ENV} environment variable."
    )


def run(request: dict, python: str = "", timeout_s: float = 600.0) -> dict:
    """Run one request in the ictdesign runner and return its response.

    Parameters
    ----------
    request
        The request (see ``runner``); ``protocol`` is filled in.
    python
        The interpreter (``find_python`` is called on it).
    timeout_s
        How long to wait, s.

    Raises
    ------
    EngineError
        The runner failed or answered with an error.
    """
    exe = find_python(python)
    body = json.dumps(dict(request, protocol=PROTOCOL))
    with tempfile.TemporaryDirectory() as here:  # never run from a folder that holds data
        try:
            done = subprocess.run(  # noqa: S603 (the interpreter the user chose, our script)
                [exe, str(RUNNER)], input=body, capture_output=True, text=True,
                timeout=timeout_s, cwd=here, check=False,
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise EngineError(f"The ictdesign runner did not finish: {exc}") from exc
    try:
        response = json.loads(done.stdout)
    except ValueError:
        tail = (done.stderr or done.stdout).strip().splitlines()[-5:]
        raise EngineError("The ictdesign runner failed:\n" + "\n".join(tail)) from None
    if "error" in response:
        raise EngineError(response["error"])
    if response.get("protocol") != PROTOCOL:
        raise EngineError(f"The runner speaks protocol {response.get('protocol')}, "
                          f"the plugin {PROTOCOL}.")  # fmt: skip
    return response
