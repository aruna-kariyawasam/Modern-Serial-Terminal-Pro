"""CSV export for terminal data, log files and chart samples."""

import csv
import datetime
import io
import os

from terminal.log_viewer import parse_log
from utils.resources import get_data_path

_DELIMITERS = {"Comma (,)": ",", "Semicolon (;)": ";", "Tab": "\t", "Pipe (|)": "|"}
_LINE_ENDINGS = {"Windows (CRLF)": "\r\n", "Linux (LF)": "\n", "Mac (CR)": "\r"}
_DATE_FORMATS = {"yyyy-MM-dd": "%Y-%m-%d", "dd-MM-yyyy": "%d-%m-%Y", "MM-dd-yyyy": "%m-%d-%Y"}
_TIME_FORMATS = {"HH:mm:ss": "%H:%M:%S", "hh:mm:ss AP": "%I:%M:%S %p"}

SAMPLE_ROWS = [
    {"Timestamp": "2026-01-15 10:30:00.123", "Type": "RX", "Data": "Sensor: 25.5, OK"},
    {"Timestamp": "2026-01-15 10:30:00.456", "Type": "TX", "Data": "GET /status"},
    {"Timestamp": "2026-01-15 10:30:01.012", "Type": "SYSTEM", "Data": "Connected"},
]


class DataExporter:

    def __init__(self, settings):
        self.settings = settings

    def export_rows(self, rows, name):
        """Write RX/TX/... rows. Returns the path, or None when nothing is left to export."""
        table = self._table(rows)
        return self._write(table, name) if len(table) > 1 else None

    def export_log(self, path):
        name = os.path.basename(path).split(".")[0]
        return self.export_rows(parse_log(path), name)

    def export_chart(self, channels):
        """channels: {label: (x, y)}. Samples are aligned on their shared line number."""
        if not channels:
            return None
        series = [dict(zip(x.tolist(), y.tolist())) for x, y in channels.values()]
        table = [["Sample", *channels]]
        for sample in sorted(set().union(*series)):
            table.append([int(sample), *(self._number(s.get(sample)) for s in series)])
        return self._write(table, "chart_data")

    def preview(self):
        buffer = io.StringIO()
        self._writer(buffer).writerows(self._table(SAMPLE_ROWS))
        return buffer.getvalue().replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")

    # ---- helpers

    def _table(self, rows):
        get = self.settings.get
        with_time, with_hex = get("csv/timestamp"), get("csv/hex_data")
        with_text = get("csv/ascii_data") or not with_hex
        skipped = {t for t, key in (("RX", "csv/rx_data"), ("TX", "csv/tx_data")) if not get(key)}

        table = [(["Timestamp"] if with_time else []) + ["Type"]
                 + (["Data"] if with_text else []) + (["HEX"] if with_hex else [])]
        for row in rows:
            if row["Type"] in skipped:
                continue
            line = [self._timestamp(row["Timestamp"])] if with_time else []
            line.append(row["Type"])
            if with_text:
                line.append(row["Data"])
            if with_hex:
                raw = row.get("Raw")
                line.append((raw if raw is not None else row["Data"].encode("utf-8")).hex(" "))
            table.append(line)
        return table

    def _writer(self, handle):
        get = self.settings.get
        quote = get("csv/quote_char")
        options = {"delimiter": _DELIMITERS.get(get("csv/delimiter"), ","),
                   "lineterminator": _LINE_ENDINGS.get(get("csv/line_ending"), "\r\n")}
        if quote == "None":
            options.update(quoting=csv.QUOTE_NONE, quotechar=None, escapechar="\\")
        else:
            options["quotechar"] = "'" if quote == "'" else '"'
            if get("csv/escape_char").startswith("Backslash"):
                options.update(doublequote=False, escapechar="\\")
        return csv.writer(handle, **options)

    def _write(self, table, name):
        path = self._path(name)
        encoding = self.settings.get("csv/encoding")
        if encoding == "UTF-8":
            encoding = "utf-8-sig"      # lets Excel detect UTF-8
        with open(path, "w", newline="", encoding=encoding, errors="backslashreplace") as handle:
            self._writer(handle).writerows(table)
        return path

    def _path(self, name):
        get = self.settings.get
        folder = get_data_path(get("csv/folder") or "exports")
        os.makedirs(folder, exist_ok=True)
        custom = get("csv/default_filename")
        if custom and custom != "serial_export":
            name = custom
        now = datetime.datetime.now()
        if get("csv/append_date"):
            name += f"_{now:%Y%m%d}"
        if get("csv/append_time"):
            name += f"_{now:%H%M%S}"
        extension = get("csv/extension")
        path, number = os.path.join(folder, name + extension), 1
        while os.path.exists(path) and not get("csv/overwrite"):
            path = os.path.join(folder, f"{name}_{number}{extension}")
            number += 1
        return path

    def _timestamp(self, text):
        try:
            when = datetime.datetime.fromisoformat(text)
        except ValueError:
            return text                 # never invent a time
        get = self.settings.get
        date = when.strftime(_DATE_FORMATS.get(get("csv/date_format"), "%Y-%m-%d"))
        style = get("csv/time_format")
        if style == "HH:mm:ss.zzz":
            return f"{date} {when:%H:%M:%S}.{when.microsecond // 1000:03d}"
        return f"{date} {when.strftime(_TIME_FORMATS.get(style, '%H:%M:%S'))}"

    def _number(self, value):
        if value is None:
            return ""
        text = f"{value:.{self.settings.get('csv/precision')}f}"
        return text.replace(".", ",") if self.settings.get("csv/decimal_separator") == "," else text
