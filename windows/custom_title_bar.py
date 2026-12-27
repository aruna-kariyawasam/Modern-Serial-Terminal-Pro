"""Title bar shared by the frameless main and settings windows: logo, title, drag, maximize, close."""

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QWidget

from utils.icons import icon
from utils.resources import get_resource_path


class CustomTitleBar(QWidget):

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setObjectName("customTitleBar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(38)
        self._color = "#FFFFFF"
        self._drag_offset = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 4, 0)
        layout.setSpacing(6)

        logo = QLabel()
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(get_resource_path("resources/appLogo/app_logo.png")).scaled(
            QSize(22, 22) * ratio, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pixmap.setDevicePixelRatio(ratio)
        logo.setPixmap(pixmap)
        layout.addWidget(logo)

        label = QLabel(title)
        label.setObjectName("titleBarLabel")
        layout.addWidget(label)
        layout.addStretch()

        self.minBtn = self._button("titleBarMinBtn", "Minimize", self.window().showMinimized)
        self.maxBtn = self._button("titleBarMaxBtn", "Maximize", self.toggle_maximize)
        # A minimized dialog would leave the main window blocked with nothing to click.
        self.minBtn.setVisible(not isinstance(self.window(), QDialog))
        self.closeBtn = self._button("titleBarCloseBtn", "Close", self.window().close)

    def _button(self, name, tip, slot):
        button = QPushButton()
        button.setObjectName(name)
        button.setToolTip(tip)
        button.setFixedSize(42, 30)
        button.setIconSize(QSize(18, 18))
        button.setFocusPolicy(Qt.NoFocus)
        button.clicked.connect(slot)
        self.layout().addWidget(button)
        return button

    def set_icon_color(self, color):
        self._color = color
        self.minBtn.setIcon(icon("minimize", color))
        self.closeBtn.setIcon(icon("close", color))
        self.update_maximize_icon()

    def update_maximize_icon(self):
        maximized = self.window().isMaximized()
        self.maxBtn.setIcon(icon("restore" if maximized else "maximize", self._color))
        self.maxBtn.setToolTip("Restore" if maximized else "Maximize")

    def toggle_maximize(self):
        window = self.window()
        window.showNormal() if window.isMaximized() else window.showMaximized()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPos() - self.window().frameGeometry().topLeft()
            self._dragged = False

    def mouseMoveEvent(self, event):
        if self._drag_offset is None or not event.buttons() & Qt.LeftButton:
            return
        window = self.window()
        if not self._dragged:
            start = window.frameGeometry().topLeft() + self._drag_offset
            if (event.globalPos() - start).manhattanLength() < QApplication.startDragDistance():
                return
            self._dragged = True
            if window.isMaximized():
                # Keep the cursor over the same relative spot of the restored window.
                fraction = self._drag_offset.x() / max(1, window.width())
                window.showNormal()
                self._drag_offset.setX(int(window.width() * fraction))
        window.move(event.globalPos() - self._drag_offset)

    def mouseReleaseEvent(self, event):
        dragged = self._drag_offset is not None and self._dragged
        self._drag_offset = None
        screen = QApplication.screenAt(event.globalPos())
        if dragged and screen and event.globalPos().y() <= screen.geometry().top() + 4:
            self.window().showMaximized()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = None
            self.toggle_maximize()
