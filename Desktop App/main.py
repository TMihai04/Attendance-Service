"""Application entrypoint for RFID Attendance System (GUI and Headless modes)."""

import logging
import os
import sys

from PySide6.QtWidgets import QApplication

from backend.app import AttendanceApp, run_app_standalone
from backend.ui.main_window import MainWindow


def setup_logging():
    """Configures console logging with --debug mode support."""
    is_debug = "--debug" in sys.argv
    log_level = logging.DEBUG if is_debug else logging.INFO
    log_format = "%(asctime)s [%(levelname)s] (%(threadName)s) %(name)s: %(message)s" if is_debug else "[%(levelname)s] %(message)s"

    logging.basicConfig(
        level=log_level,
        format=log_format,
        datefmt="%H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
    if is_debug:
        # Silence noisy 3rd-party library internal loggers (e.g. bleak advertisement scanner)
        logging.getLogger("bleak").setLevel(logging.INFO)
        logging.info("--- DEBUG MODE ACTIVATED (live terminal logging enabled) ---")


def run_gui():
    """Boots the PySide6 desktop GUI."""
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("RFID Attendance Manager")

    backend_app = AttendanceApp(enable_serial=True)
    backend_app.start()

    window = MainWindow(backend_app)
    window.show()

    exit_code = qt_app.exec()
    backend_app.stop()
    # Instant process exit ensuring immediate return to terminal prompt
    os._exit(exit_code)


if __name__ == "__main__":
    setup_logging()
    if "--headless" in sys.argv:
        run_app_standalone()
    else:
        run_gui()
