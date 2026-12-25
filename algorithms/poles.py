"""Processing algorithms: find utility poles in imagery with a trained model, and make the
training chips that teach it (see ``engine.poles`` for the model and its card).

Both render the imagery the way QGIS draws it, so any raster layer works: a GeoTIFF, a WMS or
WMTS service, an XYZ tile layer. The area is cut into square chips on a grid of the area's
coordinate system, rendered at the model's ground sample distance, so a chip of the same
place always has the same name and the same pixels' worth of ground.

The loop: detect poles in an area; review the layer (set ``status`` to ``accepted``,
``rejected`` or ``moved``, and drag a point that is off, or add one that was missed with
status ``accepted``); make chips from the reviewed layer into the training folder; train
again (ictdesign-models) and detect with the new model.
"""

import json
import math
import tempfile
from pathlib import Path

from qgis.core import (
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsGeometry,
    QgsMapRendererCustomPainterJob,
    QgsMapSettings,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterFile,
    QgsProcessingParameterFolderDestination,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterLayer,
    QgsRectangle,
)
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor, QImage, QPainter

from ..engine import client, poles
from . import features
from .compat import DOUBLE, INTEGER, NO_THREADING, POINT, POLYGON, SKIP_VALIDITY, WKB_POINT
from .settings import python_setting

SCHEMA = [("id", "str"), ("score", "float"), ("model", "str"), ("model_version", "str"),
          ("status", "str")]  # fmt: skip
STATUSES = ("detected", "accepted", "rejected", "moved")
POLE = ("", "accepted", "moved")  # statuses that make a point a pole in training
OVERLAP_PX = 64  # chips overlap by this much when detecting, so a pole on an edge is whole


def area_of(source, context) -> tuple[QgsGeometry, object]:
    """The union of the area layer's polygons and its coordinate system (projected)."""
    crs = source.sourceCrs()
    features.scale_of(crs)
    parts = [QgsGeometry(f.geometry()) for f in source.getFeatures(QgsFeatureRequest(),
                                                                  SKIP_VALIDITY)]  # fmt: skip
    parts = [g.makeValid() for g in parts if not g.isEmpty()]
    if not parts:
        raise QgsProcessingException("The area layer has no polygon.")
    return QgsGeometry.unaryUnion(parts), crs


def grid(area: QgsGeometry, step: float):
    """The chips that touch ``area``: ``(i, j, left, top)``, ``step`` map units apart, column
    ``i`` east and row ``j`` south of the system's origin."""
    box = area.boundingBox()
    i0, i1 = math.floor(box.xMinimum() / step), math.ceil(box.xMaximum() / step)
    j0, j1 = math.floor(-box.yMaximum() / step), math.ceil(-box.yMinimum() / step)
    for j in range(j0, j1):
        for i in range(i0, i1):
            left, top = i * step, -j * step
            if area.intersects(QgsGeometry.fromRect(QgsRectangle(left, top - step,
                                                                 left + step, top))):  # fmt: skip
                yield i, j, left, top


def render(layer, crs, left: float, top: float, side: float, size: int, context) -> QImage:
    """The imagery of a square ``side`` map units across, with ``left``, ``top`` its corner,
    drawn ``size`` pixels across (black where the layer has nothing)."""
    settings = QgsMapSettings()
    settings.setLayers([layer])
    settings.setDestinationCrs(crs)
    settings.setTransformContext(context.transformContext())
    settings.setOutputSize(QSize(size, size))
    settings.setExtent(QgsRectangle(left, top - side, left + side, top))
    settings.setBackgroundColor(QColor(0, 0, 0))
    image = QImage(size, size, QImage.Format.Format_RGB888)
    image.fill(QColor(0, 0, 0))
    painter = QPainter(image)
    job = QgsMapRendererCustomPainterJob(settings, painter)
    job.start()
    job.waitForFinished()
    painter.end()
    return image


def rgb_bytes(image: QImage) -> bytes:
    """An RGB888 image's pixels, row by row with no padding (``engine.poles.read_chip``)."""
    w, h, line = image.width(), image.height(), image.bytesPerLine()
    bits = image.constBits()
    bits.setsize(line * h)
    data = bytes(bits)
    return b"".join(data[r * line : r * line + w * 3] for r in range(h))


def _px(x: float, y: float, left: float, top: float, px: float) -> list[float]:
    """A map point in pixels from a chip's top-left corner (x right, y down)."""
    return [round((x - left) / px, 2), round((top - y) / px, 2)]


def _model_param(alg):
    alg.addParameter(QgsProcessingParameterFile("MODEL", "Pole model (ONNX, with its card beside "
                                                "it)", extension="onnx"))  # fmt: skip


class DetectPolesAlgorithm(QgsProcessingAlgorithm):
    """Find the utility poles in an area of imagery with a trained model."""

    def name(self):
        return "detect_poles"

    def displayName(self):
        return "Detect utility poles"

    def group(self):
        return "Imagery"

    def groupId(self):
        return "imagery"

    def flags(self):
        return super().flags() | NO_THREADING  # renders layers, which belong to the main thread

    def shortHelpString(self):
        return (
            "Finds the utility poles in the imagery inside the area's polygons with a trained "
            "pole model, and makes a point for each with its score and status 'detected'. "
            "Review the points (status accepted, rejected or moved), then make training chips "
            "from them to train a better model. The imagery is rendered at the model's ground "
            "sample distance, so any raster, WMS or XYZ layer works if it is that sharp."
        )

    def createInstance(self):
        return DetectPolesAlgorithm()

    def initAlgorithm(self, config=None):
        P = self.addParameter
        P(QgsProcessingParameterFeatureSource("AREA", "Area", [POLYGON]))
        P(QgsProcessingParameterRasterLayer("IMAGERY", "Imagery"))
        _model_param(self)
        P(QgsProcessingParameterNumber("THRESHOLD", "Least score", DOUBLE, 0.5, minValue=0.01,
                                       maxValue=1.0))  # fmt: skip
        P(QgsProcessingParameterNumber("MERGE", "Points closer than this are one pole (m)",
                                       DOUBLE, 1.5, minValue=0.0))  # fmt: skip
        P(QgsProcessingParameterFeatureSink("OUTPUT", "Utility poles"))

    def processAlgorithm(self, parameters, context, feedback):
        model = self.parameterAsFile(parameters, "MODEL", context)
        try:
            meta = poles.card(model)
        except poles.ModelError as exc:
            raise QgsProcessingException(str(exc)) from exc
        area, crs = area_of(self.parameterAsSource(parameters, "AREA", context), context)
        layer = self.parameterAsRasterLayer(parameters, "IMAGERY", context)
        scale = features.scale_of(crs)
        size = int(meta["input_px"])
        px = float(meta["gsd_m"]) / scale  # map units per pixel
        side, step = size * px, (size - OVERLAP_PX) * px
        tiles = list(grid(area, step))
        feedback.pushInfo(f"{meta['slug']} {meta['version']}: {len(tiles)} chips of {size} px "
                          f"at {meta['gsd_m']} m")  # fmt: skip
        with tempfile.TemporaryDirectory(prefix="qgis-ictdesign-chips-") as here:
            chips = []
            for n, (i, j, left, top) in enumerate(tiles):
                if feedback.isCanceled():
                    return {}
                path = Path(here, f"{i}_{j}.rgb")
                path.write_bytes(rgb_bytes(render(layer, crs, left, top, side, size, context)))
                chips.append({"path": str(path), "x0_m": left * scale, "y0_m": top * scale})
                feedback.setProgress(80 * (n + 1) / max(len(tiles), 1))
            request = {"task": "detect_poles", "model": model, "chips": chips,
                       "threshold": self.parameterAsDouble(parameters, "THRESHOLD", context),
                       "merge_m": self.parameterAsDouble(parameters, "MERGE", context)}  # fmt: skip
            try:
                response = client.run(request, python_setting())
            except client.EngineError as exc:
                raise QgsProcessingException(str(exc)) from exc
        found = [f for f in response["layers"]["poles"]
                 if area.contains(features.geometry_of(f["geometry"], scale))]  # fmt: skip
        for n, f in enumerate(found, 1):
            f["properties"]["id"] = f"pole:D-{n}"
        feedback.pushInfo(f"{len(found)} poles in the area ({response['summary']['found']} "
                          "peaks before merging and clipping)")  # fmt: skip
        fields = features.fields_of(SCHEMA)
        sink, dest = self.parameterAsSink(parameters, "OUTPUT", context, fields, WKB_POINT, crs)
        if sink is None:
            raise QgsProcessingException("Can't write the poles layer.")
        features.write(sink, fields, found, scale)
        return {"OUTPUT": dest, "POLES": len(found)}


class PoleChipsAlgorithm(QgsProcessingAlgorithm):
    """Make training chips: the imagery of an area cut into squares, with the poles in it."""

    def name(self):
        return "pole_chips"

    def displayName(self):
        return "Make pole training chips"

    def group(self):
        return "Imagery"

    def groupId(self):
        return "imagery"

    def flags(self):
        return super().flags() | NO_THREADING

    def shortHelpString(self):
        return (
            "Cuts the imagery inside the area's polygons into square chips and writes them, "
            "with where the poles are in each, to a training folder (chips/*.png and "
            "labels.json). Mark each pole at its base, where its shadow starts. Draw the area "
            "round only where every pole is marked: a pole left "
            "out teaches the model that a pole is not one. A point is a pole when its status "
            "is accepted, moved or empty (or the layer has no status field); a rejected point "
            "is kept as a place that is not a pole. A chip with a point still 'detected' "
            "(not reviewed) is left out. Run it again on the same folder to add or replace "
            "chips; their ground sample distance and size must match the folder's."
        )

    def createInstance(self):
        return PoleChipsAlgorithm()

    def initAlgorithm(self, config=None):
        P = self.addParameter
        P(QgsProcessingParameterFeatureSource("AREA", "Area where every pole is marked",
                                              [POLYGON]))  # fmt: skip
        P(QgsProcessingParameterRasterLayer("IMAGERY", "Imagery"))
        P(QgsProcessingParameterFeatureSource("POLES", "Poles (points)", [POINT]))
        P(QgsProcessingParameterField("STATUS", "Status field", "status", "POLES",
                                      optional=True))  # fmt: skip
        P(QgsProcessingParameterNumber("GSD", "Ground sample distance (m per pixel)", DOUBLE,
                                       0.075, minValue=0.01, maxValue=2.0))  # fmt: skip
        P(QgsProcessingParameterNumber("SIZE", "Chip size (pixels)", INTEGER, 512, minValue=64,
                                       maxValue=2048))  # fmt: skip
        P(QgsProcessingParameterFolderDestination("OUTPUT", "Training folder"))

    def processAlgorithm(self, parameters, context, feedback):
        area, crs = area_of(self.parameterAsSource(parameters, "AREA", context), context)
        layer = self.parameterAsRasterLayer(parameters, "IMAGERY", context)
        scale = features.scale_of(crs)
        gsd = self.parameterAsDouble(parameters, "GSD", context)
        size = self.parameterAsInt(parameters, "SIZE", context)
        folder = Path(self.parameterAsString(parameters, "OUTPUT", context))
        labels = self._labels(folder, crs.authid(), gsd, size)
        points = self._points(parameters, context, crs)
        px = gsd / scale
        side = size * px
        made = skipped = 0
        (folder / "chips").mkdir(parents=True, exist_ok=True)
        tiles = list(grid(area, side))
        for n, (i, j, left, top) in enumerate(tiles):
            if feedback.isCanceled():
                break
            inside = [(x, y, s) for x, y, s in points
                      if left <= x < left + side and top - side < y <= top]  # fmt: skip
            if any(s == "detected" for _, _, s in inside):
                skipped += 1
                continue
            name = f"chips/{i}_{j}.png"
            render(layer, crs, left, top, side, size, context).save(str(folder / name), "PNG")
            labels["chips"][name] = {
                "file": name, "x0_m": round(left * scale, 3), "y0_m": round(top * scale, 3),
                "poles": sorted(_px(x, y, left, top, px) for x, y, s in inside if s in POLE),
                "not_poles": sorted(_px(x, y, left, top, px) for x, y, s in inside
                                    if s == "rejected"),
            }  # fmt: skip
            made += 1
            feedback.setProgress(100 * (n + 1) / max(len(tiles), 1))
        labels["chips"] = [labels["chips"][k] for k in sorted(labels["chips"])]
        (folder / "labels.json").write_text(json.dumps(labels, indent=1, sort_keys=True) + "\n",
                                            encoding="utf-8")  # fmt: skip
        if skipped:
            feedback.reportError(f"{skipped} chips left out: they hold poles still 'detected'. "
                                 "Review them, then run this again.", False)  # fmt: skip
        total = sum(len(c["poles"]) for c in labels["chips"])
        feedback.pushInfo(f"{made} chips written; the folder has {len(labels['chips'])} chips "
                          f"and {total} poles")  # fmt: skip
        return {"OUTPUT": str(folder), "CHIPS": made, "SKIPPED": skipped}

    @staticmethod
    def _labels(folder: Path, crs: str, gsd: float, size: int) -> dict:
        """The folder's labels, by chip file, or new ones; refuses a folder of another kind."""
        new = {"format": poles.FORMAT, "version": poles.FORMAT_VERSION, "crs": crs,
               "gsd_m": gsd, "size_px": size, "producer": "ictdesign.dev", "chips": {}}  # fmt: skip
        path = folder / "labels.json"
        if not path.exists():
            return new
        old = json.loads(path.read_text(encoding="utf-8"))
        for key in ("format", "version", "crs", "gsd_m", "size_px"):
            if old.get(key) != new[key]:
                raise QgsProcessingException(f"The training folder's {key} is {old.get(key)!r}, "
                                             f"not {new[key]!r}: use another folder.")  # fmt: skip
        return dict(old, chips={c["file"]: c for c in old["chips"]})

    def _points(self, parameters, context, crs) -> list[tuple[float, float, str]]:
        source = self.parameterAsSource(parameters, "POLES", context)
        status = self.parameterAsString(parameters, "STATUS", context)
        if status and source.fields().indexOf(status) < 0:
            status = ""
        t = None
        if source.sourceCrs() != crs:
            t = QgsCoordinateTransform(source.sourceCrs(), crs, context.transformContext())
        out = []
        for f in source.getFeatures(QgsFeatureRequest(), SKIP_VALIDITY):
            g = QgsGeometry(f.geometry())
            if g.isEmpty():
                continue
            if t is not None:
                g.transform(t)
            p = g.centroid().asPoint()
            s = str(f[status] or "").strip().lower() if status else ""
            s = "" if s == "null" else s
            if s not in ("", *STATUSES):
                raise QgsProcessingException(f"Pole status {s!r} is not one of "
                                             f"{', '.join(STATUSES)}.")  # fmt: skip
            out.append((p.x(), p.y(), s))
        return out
