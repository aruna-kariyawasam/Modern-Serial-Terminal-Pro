"""Log file writer with TXT/CSV/JSON/XML output, rotation, compression and clean-up."""

import csv
import datetime
import gzip
import io
import json
import logging
import os
import shutil
import time
from xml.sax.saxutils import escape, quoteattr

from utils.resources import get_data_path

EXTENSIONS = {"TXT": ".txt", "CSV": ".csv", "JSON": ".json", "XML": ".xml"}
FLUSH_INTERVAL = 1.0
_TYPE_SETTINGS = {
    "RX": "logging/include_rx",
    "TX": "logging/include_tx",
    "SYSTEM": "logging/include_system",
    "ERROR": "logging/include_errors",
    "CONNECTION": "logging/include_connection",
}
log = logging.getLogger(__name__)


class LogWriter:

    def __init__(self, settings):
        self.settings = settings
        self._file = None
        self.path = None
        self.last_error = ""

    @property
    def is_logging(self):
        return self._file is not None

    def start_logging(self):
        """Open a new log file. Returns True on success."""
        if self._file:
            return True
        self._folder = get_data_path(self.settings.get("logging/folder") or "logs")
        self._name = self.settings.get("logging/filename") or "serial_log"
        # Fixed for the whole session, so header, entries and footer always match.
        self._format = self.settings.get("logging/format")
        if self._format not in EXTENSIONS:
            self._format = "TXT"
        self._with_time = self.settings.get("logging/include_timestamp")
        self._with_hex = self.settings.get("logging/include_hex")
        return self._open()

    def stop_logging(self):
        """Close the file and return its path (None if logging was not active)."""
        if not self._file:
            return None
        path = self.path
        self._close()
        return path

    def config_changed(self):
        """True when the saved settings no longer match the open file."""
        get = self.settings.get
        return self.is_logging and (
            get_data_path(get("logging/folder") or "logs") != self._folder
            or (get("logging/filename") or "serial_log") != self._name
            or get("logging/format") != self._format
            or get("logging/include_hex") != self._with_hex
            or get("logging/include_timestamp") != self._with_time)

    def write_entry(self, entry_type, text, raw=None, when=None):
        if not self._file:
            return
        setting = _TYPE_SETTINGS.get(entry_type)
        if setting and not self.settings.get(setting):
            return
        when = when or datetime.datetime.now()
        try:
            if self._rotation_due(when):
                self._rotate()
                if not self._file:
                    return
            self._file.write(self._render(entry_type, text, raw, when))
            if time.monotonic() - self._flushed >= FLUSH_INTERVAL:
                self.flush()
        except OSError as exc:
            self._fail(exc)

    def flush(self):
        if self._file:
            try:
                self._file.flush()
                self._flushed = time.monotonic()
            except OSError as exc:
                self._fail(exc)

    # ---- file handling

    def _open(self):
        try:
            os.makedirs(self._folder, exist_ok=True)
            now = datetime.datetime.now()
            base = os.path.join(self._folder, f"{self._name}_{now:%Y%m%d_%H%M%S}")
            path, number = base + EXTENSIONS[self._format], 1
            while os.path.exists(path):
                path = f"{base}_{number}{EXTENSIONS[self._format]}"
                number += 1
            self._file = open(path, "w", encoding="utf-8", newline="")
        except OSError as exc:
            self._fail(exc)
            return False
        self.path = path
        self._opened = now
        self._first_entry = True
        self._flushed = time.monotonic()
        if self._format == "CSV":
            header = ["Timestamp", "Type", "Data"] + (["HEX"] if self._with_hex else [])
            self._file.write(",".join(header) + "\r\n")
        elif self._format == "JSON":
            self._file.write("[")
        elif self._format == "XML":
            self._file.write('<?xml version="1.0" encoding="UTF-8"?>\n<log>\n')
        return True

    def _close(self):
        handle, self._file = self._file, None
        self.path = None
        try:
            if self._format == "JSON":
                handle.write("\n]\n")
            elif self._format == "XML":
                handle.write("</log>\n")
            handle.close()
        except OSError as exc:
            self._fail(exc)

    def _fail(self, exc):
        self.last_error = str(exc)
        log.error("Log file error: %s", exc)
        handle, self._file = self._file, None
        if handle:
            try:
                handle.close()
            except OSError:
                pass

    def _render(self, entry_type, text, raw, when):
        stamp = f"{when:%Y-%m-%d %H:%M:%S}.{when.microsecond // 1000:03d}" if self._with_time else ""
        hex_text = ""
        if self._with_hex:
            hex_text = (raw if raw is not None else text.encode("utf-8")).hex(" ")

        if self._format == "CSV":
            buffer = io.StringIO()
            row = [stamp, entry_type, text] + ([hex_text] if self._with_hex else [])
            csv.writer(buffer, quoting=csv.QUOTE_ALL).writerow(row)
            return buffer.getvalue()
        if self._format == "JSON":
            entry = {"timestamp": stamp} if self._with_time else {}
            entry.update(type=entry_type, data=text)
            if self._with_hex:
                entry["hex"] = hex_text
            prefix, self._first_entry = ("\n  " if self._first_entry else ",\n  "), False
            return prefix + json.dumps(entry, ensure_ascii=False)
        if self._format == "XML":
            attrs = f" type={quoteattr(entry_type)}"
            if self._with_time:
                attrs += f" timestamp={quoteattr(stamp)}"
            if self._with_hex:
                attrs += f" hex={quoteattr(hex_text)}"
            return f"  <entry{attrs}>{escape(text)}</entry>\n"
        line = f"[{stamp}] " if self._with_time else ""
        line += f"{entry_type} : {text}\n"
        return line + (f"  HEX: {hex_text}\n" if self._with_hex else "")

    # ---- rotation

    def _rotation_due(self, now):
        policy = self.settings.get("logging/rotation_policy")
        if policy == "By File Size":
            return self._file.tell() >= self.settings.get("logging/max_file_size_mb") * 1024 * 1024
        if policy == "Daily":
            return now.date() != self._opened.date()
        if policy == "Weekly":
            return now.isocalendar()[:2] != self._opened.isocalendar()[:2]
        if policy == "Monthly":
            return (now.year, now.month) != (self._opened.year, self._opened.month)
        return False

    def _rotate(self):
        finished = self.path
        self._close()
        if self.settings.get("logging/compress_old_logs"):
            with open(finished, "rb") as source, gzip.open(finished + ".gz", "wb") as target:
                shutil.copyfileobj(source, target)
            os.remove(finished)
        if self._open() and self.settings.get("logging/delete_old_logs"):
            self._delete_oldest()

    def _delete_oldest(self):
        """Keep only the newest files that this logger created."""
        endings = tuple(EXTENSIONS.values()) + (".gz",)
        paths = [os.path.join(self._folder, name) for name in os.listdir(self._folder)
                 if name.startswith(self._name + "_") and name.endswith(endings)]
        paths = sorted((p for p in paths if p != self.path), key=os.path.getmtime)
        keep = self.settings.get("logging/max_files") - 1
        for path in paths[:max(0, len(paths) - keep)]:
            os.remove(path)
