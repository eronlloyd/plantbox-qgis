"""Names that moved between QGIS 3 and QGIS 4, looked up once so the algorithms run on both.

QGIS 3.36 added scoped enums on ``Qgis`` (``Qgis.ProcessingSourceType`` …) and QGIS 4 drops
the old ones on ``QgsProcessing``; QGIS 4 types fields by ``QMetaType`` where QGIS 3 took
``QVariant``.
"""

from qgis.core import (
    Qgis,
    QgsField,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingFeatureSource,
    QgsProcessingParameterNumber,
    QgsUnitTypes,
    QgsWkbTypes,
)


def _pick(new_owner, new_name, old_owner, old_name):
    if new_owner is not None and hasattr(new_owner, new_name):
        return getattr(new_owner, new_name)
    return getattr(old_owner, old_name)


_source = getattr(Qgis, "ProcessingSourceType", None)
LINE = _pick(_source, "VectorLine", QgsProcessing, "TypeVectorLine")
POLYGON = _pick(_source, "VectorPolygon", QgsProcessing, "TypeVectorPolygon")
POINT = _pick(_source, "VectorPoint", QgsProcessing, "TypeVectorPoint")

_number = getattr(Qgis, "ProcessingNumberParameterType", None)
INTEGER = _pick(_number, "Integer", QgsProcessingParameterNumber, "Integer")
DOUBLE = _pick(_number, "Double", QgsProcessingParameterNumber, "Double")

_wkb = getattr(Qgis, "WkbType", None)
WKB_POINT = _pick(_wkb, "Point", QgsWkbTypes, "Point")
WKB_LINE = _pick(_wkb, "LineString", QgsWkbTypes, "LineString")
WKB_POLYGON = _pick(_wkb, "Polygon", QgsWkbTypes, "Polygon")

_flags = getattr(Qgis, "ProcessingFeatureSourceFlag", None)
SKIP_VALIDITY = _pick(_flags, "SkipGeometryValidityChecks", QgsProcessingFeatureSource,
                      "FlagSkipGeometryValidityChecks")  # fmt: skip

_units = getattr(Qgis, "DistanceUnit", None)
METERS = _pick(_units, "Meters", QgsUnitTypes, "DistanceMeters")


def field(name: str, kind: str) -> QgsField:
    """A field of ``kind`` ``str``, ``int`` or ``float``, typed the way this QGIS takes."""
    try:
        from qgis.PyQt.QtCore import QMetaType

        types = {"str": QMetaType.Type.QString, "int": QMetaType.Type.Int,
                 "float": QMetaType.Type.Double}  # fmt: skip
        return QgsField(name, types[kind])
    except TypeError:  # QGIS 3 before 3.38 takes QVariant
        from qgis.PyQt.QtCore import QVariant

        types = {"str": QVariant.String, "int": QVariant.Int, "float": QVariant.Double}
        return QgsField(name, types[kind])


_algorithm = getattr(Qgis, "ProcessingAlgorithmFlag", None)
NO_THREADING = _pick(_algorithm, "NoThreading", QgsProcessingAlgorithm, "FlagNoThreading")
