"""The plugin's one setting: the Python that runs ictdesign.

It is a Processing setting (Processing > Options > Providers > ictdesign), stored by QGIS
under ``Processing/Configuration/ICTDESIGN_PYTHON``. Left empty, the plugin falls back
on the ``ICTDESIGN_PYTHON`` environment variable, then ``python3.14`` on the ``PATH``.
"""

from qgis.core import QgsSettings

KEY = "ICTDESIGN_PYTHON"
OLD_KEY = "PLANTBOX_ICTDESIGN_PYTHON"  # kept by QGIS from before the plugin was renamed
LABEL = "Python with ictdesign (3.14 or newer)"


def python_setting() -> str:
    """The interpreter set in the plugin's Processing options, or ``""``."""
    try:
        from processing.core.ProcessingConfig import ProcessingConfig

        value = ProcessingConfig.getSetting(KEY)
    except ImportError:  # Processing isn't loaded: read what it stores
        value = None
    if value is None:
        value = QgsSettings().value(f"Processing/Configuration/{KEY}", "")
    if not value:
        value = QgsSettings().value(f"Processing/Configuration/{OLD_KEY}", "")
    return str(value or "")


def add_settings(group: str) -> None:
    """Show the setting in the Processing options, under ``group``."""
    from processing.core.ProcessingConfig import ProcessingConfig, Setting

    ProcessingConfig.addSetting(Setting(group, KEY, LABEL, "", valuetype=Setting.FILE))
    ProcessingConfig.readSettings()


def remove_settings() -> None:
    """Take the setting out of the Processing options."""
    from processing.core.ProcessingConfig import ProcessingConfig

    ProcessingConfig.removeSetting(KEY)
