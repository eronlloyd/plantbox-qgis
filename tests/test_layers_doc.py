"""docs/layers.md matches the fields the algorithms write, so the documented schema holds."""

import re
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs" / "layers.md"


def _tables() -> dict[str, list[tuple[str, str]]]:
    out, layer = {}, None
    for line in DOC.read_text(encoding="utf-8").splitlines():
        m = re.match(r"### (\w+) \(", line)
        if line.startswith("## "):
            layer = None
        if m:
            layer = m.group(1)
            out[layer] = []
        elif layer and line.startswith("| ") and not line.startswith("| Field"):
            name, kind = (c.strip() for c in line.strip("|").split("|")[:2])
            out[layer].append((name, kind))
    return out


def test_doc_matches_the_algorithms(qgis_app):
    from qgis_ictdesign.algorithms import ftth, poles, sample

    assert _tables() == {**ftth.SCHEMAS, **sample.SCHEMAS, "poles": poles.SCHEMA}


def test_runner_writes_the_documented_fields(ictdesign_python):
    """Every field the runner sends is documented, for both tasks."""
    from qgis_ictdesign.engine import client

    tables = _tables()
    sample = client.run({"task": "sample", "crs": "EPSG:32618",
                         "options": {"kind": "neighborhood", "parcels": 40, "seed": 1}},
                        ictdesign_python)  # fmt: skip
    layers = sample["layers"]
    ftth = client.run({
        "task": "ftth", "crs": "EPSG:32618",
        "streets": [{"name": f["properties"]["name"], "kind": f["properties"]["kind"],
                     "points": f["geometry"]["coordinates"]} for f in layers["streets"]],
        "parcels": [{"id": f["properties"]["id"], "outline": f["geometry"]["coordinates"][0],
                     "use": f["properties"]["use"]} for f in layers["parcels"]],
        "co": {"point": layers["central_office"][0]["geometry"]["coordinates"]},
    }, ictdesign_python)  # fmt: skip
    for response in (sample, ftth):
        for layer, features in response["layers"].items():
            assert set(features[0]["properties"]) == {n for n, _ in tables[layer]}, layer
