"""Loading, searching, filtering and parsing of saved log files (no UI code)."""

import csv
import datetime
import gzip
import json
import os
import re
import xml.etree.ElementTree as ElementTree

from utils.resources import get_data_path

LOG_ENDINGS = (".txt", ".csv", ".json", ".xml")
ENTRY_TYPES = ("RX", "TX", "SYSTEM", "ERROR", "CONNECTION")
_TXT_ENTRY = re.compile(r"^(?:\[([^\]]+)\] )?(RX|TX|SYSTEM|ERROR|CONNECTION|COMMAND) : (.*)$")


def _type_pattern(entry_type):
    return re.compile(rf'^(?:\[[^\]]+\] )?{entry_type} : |^"[^"]*","{entry_type}",'
                      rf'|"type": "{entry_type}"|<entry type="{entry_type}"')


def _open_text(path):
    opener = gzip.open if path.endswith(".gz") else open
    return opener(path, "rt", encoding="utf-8", errors="replace", newline="")


def format_size(size):
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def parse_log(path):
    """Read any supported log file into [{'Timestamp', 'Type', 'Data'}]."""
    name = path[:-3] if path.endswith(".gz") else path
    with _open_text(path) as handle:
        if name.endswith(".json"):
            return [{"Timestamp": e.get("timestamp", ""), "Type": e.get("type", ""),
                     "Data": e.get("data", "")} for e in json.load(handle)]
        if name.endswith(".xml"):
            return [{"Timestamp": e.get("timestamp", ""), "Type": e.get("type", ""),
                     "Data": e.text or ""} for e in ElementTree.parse(handle).getroot()]
        if name.endswith(".csv"):
            return [{"Timestamp": r[0], "Type": r[1], "Data": r[2]}
                    for r in csv.reader(handle) if len(r) >= 3 and r[1] != "Type"]
        rows = []
        for line in handle:
            match = _TXT_ENTRY.match(line.rstrip("\r\n"))
            if match:
                rows.append({"Timestamp": match[1] or "", "Type": match[2], "Data": match[3]})
        return rows


class LogViewer:

    def __init__(self, settings):
        self.settings = settings
        self.clear()

    def clear(self):
        self.current_file = None
        self._lines = []

    def list_log_files(self):
        """Newest first: [{'name', 'path', 'info'}]."""
        folder = get_data_path(self.settings.get("logging/folder") or "logs")
        files = []
        if os.path.isdir(folder):
            for entry in os.scandir(folder):
                name = entry.name[:-3] if entry.name.endswith(".gz") else entry.name
                if entry.is_file() and name.endswith(LOG_ENDINGS):
                    stat = entry.stat()
                    files.append((stat.st_mtime, entry.name, entry.path, stat.st_size))
        files.sort(reverse=True)
        return [{"name": name, "path": path,
                 "info": f"{format_size(size)}   "
                         f"{datetime.datetime.fromtimestamp(mtime):%Y-%m-%d %H:%M}"}
                for mtime, name, path, size in files]

    def load_file(self, path):
        with _open_text(path) as handle:
            self._lines = handle.read().splitlines()
        self.current_file = path

    def filtered(self, entry_type="ALL", query=""):
        """Lines matching both the type filter and the search text."""
        lines = self._lines
        if entry_type and entry_type != "ALL":
            pattern = _type_pattern(entry_type)
            lines = [line for line in lines if pattern.search(line.lstrip())]
        if query:
            query = query.lower()
            lines = [line for line in lines if query in line.lower()]
        return lines
