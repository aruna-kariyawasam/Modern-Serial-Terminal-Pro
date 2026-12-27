"""Entry point of Modern Serial Terminal Pro."""

import logging
import os
import sys
import traceback
from logging.handlers import RotatingFileHandler

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QMessageBox

from utils.resources import get_data_path


def setup_logging():
    """Record internal errors in logs/app/app.log; a packaged build has no console."""
    handlers = [logging.StreamHandler()] if sys.stderr else []
    try:
        folder = get_data_path("logs/app")
        os.makedirs(folder, exist_ok=True)
        handlers.append(RotatingFileHandler(os.path.join(folder, "app.log"), maxBytes=500_000,
                                            backupCount=2, encoding="utf-8"))
    except OSError:
        pass
    logging.basicConfig(level=logging.WARNING, handlers=handlers or [logging.NullHandler()],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def handle_exception(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    details = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    logging.critical("Unhandled exception\n%s", details)
    if QApplication.instance() and not handle_exception.showing:
        handle_exception.showing = True     # a failing timer must not open endless dialogs
        box = QMessageBox(QMessageBox.Critical, "Unexpected Error",
                          "An unexpected error occurred. You can continue, but save your work.")
        box.setDetailedText(details)
        box.exec_()
        handle_exception.showing = False


handle_exception.showing = False


def main():
    setup_logging()
    sys.excepthook = handle_exception
    if sys.platform == "win32":
        import ctypes
        # Gives the taskbar our icon instead of Python's.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ModernSerialTerminalPro")

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    from windows.main_window import MainWindow
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
