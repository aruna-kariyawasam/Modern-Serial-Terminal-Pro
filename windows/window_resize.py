"""Edge and corner resizing for the frameless main window."""

from PyQt5.QtCore import QEvent, QObject, QRect, Qt

LEFT, RIGHT, TOP, BOTTOM = 1, 2, 4, 8
_CURSORS = {
    LEFT: Qt.SizeHorCursor, RIGHT: Qt.SizeHorCursor, TOP: Qt.SizeVerCursor, BOTTOM: Qt.SizeVerCursor,
    TOP | LEFT: Qt.SizeFDiagCursor, BOTTOM | RIGHT: Qt.SizeFDiagCursor,
    TOP | RIGHT: Qt.SizeBDiagCursor, BOTTOM | LEFT: Qt.SizeBDiagCursor,
}


class WindowResizeHandler(QObject):
    """Watches the empty border of the central widget."""

    def __init__(self, window, surface, border=6):
        super().__init__(window)
        self._window = window
        self._surface = surface
        self._border = border
        self._edge = 0
        self._start = None
        surface.setMouseTracking(True)
        surface.installEventFilter(self)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._edge = self._edge_at(event.pos())
            if self._edge:
                self._start = (event.globalPos(), self._window.geometry())
                return True
        elif kind == QEvent.MouseMove:
            if self._start:
                self._resize(event.globalPos())
                return True
            cursor = _CURSORS.get(self._edge_at(event.pos()))
            self._surface.setCursor(cursor) if cursor is not None else self._surface.unsetCursor()
        elif kind == QEvent.MouseButtonRelease and self._start:
            self._start = None
            return True
        elif kind == QEvent.Leave and not self._start:
            self._surface.unsetCursor()
        return False

    def _edge_at(self, pos):
        if self._window.isMaximized():
            return 0
        width, height, border = self._surface.width(), self._surface.height(), self._border
        return ((LEFT if pos.x() <= border else RIGHT if pos.x() >= width - border else 0)
                | (TOP if pos.y() <= border else BOTTOM if pos.y() >= height - border else 0))

    def _resize(self, position):
        origin, geometry = self._start
        delta = position - origin
        rect = QRect(geometry)
        min_w, min_h = self._window.minimumWidth(), self._window.minimumHeight()
        if self._edge & LEFT:
            rect.setLeft(min(geometry.left() + delta.x(), geometry.right() - min_w + 1))
        elif self._edge & RIGHT:
            rect.setRight(max(geometry.right() + delta.x(), geometry.left() + min_w - 1))
        if self._edge & TOP:
            rect.setTop(min(geometry.top() + delta.y(), geometry.bottom() - min_h + 1))
        elif self._edge & BOTTOM:
            rect.setBottom(max(geometry.bottom() + delta.y(), geometry.top() + min_h - 1))
        self._window.setGeometry(rect)
