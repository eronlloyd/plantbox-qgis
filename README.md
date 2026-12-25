# ictdesign for QGIS

> **Not taking contributions.** This is an earlier ictdesign.dev experiment and isn't maintained
> right now, so pull requests won't be reviewed. Questions are welcome in the ictdesign
> [Discussions](https://github.com/eronlloyd/ictdesign/discussions); the active projects are listed in
> [governance](https://github.com/eronlloyd/ictdesign/blob/main/GOVERNANCE.md#repositories).

## Overview

The ictdesign QGIS plugin brings outside plant (OSP) design into QGIS with the
[ictdesign](https://github.com/eronlloyd/ictdesign) library, the way
[netbox-facilities](https://github.com/eronlloyd/netbox-facilities) brings it into NetBox. It
also provides toolbars, menus and dialogs for the
[PlantBox database](https://github.com/telecomcraft/plantbox-db-api).

Its **ictdesign** Processing provider (Processing Toolbox > ictdesign > Outside plant, and
Imagery) has:

| Algorithm | Id | What it does |
|---|---|---|
| Design FTTH network (PON) | `ictdesign:ftth` | From street centerlines, parcels and a central office, lays out a centralized-split XGS-PON or GPON network (ictdesign `network.pon.ftth.design`): FATs along each block face, distribution hubs, splice cases, F1, F2, distribution and drop cables, and each ONT's loss budget and addresses. Writes them as layers, to memory or a GeoPackage. |
| Make a sample town | `ictdesign:sample` | Streets, parcels and a central office of a fictional mid-Atlantic town or a simpler neighborhood (ictdesign `spaces.towns`, `spaces.streets`), to try the design on. The same seed gives the same place. |
| Detect utility poles | `ictdesign:detect_poles` | Finds the utility poles in the imagery inside an area's polygons with a pole model you train (an ONNX file with its card), and makes a point for each with its score and status `detected`. Any raster layer works (GeoTIFF, WMS, XYZ) if it is sharp enough: about 7.5 cm a pixel. |
| Make pole training chips | `ictdesign:pole_chips` | Cuts the imagery of an area where every pole is marked into square chips, with where the poles are in each, into a training folder. Run it on the poles you reviewed (status accepted, rejected or moved) to train the next model. |

Both run in models, batch mode and scripts:

```python
processing.run(
    "ictdesign:ftth",
    {
        "STREETS": streets,
        "STREET_NAME": "name",
        "PARCELS": parcels,
        "CENTRAL_OFFICE": co,
        "CABLES": "ogr:dbname='ftth.gpkg' table=\"cables\" (geom)",
        "FATS": "TEMPORARY_OUTPUT",
        "FDHS": "TEMPORARY_OUTPUT",
        "SPLICE_CASES": "TEMPORARY_OUTPUT",
        "ONTS": "TEMPORARY_OUTPUT",
    },
)
```

The layers they write, field by field, are in [docs/layers.md](docs/layers.md) (schema 1, kept
stable for the NetBox plugin and other tools).

Pole detection is a loop you run yourself: detect, review the points, make chips from the
reviewed layer, train again with the code in
[ictdesign-models](https://github.com/eronlloyd/ictdesign-models), and detect with the new
model. The imagery and every model trained on it stay on your machine. The plugin ships no pole
model; the model's card says the chip size and ground sample distance it reads
(`engine/poles.py`).

Layers are read in the parcels' coordinate system, which must be projected (meters or feet,
such as a UTM or State Plane zone). A parcel with no street field fronts the street nearest
its centroid; parcels whose use is `central office` are not served.

## Install

Download `qgis-ictdesign-<version>.zip` (from a release, or the `qgis-ictdesign-plugin` artifact of a CI
run), then in QGIS: Plugins > Manage and Install Plugins > Install from ZIP. Or build it from a
checkout with `python3 scripts/package.py` (it writes `dist/qgis-ictdesign-<version>.zip`). The
plugin is experimental, so tick "Show also experimental plugins" in the plugin manager's
settings to see its updates.

## Requirements

- QGIS 3.44 or newer. The code also takes the QGIS 4 (Qt 6) API; CI runs the tests on the
  `qgis/qgis` `ltr` and `latest` images.
- **A separate Python 3.14 or newer with ictdesign installed.** ictdesign needs Python 3.14,
  which QGIS does not ship, so the plugin runs it in its own interpreter and exchanges
  features with it as JSON (`engine/client.py` in QGIS, `engine/runner.py` in that Python).
  The FTTH design is on ictdesign's `release/0.7` branch until 0.7 is released:

  ```sh
  uv venv -p 3.14 ~/.ictdesign
  uv pip install -p ~/.ictdesign/bin/python "ictdesign @ git+https://github.com/eronlloyd/ictdesign@release/0.7"
  ```

  Then set its path (`~/.ictdesign/bin/python`, or `Scripts\python.exe` on Windows) in
  Processing > Options > Providers > ictdesign, or in the `ICTDESIGN_PYTHON`
  environment variable. Left unset, the plugin looks for `python3.14` on the `PATH`.

  Pole detection also needs numpy and onnxruntime there:
  `uv pip install -p ~/.ictdesign/bin/python numpy onnxruntime`.

## Development

```sh
uvx ruff check --fix .
uvx ruff format .
ICTDESIGN_PYTHON=~/.ictdesign/bin/python python3 -m pytest -q   # QGIS's Python
```

The tests run in QGIS's own Python (on Windows, from the OSGeo4W shell). The engine tests
skip without a Python with ictdesign, and the Processing tests skip without QGIS. CI runs
them in the `qgis/qgis` Docker images ([.github/workflows/tests.yml](.github/workflows/tests.yml)).
