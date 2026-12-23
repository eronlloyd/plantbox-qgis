"""The PlantBox Processing provider: ictdesign's outside plant tools in the Processing
toolbox, in models and in scripts (``processing.run("plantbox:ftth", {...})``)."""

from qgis.core import QgsApplication, QgsProcessingProvider

from .ftth import FtthAlgorithm
from .poles import DetectPolesAlgorithm, PoleChipsAlgorithm
from .sample import SampleAlgorithm
from .settings import add_settings, remove_settings


class PlantBoxProvider(QgsProcessingProvider):
    """Outside plant design algorithms that run the ictdesign library."""

    def id(self):
        return "plantbox"

    def name(self):
        return "PlantBox"

    def longName(self):
        return "PlantBox outside plant design (ictdesign)"

    def icon(self):
        return QgsApplication.getThemeIcon("/mActionShowPluginManager.svg")

    def load(self):
        try:
            add_settings(self.name())
        except ImportError:  # no Processing plugin (a bare test application): no options page
            pass
        self.refreshAlgorithms()
        return True

    def unload(self):
        try:
            remove_settings()
        except ImportError:
            pass

    def loadAlgorithms(self):
        self.addAlgorithm(FtthAlgorithm())
        self.addAlgorithm(SampleAlgorithm())
        self.addAlgorithm(DetectPolesAlgorithm())
        self.addAlgorithm(PoleChipsAlgorithm())
