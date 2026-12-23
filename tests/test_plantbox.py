import unittest
from unittest.mock import MagicMock

import pytest


@pytest.mark.usefixtures("qgis_app")
class TestPlantBox(unittest.TestCase):
    def setUp(self):
        """Runs before EACH test. Sets up a fresh mock interface and plugin instance."""
        from qgis_ictdesign.plantbox import PlantBox

        self.mock_iface = MagicMock()
        self.plugin = PlantBox(self.mock_iface)

    def test_plantbox_initialization(self):
        """
        Test 1: Does the plugin instantiate correctly?
        Verifies that the main class accepts the iface and sets default states.
        """
        self.assertEqual(self.plugin.iface, self.mock_iface)
        self.assertIsNone(self.plugin.action)
        self.assertIsNone(self.plugin.dialog)
        self.assertIsNone(self.plugin.provider)


if __name__ == "__main__":
    unittest.main()
