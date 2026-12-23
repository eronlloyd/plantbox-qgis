"""Processing algorithm: a fictional town or neighborhood from ictdesign to try the plugin on."""

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterCrs,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterNumber,
)

from ..engine import client
from . import features
from .compat import DOUBLE, INTEGER, WKB_LINE, WKB_POINT, WKB_POLYGON
from .settings import python_setting

KINDS = ("town", "neighborhood")
SCHEMAS = {
    "streets": [("name", "str"), ("kind", "str")],
    "parcels": [
        ("id", "str"),
        ("street", "str"),
        ("number", "int"),
        ("use", "str"),
        ("address", "str"),
    ],
    "central_office": [("name", "str")],
}
OUTPUTS = (
    ("STREETS", "streets", "Sample streets", WKB_LINE),
    ("PARCELS", "parcels", "Sample parcels", WKB_POLYGON),
    ("CENTRAL_OFFICE", "central_office", "Sample central office", WKB_POINT),
)


class SampleAlgorithm(QgsProcessingAlgorithm):
    """Make the streets, parcels and central office of a fictional place (ictdesign
    ``spaces.towns.town`` or ``spaces.streets.neighborhood``)."""

    def name(self):
        return "sample"

    def displayName(self):
        return "Make a sample town"

    def group(self):
        return "Outside plant"

    def groupId(self):
        return "osp"

    def shortHelpString(self):
        return (
            "Makes the streets, parcels and central office of a fictional mid-Atlantic town "
            "(or a simpler neighborhood) with the ictdesign library, to try the FTTH design "
            "on. The same seed always gives the same place. Its top-left corner sits at the "
            "easting and northing given, in the units of the coordinate system given. A town "
            "needs about 300 parcels or more."
        )

    def createInstance(self):
        return SampleAlgorithm()

    def initAlgorithm(self, config=None):
        P = self.addParameter
        P(QgsProcessingParameterEnum("KIND", "Kind", list(KINDS), defaultValue=0))
        P(QgsProcessingParameterNumber("COUNT", "Parcels", INTEGER, 300, minValue=1,
                                       maxValue=5000))  # fmt: skip
        P(QgsProcessingParameterNumber("SEED", "Seed", INTEGER, 0, minValue=0))
        P(QgsProcessingParameterCrs("CRS", "Coordinate system (projected)",
                                    QgsCoordinateReferenceSystem("EPSG:32618")))  # fmt: skip
        P(QgsProcessingParameterNumber("EASTING", "Easting of the top-left corner (map units)",
                                       DOUBLE, 500000.0))  # fmt: skip
        P(QgsProcessingParameterNumber("NORTHING", "Northing of the top-left corner (map units)",
                                       DOUBLE, 4400000.0))  # fmt: skip
        for key, _, label, _ in OUTPUTS:
            P(QgsProcessingParameterFeatureSink(key, label))

    def processAlgorithm(self, parameters, context, feedback):
        crs = self.parameterAsCrs(parameters, "CRS", context)
        scale = features.scale_of(crs)
        request = {
            "task": "sample",
            "crs": crs.authid(),
            "options": {
                "kind": KINDS[self.parameterAsEnum(parameters, "KIND", context)],
                "parcels": self.parameterAsInt(parameters, "COUNT", context),
                "seed": self.parameterAsInt(parameters, "SEED", context),
                "origin_m": [self.parameterAsDouble(parameters, "EASTING", context) * scale,
                             self.parameterAsDouble(parameters, "NORTHING", context) * scale],
            },
        }  # fmt: skip
        try:
            response = client.run(request, python_setting())
        except client.EngineError as exc:
            raise QgsProcessingException(str(exc)) from exc
        feedback.pushInfo(f"ictdesign {response.get('ictdesign', '')}: {response['summary']}")
        results = {}
        for key, layer, _, wkb in OUTPUTS:
            fields = features.fields_of(SCHEMAS[layer])
            sink, dest = self.parameterAsSink(parameters, key, context, fields, wkb, crs)
            if sink is None:
                raise QgsProcessingException(f"Can't write the {layer} layer.")
            features.write(sink, fields, response["layers"][layer], scale)
            results[key] = dest
        return results
