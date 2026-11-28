"""Application entrypoint for RFID Attendance System (GUI and Headless modes)."""

import ctypes
import logging
import os
import sys

import signal
from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from backend.app import AttendanceApp, run_app_standalone
from backend.core.config import (
    APP_NAME,
    APP_USER_MODEL_ID,
    ENABLE_SERIAL,
    LOG_FILE_PATH,
    get_app_icon_path,
)
from backend.ui.main_window import MainWindow

_DEVNULL_STREAMS = []


def ensure_stdio_streams() -> None:
    """Redirects None sys.stdout/sys.stderr to os.devnull for windowed GUI builds."""
    if sys.stdout is None:
        out_stream = open(os.devnull, "w", encoding="utf-8")
        _DEVNULL_STREAMS.append(out_stream)
        sys.stdout = out_stream
    if sys.stderr is None:
        err_stream = open(os.devnull, "w", encoding="utf-8")
        _DEVNULL_STREAMS.append(err_stream)
        sys.stderr = err_stream


def setup_logging():
    """Configures console logging with --debug mode support and routes bleak logs cleanly."""
    ensure_stdio_streams()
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
    # Keep root console handlers at log_level even when BLE transport/dispatcher capture DEBUG to bleak_logs.txt
    for root_handler in logging.getLogger().handlers:
        root_handler.setLevel(log_level)

    # Clear bleak_logs.txt on startup and write bleak + BLE transport/dispatcher debug logs there cleanly
    bleak_log_path = LOG_FILE_PATH
    log_dir = os.path.dirname(os.path.abspath(bleak_log_path))
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
    bleak_handler = logging.FileHandler(bleak_log_path, mode="w", encoding="utf-8")
    bleak_handler.setLevel(logging.DEBUG)
    bleak_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s [%(levelname)s] (%(threadName)s) %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )
    )

    for target_name, should_propagate in (
        ("bleak", False),
        ("backend.transports.ble_transport", True),
        ("backend.transports.dispatcher", True),
    ):
        target_logger = logging.getLogger(target_name)
        for existing_h in list(target_logger.handlers):
            if isinstance(existing_h, logging.FileHandler):
                target_logger.removeHandler(existing_h)
                try:
                    existing_h.close()
                except Exception:
                    pass
        target_logger.setLevel(logging.DEBUG)
        target_logger.addHandler(bleak_handler)
        target_logger.propagate = should_propagate

    if is_debug:
        logging.info("--- DEBUG MODE ACTIVATED (live terminal logging enabled) ---")


def set_windows_app_user_model_id(app_id: str = APP_USER_MODEL_ID) -> None:
    """Registers an explicit Windows AppUserModelID so the taskbar uses the app's own icon."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception as exc:
        logging.debug(f"[Startup] Could not set Windows AppUserModelID: {exc}")


def load_app_icon() -> QIcon:
    """Loads the application icon from assets/app.ico if present."""
    icon_path = get_app_icon_path()
    return QIcon(str(icon_path)) if icon_path else QIcon()


def run_gui():
    """Boots the PySide6 desktop GUI."""
    ensure_stdio_streams()
    # Must run before QApplication so Windows associates the taskbar entry with our AppUserModelID.
    set_windows_app_user_model_id()

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName(APP_NAME)
    app_icon = load_app_icon()
    if not app_icon.isNull():
        qt_app.setWindowIcon(app_icon)

    is_serial_cli = "--serial" in sys.argv
    is_no_serial_cli = "--no-serial" in sys.argv
    if is_no_serial_cli:
        enable_serial = False
    elif is_serial_cli:
        enable_serial = True
    else:
        enable_serial = ENABLE_SERIAL

    if enable_serial:
        logging.info("[Hardware] USB/Serial port scanner is ENABLED.")
    else:
        logging.info("[Hardware] USB/Serial connections are IGNORED (BLE-only mode). Pass --serial to enable.")

    backend_app = AttendanceApp(enable_serial=enable_serial)
    backend_app.start()

    window = MainWindow(backend_app)
    window.show()

    # Allow Ctrl+C in terminal to terminate the Qt GUI event loop cleanly
    signal.signal(signal.SIGINT, lambda *args: qt_app.quit())

    # Heartbeat timer yielding control to Python runtime every 200ms to process signals
    sigint_timer = QTimer()
    sigint_timer.timeout.connect(lambda: None)
    sigint_timer.start(200)

    exit_code = qt_app.exec()
    backend_app.stop()
    # Clean process exit allowing native threads to unwind properly
    sys.exit(exit_code)


if __name__ == "__main__":
    ensure_stdio_streams()
    setup_logging()
    if "--headless" in sys.argv:
        run_app_standalone()
    else:
        run_gui()
