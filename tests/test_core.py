"""Framing, formatting, logging, export, charts and settings."""

import csv
import datetime
import gzip
import json
import xml.etree.ElementTree as ElementTree

import pytest
from PyQt5.QtCore import QSettings

from charts.chart_manager import ChartManager, LineAssembler, parse_values
from serial_core.data_exporter import DataExporter
from serial_core.serial_worker import Framer
from settings.default_settings import DEFAULT_SETTINGS
from settings.settings_manager import SettingsManager
from terminal.hex_viewer import HexViewer, parse_hex, to_text
from terminal.log_viewer import LogViewer, parse_log
from terminal.logger import LogWriter


# ---- framing

def test_lines_are_split_and_blank_lines_kept():
    framer = Framer()
    assert framer.feed(b"one\r\ntwo\n\nthr", 0) == [b"one", b"two", b""]
    assert framer.feed(b"ee\n", 0.01) == [b"three"]


def test_data_without_newline_is_delivered_after_a_gap():
    framer = Framer()
    assert framer.feed(b"login: ", 0) == []
    assert framer.poll(0.02) == []
    assert framer.poll(0.06) == [b"login: "]


def test_binary_mode_keeps_newline_bytes_inside_the_packet():
    framer = Framer()
    framer.line_mode = False
    assert framer.feed(b"\x01\x03\x0a\x0d\xff", 0) == []
    assert framer.poll(0.06) == [b"\x01\x03\x0a\x0d\xff"]


def test_frames_are_bounded_without_losing_bytes():
    framer = Framer()
    framer.max_frame = 100
    data = bytes(range(256)).replace(b"\n", b"") * 3
    assert b"".join(framer.feed(data, 0) + framer.flush()) == data


# ---- formatting

@pytest.mark.parametrize("text", ["01 03 FF 80", "0103ff80", "0x01,0x03, 0xFF 0x80", "1 3 FF 80"])
def test_parse_hex(text):
    assert parse_hex(text) == b"\x01\x03\xff\x80"


@pytest.mark.parametrize("text", ["", "123", "ABC", "GG", "01 0Z"])
def test_parse_hex_rejects_bad_input(text):
    with pytest.raises(ValueError):
        parse_hex(text)


def test_text_view_shows_every_byte():
    assert to_text("25 °C".encode()) == "25 °C"
    assert to_text(b"a\x00\xffb") == "a\\x00\\xffb"


def test_hex_modes(settings):
    viewer = HexViewer(settings)
    assert viewer.format(b"\x01\xff", "HEX") == "01 FF"
    assert viewer.format(b"T=1", "HEX + ASCII") == "00000000  54 3D 31  |T=1|"
    settings.set("hex/byte_grouping", "2 Bytes")
    settings.set("hex/leading_zeros", False)
    settings.set("hex/show_address", False)
    assert viewer.format(b"\x01\x02\x03\x04", "HEX + ASCII") == " 1  2   3  4  |....|"
    for mode in ("Text", "ASCII", "Hex + Text", "Binary", "Decimal", "Octal", "UTF-16", "UTF-8"):
        assert viewer.format(b"A\x00", mode)


# ---- logging

def write_log(settings, fmt):
    settings.set("logging/format", fmt)
    settings.set("logging/include_hex", True)
    writer = LogWriter(settings)
    assert writer.start_logging()
    writer.write_entry("RX", 'say "hi", <b>', b'say "hi", <b>')
    writer.write_entry("TX", "01 FF", b"\x01\xff")
    settings.set("logging/format", "XML" if fmt != "XML" else "TXT")   # must not affect the open file
    return writer.stop_logging()


@pytest.mark.parametrize("fmt", ["TXT", "CSV", "JSON", "XML"])
def test_logs_are_valid_and_can_be_read_back(settings, fmt):
    path = write_log(settings, fmt)
    text = open(path, encoding="utf-8").read()
    if fmt == "JSON":
        assert json.loads(text)[1]["hex"] == "01 ff"
    elif fmt == "XML":
        assert ElementTree.fromstring(text)[0].text == 'say "hi", <b>'
    elif fmt == "CSV":
        assert {len(row) for row in csv.reader(open(path, encoding="utf-8", newline=""))} == {4}
    else:
        assert "</log>" not in text
    rows = parse_log(path)
    assert [(r["Type"], r["Data"]) for r in rows] == [("RX", 'say "hi", <b>'), ("TX", "01 FF")]
    viewer = LogViewer(settings)
    assert [f["path"] for f in viewer.list_log_files()] == [path]
    viewer.load_file(path)
    assert len(viewer.filtered("RX")) == 1
    assert len(viewer.filtered("ALL", "SAY")) == 1


def test_rotation_compresses_and_removes_old_files(settings, tmp_path):
    for key, value in {"format": "JSON", "rotation_policy": "Daily", "compress_old_logs": True,
                       "delete_old_logs": True, "max_files": 2}.items():
        settings.set(f"logging/{key}", value)
    folder = tmp_path / "logs"
    folder.mkdir()
    (folder / "notes.txt").write_text("mine")
    writer = LogWriter(settings)
    writer.start_logging()
    for day in range(1, 5):
        writer.write_entry("RX", "x", when=datetime.datetime.now() + datetime.timedelta(days=day))
    writer.stop_logging()
    names = sorted(p.name for p in folder.iterdir())
    assert "notes.txt" in names and len(names) == 3
    packed = next(p for p in folder.iterdir() if p.suffix == ".gz")
    assert isinstance(json.load(gzip.open(packed)), list)


# ---- export

def test_csv_export(settings):
    settings.set("csv/delimiter", "Semicolon (;)")
    settings.set("csv/hex_data", True)
    settings.set("csv/tx_data", False)
    rows = [{"Timestamp": "2026-01-15 10:30:00.123", "Type": "RX", "Data": 'a;"b"', "Raw": b'a;"b"'},
            {"Timestamp": "", "Type": "TX", "Data": "x", "Raw": b"x"}]
    path = DataExporter(settings).export_rows(rows, "t")
    table = list(csv.reader(open(path, encoding="utf-8-sig", newline=""), delimiter=";"))
    assert table == [["Timestamp", "Type", "Data", "HEX"],
                     ["2026-01-15 10:30:00", "RX", 'a;"b"', "61 3b 22 62 22"]]
    assert DataExporter(settings).export_rows(rows[1:], "t") is None


@pytest.mark.parametrize("quote", ['"', "'", "None"])
@pytest.mark.parametrize("escape", ['Double Quote ("")', "Backslash (\\)"])
def test_csv_preview_supports_all_quote_settings(settings, quote, escape):
    settings.set("csv/quote_char", quote)
    settings.set("csv/escape_char", escape)
    assert len(DataExporter(settings).preview().splitlines()) == 4


# ---- charts

@pytest.mark.parametrize("line, expected", [
    ("21.5", {"Ch1": 21.5}), ("1, -2.5;3e2", {"Ch1": 1, "Ch2": -2.5, "Ch3": 300}),
    ("RX : TEMPERATURE = 20.4 C", {"TEMPERATURE": 20.4}), ("WL=440nm ABS=0.190", {"WL": 440, "ABS": 0.19}),
    ('{"t": 21, "ok": true, "s": "x"}', {"t": 21}), ("Scan Complete", {}), ("ERROR 404 at boot", {}), ("time=12:30:01 id=0x1F ver=1.2.3 mac=1A2B", {})])
def test_parse_values(line, expected):
    assert parse_values(line) == expected


def test_line_assembler_joins_chunks():
    lines = LineAssembler()
    assert lines.feed(b"a=1\nb=") == ["a=1"]
    assert lines.feed(b"2\n") == ["b=2"]


@pytest.mark.parametrize("kind", ["Line Chart", "Scatter Plot", "Bar Chart", "Step Plot"])
def test_chart_survives_setting_changes_and_exports(settings, tmp_path, kind):
    settings.set("charts/chart_type", kind)
    chart = ChartManager(settings)
    chart.widget.resize(500, 300)
    chart.apply_settings(True, "#FFFFFF")
    for i in range(20):
        chart.append({"a": i, "b": i * 2})
    chart.refresh()
    chart.apply_settings(False, "#000000")
    items = [i for i in chart.widget.getPlotItem().listDataItems()]
    assert [len(i.yData) for i in items] == [20, 20]
    for name in ("c.png", "c.jpg", "c.svg"):
        chart.export_image(str(tmp_path / name), 150)
        assert (tmp_path / name).stat().st_size > 1000
    path = DataExporter(settings).export_chart(chart.channels())
    assert open(path, encoding="utf-8-sig").readline().strip() == "Sample,a,b"


# ---- settings

def test_settings_types_and_unknown_keys(settings):
    settings.set("perf/ui_refresh", "45")
    assert settings.get("perf/ui_refresh") == 45
    with pytest.raises(KeyError):
        settings.get("does/not_exist")


def test_migration_repairs_damaged_values(app, tmp_path):
    store = QSettings(str(tmp_path / "old.ini"), QSettings.IniFormat)
    for key, value in {"serial/default_dtr": False, "perf/max_lines": 99, "appearance/theme": "Light"}.items():
        store.setValue(key, value)
    manager = SettingsManager(store)
    assert manager.get("serial/default_dtr") is True
    assert manager.get("appearance/theme") == "Light"
    assert "perf/max_lines" not in store.allKeys()
    manager.set("serial/default_dtr", False)
    assert SettingsManager(store).get("serial/default_dtr") is False


def test_import_rejects_other_files(settings, tmp_path):
    path = tmp_path / "x.json"
    path.write_text('{"a": 1}')
    with pytest.raises(ValueError):
        settings.import_from_file(str(path))
    settings.export_to_file(str(path))
    settings.import_from_file(str(path))
    assert set(json.loads(path.read_text())) == set(DEFAULT_SETTINGS)


def test_terminal_colours_follow_the_theme_unless_customised(settings):
    from styles.theme import terminal_color
    settings.set("appearance/theme", "Light")
    assert terminal_color(settings, "bg") == "#FFFFFF"
    settings.set("terminal/color_bg", "#1E1E2E")        # default of earlier versions
    assert terminal_color(settings, "bg") == "#FFFFFF"
    settings.set("terminal/color_bg", "#123456")
    assert terminal_color(settings, "bg") == "#123456"
    settings.set("appearance/theme", "Dark")
    assert terminal_color(settings, "rx") == DEFAULT_SETTINGS["terminal/color_rx"]
