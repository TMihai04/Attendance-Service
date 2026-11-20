# How to Run & Environment Setup Guide

This guide explains how to set up the Python environment using `uv` and `pyproject.toml`, configure environment variables, and launch the **RFID Attendance Manager** desktop application in normal, debug, and headless modes.

---

## 1. Prerequisites

1. **Python 3.11+** installed on your system.
2. **`uv` Package Manager**:
   `uv` is an extremely fast Python package and project manager built in Rust.
   - **Windows (PowerShell)**:
     ```powershell
     powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
     ```
   - **macOS / Linux**:
     ```bash
     curl -LsSf https://astral.sh/uv/install.sh | sh
     ```
   - Verify installation:
     ```powershell
     uv --version
     ```

---

## 2. Environment Setup (Using `pyproject.toml`)

All dependencies (PySide6, Bleak, pySerial, etc.) are declared in [`pyproject.toml`](pyproject.toml).

### Automatic Virtual Environment Sync
From the `Desktop App` directory, run:
```powershell
uv sync
```
This automatically:
- Creates the local virtual environment in `.venv/`.
- Resolves and installs all required dependencies at exact, compatible versions.
- Locks the environment into `uv.lock`.

> [!TIP]
> You do **not** need to manually activate the virtual environment (`.venv\Scripts\activate`) when using `uv run`. `uv run` automatically executes commands inside the project's virtual environment.

---

## 3. Configuration (`.env`)

A local `.env` file in the project root allows customizing ports, tokens, and BLE UUIDs without touching the codebase.

If it does not already exist, create a `.env` file in the project root:
```env
# Pre-Shared Authentication Token (Must match ESP32 & Phone firmware)
DEVICE_AUTH_TOKEN=er_secure_token_2026

# Physical Serial / USB Connections (Defaults to false to ignore USB connections; set true or pass --serial to enable)
ENABLE_SERIAL=false

LAPTOP_NAME=Laptop-Name
DEFAULT_ROOM=Room

# Bluetooth Low Energy (BLE) Configuration
# Active default: Nordic UART Service (NUS)
# COMMS_UUID=6e400001-b5a3-f393-e0a9-e50e24dcca9e
# COMMS_CHAR_RX_UUID=6e400002-b5a3-f393-e0a9-e50e24dcca9e
# COMMS_CHAR_TX_UUID=6e400003-b5a3-f393-e0a9-e50e24dcca9e

# SQLite Database Location (Defaults to attendance.db in project root)
# RFID_DB_PATH=attendance.db
```

---

## 4. Running the Application

### 4.1 Normal Desktop GUI Mode
Launches the full PySide6 desktop user interface with minimal console logging:
```powershell
uv run main.py
```
- Opens the interactive dark-themed dashboard.
- USB serial connections (COM ports) are **ignored by default**, preventing plugged-in ESP32 devices (used for charging or flashing) from being seized or probed over serial.
- Scans for nearby BLE devices and authenticated phones over Bluetooth Low Energy in the background.
- Closing the GUI window exits instantly without lingering background processes.

---

### 4.2 USB / Serial Connections (`--serial` / `--no-serial`)
By default, the desktop app runs in wireless BLE-only mode and ignores USB COM ports.
- To enable automatic USB serial discovery and COM port communication:
  ```powershell
  uv run main.py --serial
  ```
  *(or set `ENABLE_SERIAL=true` in `.env`)*
- To explicitly force-disable USB serial:
  ```powershell
  uv run main.py --no-serial
  ```

---

### 4.3 Live Debug Mode (`--debug`)
Launches the application with unbuffered live console logging enabled:
```powershell
uv run main.py --debug
```
**Features of Debug Mode:**
- Every line includes a timestamp and thread identifier: `15:30:10 [DEBUG] (MainThread) backend.services.attendance_service: ...`
- Real-time logging of:
  - **Inbound wire actions**: `[Dispatcher] INBOUND 'SCAN' from ESP32`
  - **Card resolution decisions**: `[AttendanceService] Scan RECORDED: student='Ion Popescu' (12345)` or `Scan DUPLICATE`
  - **Session state transitions**: `[SessionService] Session started`, `Session selected`
  - **Mobile sync summaries**: `[SyncService] Phase 1 PUSH completed: 1 sessions accepted, 2 attendances accepted`
  - **BLE discovery & connections**: `[BLEManager] Discovered matching BLE device: 'Room 101 Reader'`
- **No Log Flooding**: Third-party BLE advertisement scanner logs (`bleak`) are silenced, keeping your console clean and readable.

---

### 4.4 Headless Server Mode (`--headless`)
Runs the backend orchestrator and communications engine without displaying the graphical desktop UI:
```powershell
uv run main.py --headless
```
With debug logs enabled:
```powershell
uv run main.py --headless --debug
```
- Useful for running on headless servers, micro-PCs, or inside automated test pipelines.
- Press `Ctrl + C` in the terminal to stop cleanly.

---

### 4.5 Running Device Emulators (ESP32 & Mobile Phone)

The project includes two full-featured interactive software emulators located in `emulators/` for testing without physical microcontrollers or Android devices.

#### A. ESP32 Desk Scanner Emulator (`emulators/esp32_emulator.py`)
Simulates the physical ESP32 RFID desk reader, complete with in-RAM roster caching, autonomous duplicate detection, offline FIFO buffering, and LED/tone feedback.

- **Launch via Serial Loopback** (e.g. `com0com` virtual COM pair `COM_SRV_ESP` $\leftrightarrow$ `COM_EMU_ESP`):
  ```powershell
  uv run emulators/esp32_emulator.py --port COM_EMU_ESP --baud 115200
  ```
- **Launch via TCP Socket Bridge** (Default port `8888`):
  ```powershell
  uv run emulators/esp32_emulator.py --tcp --port 8888
  ```
- **Interactive Shell Commands**:
  - `tap <rfid_uid>`: Simulates tapping a card (e.g. `tap CARD-001`). Evaluates local RAM duplicate check and transmits `SCAN` frame.
  - `burst <count>`: Rapidly fires sequential taps to test debounce and buffer limits.
  - `status`: Displays current in-memory active session, roster count, and present attendances count.
  - `roster`: Lists cached compact student serials and card UIDs.
  - `flush`: Flushes buffered offline scans across the wire to the Laptop.
  - `quit` or `exit`: Disconnects and exits.

#### B. Mobile Phone App Emulator (`emulators/phone_emulator.py`)
Simulates the Android companion application, featuring a local SQLite mirror, offline registration and scanning, 2-phase synchronization, and remote session control.

- **Launch via Serial Loopback**:
  ```powershell
  uv run emulators/phone_emulator.py --port COM_EMU_PHONE --baud 115200
  ```
- **Launch via TCP Socket Bridge** (Default port `8889`):
  ```powershell
  uv run emulators/phone_emulator.py --tcp --port 8889
  ```
- **Interactive Shell Commands**:
  - `sync`: Initiates the full 2-phase mobile handshake (`CONN_ACK` $\to$ `SYNC_PUSH` $\to$ `SYNC_REPLY` $\to$ `DELETE_ACK`).
  - `register <serial> <name> <faculty> <rfid>`: Registers a student offline into the phone mirror.
  - `scan <rfid>`: Records an attendance check-in locally into the phone mirror.
  - `start <class_id> [duration_hours]`: Remotely starts an active session on the Laptop.
  - `select <session_id>`: Remotely selects an active session on the Laptop.
  - `close <session_id>`: Remotely stops an active session on the Laptop.
  - `status`: Displays local mirror sync timestamps, offline buffer sizes, and active session state.
  - `classes`: Queries and displays timetable classes.
  - `help`: Lists all interactive commands.

---

### 4.6 Multi-ESP Scanner Provisioning & Session Unbinding

The system decouples hardware readers from a single global target session, allowing each connected scanner to operate independently:

1. **`ConnectEspSessionDialog` (On-Connect Session Assignment)**:
   - When an ESP32 connects while active sessions are running, the dialog prompts the operator to assign a running session to that reader or select `None (Connect as Idle)`.
   - **Full-Row Selection**: The whole row (card container, padding, badges, and text) is clickable to select the option, with an emerald green highlight (`border: 1.5px solid #10b981;`).
   - **Live Countdowns**: Displays dynamic remaining times (`⏱ XXh YYm remaining`) that tick every second and auto-prune expired sessions.
2. **`TargetDevicesDialog` (Selective Multi-Device Provisioning)**:
   - When $\ge 2$ ESP readers are connected, starting or selecting a session displays `TargetDevicesDialog`, letting the operator choose which readers receive the session.
3. **`Unbind Session` Action**:
   - Each ESP card in the Main tab features an `Unbind Session` button.
   - Clicking it sends `{"action": "END_SESSION", "session_id": "..."}` specifically to that individual ESP reader, clearing its RAM and reverting it to Idle mode without ending the session on other devices or the desktop.
   - The same packet is sent when a session ends due to timeout or when stopped by the user.
4. **Reactive Real-Time UI Updates**:
   - The left sidebar ESP list dynamically displays real-time countdowns `(XXh YYm remaining)` and immediately resets to `Idle` upon unbind.
   - Main tab ESP cards display the assigned session's subject theme color via an accent left border and color swatch dot.
   - The Main tab ESP list automatically refreshes when readers connect or disconnect.

---

## 5. Troubleshooting & FAQs

### Q: What BLE UUIDs does the desktop application expect?
The application defaults to the standard **Nordic UART Service (NUS)** UUID profile:
- **Service (`COMMS_UUID`)**: `6e400001-b5a3-f393-e0a9-e50e24dcca9e`
- **RX (`COMMS_CHAR_RX_UUID`)**: `6e400002-b5a3-f393-e0a9-e50e24dcca9e` (Laptop writes to peripheral)
- **TX (`COMMS_CHAR_TX_UUID`)**: `6e400003-b5a3-f393-e0a9-e50e24dcca9e` (Peripheral notifies laptop)

If a `<COMMS_UUID_HERE>` placeholder is configured, it falls back to the development service UUID (`0000ffe0-0000-1000-8000-00805f9b34fb`). See [`BLE_setup.md`](BLE_setup.md) for full configuration and firmware code.

### Q: Why is my BLE device not appearing in the app?
1. Check that the ESP32 or Phone advertises the matching Service UUID (`COMMS_UUID`). See [`BLE_setup.md`](BLE_setup.md) for full implementation details.
2. Make sure Bluetooth is powered on in Windows Settings.
3. Verify that the device firmware is actively advertising.

### Q: How do I cleanly exit the desktop GUI?
Simply close the window or click the exit button. The application intercepts the Qt close event, stops background worker threads, and terminates the Python process in $< 0.05$ seconds without hanging the terminal.
