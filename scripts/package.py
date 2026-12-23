"""Build the installable plugin: ``dist/plantbox-<version>.zip``, one ``plantbox/`` folder with
only what QGIS loads (Plugins > Manage and Install Plugins > Install from ZIP).

    python3 scripts/package.py            # writes dist/plantbox-<version>.zip
    python3 scripts/package.py --list     # prints the files it would hold

It takes the files git tracks, so a build from a clean checkout is the same on every machine.
"""

import argparse
import configparser
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "plantbox"
INCLUDE = ("__init__.py", "plantbox.py", "plantbox_dialog.py", "metadata.txt", "LICENSE",
           "README.md", "algorithms/", "engine/", "docs/")  # fmt: skip
STAMP = (2026, 1, 1, 0, 0, 0)  # every entry's time, so two builds are byte-identical


def version() -> str:
    meta = configparser.ConfigParser(interpolation=None, strict=False)
    meta.read(ROOT / "metadata.txt", encoding="utf-8")
    return meta["general"]["version"]


def files() -> list[str]:
    """The tracked files the plugin needs, sorted."""
    out = subprocess.run(  # noqa: S603 (fixed arguments)
        ["git", "ls-files", "-z"],  # noqa: S607 (git from PATH, as a developer runs it)
        cwd=ROOT, capture_output=True, check=True,
    )  # fmt: skip
    tracked = [p for p in out.stdout.decode().split("\0") if p]

    def wanted(p: str) -> bool:
        return any(p == i or (i.endswith("/") and p.startswith(i)) for i in INCLUDE)

    return sorted(p for p in tracked if wanted(p))


def build(dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"{NAME}-{version()}.zip"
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
