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

## 3. Configuration (`backend/core/config.py` & Laptop Identity Settings)

Core protocol constants are built directly into [`backend/core/config.py`](backend/core/config.py) (no `.env` file required):
- **`DEVICE_AUTH_TOKEN`**: `"er_secure_token_2026"` (pre-shared token matching ESP32 & Phone firmware)
- **`ENABLE_SERIAL`**: `False` (USB serial scanning is disabled by default; pass `--serial` to enable on a run)
- **`COMMS_UUID` / `COMMS_CHAR_RX_UUID` / `COMMS_CHAR_TX_UUID`**: Custom Transparent UART GATT UUIDs (`0e262960-...`, `0e262961-...`, `0e262962-...`)
- **`DEFAULT_LAPTOP_NAME`**: Defaults to the machine hostname (`socket.gethostname()`), dynamically editable from **Advanced $\to$ Laptop Identity & Classroom (`Edit`)**
- **`DEFAULT_ROOM`**: `"PR301"` initially, dynamically editable from **Advanced $\to$ Laptop Identity & Classroom (`Edit`)**

**Runtime Paths (Source vs. Frozen Executable):**
- When running from source, `attendance.db`, `bleak_logs.txt`, and `settings.json` are stored in the project directory.
- When running as a frozen executable (`getattr(sys, "frozen", False)`), read-only bundle resources (such as `assets/app.ico` for the window and Windows taskbar icon) resolve relative to the executable / `sys._MEIPASS`, while writable data (`attendance.db`, `bleak_logs.txt`, `settings.json`) is stored under `%LOCALAPPDATA%\RFID Attendance Manager\`.

---

## 4. Running the Application

### 4.1 Normal Desktop GUI Mode
Launches the full PySide6 desktop user interface with minimal console logging:
```powershell
uv run main.py
```
- Opens the interactive dark-themed dashboard.
- USB serial connections (COM ports) are **ignored by default**, preventing plugged-in ESP32 devices (used for charging or flashing) from being seized or probed over serial.
- Scans for nearby BLE devices advertising `COMMS_UUID` and lists them under **Ready to connect** until clicked (`+ Connect`) and classified into **Phones** or **ESP32s** (pausing background scans briefly while an active connect/auth handshake completes).
- Writes detailed `bleak`, `backend.transports.ble_transport`, and `backend.transports.dispatcher` debug logs to `bleak_logs.txt` (located in the project root from source, or `%LOCALAPPDATA%\RFID Attendance Manager\bleak_logs.txt` in frozen builds, truncated on each startup) while keeping the normal terminal uncluttered.
- Closing the GUI window exits instantly without lingering background processes.

---

### 4.2 USB / Serial Connections (`--serial` / `--no-serial`)
By default, the desktop app runs in wireless BLE-only mode and ignores USB COM ports.
- To enable automatic USB serial discovery and COM port communication:
  ```powershell
  uv run main.py --serial
  ```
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
- **No Log Flooding**: Third-party BLE advertisement scanner logs (`bleak`) are silenced on the console and routed—together with `backend.transports.ble_transport` and `backend.transports.dispatcher` debug events—to `bleak_logs.txt`, keeping your terminal clean and readable.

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
  - `start_session <class_id> [duration_hours]`: Starts a local attendance session on the phone.
  - `scan <rfid>`: Records an attendance check-in locally into the phone mirror.
  - `end_session [session_id]`: Ends the phone session and, if connected & authenticated, pushes it immediately via `SESSION_PUSH`.
  - `session_push [session_id]`: Manually pushes a local phone session and its attendances via `SESSION_PUSH`.
  - `status`: Displays local mirror sync timestamps, offline buffer sizes, and active session state.
  - `classes`: Queries and displays timetable classes.
  - `help`: Lists all interactive commands.

---

### 4.6 Multi-ESP Scanner Provisioning & Session Unbinding

The system decouples hardware readers from a single global target session, allowing each connected scanner to operate independently:

1. **Idle on Connect & Manual Session Assignment**:
   - Every newly connected ESP32 starts in **Idle** mode (`active_session: null` on `CONN_ACK`) with no session automatically bound.
   - To bind a session to one or more connected scanners, the operator selects an active session (from the sidebar carousel, Main tab, or Sessions tab `Bind ESP` / `Manage ESPs` action).
2. **`TargetDevicesDialog` (Selective Multi-Device Provisioning)**:
   - Selecting an active session when scanners are connected opens `TargetDevicesDialog`, letting the operator choose which ESP readers receive and run that session.
3. **`Unbind Session` Action & Automatic Unbinding on Delete/Reset**:
   - Each ESP card in the Main tab features an `Unbind Session` button.
   - Clicking it sends `{"action": "END_SESSION", "session_id": "..."}` specifically to that individual ESP reader, clearing its RAM and reverting it to Idle mode without ending the session on other devices or the desktop.
   - The same packet is sent automatically when a session expires, is stopped, is soft- or hard-deleted, when sessions/classes/tables are erased, or when the database is reset or imported.
4. **Reactive Real-Time UI Updates**:
   - The left sidebar ESP list dynamically displays real-time countdowns `(XXh YYm remaining)` and immediately resets to `Idle` upon unbind.
   - Main tab ESP cards display the assigned session's subject theme color via an accent left border and color swatch dot.
   - Both the Main tab ESP list and the **Sessions** tab session cards automatically refresh bound-reader status immediately whenever readers connect or disconnect.

---

## 5. Troubleshooting & FAQs

### Q: What BLE UUIDs does the desktop application expect?
The application defaults to the custom Transparent UART Service UUID profile:
- **Service (`COMMS_UUID`)**: `0e262960-ebfc-4437-9142-ae016b51a917`
- **RX (`COMMS_CHAR_RX_UUID`)**: `0e262961-ebfc-4437-9142-ae016b51a917` (Laptop writes to peripheral)
- **TX (`COMMS_CHAR_TX_UUID`)**: `0e262962-ebfc-4437-9142-ae016b51a917` (Peripheral notifies laptop)

If a `<COMMS_UUID_HERE>` placeholder is configured, it falls back to the development service UUID (`0000ffe0-0000-1000-8000-00805f9b34fb`). See [`BLE_setup.md`](BLE_setup.md) for full configuration and firmware code.

### Q: Why is my BLE device not appearing in the app?
1. Check that the ESP32 or Phone advertises the matching Service UUID (`COMMS_UUID`). See [`BLE_setup.md`](BLE_setup.md) for full implementation details.
2. Make sure Bluetooth is powered on in Windows Settings.
3. Verify that the device firmware is actively advertising.

### Q: How do I cleanly exit the desktop GUI?
Simply close the window or click the exit button. The application intercepts the Qt close event, stops background worker threads, and terminates the Python process in $< 0.05$ seconds without hanging the terminal.
