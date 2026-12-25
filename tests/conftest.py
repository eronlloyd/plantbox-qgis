"""Shared set-up: the plugin importable as ``qgis_ictdesign`` (as QGIS loads it, by its folder
name), and one headless QGIS for the tests that need it.

The engine tests need a Python with ictdesign (3.14 or newer): set
``ICTDESIGN_PYTHON`` to it, or have ``python3.14`` on the ``PATH``; without one
they are skipped. The QGIS tests need QGIS's Python bindings and are skipped without them.
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_plugins = Path(tempfile.mkdtemp(prefix="qgis-ictdesign-plugins-"))
(_plugins / "qgis_ictdesign").symlink_to(ROOT, target_is_directory=True)
sys.path.insert(0, str(_plugins))  # qgis_ictdesign, as QGIS imports the plugin

from qgis_ictdesign.engine import client  # noqa: E402 (after the path is set)

_keep = []


@pytest.fixture(scope="session")
def ictdesign_python():
    """The interpreter with ictdesign, or skip."""
    try:
        return client.find_python()
    except client.EngineError as exc:
        pytest.skip(str(exc))


@pytest.fixture(scope="session")
def qgis_app():
    """One headless QGIS application with Processing and the ictdesign provider, or skip."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    qgis_core = pytest.importorskip("qgis.core")
    app = qgis_core.QgsApplication.instance()
    if app is None:
        prefix = os.environ.get("QGIS_PREFIX_PATH")
        if not prefix and os.name == "nt":
            prefix = r"C:\Program Files\QGIS 3.44.8\apps\qgis"
        if prefix:
            qgis_core.QgsApplication.setPrefixPath(prefix, True)
        app = qgis_core.QgsApplication([], False)
        app.initQgis()
    for where in (os.environ.get("QGIS_PLUGINS_PATH", ""), "/usr/share/qgis/python/plugins"):
        if where and where not in sys.path and Path(where, "processing").exists():
            sys.path.append(where)
    from processing.core.Processing import Processing

    Processing.initialize()
    from qgis_ictdesign.algorithms.provider import IctdesignProvider

    registry = qgis_core.QgsApplication.processingRegistry()
    if registry.providerById("ictdesign") is None:
        _keep.append(IctdesignProvider())  # Python must hold the provider, or it is lost
        registry.addProvider(_keep[-1])
    return app
