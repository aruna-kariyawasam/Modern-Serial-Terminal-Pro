import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication

from settings.settings_manager import SettingsManager


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def settings(app, tmp_path):
    """Isolated settings: tests never touch the real registry or folders."""
    manager = SettingsManager(QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat))
    manager.set("logging/folder", str(tmp_path / "logs"))
    manager.set("csv/folder", str(tmp_path / "exports"))
    return manager
