"""The plugin zip holds what QGIS loads and nothing else, the same bytes every build, and the
plugin loads from it."""

import importlib.util
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("package", ROOT / "scripts" / "package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


def test_the_zip_holds_the_plugin_and_not_its_tests(tmp_path):
    path = package.build(tmp_path)
    assert path.name == f"plantbox-{package.version()}.zip"
    names = zipfile.ZipFile(path).namelist()
    assert {"plantbox/__init__.py", "plantbox/metadata.txt", "plantbox/engine/runner.py",
            "plantbox/engine/poles.py", "plantbox/algorithms/poles.py"} <= set(names)  # fmt: skip
    assert all(n.startswith("plantbox/") for n in names)
    assert not [n for n in names if "/tests/" in n or "archive" in n or n.endswith(".pyc")]


def test_two_builds_are_byte_identical(tmp_path):
    a = package.build(tmp_path / "a").read_bytes()
    b = package.build(tmp_path / "b").read_bytes()
    assert a == b


def test_the_plugin_loads_from_the_zip(tmp_path, qgis_app):
    zipfile.ZipFile(package.build(tmp_path)).extractall(tmp_path / "plugins")
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import plantbox; "
            "from plantbox.algorithms.provider import PlantBoxProvider; "
            "from plantbox.engine import runner; print(runner.PROTOCOL)")  # fmt: skip
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path / "plugins")],
                          capture_output=True, text=True, check=False)  # fmt: skip
    assert done.stdout.strip() == "1", done.stderr
