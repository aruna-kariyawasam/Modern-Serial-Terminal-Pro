"""Paths for shipped resources and user data, in source and packaged builds."""

import logging
import os
import subprocess
import sys
from pathlib import Path

APP_FOLDER = "Modern Serial Terminal Pro"
_FROZEN = getattr(sys, "frozen", False)
_ROOT = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent.parent)


def get_resource_path(relative):
    """Absolute path of a file shipped with the application."""
    return str(_ROOT / relative)


def get_data_path(folder):
    """Absolute path of a user folder such as 'logs'.

    Relative names live next to the source, or under Documents for a packaged
    build, whose own folder may be read-only.
    """
    path = Path(folder).expanduser()
    if not path.is_absolute():
        base = Path.home() / "Documents" / APP_FOLDER if _FROZEN else _ROOT
        path = base / path
    return os.path.normpath(path)


def open_folder(path):
    """Show a folder in the system file manager."""
    try:
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
    except OSError as exc:
        logging.getLogger(__name__).warning("Cannot open %s: %s", path, exc)
