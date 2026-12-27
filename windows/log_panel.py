"""Contents of the Logs tab: file list, search, type filter and viewer."""

import logging

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QPushButton, QSplitter, QVBoxLayout, QWidget)

from terminal.log_viewer import ENTRY_TYPES, LogViewer
from utils.icons import icon
from utils.resources import get_data_path

log = logging.getLogger(__name__)


class LogPanel(QWidget):

    def __init__(self, viewer, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.model = LogViewer(settings)
        self.viewer = viewer
        viewer.setPlaceholderText("Select a log file to view its contents")
        viewer.setLineWrapMode(viewer.NoWrap)

        self.openBtn = QPushButton("Open")
        self.refreshBtn = QPushButton("Refresh")
        self.clearBtn = QPushButton("Close File")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search this log")
        self.search.setClearButtonEnabled(True)
        self.filter = QComboBox()
        self.filter.addItems(["ALL", *ENTRY_TYPES])
        self.count = QLabel()
        self.count.setProperty("hint", True)

        bar = QHBoxLayout()
        for widget in (self.openBtn, self.refreshBtn, self.clearBtn):
            widget.setIconSize(QSize(18, 18))
            bar.addWidget(widget)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.filter)
        bar.addWidget(self.count)

        self.files = QListWidget()
        self.files.setMinimumWidth(200)
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.files)
        splitter.addWidget(viewer)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([280, 800])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(bar)
        layout.addWidget(splitter, 1)

        self.openBtn.clicked.connect(self.open_file)
        self.refreshBtn.clicked.connect(self.refresh)
        self.clearBtn.clicked.connect(self.close_file)
        self.search.textChanged.connect(self.update_view)
        self.filter.currentTextChanged.connect(self.update_view)
        self.files.currentItemChanged.connect(self._selected)

    def set_icon_color(self, color):
        self.openBtn.setIcon(icon("folder", color))
        self.refreshBtn.setIcon(icon("refresh", color))
        self.clearBtn.setIcon(icon("close", color))

    def refresh(self):
        """Re-read the log folder, keeping the open file selected."""
        self.files.blockSignals(True)
        self.files.clear()
        for entry in self.model.list_log_files():
            item = QListWidgetItem(f"{entry['name']}\n{entry['info']}")
            item.setData(Qt.UserRole, entry["path"])
            item.setToolTip(entry["path"])
            self.files.addItem(item)
            if entry["path"] == self.model.current_file:
                self.files.setCurrentItem(item)
        self.files.blockSignals(False)
        if self.model.current_file:
            self.load(self.model.current_file)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Log File", get_data_path(self.settings.get("logging/folder")),
            "Log files (*.txt *.csv *.json *.xml *.gz);;All files (*)")
        if path:
            self.load(path)

    def close_file(self):
        self.model.clear()
        self.files.setCurrentItem(None)
        self.viewer.clear()
        self.count.clear()

    def load(self, path):
        try:
            self.model.load_file(path)
        except OSError as exc:
            log.warning("Cannot open log: %s", exc)
            self.model.clear()
            self.viewer.setPlainText(f"Cannot open this file: {exc}")
            return
        self.update_view()

    def update_view(self, *_):
        if not self.model.current_file:
            return
        lines = self.model.filtered(self.filter.currentText(), self.search.text())
        self.viewer.setPlainText("\n".join(lines))
        self.count.setText(f"{len(lines):,} lines")

    def _selected(self, item, _previous):
        if item:
            self.load(item.data(Qt.UserRole))
