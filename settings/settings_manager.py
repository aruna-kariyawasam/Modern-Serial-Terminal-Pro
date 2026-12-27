"""Persistent application settings (registry on Windows, ini file on Linux)."""

import json

from PyQt5.QtCore import QSettings

from settings.default_settings import DEFAULT_SETTINGS

_VERSION_KEY = "meta/version"
_VERSION = 2
# Version 1 overwrote these with wrong values every time the dialog was saved.
_DAMAGED = ("serial/default_dtr", "serial/default_rts")


class SettingsManager:

    ORG = "YourCompany"
    APP = "ModernSerialTerminalPro"

    def __init__(self, store=None):
        self._store = store or QSettings(self.ORG, self.APP)
        self._cache = {}
        self._migrate()

    def get(self, key):
        """Return the value with the type of its default. Unknown keys raise KeyError."""
        if key not in self._cache:
            self._cache[key] = self._convert(key, self._store.value(key))
        return self._cache[key]

    def set(self, key, value):
        self._cache[key] = self._convert(key, value)
        self._store.setValue(key, self._cache[key])

    def sync(self):
        self._store.sync()

    def restore_defaults(self):
        for key, value in DEFAULT_SETTINGS.items():
            self.set(key, value)
        self.sync()

    def export_to_file(self, path):
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({key: self.get(key) for key in DEFAULT_SETTINGS}, handle, indent=2)

    def import_from_file(self, path):
        """Load known keys from a JSON file. Raises OSError or ValueError on bad files."""
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("not a settings file")
        known = {key: value for key, value in data.items() if key in DEFAULT_SETTINGS}
        if not known:
            raise ValueError("no settings found in this file")
        for key, value in known.items():
            self.set(key, value)
        self.sync()

    @staticmethod
    def _convert(key, value):
        default = DEFAULT_SETTINGS[key]
        if value is None:
            return default
        if isinstance(default, bool):
            return str(value).strip().lower() in ("true", "1", "yes", "on")
        if isinstance(default, int):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default
        return str(value)

    def _migrate(self):
        if self._store.value(_VERSION_KEY) is not None:
            return
        for key in self._store.allKeys():
            if key in _DAMAGED or key not in DEFAULT_SETTINGS:
                self._store.remove(key)
        self._store.setValue(_VERSION_KEY, _VERSION)
