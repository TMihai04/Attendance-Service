"""Global configuration and settings for RFID Attendance Backend."""

import os
from pathlib import Path

# Base project paths
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load local .env configuration if present
ENV_FILE = BASE_DIR / ".env"
if ENV_FILE.is_file():
    try:
        with open(ENV_FILE, "r", encoding="utf-8") as _f:
            for _line in _f:
                _line = _line.strip()
                if not _line or _line.startswith("#") or "=" not in _line:
                    continue
                _k, _v = _line.split("=", 1)
                _k, _v = _k.strip(), _v.strip().strip("'\"")
                if _k and _k not in os.environ:
                    os.environ[_k] = _v
    except Exception:
        pass

DEFAULT_DB_PATH = os.getenv("RFID_DB_PATH", str(BASE_DIR / "attendance.db"))

# Bluetooth / Serial Port Configuration
# Serial / USB COM port scanning is disabled by default to ignore USB connections and focus on BLE.
# Can be enabled via ENABLE_SERIAL=true in .env or passing --serial CLI argument.
ENABLE_SERIAL = os.getenv("ENABLE_SERIAL", "false").lower() in ("true", "1", "yes")
ESP32_COM_PORT = os.getenv("ESP32_COM_PORT", "COM4")
PHONE_COM_PORT = os.getenv("PHONE_COM_PORT", "COM5")
BAUD_RATE = int(os.getenv("BAUD_RATE", "115200"))
SERIAL_TIMEOUT = float(os.getenv("SERIAL_TIMEOUT", "1.0"))
AUTO_RECONNECT_INTERVAL = float(os.getenv("AUTO_RECONNECT_INTERVAL", "3.0"))

# Bluetooth Low Energy (BLE) Configuration
DEFAULT_BLE_DEV_SERVICE_UUID = "0000ffe0-0000-1000-8000-00805f9b34fb"
DEFAULT_BLE_DEV_CHAR_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"
# COMMS_UUID = os.getenv("COMMS_UUID", DEFAULT_BLE_DEV_SERVICE_UUID)
# COMMS_CHAR_RX_UUID = os.getenv("COMMS_CHAR_RX_UUID", DEFAULT_BLE_DEV_CHAR_UUID)
# COMMS_CHAR_TX_UUID = os.getenv("COMMS_CHAR_TX_UUID", DEFAULT_BLE_DEV_CHAR_UUID)

# Peripherals read from THIS RX and write to THIS TX
COMMS_UUID = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
COMMS_CHAR_RX_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
COMMS_CHAR_TX_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"

# Phone BLE Advertisement Marker (Identifies mobile app in BLE scan responses)
PHONE_BLE_MANUFACTURER_ID = int(os.getenv("PHONE_BLE_MANUFACTURER_ID", "0x6969"), 16)
PHONE_BLE_MARKER_BYTES = os.getenv("PHONE_BLE_MARKER_BYTES", "source:PHONE").encode("utf-8")

# Business Logic Defaults
DEFAULT_GRACE_PERIOD_MINUTES = int(os.getenv("DEFAULT_GRACE_PERIOD_MINUTES", "15"))
DEFAULT_CLASS_DURATION_HOURS = float(os.getenv("DEFAULT_CLASS_DURATION_HOURS", "2.0"))

# Security and Device Authentication
DEVICE_AUTH_TOKEN = os.getenv("DEVICE_AUTH_TOKEN")
if not DEVICE_AUTH_TOKEN:
    raise ValueError(
        "Missing required environment variable: 'DEVICE_AUTH_TOKEN'. "
        "Please define it in your .env file or system environment."
    )

# Laptop Identity and Classroom Defaults
import socket
LAPTOP_NAME = os.getenv("LAPTOP_NAME", socket.gethostname())
DEFAULT_ROOM = os.getenv("DEFAULT_ROOM", "PR301")

