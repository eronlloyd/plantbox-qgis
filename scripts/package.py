"""Build the installable plugin: ``dist/qgis-ictdesign-<version>.zip``, one ``qgis_ictdesign/``
folder with only what QGIS loads (Plugins > Manage and Install Plugins > Install from ZIP).

    python3 scripts/package.py            # writes dist/qgis-ictdesign-<version>.zip
    python3 scripts/package.py --list     # prints the files it would hold

A build from a clean checkout is the same on every machine (no git needed).
"""

import argparse
import configparser
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "qgis_ictdesign"  # the folder QGIS installs the plugin as
INCLUDE = ("__init__.py", "ictdesign_plugin.py", "ictdesign_dialog.py", "metadata.txt", "LICENSE",
           "README.md", "algorithms/", "engine/", "docs/")  # fmt: skip
STAMP = (2026, 1, 1, 0, 0, 0)  # every entry's time, so two builds are byte-identical


def version() -> str:
    meta = configparser.ConfigParser(interpolation=None, strict=False)
    meta.read(ROOT / "metadata.txt", encoding="utf-8")
    return meta["general"]["version"]


def files() -> list[str]:
    """The files the plugin needs, sorted: those under ``INCLUDE``, less caches and bytecode."""
    out = []
    for item in INCLUDE:
        path = ROOT / item
        found = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        out += [p.relative_to(ROOT).as_posix() for p in found
                if "__pycache__" not in p.parts and p.suffix != ".pyc"]  # fmt: skip
    return sorted(out)


def build(dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"qgis-ictdesign-{version()}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files():
            info = zipfile.ZipInfo(f"{NAME}/{f}", STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, (ROOT / f).read_bytes())
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--list", action="store_true", help="print the files and stop")
    ap.add_argument("--dest", default=str(ROOT / "dist"))
    a = ap.parse_args()
    if a.list:
        print("\n".join(files()))
        return 0
    print(build(Path(a.dest)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
