"""Settings dialog. BINDINGS is the single source of truth for loading and saving."""

import datetime
import json
import platform
from importlib import metadata
from urllib.parse import quote

import serial
from PyQt5.QtCore import PYQT_VERSION_STR, QT_VERSION_STR, QEvent, QSize, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QDesktopServices, QFont, QKeySequence, QPixmap
from PyQt5.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QColorDialog, QDialog, QFileDialog,
                             QHeaderView, QKeySequenceEdit, QLabel, QLineEdit, QMessageBox,
                             QPushButton, QSlider, QSpinBox, QStyledItemDelegate, QTableWidgetItem, QVBoxLayout)

from serial_core.data_exporter import DataExporter
from serial_core.serial_manager import SerialManager
from settings.default_settings import DEFAULT_SETTINGS
from styles.theme import (ACCENTS, TERMINAL_FONTS, UI_FONTS, available_fonts, load_palette, terminal_color,
                          terminal_font, text_on, ui_font)
from terminal.hex_viewer import HexViewer, normalize_mode
from terminal.logger import LogWriter
from ui.ui_settingsDialog import Ui_Dialog
from utils.icons import icon
from utils.resources import get_data_path, get_resource_path
from windows.custom_title_bar import CustomTitleBar
from windows.wheel_guard import WheelGuard
from windows.window_resize import WindowResizeHandler

APP_NAME = "Modern Serial Terminal Pro"
APP_VERSION = "1.1.0"
DEVELOPER = "AKSM"
PROJECT_URL = "https://github.com/aruna-kariyawasam/Modern-Serial-Terminal-Pro"

FIRST_PORT = "First available port"

PAGE_ICONS = ("palette", "serial", "terminal", "log", "chart", "table", "hex", "keyboard", "gauge", "info")

BINDINGS = {
    "appearance/theme": "themeCombo", "appearance/accent": "accentCombo",
    "appearance/font_family": "fontCombo", "appearance/font_size": "fontSizeSpin",
    "appearance/ui_scale": "uiScaleCombo", "appearance/animations": "chkAnimations",

    "serial/default_port": "defaultPortCombo", "serial/default_baud": "baudRateCombo",
    "serial/default_databits": "settingDataBitsCombo", "serial/default_parity": "settingParityCombo",
    "serial/default_stopbits": "settingStopBitsCombo", "serial/default_flow_control": "settingFlowControlCombo",
    "serial/default_dtr": "chkDefaultDTR", "serial/default_rts": "chkDefaultRTS",
    "serial/auto_connect": "chkAutoConnect", "serial/remember_last_port": "chkRememberLastPort",
    "serial/auto_refresh_ports": "chkAutoRefreshPorts", "serial/refresh_interval": "refreshIntervalSpin",
    "serial/auto_reconnect": "chkAutoReconnect",

    "terminal/font_family": "terminalFontCombo", "terminal/font_size": "terminalFontSizeSpin",
    "terminal/cursor_width": "cursorWidthSpin", "terminal/word_wrap": "chkWordWrap",
    "terminal/blink_cursor": "chkBlinkCursor", "terminal/highlight_line": "chkHighlightLine",
    "terminal/max_lines": "terminalMaximumLinesSpin",
    "terminal/clear_on_connect": "ckTerminalBufferClearOnConnect",
    "terminal/clear_on_disconnect": "ckTerminalBufferClearOnDisconn",
    "terminal/show_rx_prefix": "chkRxPrefix", "terminal/show_tx_prefix": "chkTxPrefix",
    "terminal/show_system_messages": "chkSystemMessages", "terminal/show_error_messages": "chkErrorMessages",
    "terminal/auto_scroll": "chkAutoScroll", "terminal/show_timestamp": "chkTimestamp",

    "logging/auto_start": "chkAutoStartLogging", "logging/pause_on_disconnect": "chkPauseLogging",
    "logging/folder": "logFolderEdit", "logging/filename": "logFileNameEdit", "logging/format": "logFormatCombo",
    "logging/include_timestamp": "chkLoggingTimestamp", "logging/include_rx": "chkRx",
    "logging/include_tx": "chkTx", "logging/include_system": "chkSystem", "logging/include_errors": "chkErrors",
    "logging/include_hex": "chkHex", "logging/include_connection": "chkConnection",
    "logging/max_file_size_mb": "loggingMaximumFileSizeSpin", "logging/max_files": "LogingMaximumLogFilesSpin",
    "logging/rotation_policy": "loggingRotationPolicyCombo", "logging/compress_old_logs": "ckCompressOldLogs",
    "logging/delete_old_logs": "ckDeleteOldLogsAuto", "logging/open_folder_after": "ckOpenLogFolderAfterLogging",

    "charts/enabled": "ckChartsEnableLiveCharts", "charts/chart_type": "liveChartDefaultChartTypeCombo",
    "charts/visible_channels": "chartsDefaultVisibleChannelsSpin",
    "charts/update_interval": "acquisitionUpdateIntervalSpin",
    "charts/max_data_points": "acquisitionMaximumDataPointsSpin",
    "charts/appearance_theme": "chartAppearanceThemeCombo",
    "charts/line_thickness": "chartAppearanceLineThiknessSpin",
    "charts/marker_size": "chartAppearanceMarkerSizeSpin", "charts/grid_opacity": "chartAppearanceGridOpacitySlider",
    "charts/show_grid": "ckAxesShowGrid", "charts/show_legend": "ckAxesShowLegend",
    "charts/auto_scale_x": "ckAxesAutoScaleX", "charts/auto_scale_y": "ckAxesAutoScaleY",
    "charts/show_crosshair": "ckAxesShowCrosshair", "charts/show_axis_labels": "ckAxesShowAxisLabels",
    "charts/show_channel_names": "ckAxesShowChannelNames",
    "charts/export_format": "exportImageFormatCombo", "charts/export_dpi": "dpiSpin",

    "csv/folder": "csvFolderEdit", "csv/default_filename": "csvFileNameEdit", "csv/extension": "csvExtensionCombo",
    "csv/timestamp": "csvChkTimestamp", "csv/rx_data": "csvChkRxData", "csv/tx_data": "csvChkTxData",
    "csv/hex_data": "csvChkHexData", "csv/ascii_data": "csvChkAsciiData", "csv/delimiter": "csvDelimiterCombo",
    "csv/decimal_separator": "csvDecimalSeparatorCombo", "csv/precision": "csvPrecisionSpin",
    "csv/date_format": "csvDateFormatCombo", "csv/time_format": "csvTimeFormatCombo",
    "csv/encoding": "csvEncodingCombo", "csv/line_ending": "csvLineEndingCombo",
    "csv/quote_char": "csvQuoteCharCombo", "csv/escape_char": "csvEscapeCharCombo",
    "csv/auto_export": "csvChkAutoExport", "csv/open_folder": "csvChkOpenFolder",
    "csv/overwrite": "csvChkOverwrite", "csv/append_date": "csvChkAppendDate", "csv/append_time": "csvChkAppendTime",

    "hex/view_mode": "hexViewModeCombo", "hex/bytes_per_line": "hexBytesPerLineSpin",
    "hex/byte_grouping": "hexByteGroupingCombo", "hex/address_format": "hexAddressFormatCombo",
    "hex/show_address": "hexChkAddressColumn", "hex/show_ascii": "hexChkAsciiColumn",
    "hex/show_binary": "hexChkBinaryColumn", "hex/show_decimal": "hexChkDecimalValues",
    "hex/uppercase": "hexChkUppercase", "hex/leading_zeros": "hexChkLeadingZeros",

    "perf/preset": "perfPresetCombo", "perf/read_interval": "perfReadIntervalSpin",
    "perf/max_frame": "perfBufferSizeSpin", "perf/idle_timeout": "perfPacketTimeoutSpin",
    "perf/ui_refresh": "perfUiRefreshSpin", "perf/antialiasing": "perfChkAntialiasing",
}

SHORTCUTS = {
    "open_settings": ("shortcutOpenSettingsKey", "Open settings"),
    "toggle_theme": ("shortcutToggleThemeKey", "Toggle theme"),
    "exit_app": ("shortcutExitAppKey", "Exit"),
    "send": ("shortcutSendKey", "Send"),
    "clear_terminal": ("shortcutClearTerminalKey", "Clear terminal"),
    "pause_terminal": ("shortcutPauseTerminalKey", "Pause terminal"),
    "find": ("shortcutFindKey", "Find"),
    "copy": ("shortcutCopyKey", "Copy selection"),
    "connect": ("shortcutConnectKey", "Connect / disconnect"),
    "refresh_ports": ("shortcutRefreshPortsKey", "Refresh ports"),
    "disconnect": ("shortcutDisconnectKey", "Disconnect"),
    "start_logging": ("shortcutStartLoggingKey", "Start logging"),
    "stop_logging": ("shortcutStopLoggingKey", "Stop logging"),
    "export_csv": ("shortcutExportCsvKey", "Export CSV"),
    "start_chart": ("shortcutStartChartKey", "Start chart"),
    "stop_chart": ("shortcutStopChartKey", "Stop chart"),
    "reset_zoom": ("shortcutResetZoomKey", "Reset chart zoom"),
    "save_chart": ("shortcutSaveChartKey", "Save chart image"),
}
BINDINGS.update({f"shortcuts/{name}": widget for name, (widget, _) in SHORTCUTS.items()})

COLOR_BUTTONS = {
    "terminal/color_bg": "terminalBgColorBtn", "terminal/color_text": "terminalTextColorBtn",
    "terminal/color_rx": "terminalRxColorBtn", "terminal/color_tx": "terminalTxColorBtn",
    "terminal/color_error": "terminalErrorColorBtn", "terminal/color_system": "terminalSystemColorBtn",
    "appearance/custom_accent_color": "accentColorBtn",
}

PRESETS = {
    "Power Saving": {"perf/read_interval": 50, "perf/ui_refresh": 150, "perf/antialiasing": False,
                     "terminal/max_lines": 2000, "charts/update_interval": 500, "charts/max_data_points": 200},
    "Balanced (Recommended)": {"perf/read_interval": 10, "perf/ui_refresh": 30, "perf/antialiasing": True,
                               "terminal/max_lines": 5000, "charts/update_interval": 100,
                               "charts/max_data_points": 500},
    "High Performance": {"perf/read_interval": 2, "perf/ui_refresh": 30, "perf/antialiasing": False,
                         "terminal/max_lines": 20000, "charts/update_interval": 50, "charts/max_data_points": 5000},
}


class _Values(dict):
    """Unsaved dialog values with the get() interface of SettingsManager."""

    def get(self, key):
        return self[key]


class FontNameDelegate(QStyledItemDelegate):
    """Draws each name in its own font, so the list looks the same whatever font the app uses."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.font = QFont(index.data(), 11)

    def sizeHint(self, option, index):
        return QSize(super().sizeHint(option, index).width(), 30)


class SettingsDialog(QDialog):

    settings_applied = pyqtSignal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.colors = {}
        self._loading = False
        self._replace_all = False       # set by Restore Defaults: store every value
        self.ui = Ui_Dialog()
        self.ui.setupUi(self)
        self.setWindowTitle("Settings")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self._build_ui()
        self._fill_about_page()
        self.load_values(settings)
        self._connect_signals()
        self._wheel_guard = WheelGuard(self)
        self.update_previews()

    # ------------------------------------------------------------ construction

    def _build_ui(self):
        ui = self.ui
        self._build_frame()
        ui.fontCombo.addItems(available_fonts(UI_FONTS))
        ui.terminalFontCombo.addItems(available_fonts(TERMINAL_FONTS))
        for combo in (ui.fontCombo, ui.terminalFontCombo):
            combo.setItemDelegate(FontNameDelegate(combo))

        for row, (name, text) in enumerate((("chkDefaultDTR", "DTR on connect (Data Terminal Ready)"),
                                            ("chkDefaultRTS", "RTS on connect (Request To Send)")), start=4):
            box = QCheckBox(text)
            box.setObjectName(name)
            setattr(ui, name, box)
            ui.formLayout_6.setWidget(row, ui.formLayout_6.SpanningRole, box)

        ui.accentColorBtn = QPushButton()
        ui.accentColorBtn.setToolTip("Custom accent colour")
        ui.grpTheme.layout().addRow("Custom Color", ui.accentColorBtn)

        self.importBtn, self.exportBtn = QPushButton("Import"), QPushButton("Export")
        self.importBtn.setToolTip("Load all settings from a file")
        self.exportBtn.setToolTip("Save all settings to a file")
        ui.horizontalLayout_6.insertWidget(0, self.importBtn)
        ui.horizontalLayout_6.insertWidget(1, self.exportBtn)
        ui.settingsOkBtn.setDefault(True)

        ui.navigationList.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        ui.navigationList.setIconSize(QSize(20, 20))
        self._apply_icons()
        for form in self.findChildren(type(ui.formLayout_6)):
            form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            form.setFieldGrowthPolicy(form.AllNonFixedFieldsGrow)
            form.setHorizontalSpacing(16)
            form.setVerticalSpacing(8)
            for row in range(form.rowCount()):      # centre each label on its field
                label, field = form.itemAt(row, form.LabelRole), form.itemAt(row, form.FieldRole)
                if label and field and isinstance(label.widget(), QLabel):
                    label.widget().setMinimumHeight(field.sizeHint().height())

        table = ui.shortcutSummaryTable
        table.setColumnCount(3)
        table.setHorizontalHeaderLabels(["Action", "Shortcut", "Status"])
        table.setRowCount(len(SHORTCUTS))
        for view in (table, ui.aboutLibrariesTable):
            view.verticalHeader().hide()
            view.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            view.setEditTriggers(view.NoEditTriggers)
            view.setMinimumHeight(240)

    def _build_frame(self):
        """Same title bar as the main window; the search box sits above the page list."""
        ui = self.ui
        self.titleBar = CustomTitleBar(self, self.windowTitle())
        ui.verticalLayout_2.setContentsMargins(12, 6, 12, 12)
        ui.verticalLayout_2.insertWidget(0, self.titleBar)
        self._resize_handler = WindowResizeHandler(self, self)

        side = QVBoxLayout()
        side.setSpacing(8)
        ui.horizontalLayout_3.removeWidget(ui.navigationList)
        ui.horizontalLayout_3.insertLayout(0, side)
        ui.searchSettings.setMaximumWidth(ui.navigationList.maximumWidth())
        side.addWidget(ui.searchSettings)
        side.addWidget(ui.navigationList)
        ui.headerFrame.hide()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            self.titleBar.update_maximize_icon()

    def _logo(self, size):
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(get_resource_path("resources/appLogo/app_logo.png")).scaled(
            QSize(size, size) * ratio, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pixmap.setDevicePixelRatio(ratio)
        return pixmap

    def _apply_icons(self):
        ui = self.ui
        self.palette_values = load_palette(self.settings)
        color = self.palette_values["text"]
        self.titleBar.set_icon_color(color)
        for row, name in enumerate(PAGE_ICONS):
            ui.navigationList.item(row).setIcon(icon(name, color, self.palette_values["on_accent"]))
        for button, name in ((self.importBtn, "import"), (self.exportBtn, "export"),
                             (ui.settingsRestoreDefaultsBtn, "reset"), (ui.browseLogFolderBtn, "folder"),
                             (ui.csvBrowseFolderBtn, "folder"), (ui.shortcutRestoreDefaultsBtn, "reset"),
                             (ui.shortcutExportProfileBtn, "export"), (ui.shortcutImportProfileBtn, "import"),
                             (ui.shortcutConflictCheckBtn, "search"), (ui.aboutCopyInfoBtn, "copy"),
                             (ui.aboutSupportBtn, "info"), (ui.aboutBugReportBtn, "info")):
            button.setIcon(icon(name, color))
            button.setIconSize(QSize(18, 18))

    def _connect_signals(self):
        ui = self.ui
        ui.navigationList.currentRowChanged.connect(ui.pagesStack.setCurrentIndex)
        ui.navigationList.setCurrentRow(0)
        ui.searchSettings.textChanged.connect(self.filter_pages)
        ui.settingsOkBtn.clicked.connect(self.accept)
        ui.settingsApplyBtn.clicked.connect(self.apply)
        ui.settingsCancelBtn.clicked.connect(self.reject)
        ui.settingsRestoreDefaultsBtn.clicked.connect(self.restore_defaults)
        self.importBtn.clicked.connect(self.import_settings)
        self.exportBtn.clicked.connect(self.export_settings)
        ui.browseLogFolderBtn.clicked.connect(lambda: self._browse(ui.logFolderEdit))
        ui.csvBrowseFolderBtn.clicked.connect(lambda: self._browse(ui.csvFolderEdit))
        ui.perfApplyPresetBtn.clicked.connect(self.apply_preset)
        ui.shortcutRestoreDefaultsBtn.clicked.connect(self.restore_shortcuts)
        ui.shortcutExportProfileBtn.clicked.connect(self.export_shortcuts)
        ui.shortcutImportProfileBtn.clicked.connect(self.import_shortcuts)
        ui.shortcutConflictCheckBtn.clicked.connect(self.show_conflicts)
        ui.aboutCopyInfoBtn.clicked.connect(self.copy_system_info)
        for button, title in ((ui.aboutSupportBtn, "Support request: "), (ui.aboutBugReportBtn, "Bug: ")):
            url = f"{PROJECT_URL}/issues/new?title={quote(title)}"
            button.clicked.connect(lambda _=False, url=url: QDesktopServices.openUrl(QUrl(url)))
        for key, name in COLOR_BUTTONS.items():
            getattr(ui, name).clicked.connect(lambda _=False, k=key: self.pick_color(k))
        for name in BINDINGS.values():
            widget = getattr(ui, name)
            for signal in ("toggled", "valueChanged", "currentTextChanged", "textChanged", "keySequenceChanged"):
                if hasattr(widget, signal):
                    getattr(widget, signal).connect(self.update_previews)
                    break

    # ------------------------------------------------------------ values

    def _read(self, widget):
        if isinstance(widget, QAbstractButton):
            return widget.isChecked()
        if isinstance(widget, (QSpinBox, QSlider)):
            return widget.value()
        if isinstance(widget, QLineEdit):
            return widget.text().strip()
        if isinstance(widget, QKeySequenceEdit):
            return widget.keySequence().toString()
        return widget.currentText()

    def _write(self, widget, value):
        if isinstance(widget, QAbstractButton):
            widget.setChecked(value)
        elif isinstance(widget, (QSpinBox, QSlider)):
            widget.setValue(value)
        elif isinstance(widget, QLineEdit):
            widget.setText(value)
        elif isinstance(widget, QKeySequenceEdit):
            widget.setKeySequence(QKeySequence(value))
        else:
            index = widget.findText(str(value))
            if index >= 0:
                widget.setCurrentIndex(index)

    def load_values(self, source):
        """Show the values of source (settings or a dict of defaults)."""
        self._loading = True
        ports = [FIRST_PORT] + [device for device, _ in SerialManager.get_ports()]
        saved = source.get("serial/default_port")
        if saved and saved not in ports:
            ports.append(saved)         # keep a port that is unplugged right now
        self.ui.defaultPortCombo.clear()
        self.ui.defaultPortCombo.addItems(ports)
        self._loaded = {}
        for key, name in BINDINGS.items():
            widget, value = getattr(self.ui, name), source.get(key)
            if key == "appearance/ui_scale":
                value = f"{value}%"
            elif key == "serial/default_port":
                value = value or FIRST_PORT
            elif key == "appearance/font_family":
                value = ui_font(source)
            elif key == "terminal/font_family":
                value = terminal_font(source)
            elif key == "hex/view_mode":
                value = normalize_mode(value)
            self._write(widget, value)
            self._loaded[key] = self._read(widget)
        for key in COLOR_BUTTONS:
            self.colors[key] = source.get(key)
        self._loading = False
        self.update_previews()

    def values(self):
        """Current dialog content as {setting: value}."""
        result = _Values(self.colors)
        for key, name in BINDINGS.items():
            result[key] = self._read(getattr(self.ui, name))
        result["appearance/ui_scale"] = int(result["appearance/ui_scale"].rstrip("%"))
        if result["serial/default_port"] == FIRST_PORT:
            result["serial/default_port"] = ""
        return result

    def save_values(self):
        for key, value in self.values().items():
            # An untouched control never changes the stored value, e.g. a font missing on this PC.
            if (not self._replace_all and key in BINDINGS
                    and self._read(getattr(self.ui, BINDINGS[key])) == self._loaded[key]):
                continue
            self.settings.set(key, value)
        self._replace_all = False
        self.settings.sync()
        self._loaded = {key: self._read(getattr(self.ui, name)) for key, name in BINDINGS.items()}

    def apply(self):
        """Save and apply. Returns False if a shortcut conflict must be fixed first."""
        if self.conflicts():
            self.ui.navigationList.setCurrentRow(PAGE_ICONS.index("keyboard"))
            self.show_conflicts()
            return False
        self.save_values()
        self.settings_applied.emit()
        self._apply_icons()
        self.update_previews()
        return True

    def accept(self):
        if self.apply():
            super().accept()

    def restore_defaults(self):
        """Fill in the defaults. Nothing is stored until Apply or OK."""
        self.load_values(DEFAULT_SETTINGS)
        self._replace_all = True

    def apply_preset(self):
        for key, value in PRESETS.get(self.ui.perfPresetCombo.currentText(), {}).items():
            self._write(getattr(self.ui, BINDINGS[key]), value)

    def pick_color(self, key):
        color = QColorDialog.getColor(QColor(self._shown_color(key, self.values())), self, "Select Color")
        if color.isValid():
            self.colors[key] = color.name()
            self.update_previews()

    def _shown_color(self, key, values):
        """The colour in use: default terminal colours depend on the chosen theme."""
        name = key.partition("terminal/color_")[2]
        return terminal_color(values, name) if name else self.colors[key]

    def _browse(self, edit):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder", get_data_path(edit.text() or "."))
        if folder:
            edit.setText(folder)

    # ------------------------------------------------------------ import and export

    def export_settings(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export Settings", "serial_terminal_settings.json", "JSON (*.json)")
        if path and self.apply():
            self._try("Export failed", lambda: self.settings.export_to_file(path))

    def import_settings(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import Settings", "", "JSON (*.json)")
        if path and self._try("Import failed", lambda: self.settings.import_from_file(path)):
            self.load_values(self.settings)
            self.settings_applied.emit()

    def export_shortcuts(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export Shortcuts", "shortcuts.json", "JSON (*.json)")
        if path:
            values = {k: v for k, v in self.values().items() if k.startswith("shortcuts/")}

            def save():
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(values, handle, indent=2)
            self._try("Export failed", save)

    def import_shortcuts(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import Shortcuts", "", "JSON (*.json)")
        if path:
            def load():
                with open(path, encoding="utf-8") as handle:
                    data = json.load(handle)
                for name, (widget, _) in SHORTCUTS.items():
                    if f"shortcuts/{name}" in data:
                        self._write(getattr(self.ui, widget), str(data[f"shortcuts/{name}"]))
            self._try("Import failed", load)

    def _try(self, title, action):
        try:
            action()
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            QMessageBox.warning(self, title, str(exc))
            return False
        return True

    # ------------------------------------------------------------ shortcuts

    def restore_shortcuts(self):
        for name, (widget, _) in SHORTCUTS.items():
            self._write(getattr(self.ui, widget), DEFAULT_SETTINGS[f"shortcuts/{name}"])

    def conflicts(self):
        """Return {key sequence: [action labels]} for sequences used more than once."""
        used = {}
        for widget, label in SHORTCUTS.values():
            sequence = self._read(getattr(self.ui, widget))
            if sequence:
                used.setdefault(sequence, []).append(label)
        return {sequence: labels for sequence, labels in used.items() if len(labels) > 1}

    def show_conflicts(self):
        conflicts = self.conflicts()
        if conflicts:
            lines = "\n".join(f"{sequence}: {', '.join(labels)}" for sequence, labels in conflicts.items())
            QMessageBox.warning(self, "Shortcut Conflicts", f"Change these shortcuts before saving:\n\n{lines}")
        else:
            QMessageBox.information(self, "Shortcuts", "All shortcuts are unique.")

    # ------------------------------------------------------------ previews

    def update_previews(self, *_):
        if self._loading:
            return
        ui, values = self.ui, self.values()

        ui.accentColorBtn.setEnabled(values["appearance/accent"] == "Custom")
        for key, name in COLOR_BUTTONS.items():
            color = self._shown_color(key, values)
            getattr(ui, name).setText(color.upper())
            getattr(ui, name).setStyleSheet(f"background-color: {color}; color: {text_on(color)};")
        accent = (self.colors["appearance/custom_accent_color"] if values["appearance/accent"] == "Custom"
                  else ACCENTS[values["appearance/accent"]])
        size = max(6, round(values["appearance/font_size"] * values["appearance/ui_scale"] / 100))
        ui.lblPreview.setStyleSheet(
            f"background-color: {accent}; color: {text_on(accent)}; border-radius: 10px; padding: 12px;"
            f" font-family: '{ui_font(values)}'; font-size: {size}pt;")
        ui.lblPreview.setText(f"{ui_font(values)}, {size} pt")

        ui.lblConnectionPreview.setText(
            f"{values['serial/default_port'] or FIRST_PORT} @ {values['serial/default_baud']} "
            f"{values['serial/default_databits']}-{values['serial/default_parity'][0]}-"
            f"{values['serial/default_stopbits']}, flow control: {values['serial/default_flow_control']}")

        ui.terminalPreview.setStyleSheet(
            f"background-color: {terminal_color(values, 'bg')}; color: {terminal_color(values, 'text')};"
            f" font-family: '{terminal_font(values)}'; font-size: {values['terminal/font_size']}pt;")
        samples = [("rx", "[RX] " * values["terminal/show_rx_prefix"] + "Temperature = 25.5"),
                   ("tx", "[TX] " * values["terminal/show_tx_prefix"] + "GET /status")]
        if values["terminal/show_system_messages"]:
            samples.append(("system", "Connected to COM3 @ 115200"))
        if values["terminal/show_error_messages"]:
            samples.append(("error", "Connection lost"))
        ui.terminalPreview.clear()
        for name, text in samples:
            ui.terminalPreview.appendHtml(f'<span style="color:{terminal_color(values, name)}">{text}</span>')

        ui.logPreview.setPlainText(self._log_preview(values))
        ui.csvPreviewEdit.setPlainText(DataExporter(values).preview())
        viewer = HexViewer(values)
        ui.plainTextEdit.setPlainText(viewer.format(b"Hello, serial! 0123456789") + "\n\n"
                                      + viewer.format(bytes(range(16)) + b"\xfe\xff"))
        self._update_shortcut_table()

    @staticmethod
    def _log_preview(values):
        writer = LogWriter(values)
        writer._format = values["logging/format"]
        writer._with_time, writer._with_hex = values["logging/include_timestamp"], values["logging/include_hex"]
        writer._first_entry = True
        when = datetime.datetime(2026, 1, 15, 10, 30, 0, 123000)
        rows = (("RX", "rx", "Temperature = 25.5"), ("TX", "tx", "GET /status"),
                ("SYSTEM", "system", "Logging started"), ("ERROR", "errors", "Connection lost"))
        return "".join(writer._render(kind, text, None, when) for kind, key, text in rows
                       if values[f"logging/include_{key}"]).strip("\r\n")

    def _update_shortcut_table(self):
        conflicts = self.conflicts()
        for row, (widget, label) in enumerate(SHORTCUTS.values()):
            sequence = self._read(getattr(self.ui, widget))
            status = "Conflict" if sequence in conflicts else "OK" if sequence else "Not assigned"
            for column, text in enumerate((label, sequence, status)):
                item = QTableWidgetItem(text)
                if status == "Conflict":
                    item.setForeground(QColor(self.palette_values["red"]))
                self.ui.shortcutSummaryTable.setItem(row, column, item)

    # ------------------------------------------------------------ search

    def filter_pages(self, query):
        """Show only the pages whose name or labels contain the text."""
        ui, query = self.ui, query.strip().lower()
        first = None
        for row in range(ui.navigationList.count()):
            page = ui.pagesStack.widget(row)
            texts = [ui.navigationList.item(row).text()]
            texts += [w.text() for w in page.findChildren(QLabel)] + [w.text() for w in page.findChildren(QAbstractButton)]
            texts += [box.title() for box in page.findChildren(type(ui.grpTheme))]
            match = any(query in text.lower() for text in texts)
            ui.navigationList.item(row).setHidden(not match)
            if match and first is None:
                first = row
        if query and first is not None:
            ui.navigationList.setCurrentRow(first)

    # ------------------------------------------------------------ about

    def _fill_about_page(self):
        ui = self.ui
        ui.aboutLogoLabel.setPixmap(self._logo(88))
        ui.aboutLogoLabel.setAlignment(Qt.AlignCenter)
        self._system = {"Operating system": platform.platform(), "Python": platform.python_version(),
                        "Qt": QT_VERSION_STR, "PyQt5": PYQT_VERSION_STR, "Processor": platform.machine()}
        for label, text in (
                (ui.aboutTitleLabel, APP_NAME), (ui.aboutSubtitleLabel, "Serial communication tool"),
                (ui.aboutVersionHeaderLabel, f"Version {APP_VERSION}"), (ui.aboutAppNameLabel, APP_NAME),
                (ui.aboutVersionLabel, APP_VERSION), (ui.aboutBuildLabel, "2026.12.24"),
                (ui.aboutReleaseDateLabel, "December 2026"), (ui.aboutDeveloperLabel, DEVELOPER),
                (ui.aboutWebsiteLabel, PROJECT_URL.partition("//")[2]), (ui.aboutOSLabel, self._system["Operating system"]),
                (ui.aboutPythonLabel, self._system["Python"]), (ui.aboutQtLabel, QT_VERSION_STR),
                (ui.aboutPyQtLabel, PYQT_VERSION_STR), (ui.aboutCpuLabel, self._system["Processor"])):
            label.setText(text)

        table = ui.aboutLibrariesTable
        table.setColumnCount(2)
        table.setHorizontalHeaderLabels(["Library", "Version"])
        libraries = {"pyserial": serial.VERSION}
        for name in ("PyQt5", "pyqtgraph", "numpy", "psutil"):
            try:
                libraries[name] = metadata.version(name)
            except metadata.PackageNotFoundError:   # not recorded in packaged builds
                libraries[name] = getattr(__import__(name), "__version__", PYQT_VERSION_STR)
        table.setRowCount(len(libraries))
        for row, (name, version) in enumerate(libraries.items()):
            table.setItem(row, 0, QTableWidgetItem(name))
            table.setItem(row, 1, QTableWidgetItem(version))
        self._system.update(libraries)

        ui.aboutLicenseEdit.setPlainText(
            f"{APP_NAME}\nCopyright (c) 2026 {DEVELOPER}\n\n"
            "Released under the MIT License. You may use, copy, change, share and sell this software if you keep "
            "the copyright notice and the license text. It comes without any warranty. The full text is in the "
            "LICENSE file. PyQt5 is licensed under the GPL v3.")
        ui.aboutLicenseEdit.setMinimumHeight(ui.aboutLicenseEdit.fontMetrics().lineSpacing() * 9)

    def copy_system_info(self):
        lines = [f"{APP_NAME} {APP_VERSION}"] + [f"{name}: {value}" for name, value in self._system.items()]
        QApplication.clipboard().setText("\n".join(lines))
        self.ui.aboutCopyInfoBtn.setText("Copied")
