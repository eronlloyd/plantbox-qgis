"""The engine: the runner run in a Python with ictdesign, through the client, without QGIS."""

import json
import subprocess
import sys

import pytest
from qgis_ictdesign.engine import client, runner

E, N = 500000.0, 4400000.0  # a UTM easting and northing, m


def _request_from(sample: dict, *, streets_named: bool = True) -> dict:
    """An FTTH request made of a sample's layers, as the plugin sends one."""
    layers = sample["layers"]
    return {
        "task": "ftth",
        "crs": "EPSG:32618",
        "streets": [{"name": f["properties"]["name"], "kind": f["properties"]["kind"],
                     "points": f["geometry"]["coordinates"]} for f in layers["streets"]],
        "parcels": [{"id": f["properties"]["id"], "outline": f["geometry"]["coordinates"][0],
                     "number": f["properties"]["number"], "use": f["properties"]["use"],
                     "street": f["properties"]["street"] if streets_named else ""}
                    for f in layers["parcels"]],
        "co": {"name": "CO", "point": layers["central_office"][0]["geometry"]["coordinates"]},
    }  # fmt: skip


def _sample(python, kind="neighborhood", parcels=120, seed=7):
    return client.run({"task": "sample", "crs": "EPSG:32618",
                       "options": {"kind": kind, "parcels": parcels, "seed": seed,
                                   "origin_m": [E, N]}}, python)  # fmt: skip


def _one_street() -> dict:
    """Oak St runs 200 m east from (E, N); four 20 m by 30 m lots front it on its south
    side, 5 m back, from 20 m along; the central office stands north of its west end."""
    lots = [[[E + x, N - 5], [E + x + 20, N - 5], [E + x + 20, N - 35], [E + x, N - 35],
             [E + x, N - 5]] for x in (20, 40, 60, 80)]  # fmt: skip
    return {"task": "ftth", "crs": "EPSG:32618",
            "streets": [{"name": "Oak St", "kind": "local", "points": [[E, N], [E + 200, N]]}],
            "parcels": [{"id": f"P{k}", "outline": o, "number": 100 + 2 * k}
                        for k, o in enumerate(lots)],
            "co": {"name": "CO", "point": [E + 5, N + 10]}}  # fmt: skip


def test_same_seed_gives_byte_identical_layers(ictdesign_python):
    a = json.dumps(_sample(ictdesign_python), sort_keys=True)
    assert a == json.dumps(_sample(ictdesign_python), sort_keys=True)
    assert a != json.dumps(_sample(ictdesign_python, seed=8), sort_keys=True)


def test_sample_sits_at_its_origin(ictdesign_python):
    s = _sample(ictdesign_python)
    pts = [q for f in s["layers"]["parcels"] for q in f["geometry"]["coordinates"][0]]
    pts += [q for f in s["layers"]["streets"] for q in f["geometry"]["coordinates"]]
    assert min(p[0] for p in pts) == pytest.approx(E)
    assert max(p[1] for p in pts) == pytest.approx(N)


def test_ftth_on_a_sample_matches_the_library(ictdesign_python):
    """A neighborhood sent out as GIS layers and read back designs as the library designs it
    directly: the bridge loses nothing."""
    r = client.run(_request_from(_sample(ictdesign_python)), ictdesign_python)
    direct = subprocess.run(  # noqa: S603 (our interpreter, our snippet)
        [ictdesign_python, "-c",
         "import json; from ictdesign.spaces.streets import neighborhood;"
         "from ictdesign.network.pon.ftth import design;"
         "d = design(neighborhood(parcels=120, seed=7));"
         "print(json.dumps([len(d.fats), len(d.fdhs), len(d.splice_cases), len(d.splitters),"
         " d.olts, round(sum(c.length_m for c in d.cables), 1)]))"],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    s = r["summary"]
    total = round(sum(f["properties"]["length_m"] for f in r["layers"]["cables"]), 1)
    assert [s["fats"], s["fdhs"], s["splice_cases"], s["splitters"], s["olts"], total] == \
        json.loads(direct)  # fmt: skip
    assert s["parcels"] == 120  # the central office's own lot is not served
    assert r["problems"] == []


def test_ftth_replays(ictdesign_python):
    req = _request_from(_sample(ictdesign_python))
    a = client.run(req, ictdesign_python)
    b = client.run(json.loads(json.dumps(req)), ictdesign_python)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_parcels_without_a_street_front_the_nearest(ictdesign_python):
    r = client.run(_request_from(_sample(ictdesign_python), streets_named=False),
                   ictdesign_python)  # fmt: skip
    assert r["summary"]["parcels"] == 120
    assert all(f["properties"]["address"] for f in r["layers"]["onts"])


def test_one_street_by_hand(ictdesign_python):
    """Worked by hand: the FAT stands midway along its lots' frontages (30 m and 90 m along
    Oak St: 60 m); each ONT sits at its lot's centroid; the first lot's drop runs 30 m along
    the street from the FAT to its frontage and 20 m in to the centroid, 50 m, with 5 %
    slack: 52.5 m."""
    r = client.run(_one_street(), ictdesign_python)
    layers = r["layers"]
    assert [f["geometry"]["coordinates"] for f in layers["fats"]] == [[E + 60, N]]
    assert [f["geometry"]["coordinates"] for f in layers["onts"]] == \
        [[E + 30, N - 20], [E + 50, N - 20], [E + 70, N - 20], [E + 90, N - 20]]  # fmt: skip
    drops = {f["properties"]["name"]: f["properties"]["length_m"] for f in layers["cables"]
             if f["properties"]["level"] == "drop"}  # fmt: skip
    assert drops["DR-P0"] == pytest.approx((30 + 20) * 1.05)
    assert drops["DR-P1"] == pytest.approx((10 + 20) * 1.05)
    assert [f["properties"]["address"] for f in layers["onts"]][0] == "100 Oak St"


@pytest.mark.parametrize(("change", "message"), [
    ({"streets": []}, "no streets"),
    ({"parcels": []}, "no parcels"),
    ({"co": None}, "no central office"),
    ({"options": {"hue": 1}}, "Unknown options: hue"),
    ({"task": "paint"}, "Unknown task"),
])  # fmt: skip
def test_errors_come_back_as_messages(ictdesign_python, change, message):
    with pytest.raises(client.EngineError, match=message):
        client.run({**_one_street(), **change}, ictdesign_python)


def test_wrong_protocol_is_refused():
    with pytest.raises(runner.RequestError, match="protocol"):
        runner.run({"protocol": 99, "task": "ftth"})


def test_a_python_without_ictdesign_says_so(tmp_path):
    bare = sys.executable  # the test's own Python, which need not have ictdesign
    try:
        import ictdesign  # noqa: F401
    except ImportError:
        with pytest.raises(client.EngineError, match="ictdesign is not installed"):
            client.run(_one_street(), bare)
    else:
        pytest.skip("this Python has ictdesign")


def test_find_python_order(monkeypatch, tmp_path):
    exe = tmp_path / "python"
    exe.write_text("")
    monkeypatch.setenv(client.ENV, str(exe))
    assert client.find_python() == str(exe)
    assert client.find_python(sys.executable) == sys.executable  # the setting wins
    monkeypatch.setenv(client.ENV, str(tmp_path / "missing"))
    with pytest.raises(client.EngineError, match="does not exist"):
        client.find_python()


def test_find_python_reads_the_old_name(monkeypatch, tmp_path):
    exe = tmp_path / "python"
    exe.write_text("")
    monkeypatch.delenv(client.ENV, raising=False)
    monkeypatch.setenv(client.OLD_ENV, str(exe))
    assert client.find_python() == str(exe)
