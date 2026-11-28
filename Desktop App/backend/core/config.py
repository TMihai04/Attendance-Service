"""Global configuration, frozen-path resolution, and settings persistence for RFID Attendance Backend."""

import json
import os
import socket
import sys
from pathlib import Path
from typing import Optional, Tuple

APP_NAME = "RFID Attendance Manager"
APP_USER_MODEL_ID = "ER.RFIDAttendanceManager.Desktop.1"
APP_ICON_REL_PATH = "assets/app.ico"


def get_runtime_paths(
    frozen: Optional[bool] = None,
    executable_path: Optional[str] = None,
    meipass_path: Optional[str] = None,
    local_app_data: Optional[str] = None,
) -> Tuple[Path, Path, Path]:
    """
    Returns (bundle_dir, exec_dir, data_dir) separating read-only bundle paths
    from writable user data directories.
    - When frozen (PyInstaller):
      * bundle_dir -> sys._MEIPASS (or executable dir)
      * exec_dir   -> sys.executable parent
      * data_dir   -> %LOCALAPPDATA%/RFID Attendance Manager
    - When running from source:
      * all paths point to the Desktop App project root.
    """
    is_frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if is_frozen:
        exec_file = Path(executable_path or sys.executable).resolve()
        exec_dir = exec_file.parent
        bundle_raw = meipass_path if meipass_path is not None else getattr(sys, "_MEIPASS", None)
        bundle_dir = Path(bundle_raw).resolve() if bundle_raw else exec_dir
        app_data_root = Path(
            local_app_data
            or os.environ.get("LOCALAPPDATA")
            or (Path.home() / "AppData" / "Local")
        )
        data_dir = app_data_root / APP_NAME
        return bundle_dir, exec_dir, data_dir

    project_root = Path(__file__).resolve().parent.parent.parent
    return project_root, project_root, project_root


IS_FROZEN = getattr(sys, "frozen", False)
BUNDLE_DIR, EXEC_DIR, DATA_DIR = get_runtime_paths()
BASE_DIR = BUNDLE_DIR

if IS_FROZEN:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def resolve_resource_path(relative_path: str) -> Path:
    """Resolves a read-only file next to the executable or inside PyInstaller _MEIPASS."""
    exec_candidate = EXEC_DIR / relative_path
    if exec_candidate.exists():
        return exec_candidate
    return BUNDLE_DIR / relative_path


def get_app_icon_path() -> Optional[Path]:
    """Returns the resolved path to assets/app.ico if present, else None."""
    icon_path = resolve_resource_path(APP_ICON_REL_PATH)
    return icon_path if icon_path.is_file() else None


DEFAULT_DB_PATH = str(DATA_DIR / "attendance.db")
LOG_FILE_PATH = str(DATA_DIR / "bleak_logs.txt")
SETTINGS_FILE_PATH = DATA_DIR / "settings.json"

# Bluetooth / Serial Port Configuration
# Serial / USB COM port scanning is disabled by default (hard-coded to False).
# Pass --serial CLI flag at launch if wired COM ports should be enabled for that run.
ENABLE_SERIAL = False
ESP32_COM_PORT = "COM4"
PHONE_COM_PORT = "COM5"
BAUD_RATE = 115200
SERIAL_TIMEOUT = 1.0
AUTO_RECONNECT_INTERVAL = 3.0

# Bluetooth Low Energy (BLE) Configuration
DEFAULT_BLE_DEV_SERVICE_UUID = "0000ffe0-0000-1000-8000-00805f9b34fb"
DEFAULT_BLE_DEV_CHAR_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"

# Peripherals read from THIS RX and write to THIS TX
COMMS_UUID = "0e262960-ebfc-4437-9142-ae016b51a917"
COMMS_CHAR_RX_UUID = "0e262961-ebfc-4437-9142-ae016b51a917"
COMMS_CHAR_TX_UUID = "0e262962-ebfc-4437-9142-ae016b51a917"

# Phone BLE Advertisement Marker (Identifies mobile app in BLE scan responses)
PHONE_BLE_MANUFACTURER_ID = 0x6969
PHONE_BLE_MARKER_BYTES = b"source:PHONE"

# Business Logic Defaults
DEFAULT_GRACE_PERIOD_MINUTES = 15
DEFAULT_CLASS_DURATION_HOURS = 2.0

# Security and Device Authentication
DEVICE_AUTH_TOKEN = "er_secure_token_2026"

# Laptop Identity and Classroom Defaults
DEFAULT_LAPTOP_NAME = (socket.gethostname() or "Teacher-Laptop").strip()
LAPTOP_NAME = DEFAULT_LAPTOP_NAME
DEFAULT_ROOM = "PR301"


def load_laptop_settings(settings_path: Optional[Path] = None) -> Tuple[str, str]:
    """Loads persisted (laptop_name, room) from settings.json with fallback defaults."""
    target = Path(settings_path) if settings_path else SETTINGS_FILE_PATH
    laptop_name = DEFAULT_LAPTOP_NAME
    room = DEFAULT_ROOM
    if target.is_file():
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                saved_name = str(data.get("laptop_name", "")).strip()
                saved_room = str(data.get("room", "")).strip()
                if saved_name:
                    laptop_name = saved_name
                if saved_room:
                    room = saved_room
        except Exception:
            pass
    return laptop_name, room


def save_laptop_settings(
    laptop_name: str,
    room: str,
    settings_path: Optional[Path] = None,
) -> Tuple[str, str]:
    """Validates and persists (laptop_name, room) to settings.json."""
    clean_name = str(laptop_name or "").strip()
    clean_room = str(room or "").strip()
    if not clean_name:
        raise ValueError("Laptop name cannot be empty.")
    if not clean_room:
        raise ValueError("Room name cannot be empty.")

    target = Path(settings_path) if settings_path else SETTINGS_FILE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"laptop_name": clean_name, "room": clean_room}, indent=2),
        encoding="utf-8",
    )
    return clean_name, clean_room
