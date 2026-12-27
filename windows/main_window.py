"""Main window: connects the serial worker, terminal, charts, logging and settings."""

import datetime
import logging
import os

import psutil
from PyQt5.QtCore import (QEasingCurve, QEvent, QMetaObject, QPropertyAnimation, QSize, Qt, QThread,
                          QTimer, pyqtSignal)
from PyQt5.QtGui import QFont, QFontMetrics, QIcon, QKeySequence
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel,
                             QMainWindow, QPushButton, QShortcut, QSizePolicy, QVBoxLayout, QWidget)

from charts.chart_manager import ChartManager, LineAssembler, parse_values
from serial_core.data_exporter import DataExporter
from serial_core.serial_manager import SerialManager
from serial_core.serial_worker import SerialWorker
from settings.settings_manager import SettingsManager
from styles.theme import apply_theme, is_dark
from terminal.hex_viewer import TEXT_MODES, HexViewer, normalize_mode, parse_hex, to_hex, to_text
from terminal.logger import LogWriter
from ui.ui_modernSerialTerminalPro import Ui_MainWindow
from utils.icons import icon
from utils.resources import get_data_path, get_resource_path, open_folder
from windows.custom_title_bar import CustomTitleBar
from windows.log_panel import LogPanel
from windows.settings_dialog import SettingsDialog
from windows.terminal_view import FindBar, TerminalView
from windows.wheel_guard import WheelGuard
from windows.window_resize import WindowResizeHandler

log = logging.getLogger(__name__)

DISCONNECTED, CONNECTING, CONNECTED = "disconnected", "connecting", "connected"
RECONNECT_DELAY = 2000
MACRO_INTERVAL = 100
HISTORY_LIMIT = 200


class MainWindow(QMainWindow):

    request_open = pyqtSignal(dict)
    request_close = pyqtSignal()
    request_send = pyqtSignal(bytes)
    request_dtr = pyqtSignal(bool)
    request_rts = pyqtSignal(bool)
    request_configure = pyqtSignal(dict)

    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings or SettingsManager()
        self.hex_viewer = HexViewer(self.settings)
        self.log_writer = LogWriter(self.settings)
        self.exporter = DataExporter(self.settings)
        self.chart_lines = LineAssembler()

        self.state = DISCONNECTED
        self.tx_bytes = self.rx_bytes = 0
        self._history, self._history_index = [], 0
        self._macro, self._macro_recording = [], False
        self._shortcuts = []
        self._ports = None
        self._progress = None
        self._wrapped = (False, False)
        self._top_width = None      # set by _measure_layout
        self._retrying = False      # reopening a lost connection
        self._started = datetime.datetime.now()

        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint | Qt.WindowSystemMenuHint)
        self.setWindowIcon(QIcon(get_resource_path("resources/appLogo/app_logo.png")))

        self._build_ui()
        self._start_worker()
        self._connect_signals()
        self._wheel_guard = WheelGuard(self)
        self._start_timers()

        self._load_connection_defaults()
        self.apply_settings()
        self._show_state()
        self._fit_to_screen()
        if self.settings.get("serial/auto_connect") and self.ui.portCombo.currentText():
            QTimer.singleShot(0, self.connect_port)

    # ------------------------------------------------------------ construction

    def _build_ui(self):
        ui = self.ui
        self.titleBar = CustomTitleBar(self, self.windowTitle())
        ui.verticalLayout_5.insertWidget(0, self.titleBar)
        self._resize_handler = WindowResizeHandler(self, ui.centralwidget)
        for panel in (ui.centralwidget, ui.topBar, ui.sendPanel, ui.statusBarContainer, ui.chartContainer):
            panel.setAttribute(Qt.WA_StyledBackground)
        ui.sendFormatCombo.addItems(["ASCII", "HEX"])
        self.logBtn = self._button("Start Log", "logBtn", "Save received and sent data to a file")
        ui.controlBar.addWidget(self.logBtn)

        # Terminal tab: line controls on the left, connection details on the right.
        self.flowCombo = QComboBox()
        self.flowCombo.addItems(["None", "RTS/CTS", "XON/XOFF", "DSR/DTR"])
        self.dtrCheck, self.rtsCheck = QCheckBox("DTR"), QCheckBox("RTS")
        self.recordBtn = self._button("Record", "recordBtn", "Record sent commands as a macro")
        self.replayBtn = self._button("Replay", "replayBtn", "Send the recorded macro again")
        self.exportBtn = self._button("Export CSV", "exportBtn", "Export the terminal data to CSV")
        self.findBtn = self._button("Find", "findBtn", "Find in terminal")
        self.replayBtn.setEnabled(False)
        row = (QLabel("Flow"), self.flowCombo, self.dtrCheck, self.rtsCheck, self.recordBtn,
               self.replayBtn, self.exportBtn, self.findBtn)
        self.lineBar = self._group(row)
        ui.ConnectionInfoWidget.insertWidget(0, self.lineBar)
        self.detailBar = self._group((ui.lblConnection, ui.lblComPort, ui.lblBaudratedetails, ui.lblTX, ui.lblRX))
        ui.ConnectionInfoWidget.addWidget(self.detailBar)
        self.actionBar = self._group((ui.connectBtn, ui.refreshBtn, ui.settingsBtn, ui.themeBtn))
        ui.horizontalLayout.addWidget(self.actionBar)

        self.terminal = TerminalView(ui.terminalOutput, self.settings, self)
        self.find_bar = FindBar(self.terminal)
        ui.verticalLayout_2.insertWidget(1, self.find_bar)

        # Charts tab
        self.chart = ChartManager(self.settings, ui.chartContainer)
        layout = QVBoxLayout(ui.chartContainer)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.chart.widget)
        self.chartRunBtn = self._button("Live Chart", "chartRunBtn", "Plot numbers found in received lines")
        self.chartRunBtn.setCheckable(True)
        self.chartImageBtn = self._button("Save Image", "chartImageBtn", "Save the chart as an image")
        self.chartDataBtn = self._button("Export Data", "chartDataBtn", "Export the samples to CSV")
        self.chartZoomBtn = self._button("Reset Zoom", "chartZoomBtn", "Fit all data")
        self.chartClearBtn = self._button("Clear", "chartClearBtn", "Remove all samples")
        bar = QHBoxLayout()
        for button in (self.chartRunBtn, self.chartImageBtn, self.chartDataBtn, self.chartZoomBtn,
                       self.chartClearBtn):
            bar.addWidget(button)
        bar.addStretch()
        ui.verticalLayout_3.insertLayout(0, bar)

        # Logs tab
        self.log_panel = LogPanel(ui.logViewer, self.settings)
        ui.horizontalLayout_3.addWidget(self.log_panel)

        for label in (ui.comPortLabel, ui.baudRateLabel, ui.lblDataBits, ui.lblParity, ui.lblStopBits):
            label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)     # stay next to their combo box
        ui.settingsBtn.setToolTip("Settings")
        ui.themeBtn.setToolTip("Switch between dark and light")
        ui.refreshBtn.setToolTip("Scan for serial ports")

    @staticmethod
    def _group(widgets):
        """Put widgets in one container, so that they can move together."""
        group = QWidget()
        layout = QHBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in widgets:
            layout.addWidget(widget)
        return group

    @staticmethod
    def _button(text, name, tip):
        button = QPushButton(text)
        button.setObjectName(name)
        button.setToolTip(tip)
        button.setIconSize(QSize(18, 18))
        return button

    def _start_worker(self):
        self.serial_thread = QThread(self)
        self.worker = SerialWorker()
        self.worker.moveToThread(self.serial_thread)
        self.request_open.connect(self.worker.open_port)
        self.request_close.connect(self.worker.close_port)
        self.request_send.connect(self.worker.send)
        self.request_dtr.connect(self.worker.set_dtr)
        self.request_rts.connect(self.worker.set_rts)
        self.request_configure.connect(self.worker.configure)
        self.worker.connected.connect(self.on_connected)
        self.worker.disconnected.connect(self.on_disconnected)
        self.worker.open_failed.connect(self.on_open_failed)
        self.worker.connection_lost.connect(self.on_connection_lost)
        self.worker.send_failed.connect(lambda message: self.report(f"Send failed: {message}", "ERROR"))
        self.worker.frames_received.connect(self.on_frames)
        self.worker.data_received.connect(self.on_data)
        self.worker.bytes_sent.connect(self.on_bytes_sent)
        self.serial_thread.start()

    def _connect_signals(self):
        ui = self.ui
        ui.connectBtn.clicked.connect(self.toggle_connection)
        ui.refreshBtn.clicked.connect(self.refresh_ports)
        ui.settingsBtn.clicked.connect(self.open_settings)
        ui.themeBtn.clicked.connect(self.toggle_theme)
        ui.clearBtn.clicked.connect(self.terminal.clear)
        ui.pauseBtn.clicked.connect(self.toggle_pause)
        ui.sendBtn.clicked.connect(self.send_command)
        ui.commandEdit.returnPressed.connect(self.send_command)
        ui.commandEdit.installEventFilter(self)
        ui.autoScrollToggle.toggled.connect(self.terminal.set_auto_scroll)
        ui.timestampToggle.toggled.connect(lambda on: setattr(self.terminal, "show_timestamp", on))
        ui.sendFormatCombo.currentTextChanged.connect(self._update_placeholder)
        self._update_placeholder(ui.sendFormatCombo.currentText())
        ui.mainBar.currentChanged.connect(self._tab_changed)
        self.dtrCheck.toggled.connect(self.request_dtr)
        self.rtsCheck.toggled.connect(self.request_rts)
        self.logBtn.clicked.connect(self.toggle_logging)
        self.recordBtn.clicked.connect(self.toggle_macro_recording)
        self.replayBtn.clicked.connect(self.replay_macro)
        self.exportBtn.clicked.connect(self.export_csv)
        self.findBtn.clicked.connect(self.find_bar.open)
        self.chartRunBtn.toggled.connect(self.set_chart_running)
        self.chartImageBtn.clicked.connect(self.export_chart_image)
        self.chartDataBtn.clicked.connect(self.export_chart_data)
        self.chartZoomBtn.clicked.connect(self.chart.reset_zoom)
        self.chartClearBtn.clicked.connect(self.chart.clear)

    def _start_timers(self):
        def timer(slot, interval=0, single=False):
            result = QTimer(self)
            result.setSingleShot(single)
            result.setInterval(interval)
            result.timeout.connect(slot)
            return result

        self._status_timer = timer(self._update_status_bar, 1000)
        self._status_timer.start()
        self._port_timer = timer(self.load_ports)
        self._chart_timer = timer(self._refresh_chart)
        self._reconnect_timer = timer(self.connect_port, RECONNECT_DELAY, single=True)
        self._macro_timer = timer(self._send_next_macro, MACRO_INTERVAL)
        self._update_status_bar()

    # ------------------------------------------------------------ settings and appearance

    def open_settings(self):
        dialog = SettingsDialog(self.settings, self)
        dialog.settings_applied.connect(self._settings_applied)
        dialog.exec_()
        dialog.deleteLater()

    def _settings_applied(self):
        self.apply_settings()
        if self.state == DISCONNECTED:
            self._load_connection_defaults()
        if self.log_writer.config_changed():
            self.stop_logging()
            self.start_logging()

    def _load_connection_defaults(self):
        get = self.settings.get
        self.load_ports()
        wanted = (get("serial/last_port") if get("serial/remember_last_port") else "") or get("serial/default_port")
        for combo, value in ((self.ui.portCombo, wanted),
                             (self.ui.baudCombo, get("serial/default_baud")),
                             (self.ui.dataBitsCombo, get("serial/default_databits")),
                             (self.ui.parityCombo, get("serial/default_parity")),
                             (self.ui.stopBitsCombo, get("serial/default_stopbits")),
                             (self.flowCombo, get("serial/default_flow_control").replace("DTR/DSR", "DSR/DTR"))):
            index = combo.findText(value)
            if index >= 0:
                combo.setCurrentIndex(index)
        self.dtrCheck.setChecked(get("serial/default_dtr"))
        self.rtsCheck.setChecked(get("serial/default_rts"))

    def apply_settings(self):
        """Apply everything that may change while the application is running."""
        get = self.settings.get
        app = QApplication.instance()
        palette = apply_theme(app, self.settings)
        app.setCursorFlashTime(1000 if get("terminal/blink_cursor") else 0)
        self._apply_icons(palette)

        self.terminal.apply_settings()
        self.ui.autoScrollToggle.setChecked(get("terminal/auto_scroll"))
        self.ui.timestampToggle.setChecked(get("terminal/show_timestamp"))

        chart_theme = get("charts/appearance_theme")
        chart_dark = palette["dark"] if chart_theme == "System" else is_dark(chart_theme)
        self.chart.apply_settings(chart_dark, "#C9D2E3" if chart_dark else "#334155")
        self._chart_timer.setInterval(get("charts/update_interval"))
        self.chartRunBtn.setChecked(get("charts/enabled"))

        self.request_configure.emit({
            "interval": get("perf/read_interval"),
            "idle_ms": get("perf/idle_timeout"),
            "max_frame": get("perf/max_frame"),
            # Byte views keep whole packets: 0x0A is data there, not a line end.
            "line_mode": normalize_mode(get("hex/view_mode")) in TEXT_MODES[:2],
        })
        self._port_timer.setInterval(get("serial/refresh_interval") * 1000)
        self._port_timer.start() if get("serial/auto_refresh_ports") else self._port_timer.stop()
        self._apply_shortcuts()
        self._measure_layout()
        self._update_wrapping()

    def _apply_icons(self, palette):
        ui = self.ui
        self._palette = palette
        text = palette["text"]
        for button, name, color in (
                (ui.refreshBtn, "refresh", "amber"), (ui.settingsBtn, "settings", "cyan"),
                (ui.themeBtn, "theme", "violet"), (ui.clearBtn, "clear", "red"),
                (ui.sendBtn, "send", "on_accent"), (self.replayBtn, "play", "text"),
                (self.exportBtn, "export", "text"), (self.findBtn, "search", "text"),
                (self.chartImageBtn, "image", "text"), (self.chartDataBtn, "export", "text"),
                (self.chartZoomBtn, "reset", "text"), (self.chartClearBtn, "clear", "text")):
            button.setIcon(icon(name, palette[color]))
            button.setIconSize(QSize(20, 20))
        for index, name in enumerate(("terminal", "chart", "log")):
            ui.mainBar.setTabIcon(index, icon(name, text))
        ui.mainBar.setIconSize(QSize(18, 18))
        self.titleBar.set_icon_color(text)
        self.find_bar.set_icon_color(text)
        self.log_panel.set_icon_color(text)
        self._update_state_icons()

    def _update_state_icons(self):
        """Icons and labels of the buttons that change with the current state."""
        colors = self._palette
        connected = self.state == CONNECTED
        self._decorate(self.ui.connectBtn, "disconnect" if self.state != DISCONNECTED else "connect",
                       colors["red" if connected else "green"],
                       {DISCONNECTED: "Connect", CONNECTING: "Cancel", CONNECTED: "Disconnect"}[self.state],
                       connected=connected)
        self._decorate(self.ui.pauseBtn, "play" if self.terminal.paused else "pause", colors["gray"],
                       "Resume" if self.terminal.paused else "Pause")
        logging_now = self.log_writer.is_logging
        self._decorate(self.logBtn, "stop" if logging_now else "log", colors["red" if logging_now else "green"],
                       "Stop Log" if logging_now else "Start Log", active=logging_now)
        self._decorate(self.recordBtn, "stop" if self._macro_recording else "record", colors["red"],
                       "Stop" if self._macro_recording else "Record")
        running = self.chartRunBtn.isChecked()
        self._decorate(self.chartRunBtn, "pause" if running else "play",
                       colors["on_accent" if running else "text"], "Live Chart")

    def _decorate(self, button, icon_name, color, text, **properties):
        button.setIcon(icon(icon_name, color))
        button.setIconSize(QSize(20, 20))
        button.setText(text)
        for name, value in properties.items():
            button.setProperty(name, value)
        self._restyle(button)

    @staticmethod
    def _restyle(widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _measure_layout(self):
        """Work out how much room the labelled controls need with the current font."""
        ui = self.ui
        metrics = ui.portCombo.fontMetrics()
        for combo, sample in ((ui.portCombo, max((name for name, _ in self._ports or [("COM100", "")]), key=len)),
                              (ui.baudCombo, "4000000"), (ui.dataBitsCombo, "8"), (ui.parityCombo, "Space"),
                              (ui.stopBitsCombo, "1.5"), (ui.sendFormatCombo, "ASCII"),
                              (self.flowCombo, "XON/XOFF")):
            combo.setMinimumWidth(metrics.horizontalAdvance(sample) + 44)
        # Buttons whose label changes keep the width of the longest one.
        for button, longest in ((ui.connectBtn, "Disconnect"), (ui.pauseBtn, "Resume"),
                                (self.logBtn, "Start Log"), (self.recordBtn, "Record")):
            font = QFont(button.font())
            font.setBold(True)
            button.setMinimumWidth(QFontMetrics(font).horizontalAdvance(longest) + 54)

        # Measured in parts: a widget that was just moved back does not count until it is shown.
        self._wrap(True, True)
        for layout in (ui.horizontalLayout, ui.controlBar, ui.ConnectionInfoWidget):
            layout.invalidate()
        margins = ui.verticalLayout_5.contentsMargins()
        sides = margins.left() + margins.right()
        details = metrics.horizontalAdvance("Connected COM100 4000000 8-N-1.5 TX 10,000,000 B RX 10,000,000 B") + 40
        actions = self.actionBar.minimumSizeHint().width()
        port_settings = sides + ui.horizontalLayout.minimumSize().width()
        self._top_width = port_settings + ui.horizontalLayout.spacing() + actions
        tools = sides + 24 + self.lineBar.minimumSizeHint().width()
        self._tools_width = tools + details
        needed = max(port_settings, actions + sides, tools,
                     sides + ui.controlBar.minimumSize().width())
        area = self.screen().availableGeometry()
        self.setMinimumSize(min(needed, area.width()), min(620, area.height()))

    def _wrap(self, top, tools):
        """Give the action buttons and the connection details their own row when space is short."""
        ui = self.ui
        if top != self._wrapped[0]:
            if top:
                ui.verticalLayout.insertWidget(ui.verticalLayout.indexOf(ui.topBar) + 1, self.actionBar)
            else:
                ui.horizontalLayout.addWidget(self.actionBar)
        if tools != self._wrapped[1]:
            if tools:
                ui.verticalLayout_2.insertWidget(1, self.detailBar, 0, Qt.AlignRight)
            else:
                ui.ConnectionInfoWidget.addWidget(self.detailBar)
        self._wrapped = (top, tools)

    def _update_wrapping(self):
        """Every button keeps its icon and its label at any window size."""
        self._wrap(self.width() < self._top_width, self.width() < self._tools_width)

    def _apply_shortcuts(self):
        for shortcut in self._shortcuts:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._shortcuts = []
        actions = {
            "open_settings": self.open_settings, "toggle_theme": self.toggle_theme, "exit_app": self.close,
            "clear_terminal": self.terminal.clear, "pause_terminal": self.toggle_pause,
            "find": self.show_find, "copy": self.ui.terminalOutput.copy,
            "connect": self.toggle_connection, "disconnect": self.disconnect_port,
            "refresh_ports": self.refresh_ports, "start_logging": self.start_logging,
            "stop_logging": self.stop_logging, "export_csv": self.export_csv,
            "start_chart": lambda: self.chartRunBtn.setChecked(True),
            "stop_chart": lambda: self.chartRunBtn.setChecked(False),
            "reset_zoom": self.chart.reset_zoom, "save_chart": self.export_chart_image,
            "send": self.send_command,
        }
        used = set()
        for name, slot in actions.items():
            sequence = QKeySequence(self.settings.get(f"shortcuts/{name}"))
            key = sequence.toString()
            if not key or key in used:
                continue
            used.add(key)
            parent, context = self, Qt.WindowShortcut
            if name == "send":
                if key in ("Return", "Enter"):
                    continue        # the command box already sends on Enter
                parent, context = self.ui.commandEdit, Qt.WidgetShortcut
            elif name == "copy":    # never steal Ctrl+C from other text boxes
                parent, context = self.ui.terminalOutput, Qt.WidgetShortcut
            shortcut = QShortcut(sequence, parent)
            shortcut.setContext(context)
            shortcut.activated.connect(slot)
            self._shortcuts.append(shortcut)

    def toggle_theme(self):
        dark = is_dark(self.settings.get("appearance/theme"))
        self.settings.set("appearance/theme", "Light" if dark else "Dark")
        self.apply_settings()

    # ------------------------------------------------------------ connection

    def load_ports(self):
        """Update the port list, keeping the selection. Returns the number of ports."""
        ports = SerialManager.get_ports()
        if ports != self._ports:
            self._ports = ports
            combo = self.ui.portCombo
            selected = combo.currentText()
            combo.clear()
            for index, (device, description) in enumerate(ports):
                combo.addItem(device)
                combo.setItemData(index, description, Qt.ToolTipRole)
            if selected and combo.findText(selected) < 0 and self.state != DISCONNECTED:
                combo.addItem(selected)     # port of the running connection
            combo.setCurrentIndex(max(0, combo.findText(selected)))
        return len(ports)

    def refresh_ports(self):
        count = self.load_ports()
        self._set_state_label(f"{count} port{'' if count == 1 else 's'} found", "busy" if not count else "connected")
        QTimer.singleShot(2000, self._show_state)

    def toggle_connection(self):
        if self.state == DISCONNECTED and not self._reconnect_timer.isActive():
            self.connect_port()
        else:
            self.disconnect_port()

    def connect_port(self):
        ui = self.ui
        port = ui.portCombo.currentText()
        if self.state != DISCONNECTED:
            return
        if not port:
            self.report("No serial port found. Plug in the device and click Refresh.")
            return
        self.state = CONNECTING
        self._show_state()
        self.request_open.emit({
            "port": port, "baud": ui.baudCombo.currentText(), "databits": ui.dataBitsCombo.currentText(),
            "parity": ui.parityCombo.currentText(), "stopbits": ui.stopBitsCombo.currentText(),
            "flow": self.flowCombo.currentText(), "dtr": self.dtrCheck.isChecked(), "rts": self.rtsCheck.isChecked()})

    def disconnect_port(self):
        """Close on request. This also cancels automatic reconnection."""
        self._reconnect_timer.stop()
        self._retrying = False
        if self.state != DISCONNECTED:
            self.request_close.emit()
        else:
            self._show_state()

    def on_connected(self):
        ui = self.ui
        self.state = CONNECTED
        self._retrying = False
        self.tx_bytes = self.rx_bytes = 0
        self.chart_lines.clear()
        if self.settings.get("terminal/clear_on_connect"):
            self.terminal.clear()
        port, baud = ui.portCombo.currentText(), ui.baudCombo.currentText()
        ui.lblComPort.setText(port)
        ui.lblBaudratedetails.setText(f"{baud} {ui.dataBitsCombo.currentText()}-{ui.parityCombo.currentText()[0]}"
                                      f"-{ui.stopBitsCombo.currentText()}")
        self._show_state()
        if self.settings.get("logging/auto_start"):
            self.start_logging()
        self.report(f"Connected to {port} @ {baud}", log_type="CONNECTION")
        if self.settings.get("serial/remember_last_port"):
            self.settings.set("serial/last_port", port)

    def on_disconnected(self):
        was_open = self.state == CONNECTED
        self._connection_ended("Disconnected" if was_open else "Connection cancelled")

    def on_connection_lost(self, message):
        self._connection_ended(f"Connection lost: {message}", "ERROR", retry=True)

    def on_open_failed(self, message):
        retry = self._retrying
        self.state = DISCONNECTED
        if retry and self.settings.get("serial/auto_reconnect"):
            self._reconnect_timer.start()       # stay quiet while the device is away
            self._show_state()
            return
        self._retrying = False
        self.report(f"Connection failed: {message}", "ERROR")
        self._show_state()
        self._set_state_label("Connection failed", "error")

    def _connection_ended(self, message, kind="SYSTEM", retry=False):
        self.state = DISCONNECTED
        self._macro_timer.stop()
        if self.settings.get("terminal/clear_on_disconnect"):
            self.terminal.clear()
        self.report(message, kind, log_type="CONNECTION")
        if self.settings.get("logging/pause_on_disconnect"):
            self.stop_logging()
        self._retrying = retry and self.settings.get("serial/auto_reconnect")
        if self._retrying:
            self._reconnect_timer.start()
        self._show_state()

    def _show_state(self):
        """Update every widget that depends on the connection state."""
        ui = self.ui
        waiting = self._reconnect_timer.isActive()
        connected = self.state == CONNECTED
        if connected:
            self._set_state_label("Connected", "connected")
        elif waiting:
            self._set_state_label("Reconnecting...", "busy")
        elif self.state == CONNECTING:
            self._set_state_label("Connecting...", "busy")
        else:
            self._set_state_label("Ready", "")
        self._animate_progress(100 if connected else 85 if self.state == CONNECTING else 0)
        for widget in (ui.portCombo, ui.baudCombo, ui.dataBitsCombo, ui.parityCombo, ui.stopBitsCombo, self.flowCombo):
            widget.setEnabled(self.state == DISCONNECTED and not waiting)
        ui.lblConnection.setText("Connected" if connected else "")
        for label in (ui.lblConnection, ui.lblConnectedStatusBar):
            label.setProperty("state", "connected" if connected else "disconnected")
            self._restyle(label)
        ui.lblConnectedStatusBar.setText("Connected" if connected else "Disconnected")
        for label in (ui.lblConnection, ui.lblComPort, ui.lblBaudratedetails, ui.lblTX, ui.lblRX):
            label.setVisible(connected)
        self._update_byte_labels()
        self._update_state_icons()

    def _set_state_label(self, text, state):
        label = self.ui.connectionStateLbl
        label.setText(text)
        label.setProperty("state", state)
        self._restyle(label)

    def _animate_progress(self, target):
        bar = self.ui.progressBar
        if self._progress:
            self._progress.stop()
            self._progress = None
        bar.setProperty("done", target == 100)
        self._restyle(bar)
        if target == 0 or not self.settings.get("appearance/animations"):
            bar.setValue(target)
            return
        self._progress = QPropertyAnimation(bar, b"value", self)
        self._progress.setEndValue(target)
        self._progress.setDuration(250 if target == 100 else 1500)
        self._progress.setEasingCurve(QEasingCurve.OutCubic)
        self._progress.start()

    # ------------------------------------------------------------ receiving and sending

    def report(self, text, kind="SYSTEM", log_type=None):
        """Show a status or error message and write it to the log."""
        self.terminal.add(kind, text)
        self.log_writer.write_entry(log_type or kind, text)

    def on_frames(self, frames):
        now = datetime.datetime.now()
        mode = normalize_mode(self.settings.get("hex/view_mode"))
        for frame in frames:
            text = to_text(frame)
            display = None if mode == "Text" else self.hex_viewer.format(frame, mode)
            self.terminal.add("RX", text, frame, now, display)
            if frame:
                self.log_writer.write_entry("RX", text, frame, now)
        self._check_logging()

    def on_data(self, data):
        self.rx_bytes += len(data)
        self._update_byte_labels()
        if self.settings.get("charts/enabled"):
            for line in self.chart_lines.feed(data):
                self.chart.append(parse_values(line))

    def on_bytes_sent(self, count):
        self.tx_bytes += count
        self._update_byte_labels()

    def _update_byte_labels(self):
        self.ui.lblTX.setText(f"TX {self.tx_bytes:,} B")
        self.ui.lblRX.setText(f"RX {self.rx_bytes:,} B")

    def send_command(self):
        ui = self.ui
        text = ui.commandEdit.text()
        ending = (b"\r" if ui.checkBoxCR.isChecked() else b"") + (b"\n" if ui.checkBoxLF.isChecked() else b"")
        if not text and not ending:
            return
        if self.state != CONNECTED:
            self.report("Not sent: connect to a port first.")
            return
        as_hex = ui.sendFormatCombo.currentText() == "HEX"
        try:
            data = (parse_hex(text) if as_hex and text else text.encode("utf-8")) + ending
        except ValueError:
            self.report("Not sent: enter hex bytes such as 01 03 FF.", "ERROR")
            return
        self._transmit(data, as_hex)
        if self._macro_recording:
            self._macro.append((data, as_hex))
        if text and (not self._history or self._history[-1] != text):
            self._history = (self._history + [text])[-HISTORY_LIMIT:]
        self._history_index = len(self._history)
        ui.commandEdit.clear()

    def _transmit(self, data, as_hex):
        self.request_send.emit(data)
        text = to_hex(data) if as_hex else to_text(data.rstrip(b"\r\n"))
        self.terminal.add("TX", text, data)
        self.log_writer.write_entry("TX", text, data)

    def _update_placeholder(self, mode):
        self.ui.commandEdit.setPlaceholderText(
            "Enter hex bytes, for example 01 03 00 00 00 02" if mode == "HEX" else "Enter command...")

    def eventFilter(self, obj, event):
        """Up and Down browse the command history."""
        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Up, Qt.Key_Down) and self._history:
            step = -1 if event.key() == Qt.Key_Up else 1
            self._history_index = min(max(self._history_index + step, 0), len(self._history))
            at_end = self._history_index == len(self._history)
            self.ui.commandEdit.setText("" if at_end else self._history[self._history_index])
            return True
        return super().eventFilter(obj, event)

    def toggle_pause(self):
        """Freeze the display only. Data keeps arriving and is still logged and charted."""
        self.terminal.set_paused(not self.terminal.paused)
        self._update_state_icons()

    def show_find(self):
        self.ui.mainBar.setCurrentIndex(0)
        self.find_bar.open()

    # ------------------------------------------------------------ macros

    def toggle_macro_recording(self):
        self._macro_recording = not self._macro_recording
        if self._macro_recording:
            self._macro = []
            self.report("Macro recording started. Commands you send are recorded.")
        else:
            self.report(f"Macro recorded: {len(self._macro)} commands.")
        self.replayBtn.setEnabled(bool(self._macro) and not self._macro_recording)
        self._update_state_icons()

    def replay_macro(self):
        if self.state != CONNECTED:
            self.report("Cannot replay: connect to a port first.")
        elif not self._macro_timer.isActive():
            self._macro_queue = list(self._macro)
            self._macro_timer.start()

    def _send_next_macro(self):
        self._transmit(*self._macro_queue.pop(0))
        if not self._macro_queue:
            self._macro_timer.stop()

    # ------------------------------------------------------------ logging and export

    def toggle_logging(self):
        self.stop_logging() if self.log_writer.is_logging else self.start_logging()

    def start_logging(self):
        if self.log_writer.is_logging:
            return
        if self.log_writer.start_logging():
            self.report(f"Logging to {self.log_writer.path}")
        else:
            self.terminal.add("ERROR", f"Cannot start logging: {self.log_writer.last_error}")
        self._update_state_icons()

    def stop_logging(self):
        path = self.log_writer.stop_logging()
        if not path:
            return
        self.terminal.add("SYSTEM", f"Log saved: {path}")
        self._update_state_icons()
        if self.settings.get("csv/auto_export"):
            self._export(lambda: self.exporter.export_log(path))
        if self.settings.get("logging/open_folder_after"):
            open_folder(os.path.dirname(path))

    def _check_logging(self):
        """Tell the user if writing failed, for example because the disk is full."""
        if self.log_writer.last_error and not self.log_writer.is_logging:
            self.terminal.add("ERROR", f"Logging stopped: {self.log_writer.last_error}")
            self.log_writer.last_error = ""
            self._update_state_icons()

    def export_csv(self):
        """Export the open log on the Logs tab, otherwise the terminal data."""
        path = self.log_panel.model.current_file
        if self.ui.mainBar.currentWidget() is self.ui.Logs and path:
            self._export(lambda: self.exporter.export_log(path))
        else:
            self._export(lambda: self.exporter.export_rows(self.terminal.rows(), "terminal_data"))

    def export_chart_data(self):
        self._export(lambda: self.exporter.export_chart(self.chart.channels()))

    def _export(self, action):
        try:
            path = action()
        except Exception as exc:        # csv, json, xml and file errors all end here
            log.exception("Export failed")
            self.report(f"Export failed: {exc}", "ERROR")
            return
        if not path:
            self.report("Nothing to export.")
            return
        self.report(f"Exported to {path}")
        if self.settings.get("csv/open_folder"):
            open_folder(os.path.dirname(path))

    # ------------------------------------------------------------ charts

    def set_chart_running(self, running):
        self.settings.set("charts/enabled", running)
        self._chart_timer.start() if running else self._chart_timer.stop()
        self._update_state_icons()

    def _refresh_chart(self):
        if self.ui.mainBar.currentWidget() is self.ui.Charts and not self.isMinimized():
            self.chart.refresh()

    def export_chart_image(self):
        if not self.chart.has_data:
            self.report("The chart is empty.")
            return
        extension = {"JPEG": "jpg", "SVG": "svg"}.get(self.settings.get("charts/export_format"), "png")
        folder = get_data_path(self.settings.get("csv/folder"))
        os.makedirs(folder, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(self, "Save Chart Image", os.path.join(folder, f"chart.{extension}"),
                                              "Images (*.png *.jpg *.svg)")
        if not path:
            return
        self.chart.refresh()
        try:
            self.chart.export_image(path, self.settings.get("charts/export_dpi"))
        except Exception as exc:
            log.exception("Chart image export failed")
            self.report(f"Could not save the image: {exc}", "ERROR")
        else:
            self.report(f"Chart saved to {path}")

    def _tab_changed(self, _index):
        if self.ui.mainBar.currentWidget() is self.ui.Logs:
            self.log_writer.flush()
            self.log_panel.refresh()
        elif self.ui.mainBar.currentWidget() is self.ui.Charts:
            self.chart.refresh()

    # ------------------------------------------------------------ window

    def _update_status_bar(self):
        ui = self.ui
        ui.lblCPUStatusBar.setText(f"CPU {psutil.cpu_percent():.0f}%")
        ui.lblMemoryStatusBar.setText(f"Memory {psutil.virtual_memory().percent:.0f}%")
        seconds = int((datetime.datetime.now() - self._started).total_seconds())
        ui.lblUptimeStatusBar.setText(f"Uptime {seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}")
        ui.lblTimeStatusBar.setText(f"{datetime.datetime.now():%H:%M:%S}")
        self.log_writer.flush()

    def _fit_to_screen(self):
        area = self.screen().availableGeometry()
        width = max(1280, self._top_width, self._tools_width)     # wide enough for single rows
        self.resize(min(width, area.width() - 40), min(800, area.height() - 40))
        self.move(area.center() - self.rect().center())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._top_width is not None:
            self._update_wrapping()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            self.titleBar.update_maximize_icon()

    def closeEvent(self, event):
        self._reconnect_timer.stop()
        self._macro_timer.stop()
        self.log_writer.stop_logging()
        if self.serial_thread.isRunning():
            QMetaObject.invokeMethod(self.worker, "shutdown", Qt.BlockingQueuedConnection)
            self.serial_thread.quit()
            self.serial_thread.wait(3000)
        self.settings.sync()
        super().closeEvent(event)
