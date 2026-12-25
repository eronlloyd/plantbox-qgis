"""Pole detection: the card, the heatmap's peaks, the runner's task with a hand-made model, and
the Processing algorithms on imagery with poles at known places.

The model here is not trained: it is four ONNX operations that score how dark each 4 × 4 block
of pixels is, which finds the dark dots the test imagery draws for poles. It stands in for a
trained model so the whole loop (render, chip, run, merge, clip, write) is tested exactly.
"""

import json
import subprocess
import textwrap

import pytest
from qgis_ictdesign.engine import client, poles

CARD = """\
[model]
slug = "dark-dots"
version = "0.0"
task = "keypoints"
classes = ["pole"]
input_px = {size}
gsd_m = 0.075
stride_px = 4
"""

MAKE_MODEL = textwrap.dedent("""
    import sys
    import numpy as np
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    size = int(sys.argv[2])
    c = lambda name, v: numpy_helper.from_array(np.array(v, dtype=np.float32), name)
    nodes = [
        helper.make_node("ReduceMean", ["image", "axes"], ["gray"], keepdims=1),
        helper.make_node("Sub", ["one", "gray"], ["dark"]),
        helper.make_node("Conv", ["dark", "w"], ["share"], strides=[4, 4]),
        helper.make_node("Mul", ["share", "gain"], ["g"]),
        helper.make_node("Add", ["g", "bias"], ["z"]),
        helper.make_node("Sigmoid", ["z"], ["heatmap"]),
    ]
    inits = [numpy_helper.from_array(np.array([1], dtype=np.int64), "axes"), c("one", 1.0),
             c("w", np.full((1, 1, 4, 4), 1 / 16)), c("gain", 20.0), c("bias", -10.0)]
    graph = helper.make_graph(
        nodes, "dark-dots",
        [helper.make_tensor_value_info("image", TensorProto.FLOAT, [1, 3, size, size])],
        [helper.make_tensor_value_info("heatmap", TensorProto.FLOAT, None)], inits)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)])
    model.ir_version = 9
    onnx.save(model, sys.argv[1])
""")


@pytest.fixture(scope="module")
def model(ictdesign_python, tmp_path_factory):
    """The dark-dot model and its card, for chips of 128 pixels."""
    here = tmp_path_factory.mktemp("model")
    path = here / "dark-dots.onnx"
    done = subprocess.run([ictdesign_python, "-c", MAKE_MODEL, str(path), "128"],
                          capture_output=True, text=True, check=False)  # fmt: skip
    if done.returncode:
        pytest.skip(f"no onnx in the ictdesign Python: {done.stderr.strip()[-200:]}")
    (here / "dark-dots.toml").write_text(CARD.format(size=128))
    return path


def test_merge_keeps_the_highest_of_points_closer_than_the_distance():
    pts = [(0.0, 0.0, 0.6), (1.0, 0.0, 0.9), (2.6, 0.0, 0.7), (10.0, 0.0, 0.5)]
    assert poles.merge(pts, 1.5) == [(1.0, 0.0, 0.9), (2.6, 0.0, 0.7), (10.0, 0.0, 0.5)]
    assert poles.merge(pts, 0.0) == sorted(pts, key=lambda p: -p[2])


def test_a_peak_is_the_weighted_middle_of_its_cells():
    np = pytest.importorskip("numpy")
    heat = np.zeros((8, 8))
    heat[2, 3], heat[2, 4] = 0.9, 0.3  # a pole a quarter of a cell right of cell (2, 3)
    heat[6, 6] = 0.4  # below the threshold
    ((x, y, score),) = poles.peaks(heat, 0.5, 4)
    # x: cells 3 and 4 weighted 0.9 and 0.3 -> 3.25, its middle (3.25 + 0.5) * 4 = 15 px
    assert (x, y, score) == pytest.approx((15.0, 10.0, 0.9))


def test_a_card_says_how_the_model_reads_imagery(tmp_path):
    onnx = tmp_path / "m.onnx"
    with pytest.raises(poles.ModelError, match="No card for m.onnx"):
        poles.card(onnx)
    (tmp_path / "model.toml").write_text(CARD.format(size=512))
    assert poles.card(onnx)["gsd_m"] == 0.075
    (tmp_path / "m.toml").write_text(CARD.format(size=510))
    with pytest.raises(poles.ModelError, match="multiple of stride_px"):
        poles.card(onnx)
    (tmp_path / "m.toml").write_text(CARD.format(size=512).replace("keypoints", "detection"))
    with pytest.raises(poles.ModelError, match="not a keypoint model"):
        poles.card(onnx)


def _chip(path, size, dots, gray=180):
    """A chip of light gray with 4 × 4 pixel black dots at the given top-left pixels."""
    rows = [bytearray([gray] * size * 3) for _ in range(size)]
    for c, r in dots:
        for y in range(r, r + 4):
            rows[y][c * 3 : (c + 4) * 3] = bytes(12)
    path.write_bytes(b"".join(rows))


def test_runner_finds_the_dots_and_merges_the_overlap(model, tmp_path):
    # Two chips 64 px apart that overlap by 64 px; a dot at x 100-104 in the first is at
    # x 36-40 in the second. A second dot is only in the second chip.
    _chip(tmp_path / "a.rgb", 128, [(100, 20)])
    _chip(tmp_path / "b.rgb", 128, [(36, 20), (80, 90)])
    chips = [{"path": str(tmp_path / "a.rgb"), "x0_m": 1000.0, "y0_m": 5000.0},
             {"path": str(tmp_path / "b.rgb"), "x0_m": 1004.8, "y0_m": 5000.0}]  # fmt: skip
    r = client.run({"task": "detect_poles", "model": str(model), "chips": chips})
    assert r["summary"] == {"chips": 2, "found": 3, "poles": 2, "model": "dark-dots 0.0"}
    got = sorted(tuple(f["geometry"]["coordinates"]) for f in r["layers"]["poles"])
    # the dot's middle is pixel 102, 22: 1000 + 102 * 0.075 = 1007.65, 5000 - 22 * 0.075
    assert got[0] == pytest.approx((1007.65, 4998.35), abs=0.08)
    assert got[1] == pytest.approx((1004.8 + 82 * 0.075, 5000 - 92 * 0.075), abs=0.08)
    first = r["layers"]["poles"][0]["properties"]
    assert first["status"] == "detected" and first["model"] == "dark-dots"
    assert first["id"] == "pole:D-1" and 0.5 <= first["score"] <= 1


def test_runner_explains_a_chip_of_the_wrong_size(model, tmp_path):
    _chip(tmp_path / "a.rgb", 64, [])
    chips = [{"path": str(tmp_path / "a.rgb"), "x0_m": 0.0, "y0_m": 0.0}]
    with pytest.raises(client.EngineError, match="is not 128 × 128 RGB"):
        client.run({"task": "detect_poles", "model": str(model), "chips": chips})


# Imagery for the algorithms: a GeoTIFF at 0.075 m in UTM 18N, light gray, with black 4 x 4
# pixel dots, each a "pole", and an area polygon inside it.
LEFT, TOP, GSD, PX = 500000.0, 4400000.0, 0.075, 600
DOTS = [(50, 60), (300, 61), (520, 400), (200, 590)]  # top-left pixels; the last is outside


def _pole(c, r):
    return (LEFT + (c + 2) * GSD, TOP - (r + 2) * GSD)  # the middle of the dot


@pytest.fixture(scope="module")
def imagery(qgis_app, tmp_path_factory):
    gdal = pytest.importorskip("osgeo.gdal")
    gdal.UseExceptions()
    from qgis.core import QgsRasterLayer, QgsVectorLayer

    here = tmp_path_factory.mktemp("imagery")
    tif = str(here / "imagery.tif")
    ds = gdal.GetDriverByName("GTiff").Create(tif, PX, PX, 3, gdal.GDT_Byte)
    ds.SetGeoTransform((LEFT, GSD, 0, TOP, 0, -GSD))
    ds.SetProjection("EPSG:32618")
    rows = [bytearray([180]) * PX for _ in range(PX)]
    for c, r in DOTS:
        for y in range(r, r + 4):
            rows[y][c : c + 4] = bytes(4)
    for band in (1, 2, 3):
        ds.GetRasterBand(band).WriteRaster(0, 0, PX, PX, bytes(b"".join(rows)))
    ds = None
    raster = QgsRasterLayer(tif, "imagery")
    assert raster.isValid()
    # the area: the top 580 pixels (43.5 m), so the last dot is outside it
    x1, y1 = LEFT + PX * GSD, TOP - 580 * GSD
    area = QgsVectorLayer("Polygon?crs=EPSG:32618", "area", "memory")
    from qgis.core import QgsFeature, QgsGeometry

    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromWkt(f"POLYGON(({LEFT} {TOP},{x1} {TOP},{x1} {y1},"
                                      f"{LEFT} {y1},{LEFT} {TOP}))"))  # fmt: skip
    area.dataProvider().addFeatures([f])
    return raster, area


@pytest.fixture(scope="module")
def big_model(ictdesign_python, tmp_path_factory):
    here = tmp_path_factory.mktemp("big")
    path = here / "dark-dots.onnx"
    done = subprocess.run([ictdesign_python, "-c", MAKE_MODEL, str(path), "256"],
                          capture_output=True, text=True, check=False)  # fmt: skip
    if done.returncode:
        pytest.skip(f"no onnx in the ictdesign Python: {done.stderr.strip()[-200:]}")
    (here / "dark-dots.toml").write_text(CARD.format(size=256))
    return path


@pytest.fixture(scope="module")
def detected(imagery, big_model):
    import processing

    raster, area = imagery
    return processing.run("ictdesign:detect_poles", {
        "AREA": area, "IMAGERY": raster, "MODEL": str(big_model), "THRESHOLD": 0.5,
        "MERGE": 1.5, "OUTPUT": "TEMPORARY_OUTPUT"})  # fmt: skip


def test_detect_poles_finds_each_pole_in_the_area_once(detected):
    layer = detected["OUTPUT"]
    assert detected["POLES"] == 3 == layer.featureCount()
    assert layer.crs().authid() == "EPSG:32618"
    got = sorted((f.geometry().asPoint().x(), f.geometry().asPoint().y())
                 for f in layer.getFeatures())  # fmt: skip
    want = sorted(_pole(c, r) for c, r in DOTS[:3])
    for g, w in zip(got, want, strict=True):
        assert g == pytest.approx(w, abs=0.1)  # within about a pixel
    f = next(layer.getFeatures())
    assert f["status"] == "detected" and f["model_version"] == "0.0"
    assert [x.name() for x in layer.fields()] == [n for n, _ in __import__(
        "qgis_ictdesign.algorithms.poles", fromlist=["SCHEMA"]).SCHEMA]  # fmt: skip


def _reviewed(detected, statuses):
    """The detected layer with each point's status set, in order of easting."""
    layer = detected["OUTPUT"]
    feats = sorted(layer.getFeatures(), key=lambda f: f.geometry().asPoint().x())
    i = layer.fields().indexOf("status")
    layer.startEditing()
    for f, s in zip(feats, statuses, strict=True):
        layer.changeAttributeValue(f.id(), i, s)
    layer.commitChanges()
    return layer


def _chips(imagery, layer, folder):
    import processing

    raster, area = imagery
    return processing.run("ictdesign:pole_chips", {
        "AREA": area, "IMAGERY": raster, "POLES": layer, "STATUS": "status", "GSD": GSD,
        "SIZE": 256, "OUTPUT": str(folder)})  # fmt: skip


def test_chips_skip_a_chip_with_a_pole_not_reviewed(imagery, detected, tmp_path):
    layer = _reviewed(detected, ["accepted", "detected", "rejected"])
    r = _chips(imagery, layer, tmp_path)
    # the area takes 4 x 3 chips of 19.2 m on the system's grid; one holds the pole at x 300
    assert r["SKIPPED"] == 1 and r["CHIPS"] == 11


def test_chips_carry_the_poles_in_pixels(imagery, detected, tmp_path):
    layer = _reviewed(detected, ["accepted", "moved", "rejected"])
    r = _chips(imagery, layer, tmp_path)
    assert r["SKIPPED"] == 0 and r["CHIPS"] == 12
    labels = json.loads((tmp_path / "labels.json").read_text())
    assert (labels["format"], labels["gsd_m"], labels["size_px"]) == ("pole-chips", GSD, 256)
    chips = {c["file"]: c for c in labels["chips"]}
    # UTM 500000 / 19.2 m = column 26041.67 -> chips start at column 26041 (499987.2 m), so
    # the imagery's left edge is 12.8 m (170.67 px) into the first chip
    first = chips["chips/26041_-229167.png"]
    assert first["x0_m"] == pytest.approx(26041 * 19.2)
    pole = first["poles"][0]
    assert pole == pytest.approx([(LEFT - 26041 * 19.2) / GSD + 52, (first["y0_m"] - TOP) / GSD
                                  + 62], abs=1.5)  # fmt: skip
    assert sum(len(c["poles"]) for c in labels["chips"]) == 2
    assert sum(len(c["not_poles"]) for c in labels["chips"]) == 1
    from qgis.PyQt.QtGui import QImage

    for c in labels["chips"]:  # each label sits on its dot in the rendered chip
        image = QImage(str(tmp_path / c["file"]))
        assert image.width() == 256
        for x, y in c["poles"] + c["not_poles"]:
            assert image.pixelColor(int(x), int(y)).red() < 60
    # again on the same folder: the same chips, replaced
    _chips(imagery, layer, tmp_path)
    assert len(json.loads((tmp_path / "labels.json").read_text())["chips"]) == 12
