"""Run an ictdesign task on GIS features: the half of the plugin that runs outside QGIS.

The ictdesign library needs Python 3.14 or newer, which QGIS does not ship, so the plugin
runs this script in a separate interpreter that has ictdesign installed (see ``client``). It
reads one request as JSON on stdin and writes one response as JSON on stdout.

A request carries the features in a projected coordinate system, in meters (the plugin scales
a foot-based system to meters before it sends them), and the task's options::

    {"protocol": 1, "task": "ftth", "crs": "EPSG:32618",
     "streets": [{"name": "Oak St", "kind": "local", "points": [[e, n], ...]}, ...],
     "parcels": [{"id": "P-1", "outline": [[e, n], ...], "street": "", "number": 0,
                  "use": "residential"}, ...],
     "co": {"name": "CO", "point": [e, n]},
     "options": {"pon_class": "xgs-pon-n1", "split": 32, ...}}

The site grid of the library (mm, x east, y south) is tied to the request's system with its
origin at the top left of the features' extent (``Site.crs`` and ``Site.origin_m``), and every
point the library returns goes back through ``Site.to_crs``. Every calculation is the
library's; this script only translates.

A response is ``{"protocol": 1, "ictdesign": version, "layers": {...}, "problems": [...],
"summary": {...}}``, or ``{"protocol": 1, "error": message}`` with exit status 1.
"""

from __future__ import annotations

import json
import sys

PROTOCOL = 1
CO_SIDE_M = 10.0  # the central office's footprint when it is given as a point
DESIGN_OPTIONS = ("pon_class", "split", "fat_ports", "olt_ports", "fdh_ports",
                  "fdh_splitter_slots", "fdhs_per_splice_case", "spare_pct", "slack_pct",
                  "block", "block6")  # fmt: skip


class RequestError(Exception):
    """A request the runner can't take."""


def _grid(request: dict) -> tuple[float, float]:
    """The site grid's origin: the top left (least easting, greatest northing) of every
    point in the request, m."""
    pts = [p for s in request.get("streets", ()) for p in s["points"]]
    pts += [p for parcel in request.get("parcels", ()) for p in parcel["outline"]]
    if request.get("co"):
        pts.append(request["co"]["point"])
    if not pts:
        raise RequestError("The request has no features.")
    return (min(p[0] for p in pts), max(p[1] for p in pts))


def _to_site(origin: tuple[float, float], p) -> tuple[float, float]:
    """A point of the request (m) on the site grid (mm, y south), to the whole mm."""
    return (round((p[0] - origin[0]) * 1000), round((origin[1] - p[1]) * 1000))


def _unique(names: list[str]) -> list[str]:
    """Street names made unique: the second ``Oak St`` is ``Oak St (2)``, and so on."""
    seen: dict[str, int] = {}
    out = []
    for n in names:
        seen[n] = seen.get(n, 0) + 1
        out.append(n if seen[n] == 1 else f"{n} ({seen[n]})")
    return out


def build_site(request: dict):
    """The ``spaces.site.Site`` a request describes: its streets, parcels and central office.

    A street feature without a name is named ``Street N``; one whose name another feature
    already has gets ``(2)``, ``(3)`` … after it, since the library takes one centerline to a
    street. A parcel that names no street, or one the request has no feature of, fronts the
    street nearest its centroid.
    """
    import math

    from ictdesign.routing.streets import along
    from ictdesign.spaces.site import Site, SiteBuilding
    from ictdesign.spaces.streets import ROUTED, Parcel, Street

    origin = _grid(request)
    raw = request.get("streets") or []
    if not raw:
        raise RequestError("The request has no streets.")
    names = _unique([s.get("name") or f"Street {k}" for k, s in enumerate(raw, 1)])
    streets = []
    for name, s in zip(names, raw, strict=True):
        pts = tuple(_to_site(origin, p) for p in s["points"])
        pts = tuple(p for k, p in enumerate(pts) if k == 0 or p != pts[k - 1])
        if len(pts) < 2:
            continue  # shorter than a millimeter: nothing to route along
        streets.append(Street(name, pts, s.get("kind") or "local"))
    routed = [s for s in streets if s.kind in ROUTED]
    if not routed:
        raise RequestError("None of the streets is one cables run along "
                           f"({', '.join(ROUTED)}).")  # fmt: skip
    by_name: dict[str, list] = {}
    for given, s in zip(raw, names, strict=False):
        by_name.setdefault(given.get("name") or "", []).append(s)

    parcels = []
    for k, p in enumerate(request.get("parcels") or (), 1):
        outline = tuple(_to_site(origin, q) for q in p["outline"])
        if len(outline) > 1 and outline[0] == outline[-1]:
            outline = outline[:-1]  # GIS rings close on their first point; the library's don't
        parcel = Parcel(str(p.get("id") or f"P-{k}"), outline, "", int(p.get("number") or 0),
                        p.get("use") or "residential")  # fmt: skip
        c = parcel.centroid
        given = [s for s in routed if s.name in by_name.get(p.get("street") or "", ())]
        pool = given or routed
        best = min(pool, key=lambda s: (math.dist(along(s.points, c)[1], c), s.name))
        parcels.append(Parcel(parcel.id, outline, best.name, parcel.number, parcel.use))
    if not parcels:
        raise RequestError("The request has no parcels.")
    if len({p.id for p in parcels}) != len(parcels):
        raise RequestError("Two parcels share an id.")

    co = request.get("co")
    if not co:
        raise RequestError("The request has no central office.")
    x, y = _to_site(origin, co["point"])
    h = round(CO_SIDE_M * 1000 / 2)
    footprint = ((x - h, y - h), (x + h, y - h), (x + h, y + h), (x - h, y + h))
    name = co.get("name") or "CO"
    site = Site("PlantBox", buildings=[SiteBuilding(name, footprint, origin_mm=footprint[0])],
                streets=streets, parcels=parcels, crs=request.get("crs") or "",
                origin_m=origin)  # fmt: skip
    return site, name


def _xy(site, p) -> list[float]:
    e, n = site.to_crs(p)
    return [round(e, 3), round(n, 3)]


def _point(site, p) -> dict:
    return {"type": "Point", "coordinates": _xy(site, p)}


def _line(site, pts) -> dict:
    return {"type": "LineString", "coordinates": [_xy(site, p) for p in pts]}


def _records(d):
    """The design's ``cabling.osp_records``; on an ictdesign 0.7 branch from before they were
    renamed, its ``network.pon.records`` read the same way (drop once 0.7 is released)."""
    try:
        from ictdesign.cabling.osp_records import from_ftth
    except ImportError:
        from types import SimpleNamespace as N

        from ictdesign.network.pon.records import records

        old = records(d)
        cables = [N(**{**vars(c), "serves": c.fats}) for c in old.cables]
        enclosures = (
            [N(id=f.id, name=f.name, kind="fat", point=f.point, at=f.street, parent=f.fdh,
               serves=f.parcels, splitters=()) for f in old.fats]
            + [N(id=h.id, name=h.name, kind="fdh", point=h.point, at="",
                 parent=h.splice_case, serves=h.fats, splitters=h.splitters) for h in old.fdhs]
            + [N(id=s.id, name=s.name, kind="splice-case", point=s.point, at="", parent="",
                 serves=s.fdhs, splitters=()) for s in old.splice_cases])  # fmt: skip
        return N(cables=cables, enclosures=enclosures, onts=old.onts)
    return from_ftth(d)


def ftth(request: dict) -> dict:
    """Design an FTTH network for a request (``network.pon.ftth.design``) and return its
    layers: cables (F1, F2, distribution and drops), FATs, FDHs, splice cases and ONTs, from
    the library's shared outside plant records (``cabling.osp_records``), ids and all."""
    import ictdesign
    from ictdesign.network.pon.ftth import design

    site, co = build_site(request)
    given = request.get("options") or {}
    unknown = sorted(set(given) - set(DESIGN_OPTIONS))
    if unknown:
        raise RequestError(f"Unknown options: {', '.join(unknown)}.")
    d = design(site, co=co, **given)
    r = _records(d)

    def feature(geometry, **properties):
        return {"geometry": geometry, "properties": properties}

    def kind(k):
        return [e for e in r.enclosures if e.kind == k]

    cables = [feature(_line(site, c.points), id=c.id, name=c.name, level=c.level, a=c.a,
                      b=c.b, fibers=c.fibers, working=c.working, length_m=c.length_m,
                      parent=c.parent, fats=" ".join(c.serves))
              for c in r.cables if len(c.points) > 1]  # fmt: skip
    fats = [feature(_point(site, f.point), id=f.id, name=f.name, street=f.at, fdh=f.parent,
                    served=len(f.serves), parcels=" ".join(f.serves))
            for f in kind("fat")]  # fmt: skip
    fdhs = [feature(_point(site, h.point), id=h.id, name=h.name, splice_case=h.parent,
                    fats=len(h.serves), splitters=" ".join(h.splitters))
            for h in kind("fdh")]  # fmt: skip
    cases = [feature(_point(site, s.point), id=s.id, name=s.name, fdhs=" ".join(s.serves))
             for s in kind("splice-case")]  # fmt: skip
    onts = [feature(_point(site, o.point), id=o.id, name=o.name, parcel=o.parcel,
                    address=o.address, fat=o.fat, fat_port=o.fat_port, fdh=o.fdh,
                    splitter=o.splitter, output=o.output, olt_port=o.olt_port,
                    length_m=o.length_m, max_loss_db=o.max_loss_db, margin_db=o.margin_db,
                    ip=o.ip, ip6=o.ip6, wan=o.wan, prefix=o.prefix)
            for o in r.onts]  # fmt: skip
    problems = [{"kind": p.kind, "message": p.message, "severity": p.severity,
                 "refs": [str(r) for r in p.refs]} for p in d.check()]  # fmt: skip
    return {
        "protocol": PROTOCOL,
        "ictdesign": getattr(ictdesign, "__version__", ""),
        "layers": {
            "cables": cables,
            "fats": fats,
            "fdhs": fdhs,
            "splice_cases": cases,
            "onts": onts,
        },  # fmt: skip
        "problems": problems,
        "summary": {
            "parcels": len(d.onts),
            "fats": len(d.fats),
            "fdhs": len(d.fdhs),
            "splice_cases": len(d.splice_cases),
            "splitters": len(d.splitters),
            "olts": d.olts,
            "pon_class": d.pon_class,
        },  # fmt: skip
    }


SAMPLES = ("town", "neighborhood")


def sample(request: dict) -> dict:
    """A fictional place to try the plugin on, from the library's generators
    (``spaces.towns.town`` or ``spaces.streets.neighborhood``): its streets, parcels and
    central office as layers, placed with the top-left corner of its extent at ``origin_m``
    (easting, northing, m) in ``crs``.

    Options: ``kind`` (``town`` or ``neighborhood``), ``parcels``, ``seed`` and
    ``origin_m``. The same options always give the same layers.
    """
    import ictdesign
    from ictdesign.spaces.streets import neighborhood
    from ictdesign.spaces.towns import town

    o = request.get("options") or {}
    kind = o.get("kind", "town")
    if kind not in SAMPLES:
        raise RequestError(f"A sample is one of {', '.join(SAMPLES)}.")
    make = town if kind == "town" else neighborhood
    site = make(int(o.get("parcels", 300)), seed=int(o.get("seed", 0)))
    site.crs = request.get("crs") or ""
    # the top left of everything drawn (least x, least y: y runs south) lands on origin_m
    pts = [q for s in site.streets for q in s.points] + [q for p in site.parcels
                                                         for q in p.outline]  # fmt: skip
    left, top = min(q[0] for q in pts), min(q[1] for q in pts)
    e, n = o.get("origin_m", (0.0, 0.0))
    site.origin_m = (e - left / 1000, n + top / 1000)

    def feature(geometry, **properties):
        return {"geometry": geometry, "properties": properties}

    streets = [feature(_line(site, s.points), name=s.name, kind=s.kind) for s in site.streets]
    parcels = [feature({"type": "Polygon",
                        "coordinates": [[_xy(site, q) for q in p.outline + p.outline[:1]]]},
                       id=p.id, street=p.street, number=p.number, use=p.use,
                       address=p.address)
               for p in site.parcels]  # fmt: skip
    co = site.buildings[0]
    xs, ys = zip(*co.footprint, strict=True)
    center = (sum(xs) / len(xs), sum(ys) / len(ys))
    return {
        "protocol": PROTOCOL,
        "ictdesign": getattr(ictdesign, "__version__", ""),
        "layers": {
            "streets": streets,
            "parcels": parcels,
            "central_office": [feature(_point(site, center), name=co.name)],
        },
        "problems": [],
        "summary": {"parcels": len(site.parcels), "streets": len(site.streets)},
    }


TASKS = {"ftth": ftth, "sample": sample}


def run(request: dict) -> dict:
    """Answer one request."""
    if request.get("protocol") != PROTOCOL:
        raise RequestError(f"This runner speaks protocol {PROTOCOL}; the plugin sent "
                           f"{request.get('protocol')}.")  # fmt: skip
    task = TASKS.get(request.get("task", ""))
    if task is None:
        raise RequestError(f"Unknown task {request.get('task')!r}; known: {', '.join(TASKS)}.")
    return task(request)


def main() -> int:
    try:
        import ictdesign  # noqa: F401 (checked first, for a clear message)
    except ImportError:
        json.dump(
            {
                "protocol": PROTOCOL,
                "error": "ictdesign is not installed in "
                f"{sys.executable}. Install it there (Python 3.14 or newer).",
            },
            sys.stdout,
        )
        return 1
    try:
        response = run(json.load(sys.stdin))
    except Exception as exc:  # noqa: BLE001 (every failure goes back to QGIS as a message)
        json.dump({"protocol": PROTOCOL, "error": f"{type(exc).__name__}: {exc}"}, sys.stdout)
        return 1
    json.dump(response, sys.stdout, sort_keys=True, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
