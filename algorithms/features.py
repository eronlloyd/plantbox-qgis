"""QGIS features to and from the runner's plain points (see ``engine.runner``).

The runner takes and gives points in meters in a projected coordinate system. A system in
feet is scaled by ``scale`` (meters per map unit) on the way out and back on the way in.
"""

from qgis.core import (
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureRequest,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingException,
    QgsUnitTypes,
)

from .compat import METERS, SKIP_VALIDITY, WKB_LINE, WKB_POINT, WKB_POLYGON, field


def scale_of(crs) -> float:
    """Meters per map unit of ``crs``, which must be projected."""
    if not crs.isValid() or crs.isGeographic():
        raise QgsProcessingException(
            "The parcels need a projected coordinate system in meters or feet (such as a UTM "
            "zone or a State Plane zone); reproject them first."
        )
    return QgsUnitTypes.fromUnitToUnitFactor(crs.mapUnits(), METERS)


def _transform(source, crs, context):
    if source.sourceCrs() == crs:
        return None
    return QgsCoordinateTransform(source.sourceCrs(), crs, context.transformContext())


def _geometry(feature, transform):
    g = QgsGeometry(feature.geometry())
    if transform is not None:
        g.transform(transform)
    return g


def _features(source):
    """Every feature, invalid geometry or not: only points, rings and centroids are read,
    and real parcel layers are seldom all valid."""
    return source.getFeatures(QgsFeatureRequest(), SKIP_VALIDITY)


def _value(feature, name: str):
    if not name:
        return None
    v = feature[name]
    return None if v is None or str(v) in ("", "NULL") else v


def lines(source, crs, context, scale: float, name: str = "", kind: str = "") -> list[dict]:
    """The runner's streets: each part of each line feature, with its ``name`` and ``kind``
    fields' values."""
    t = _transform(source, crs, context)
    out = []
    for f in _features(source):
        g = _geometry(f, t)
        parts = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
        for part in parts:
            if len(part) > 1:
                out.append({"name": str(_value(f, name) or ""), "kind": str(_value(f, kind) or ""),
                            "points": [[p.x() * scale, p.y() * scale] for p in part]})  # fmt: skip
    return out


def polygons(
    source,
    crs,
    context,
    scale: float,
    ids: str = "",
    street: str = "",
    number: str = "",
    use: str = "",
) -> list[dict]:
    """The runner's parcels: the outer ring of each polygon feature (of its largest part),
    with its id, street, house number and use fields' values."""
    t = _transform(source, crs, context)
    out = []
    for f in _features(source):
        g = _geometry(f, t)
        if g.isEmpty():
            continue
        polys = g.asMultiPolygon() if g.isMultipart() else [g.asPolygon()]
        ring = max((p[0] for p in polys if p), key=len, default=None)
        if not ring:
            continue
        n = _value(f, number)
        try:
            n = int(n) if n is not None else 0
        except (TypeError, ValueError):
            n = 0
        out.append({"id": str(_value(f, ids) or f"P-{f.id()}"),
                    "outline": [[p.x() * scale, p.y() * scale] for p in ring],
                    "street": str(_value(f, street) or ""), "number": n,
                    "use": str(_value(f, use) or "residential")})  # fmt: skip
    return out


def first_point(source, crs, context, scale: float) -> list[float]:
    """The first point feature's point."""
    t = _transform(source, crs, context)
    for f in _features(source):
        g = _geometry(f, t)
        if not g.isEmpty():
            p = g.centroid().asPoint()
            return [p.x() * scale, p.y() * scale]
    raise QgsProcessingException("The central office layer has no point.")


GEOMETRY = {"Point": WKB_POINT, "LineString": WKB_LINE, "Polygon": WKB_POLYGON}


def fields_of(schema) -> QgsFields:
    """The fields of a layer from its ``(name, kind)`` pairs (kind ``str``, ``int`` or
    ``float``)."""
    out = QgsFields()
    for name, kind in schema:
        out.append(field(name, kind))
    return out


def geometry_of(geometry: dict, scale: float) -> QgsGeometry:
    """A runner geometry (meters) as a QGIS geometry in map units."""
    c = geometry["coordinates"]
    if geometry["type"] == "Point":
        return QgsGeometry.fromPointXY(QgsPointXY(c[0] / scale, c[1] / scale))
    if geometry["type"] == "LineString":
        return QgsGeometry.fromPolylineXY([QgsPointXY(x / scale, y / scale) for x, y in c])
    return QgsGeometry.fromPolygonXY([[QgsPointXY(x / scale, y / scale) for x, y in ring]
                                      for ring in c])  # fmt: skip


def write(sink, fields: QgsFields, features: list[dict], scale: float) -> None:
    """Add a runner layer's features to a sink."""
    for f in features:
        q = QgsFeature(fields)
        q.setGeometry(geometry_of(f["geometry"], scale))
        q.setAttributes([f["properties"].get(fields.at(i).name())
                         for i in range(fields.count())])  # fmt: skip
        sink.addFeature(q)
