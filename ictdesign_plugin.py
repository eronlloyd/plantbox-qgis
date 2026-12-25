from qgis.core import QgsApplication
from qgis.PyQt.QtWidgets import QAction

from .ictdesign_dialog import IctdesignDialog


class IctdesignPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = None
        self.action = None
        self.dialog = None
        self.toolbar = None
        self.provider = None

    def initProcessing(self):
        """Add the ictdesign Processing provider (ictdesign's outside plant algorithms)."""
        from .algorithms.provider import IctdesignProvider

        self.provider = IctdesignProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        """Create the menu entries and toolbar icons inside the QGIS GUI."""
        self.initProcessing()

        # 1. Borrow a standard QGIS icon for our placeholder
        icon = QgsApplication.getThemeIcon("/mActionShowPluginManager.svg")

        # 2. Create the action that will trigger the plugin
        self.action = QAction(icon, "Open ictdesign", self.iface.mainWindow())
        self.action.setToolTip("Open the ictdesign tools")
        self.action.triggered.connect(self.run)

        # 3. Add to the standard QGIS Plugins menu
        self.iface.addPluginToMenu("&ictdesign", self.action)

        # 4. Create a dedicated ictdesign toolbar
        self.toolbar = self.iface.addToolBar("ictdesign")
        self.toolbar.setObjectName("IctdesignToolbar")  # Important for QGIS saving UI state

        # 5. Add the action to our new toolbar
        self.toolbar.addAction(self.action)

    def unload(self):
        """Removes the plugin menu item and toolbar from QGIS GUI."""
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
        # Remove from menu
        if self.action:
            self.iface.removePluginMenu("&ictdesign", self.action)

        # Cleanly remove the toolbar
        if self.toolbar:
            self.toolbar.clear()
            self.iface.mainWindow().removeToolBar(self.toolbar)
            self.toolbar.deleteLater()
            self.toolbar = None

        # Clean up the action
        if self.action:
            self.action.deleteLater()
            self.action = None

    def run(self):
        """Run method that instantiates and shows the dialog."""
        # Only create the dialog if it doesn't exist yet
        if self.dialog is None:
            self.dialog = IctdesignDialog(self.iface.mainWindow())

        self.dialog.show()
        result = self.dialog.exec()  # exec_ is gone in PyQt6 (QGIS 4)

        if result:
            pass  # We will handle save/export logic here later
