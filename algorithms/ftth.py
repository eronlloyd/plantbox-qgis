"""Processing algorithm: design an FTTH network on streets and parcels with ictdesign."""

from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
)

from ..engine import client
from . import features
from .compat import DOUBLE, INTEGER, LINE, POINT, POLYGON, WKB_LINE, WKB_POINT
from .settings import python_setting

PON_CLASSES = ("xgs-pon-n1", "xgs-pon-n2", "xgs-pon-e1", "xgs-pon-e2", "gpon-b-plus",
               "gpon-c-plus")  # fmt: skip
SPLITS = (32, 16, 64)

SCHEMAS = {
    "cables": [("name", "str"), ("level", "str"), ("a", "str"), ("b", "str"), ("fibers", "int"),
               ("working", "int"), ("length_m", "float"), ("parent", "str"), ("fats", "str")],
    "fats": [("name", "str"), ("street", "str"), ("fdh", "str"), ("served", "int"),
             ("parcels", "str")],
    "fdhs": [("name", "str"), ("splice_case", "str"), ("fats", "int"), ("splitters", "str")],
    "splice_cases": [("name", "str"), ("fdhs", "str")],
    "onts": [("name", "str"), ("parcel", "str"), ("address", "str"), ("fat", "str"),
             ("fat_port", "int"), ("fdh", "str"), ("splitter", "str"), ("output", "int"),
             ("olt_port", "str"), ("length_m", "float"), ("max_loss_db", "float"),
             ("margin_db", "float"), ("ip", "str"), ("ip6", "str"), ("wan", "str"),
             ("prefix", "str")],
}  # fmt: skip
SCHEMAS = {layer: [("id", "str"), *fields] for layer, fields in SCHEMAS.items()}
OUTPUTS = (("CABLES", "cables", "FTTH cables", WKB_LINE),
           ("FATS", "fats", "Fiber access terminals", WKB_POINT),
           ("FDHS", "fdhs", "Fiber distribution hubs", WKB_POINT),
           ("SPLICE_CASES", "splice_cases", "Splice cases", WKB_POINT),
           ("ONTS", "onts", "ONTs", WKB_POINT))  # fmt: skip


class FtthAlgorithm(QgsProcessingAlgorithm):
    """Lay out a centralized-split PON from a central office to every parcel, routed along
    the street centerlines (ictdesign ``network.pon.ftth.design``)."""

    def name(self):
        return "ftth"

    def displayName(self):
        return "Design FTTH network (PON)"

    def group(self):
        return "Outside plant"

    def groupId(self):
        return "osp"

    def shortHelpString(self):
        return (
            "Designs a centralized-split PON (XGS-PON or GPON) from a central office to every "
            "parcel, routed along the street centerlines, with the ictdesign library: fiber "
            "access terminals along each block face, distribution hubs, splice cases, F1, F2, "
            "distribution and drop cables, and every ONT's loss budget and addresses.\n\n"
            "Streets are lines, parcels polygons, the central office a point. A parcel with "
            "no street field fronts the street nearest its centroid. Parcels whose use is "
            "'central office' are not served. Every layer is read in the parcels' coordinate "
            "system, which must be projected (meters or feet).\n\n"
            "ictdesign runs in its own Python (3.14 or newer): set it in Processing > Options "
            "> Providers > ictdesign."
        )

    def createInstance(self):
        return FtthAlgorithm()

    def initAlgorithm(self, config=None):
        P = self.addParameter
        P(QgsProcessingParameterFeatureSource("STREETS", "Street centerlines", [LINE]))
        P(QgsProcessingParameterField("STREET_NAME", "Street name field", None, "STREETS",
                                      optional=True))  # fmt: skip
        P(QgsProcessingParameterField("STREET_KIND", "Street kind field (local, collector, "
                                      "arterial, alley; rail and creek are not followed)",
                                      None, "STREETS", optional=True))  # fmt: skip
        P(QgsProcessingParameterFeatureSource("PARCELS", "Parcels", [POLYGON]))
        for key, label in (("PARCEL_ID", "Parcel id field"),
                           ("PARCEL_STREET", "Street the parcel fronts (field)"),
                           ("PARCEL_NUMBER", "House number field"),
                           ("PARCEL_USE", "Use field (residential, commercial, industrial, "
                                          "central office)")):  # fmt: skip
            P(QgsProcessingParameterField(key, label, None, "PARCELS", optional=True))
        P(QgsProcessingParameterFeatureSource("CENTRAL_OFFICE", "Central office", [POINT]))
        P(QgsProcessingParameterEnum("PON_CLASS", "PON class", list(PON_CLASSES),
                                     defaultValue=0))  # fmt: skip
        P(QgsProcessingParameterEnum("SPLIT", "Splitter ratio",
                                     [f"1:{n}" for n in SPLITS], defaultValue=0))  # fmt: skip
        P(QgsProcessingParameterNumber("FAT_PORTS", "Ports per FAT", INTEGER, 8, minValue=1))
        P(QgsProcessingParameterNumber("SPARE_PCT", "Spare at every stage, %", DOUBLE, 15.0,
                                       minValue=0.0, maxValue=99.0))  # fmt: skip
        for key, _, label, _ in OUTPUTS:
            P(QgsProcessingParameterFeatureSink(key, label))

    def processAlgorithm(self, parameters, context, feedback):
        src = {k: self.parameterAsSource(parameters, k, context)
               for k in ("STREETS", "PARCELS", "CENTRAL_OFFICE")}  # fmt: skip
        for k, s in src.items():
            if s is None:
                raise QgsProcessingException(f"Missing layer: {k.lower()}.")
        crs = src["PARCELS"].sourceCrs()
        scale = features.scale_of(crs)

        def f(key):
            return self.parameterAsString(parameters, key, context)

        request = {
            "task": "ftth",
            "crs": crs.authid(),
            "streets": features.lines(src["STREETS"], crs, context, scale, f("STREET_NAME"),
                                      f("STREET_KIND")),  # fmt: skip
            "parcels": features.polygons(src["PARCELS"], crs, context, scale, f("PARCEL_ID"),
                                         f("PARCEL_STREET"), f("PARCEL_NUMBER"),
                                         f("PARCEL_USE")),  # fmt: skip
            "co": {"name": "CO",
                   "point": features.first_point(src["CENTRAL_OFFICE"], crs, context, scale)},
            "options": {
                "pon_class": PON_CLASSES[self.parameterAsEnum(parameters, "PON_CLASS", context)],
                "split": SPLITS[self.parameterAsEnum(parameters, "SPLIT", context)],
                "fat_ports": self.parameterAsInt(parameters, "FAT_PORTS", context),
                "spare_pct": self.parameterAsDouble(parameters, "SPARE_PCT", context),
            },
        }  # fmt: skip
        feedback.pushInfo(f"{len(request['streets'])} street lines, "
                          f"{len(request['parcels'])} parcels; running ictdesign…")  # fmt: skip
        try:
            response = client.run(request, python_setting())
        except client.EngineError as exc:
            raise QgsProcessingException(str(exc)) from exc
        feedback.pushInfo(f"ictdesign {response.get('ictdesign', '')}: {response['summary']}")
        for p in response["problems"]:
            feedback.reportError(f"{p['severity']}: {p['kind']}: {p['message']}",
                                 fatalError=False)  # fmt: skip
        results = {}
        for key, layer, _, wkb in OUTPUTS:
            fields = features.fields_of(SCHEMAS[layer])
            sink, dest = self.parameterAsSink(parameters, key, context, fields, wkb, crs)
            if sink is None:
                raise QgsProcessingException(f"Can't write the {layer} layer.")
            features.write(sink, fields, response["layers"][layer], scale)
            results[key] = dest
        results["PROBLEMS"] = len(response["problems"])
        return results
