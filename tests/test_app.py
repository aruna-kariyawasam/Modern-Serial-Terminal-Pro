"""The whole window against a virtual serial port (Linux/macOS), plus the dialog."""

import csv
import os
import select
import sys
from pathlib import Path

import pytest
from PyQt5.QtCore import QCoreApplication, QEvent, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QComboBox, QStyle, QStyleOptionComboBox

from settings.default_settings import DEFAULT_SETTINGS
from windows.main_window import CONNECTED, DISCONNECTED, MainWindow
from windows.settings_dialog import BINDINGS, COLOR_BUTTONS, SettingsDialog

needs_pty = pytest.mark.skipif(sys.platform == "win32", reason="needs a virtual serial port")


def wait(condition, timeout=4000):
    for _ in range(timeout // 20):
        if condition():
            return True
        QTest.qWait(20)
    return condition()


@pytest.fixture(autouse=True)
def no_hidden_errors(monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args))
    yield
    assert not errors, errors


def dispose(window):
    """Delete a window the way Qt expects, not whenever Python collects it."""
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture
def window(settings):
    result = MainWindow(settings)
    result.show()
    QTest.qWait(50)
    yield result
    dispose(result)


class Device:
    def __init__(self):
        import pty
        import tty
        self.fd, slave = pty.openpty()
        tty.setraw(self.fd)
        tty.setraw(slave)
        self.name = os.ttyname(slave)
        self.slave = slave

    def write(self, data):
        os.write(self.fd, data)

    def read(self):
        QTest.qWait(150)
        return os.read(self.fd, 65536) if select.select([self.fd], [], [], 0)[0] else b""


@pytest.fixture
def device(window):
    port = Device()
    window.ui.portCombo.addItem(port.name)
    window.ui.portCombo.setCurrentText(port.name)
    window.connect_port()
    assert wait(lambda: window.state == CONNECTED)
    window.terminal.clear()
    return port


def output(window):
    QTest.qWait(150)
    window.terminal.flush()
    return window.ui.terminalOutput.toPlainText().splitlines()


@needs_pty
def test_hex_is_sent_unchanged(window, device):
    window.ui.sendFormatCombo.setCurrentText("HEX")
    everything = bytes(range(256))
    window.ui.commandEdit.setText(everything.hex(" "))
    window.send_command()
    assert device.read() == everything


@needs_pty
def test_modbus_reply_in_hex_view(window, device):
    window.settings.set("hex/view_mode", "HEX")
    window.apply_settings()
    QTest.qWait(100)        # the worker thread takes over the new view mode
    device.write(b"\x01\x03\x04\x0a\x0d\xff\xfe\x4e")
    assert output(window) == ["[RX] 01 03 04 0A 0D FF FE 4E"]


@needs_pty
def test_text_is_shown_once_and_in_order(window, device):
    window.settings.set("hex/view_mode", "HEX + ASCII")
    window.apply_settings()
    for i in range(5):
        device.write(b"T=%d" % i)
        QTest.qWait(120)
    lines = output(window)
    assert len(lines) == 5 and lines[3].endswith("|T=3|")


@needs_pty
def test_rx_and_tx_keep_their_order(window, device):
    device.write(b"first\n")
    assert wait(lambda: window.rx_bytes == 6)
    QTest.qWait(20)
    window.ui.commandEdit.setText("second")
    window.ui.checkBoxCR.setChecked(True)
    window.send_command()
    assert output(window) == ["[RX] first", "[TX] second"]
    assert device.read() == b"second\r"


@needs_pty
def test_high_volume_without_loss(window, device):
    window.start_logging()
    path = window.log_writer.path
    lines = [b"line %06d" % i for i in range(20000)]
    data, sent = b"\n".join(lines) + b"\n", 0
    os.set_blocking(device.fd, False)
    while sent < len(data):
        try:
            sent += os.write(device.fd, data[sent:sent + 4096])
        except BlockingIOError:
            pass
        QTest.qWait(1)
    assert wait(lambda: window.rx_bytes == len(data), 15000)
    assert output(window)[-1] == "[RX] line 019999"
    assert window.ui.terminalOutput.blockCount() <= DEFAULT_SETTINGS["terminal/max_lines"]
    window.stop_logging()
    received = [line.rstrip("\n").split("RX : ")[1] for line in open(path, encoding="utf-8") if " RX : " in line]
    assert received == [line.decode() for line in lines]


@needs_pty
def test_pause_freezes_the_view_but_keeps_data(window, device):
    window.toggle_pause()
    device.write(b"hidden\n")
    assert wait(lambda: window.rx_bytes == 7)
    assert output(window) == []
    window.toggle_pause()
    assert output(window) == ["[RX] hidden"]


@needs_pty
def test_reconnects_only_after_a_lost_connection(window, device, monkeypatch):
    monkeypatch.setattr("windows.main_window.RECONNECT_DELAY", 100)
    window._reconnect_timer.setInterval(100)
    window.settings.set("serial/auto_reconnect", True)
    window.disconnect_port()
    assert wait(lambda: window.state == DISCONNECTED)
    QTest.qWait(400)
    assert window.state == DISCONNECTED

    window.connect_port()
    assert wait(lambda: window.state == CONNECTED)
    window.worker.connection_lost.emit("unplugged")
    assert window.state == DISCONNECTED
    assert wait(lambda: window.state == CONNECTED)


@needs_pty
def test_macro_chart_and_auto_export(window, device, tmp_path):
    window.settings.set("csv/auto_export", True)
    window.chartRunBtn.setChecked(True)
    window.start_logging()
    window.toggle_macro_recording()
    window.ui.commandEdit.setText("PING")
    window.send_command()
    window.toggle_macro_recording()
    assert device.read() == b"PING"
    window.replay_macro()
    assert device.read() == b"PING"
    device.write(b"T=1,H=2\nT=3,H=4\n")
    assert wait(lambda: window.chart.has_data)
    assert set(window.chart.channels()) == {"T", "H"}
    window.toggle_theme()
    window.ui.mainBar.setCurrentIndex(1)
    assert len(window.chart.widget.getPlotItem().listDataItems()) == 2
    window.stop_logging()
    exported = list((tmp_path / "exports").iterdir())
    assert len(exported) == 1
    types = [row[1] for row in csv.reader(open(exported[0], encoding="utf-8-sig", newline=""))]
    assert types.count("RX") == 2 and types.count("TX") == 2


def test_failed_connection_is_reported(window):
    window.ui.portCombo.addItem("NO_SUCH_PORT")
    window.ui.portCombo.setCurrentText("NO_SUCH_PORT")
    window.connect_port()
    assert wait(lambda: window.state == DISCONNECTED)
    assert "Connection failed" in "".join(output(window))
    assert window.ui.portCombo.isEnabled()


def test_enter_in_find_and_log_search_does_not_send(window, monkeypatch):
    sent = []
    monkeypatch.setattr(window, "_transmit", lambda *args: sent.append(args))
    window.state = CONNECTED
    window.terminal.add("RX", "needle one")
    window.terminal.add("RX", "needle two")
    window.terminal.flush()
    window.ui.commandEdit.setText("REBOOT")
    window.show_find()
    window.find_bar.edit.setText("needle")
    QTest.keyClick(window.find_bar.edit, Qt.Key_Return)
    QTest.keyClick(window.log_panel.search, Qt.Key_Return)
    assert sent == [] and window.find_bar.status.text() == "2 found"
    assert window.ui.terminalOutput.textCursor().selectedText() == "needle"
    QTest.keyClick(window.ui.commandEdit, Qt.Key_Return)
    assert len(sent) == 1
    QTest.keyClick(window.ui.commandEdit, Qt.Key_Up)
    assert window.ui.commandEdit.text() == "REBOOT"
    window.state = DISCONNECTED


def test_logs_tab_lists_files(window):
    window.start_logging()
    window.stop_logging()
    window.ui.mainBar.setCurrentIndex(2)
    assert window.log_panel.files.count() == 1
    window.log_panel.files.setCurrentRow(0)
    assert "Logging to" in window.ui.logViewer.toPlainText()
    window.export_csv()
    assert "Exported to" in window.terminal.entries[-1].text


def test_every_setting_has_a_control():
    assert set(DEFAULT_SETTINGS) - set(BINDINGS) - set(COLOR_BUTTONS) == {"serial/last_port"}
    assert set(BINDINGS) | set(COLOR_BUTTONS) <= set(DEFAULT_SETTINGS)


def test_ok_without_edits_changes_nothing(window, settings):
    settings.set("serial/default_port", "COM77")
    settings.set("serial/default_rts", False)
    before = {key: settings.get(key) for key in DEFAULT_SETTINGS}
    SettingsDialog(settings, window).accept()
    assert {key: settings.get(key) for key in DEFAULT_SETTINGS} == before


def test_dialog_can_show_and_save_every_default(window, settings):
    dialog = SettingsDialog(settings, window)
    fonts = {"appearance/font_family", "terminal/font_family"}      # depend on the computer
    folders = {"logging/folder", "csv/folder"}
    values = dialog.values()
    for key, value in DEFAULT_SETTINGS.items():
        if key not in fonts | folders | {"serial/last_port"}:
            assert values[key] == value, key


def test_restore_defaults_only_applies_on_ok(window, settings):
    settings.set("terminal/max_lines", 1234)
    dialog = SettingsDialog(settings, window)
    dialog.restore_defaults()
    assert settings.get("terminal/max_lines") == 1234
    dialog.accept()
    assert settings.get("terminal/max_lines") == 5000


@pytest.mark.parametrize("size", [(900, 600), (1280, 800), (1900, 980)])
@pytest.mark.parametrize("theme", ["Dark", "Light"])
def test_every_button_shows_its_icon_and_label(window, settings, size, theme):
    if window.screen().availableGeometry().width() < 1000:
        pytest.skip("screen too small")
    settings.set("appearance/theme", theme)
    window.apply_settings()
    window.show_find()
    window.detailBar.show()
    window.resize(max(size[0], window.minimumWidth()), size[1])
    window.apply_settings()         # a theme change must keep the measured widths
    for tab in range(3):
        window.ui.mainBar.setCurrentIndex(tab)
        QTest.qWait(30)
        for button in window.findChildren(type(window.ui.sendBtn)):
            if button.isVisible():
                if not button.objectName().startswith("titleBar"):
                    assert button.text() and not button.icon().isNull(), button.objectName()
                assert button.width() >= button.minimumSizeHint().width(), button.objectName()
                right = button.mapTo(window, button.rect().topRight()).x()
                assert right <= window.width(), button.objectName()
    for combo in window.findChildren(QComboBox):
        option = QStyleOptionComboBox()
        combo.initStyleOption(option)
        room = combo.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, combo)
        if combo.isVisible() and combo is not window.ui.portCombo:
            assert room.width() >= combo.fontMetrics().horizontalAdvance(combo.currentText()), combo.objectName()


def test_starts_without_a_console(settings, monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(sys, "stdout", None)
    window = MainWindow(settings)
    SettingsDialog(settings, window)
    dispose(window)


def test_no_missing_icons():
    import re
    root = Path(__file__).resolve().parents[1]
    icons = {path.stem for path in (root / "resources/icons").glob("*.svg")}
    source = "".join(p.read_text(encoding="utf-8") for p in (root / "windows").glob("*.py"))
    used = set(re.findall(r'icon\("(\w+)"', source))
    assert used <= icons


def test_only_known_english_fonts_are_offered_and_used(window, settings):
    from PyQt5.QtGui import QFontDatabase
    from styles.theme import TERMINAL_FONTS, UI_FONTS, available_fonts
    bad = next(f for f in QFontDatabase().families() if f not in available_fonts(UI_FONTS))
    settings.set("terminal/font_family", bad)
    settings.set("appearance/font_family", bad)
    window.apply_settings()
    assert window.ui.terminalOutput.font().family() in TERMINAL_FONTS
    assert window.ui.sendBtn.font().family() in UI_FONTS
    dialog = SettingsDialog(settings, window)
    for combo, names in ((dialog.ui.fontCombo, UI_FONTS), (dialog.ui.terminalFontCombo, TERMINAL_FONTS)):
        offered = [combo.itemText(i) for i in range(combo.count())]
        assert offered == available_fonts(names) and bad not in offered
        assert combo.currentText() in offered


def test_mouse_wheel_does_not_change_settings(window, settings):
    from PyQt5.QtCore import QPoint, QPointF
    from PyQt5.QtGui import QWheelEvent
    from PyQt5.QtWidgets import QApplication
    dialog = SettingsDialog(settings, window)
    dialog.show()
    before = dialog.values()
    for widget in (dialog.ui.fontCombo, dialog.ui.terminalFontCombo, dialog.ui.accentCombo,
                   dialog.ui.terminalFontSizeSpin, window.ui.baudCombo):
        baud = window.ui.baudCombo.currentText()
        widget.setFocus()
        QApplication.sendEvent(widget, QWheelEvent(
            QPointF(5, 5), QPointF(widget.mapToGlobal(QPoint(5, 5))), QPoint(), QPoint(0, -120),
            Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
        assert window.ui.baudCombo.currentText() == baud
    assert dialog.values() == before
    dialog.reject()


def test_font_list_does_not_change_with_the_selected_font(window, settings):
    from styles.theme import UI_FONTS, available_fonts

    def picture(font):
        settings.set("appearance/font_family", font)
        window.apply_settings()
        dialog = SettingsDialog(settings, window)
        dialog.show()
        combo = dialog.ui.fontCombo
        combo.showPopup()
        view = combo.view()
        view.setCurrentIndex(combo.model().index(0, 0))
        QTest.qWait(100)
        row = view.visualRect(combo.model().index(1, 0))
        image = view.viewport().grab(row).toImage().copy(0, 0, 150, row.height())
        combo.hidePopup()
        dialog.reject()
        return image

    fonts = available_fonts(UI_FONTS)
    if len(fonts) < 3:
        pytest.skip("not enough fonts installed")
    assert picture(fonts[0]) == picture(fonts[2])


def test_settings_window_has_the_shared_title_bar(window, settings):
    from PyQt5.QtCore import QEvent, QPoint, QPointF
    from PyQt5.QtGui import QMouseEvent
    dialog = SettingsDialog(settings, window)
    dialog.show()
    QTest.qWait(50)
    bar = dialog.titleBar
    assert type(bar) is type(window.titleBar)
    assert dialog.windowFlags() & Qt.FramelessWindowHint
    assert not bar.minBtn.isVisible() and bar.maxBtn.isVisible()

    def mouse(kind, where, buttons=Qt.LeftButton):
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        QCoreApplication.sendEvent(bar, QMouseEvent(kind, QPointF(bar.mapFromGlobal(where)), QPointF(where),
                                                    button, buttons, Qt.NoModifier))
    dialog.move(200, 100)
    QTest.qWait(50)
    start, begin = dialog.pos(), bar.mapToGlobal(QPoint(300, 15))
    mouse(QEvent.MouseButtonPress, begin)
    mouse(QEvent.MouseMove, begin + QPoint(60, 40))
    mouse(QEvent.MouseButtonRelease, begin + QPoint(60, 40), Qt.NoButton)
    assert dialog.pos() - start == QPoint(60, 40)

    settings.set("terminal/max_lines", 4000)
    dialog.ui.terminalMaximumLinesSpin.setValue(9000)
    QTest.mouseClick(bar.closeBtn, Qt.LeftButton)
    assert not dialog.isVisible() and settings.get("terminal/max_lines") == 4000


def test_support_buttons_open_a_new_issue(window, settings, monkeypatch):
    from windows import settings_dialog
    opened = []
    monkeypatch.setattr(settings_dialog.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    dialog = SettingsDialog(settings, window)
    dialog.ui.aboutSupportBtn.click()
    dialog.ui.aboutBugReportBtn.click()
    assert [url.partition("/issues/new?title=")[0] for url in opened] == [settings_dialog.PROJECT_URL] * 2
    assert "Support request" in opened[0] and "Bug" in opened[1]


def test_nothing_shows_personal_details():
    root = Path(__file__).resolve().parents[1]
    for path in [root / "LICENSE", root / "README.md", *root.glob("*/*.py"), *root.glob("ui/*.ui")]:
        text = path.read_text(encoding="utf-8").lower()
        assert "@" + "gmail" not in text and "wickrama" + "rathna" not in text and "aruna" + " kariyawasam" not in text, path
