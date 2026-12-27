"""Tinted icons from the two-tone SVG set in resources/icons.

Every icon is drawn with currentColor, so one file serves all themes and states.
"""

from functools import lru_cache

from PyQt5.QtCore import QByteArray, QRectF, Qt
from PyQt5.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt5.QtSvg import QSvgRenderer

from utils.resources import get_resource_path

_SIZES = (16, 20, 24, 32, 48, 64)


@lru_cache(maxsize=None)
def _source(name):
    with open(get_resource_path(f"resources/icons/{name}.svg"), encoding="utf-8") as handle:
        return handle.read()


def _pixmap(name, color, size, opacity=1.0):
    svg = _source(name).replace("currentColor", QColor(color).name())
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setOpacity(opacity)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


@lru_cache(maxsize=256)
def icon(name, color, selected=None):
    """selected is the colour on a highlighted list row (default: same colour)."""
    result = QIcon()
    for size in _SIZES:
        result.addPixmap(_pixmap(name, color, size), QIcon.Normal)
        result.addPixmap(_pixmap(name, selected or color, size), QIcon.Selected)
        result.addPixmap(_pixmap(name, color, size, 0.35), QIcon.Disabled)
    return result
