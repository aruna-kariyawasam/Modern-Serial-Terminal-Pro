"""Stops the mouse wheel from changing drop-downs, number boxes and sliders by accident."""

from PyQt5.QtCore import QEvent, QObject
from PyQt5.QtWidgets import QAbstractSpinBox, QComboBox, QSlider


class WheelGuard(QObject):
    """The wheel scrolls the page instead. Open drop-down lists still scroll normally."""

    def __init__(self, parent):
        super().__init__(parent)
        for kind in (QComboBox, QAbstractSpinBox, QSlider):
            for widget in parent.findChildren(kind):
                widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            event.ignore()      # lets the surrounding scroll area handle it
            return True
        return False
