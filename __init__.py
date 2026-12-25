def classFactory(iface):
    """Load the plugin class from ictdesign_plugin.

    :param iface: A QGIS interface instance.
    :type iface: QgsInterface
    """
    from .ictdesign_plugin import IctdesignPlugin

    return IctdesignPlugin(iface)
