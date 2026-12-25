"""The Processing algorithms in a headless QGIS: sample town in, FTTH layers out."""

import pytest

OUTPUTS = ("CABLES", "FATS", "FDHS", "SPLICE_CASES", "ONTS")


def _sample(crs="EPSG:32618", easting=500000.0, northing=4400000.0, count=300):
    import processing

    return processing.run("ictdesign:sample", {
        "KIND": 0, "COUNT": count, "SEED": 0, "CRS": crs, "EASTING": easting,
        "NORTHING": northing, "STREETS": "TEMPORARY_OUTPUT", "PARCELS": "TEMPORARY_OUTPUT",
        "CENTRAL_OFFICE": "TEMPORARY_OUTPUT"})  # fmt: skip


def _ftth(s, **outputs):
    import processing

    return processing.run("ictdesign:ftth", {
        "STREETS": s["STREETS"], "STREET_NAME": "name", "STREET_KIND": "kind",
        "PARCELS": s["PARCELS"], "PARCEL_ID": "id", "PARCEL_STREET": "street",
        "PARCEL_NUMBER": "number", "PARCEL_USE": "use", "CENTRAL_OFFICE": s["CENTRAL_OFFICE"],
        **{k: outputs.get(k, "TEMPORARY_OUTPUT") for k in OUTPUTS}})  # fmt: skip


@pytest.fixture(scope="module")
def town(qgis_app, ictdesign_python):
    s = _sample()
    return s, _ftth(s)


def test_provider_lists_its_algorithms(qgis_app):
    from qgis.core import QgsApplication

    p = QgsApplication.processingRegistry().providerById("ictdesign")
    assert sorted(a.name() for a in p.algorithms()) == [
        "detect_poles",
        "ftth",
        "pole_chips",
        "sample",
    ]


def test_sample_town_layers(town):
    s, _ = town
    assert s["PARCELS"].featureCount() == 301  # 300 served and the central office's lot
    assert s["CENTRAL_OFFICE"].featureCount() == 1
    assert s["STREETS"].crs().authid() == "EPSG:32618"


def test_ftth_serves_every_parcel(town):
    _, r = town
    assert r["ONTS"].featureCount() == 300
    assert r["PROBLEMS"] == 0
    levels = {f["level"] for f in r["CABLES"].getFeatures()}
    assert levels == {"F1", "F2", "distribution", "drop"}
    ont = next(r["ONTS"].getFeatures())
    assert ont["address"] and ont["olt_port"].startswith("OLT-")
    assert ont["max_loss_db"] + ont["margin_db"] == pytest.approx(29.0, abs=0.02)  # N1 budget


def test_ftth_in_feet_matches_meters(town, qgis_app):
    """The same town in a State Plane zone in US feet designs the same: lengths are in
    meters either way."""
    m_per_ft = 1200 / 3937
    _, metric = town
    s = _sample("EPSG:2272", 2_000_000.0, 300_000.0)
    feet = _ftth(s)
    length = lambda r: round(sum(f["length_m"] for f in r["CABLES"].getFeatures()), 0)  # noqa: E731
    assert length(feet) == length(metric)
    a = next(metric["FATS"].getFeatures()).geometry().asPoint()
    b = next(feet["FATS"].getFeatures()).geometry().asPoint()
    assert (b.x() - 2_000_000.0) * m_per_ft == pytest.approx(a.x() - 500000.0, abs=0.01)


def test_ftth_writes_a_geopackage(town, tmp_path):
    from qgis.core import QgsVectorLayer

    s, _ = town
    gpkg = tmp_path / "ftth.gpkg"
    _ftth(s, ONTS=f"ogr:dbname='{gpkg}' table=\"onts\" (geom)",
          CABLES=f"ogr:dbname='{gpkg}' table=\"cables\" (geom)")  # fmt: skip
    onts = QgsVectorLayer(f"{gpkg}|layername=onts", "onts", "ogr")
    cables = QgsVectorLayer(f"{gpkg}|layername=cables", "cables", "ogr")
    assert onts.isValid() and onts.featureCount() == 300
    assert cables.isValid() and "fibers" in cables.fields().names()
