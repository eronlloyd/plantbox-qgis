from qgis.PyQt.QtWidgets import QDialog, QLabel, QVBoxLayout


class IctdesignDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ictdesign")
        self.resize(300, 100)

        layout = QVBoxLayout(self)
        label = QLabel("ictdesign plugin loaded.")
        layout.addWidget(label)
