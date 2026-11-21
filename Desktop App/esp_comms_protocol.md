# ESP32 Desk Scanner & Laptop Communication Protocol Specification

This document provides the definitive, exhaustive specification for the bidirectional communication protocol between the physical **ESP32 RFID Desk Scanner** (or `emulators/esp32_emulator.py`) and the **Laptop Desktop Application** (`main.py` / `backend/app.py`).

---

## 1. Architecture & Transport Layer

```mermaid
sequenceDiagram
    autonumber
    participant ESP as ESP32 Desk Scanner
    participant Port as Serial Worker / TCP Bridge (8888)
    participant Disp as ActionDispatcher
    participant Serv as Backend Services (Session, Attendance, Student)
    participant Bus as EventBus / Master SQLite DB

    Note over ESP,Port: Transport: Newline-Delimited JSON over USB-UART / TCP
    ESP->>Port: CONN_REQ (HMAC Token + Device Type: "ESP32")
    Port->>Disp: dispatch(CONN_REQ)
    Disp->>Serv: Validate Token & Device Type
    Serv-->>Disp: Authenticated (provisions active session & roster if selected)
    Disp-->>Port: CONN_ACK payload
    Port-->>ESP: {"action": "CONN_ACK", "status": "AUTHENTICATED", "active_session": {...}}

    Note over ESP,Port: Normal Online Operation (Zero-Latency Local Feedback + Real-Time Logging)
    Note over ESP: Student taps card -> ESP validates locally in RAM: Green LED / Beep
    ESP->>Port: SCAN (rfid, session_id, scan_time, source="ESP32")
    Port->>Disp: dispatch(SCAN)
    Disp->>Serv: AttendanceService.record_scan()
    Serv->>Bus: ScanReceivedEvent (persisted to master SQLite DB)
    Serv-->>Disp: Scan result (OK / DUPLICATE / LATE_REJECTED / UNREGISTERED)
    Disp-->>Port: SCAN_ACK payload
    Port-->>ESP: {"action": "SCAN_ACK", "status": "OK", "student_name": "...", ...}

    Note over Bus,ESP: Cross-Device Scan Propagation
    Bus-->>Port: Outbound ATTENDANCE_RECORDED push
    Port-->>ESP: {"action": "ATTENDANCE_RECORDED", "session_id": "...", "student_serial": "..."}
    Note over ESP: In-RAM active_attendances set updated live
```

### 1.1 Microcontroller Constraints & Architectural Principles
The ESP32 is a resource-constrained embedded microcontroller (typically 520 KB SRAM, dual Tensilica Xtensa 32-bit cores, SPI/I2C RC522 RFID reader, status LEDs, and a piezoelectric buzzer). Unlike mobile smartphones or desktop computers:
1. **Zero Database Overhead**: The ESP32 does not run an embedded database engine (no SQLite or mobile mirrors). It operates entirely within volatile RAM.
2. **Autonomous Local Duplicate Detection**: Microcontrollers must deliver **instant visual (LED) and acoustic (buzzer) feedback** to students without waiting for PC round-trip latency:
   - **Compact Roster in RAM**: A flat hash table mapping `rfid` string to `student_serial` string (e.g. `{"CARD-001": "202401", "CARD-002": "202402"}`).
   - **Active Attendances Set in RAM**: A hash set of attended student serial numbers for the currently active session (e.g. `{"202401", "202405"}`).
   - When a card is tapped:
     - If `rfid` not in `roster`: **Red LED + Error Tone** (Unregistered).
     - If `student_serial` in `active_attendances`: **Yellow LED + Double Beep** (Duplicate Tap).
     - If first-time valid: **Green LED + Success Beep**, immediately added to `active_attendances`, and transmitted or buffered.
3. **Ultra-Compact Offline Buffer**: When disconnected from the Laptop PC, the ESP32 buffers valid taps in an ultra-lightweight FIFO ring buffer storing only `{"rfid": str, "scan_time": int}`.
4. **Live Cross-Device Attendance Synchronization**: When an active session is running across multiple scanning devices (e.g. multiple ESP32s or phone apps), any scan recorded by the laptop is pushed to the ESP32 via `ATTENDANCE_RECORDED`. The ESP32 adds the student serial to its local in-RAM `active_attendances` set so its autonomous duplicate detection remains accurate in real time.

### 1.2 Physical & Virtual Transport Mechanics
- **Transport Mediums**:
  1. **Bluetooth Low Energy (BLE - Primary Wireless Transport)**: Transparent UART GATT service (Nordic UART Service NUS profile: Service `6e400001-...`, RX `6e400002-...`, TX `6e400003-...`) using Central (Laptop) and Peripheral (ESP32 GATT Server) roles. See [`BLE_setup.md`](BLE_setup.md) for full C++ firmware code.
  2. **Serial Connection (USB Hardware Transport)**: Silicon Labs CP2102 or CH340 USB-to-UART bridge running at **115200 baud**, 8 data bits, no parity, 1 stop bit (8-N-1). Enabled via `--serial` CLI flag or `ENABLE_SERIAL=true` in `.env`.
  3. **TCP Socket Bridge (Testing & Emulator)**: Connects to `127.0.0.1:8888` via TCP stream. Used by `emulators/esp32_emulator.py`.
- **Line Framing**: Every message is serialized as a single UTF-8 encoded **JSON object terminated by a single newline character (`\n`)**.
- **Pre-Handshake Silent Gating**:
  - The Laptop's background serial worker silently discards incoming bytes until a valid `CONN_REQ` is verified.
  - This prevents bootloader UART noise (ROM boot logs at 74880 baud, reset logs) and partial transmissions from polluting the backend pipeline.
- **Shared Secret / Authentication Token**:
  - Validated using constant-time string comparison (`hmac.compare_digest`).
  - System default token: `"er_secure_token_2026"`.

---

## 2. Global Protocol Conventions & Envelopes

### 2.1 Request Format (ESP32 $\to$ Laptop)
Every request payload is a single-line JSON object containing at minimum the `action` string:
```json
{
  "action": "<ACTION_NAME>",
  ...<payload_parameters>
}
```

### 2.2 Response Format (Laptop $\to$ ESP32)
Responses indicate operational status and return structured diagnostic or synchronization fields:
- `AUTHENTICATED` / `SUCCESS` / `OK` / `RECORDED`: Request completed successfully.
- `UNAUTHORIZED` / `ERROR` / `DUPLICATE` / `LATE_REJECTED` / `UNREGISTERED` / `NO_ACTIVE_SESSION`: Handshake rejection or validation failures.

```json
{
  "status": "OK",
  "message": "Optional diagnostic text",
  ...<response_fields>
}
```

### 2.3 Global Error Schema
When a frame fails dispatcher validation, the Laptop returns:
```json
{
  "status": "ERROR",
  "message": "Detailed description of validation error"
}
```

Common error conditions:
| Status | Scenario | Microcontroller Hardware Feedback |
| :--- | :--- | :--- |
| `UNAUTHORIZED` | Invalid HMAC token or unrecognized device type | Halts; status red LED remains on solid |
| `NO_ACTIVE_SESSION` | Scan submitted while scanner or server is Idle | Red LED + Error Beep |
| `UNREGISTERED` | Card UID not mapped in master registry | Red LED + Error Beep |
| `DUPLICATE` | Student already checked in for active session | Yellow LED + Double Beep |
| `LATE_REJECTED` | Scan occurred after session `scheduled_end` | Red LED + Long Error Tone |

---

## 3. ESP32 $\to$ Laptop Requests

This section documents all commands initiated by the physical ESP32 scanner and transmitted to the Laptop.

---

### 3.1 `CONN_REQ` (Connection & Authentication Handshake)

#### Description
Initiates device authentication upon opening the serial COM port or TCP bridge socket. Until this handshake succeeds, all inbound traffic on the port is silently dropped by the Laptop's transport worker.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"CONN_REQ"` | Must be exactly `"CONN_REQ"`. |
| `token` | `string` | **Yes** | — | Device authentication token (`"er_secure_token_2026"`). |
| `device_type` | `string` | **Yes** | — | Must be exactly `"ESP32"`. |

#### Accepted Responses
##### Success Response (`action: "CONN_ACK"`, `status: "AUTHENTICATED"`):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CONN_ACK"` |
| `status` | `string` | `"AUTHENTICATED"` |
| `token` | `string` | Echoes back the verified token. |
| `device_type` | `string` | Echoes back `"ESP32"`. |
| `active_session` | `object` \| `null` | Active session provisioning dictionary, or `null` if the Laptop is currently Idle. |

When `active_session` is present, it contains:
| Subfield | Type | Description |
| :--- | :--- | :--- |
| `session_id` | `string` | Active session UUID. |
| `display_title` | `string` | E.g. `"Operating Systems - Room ED03 (2 hours set duration)"`. |
| `scheduled_end` | `integer` | Session expiration epoch timestamp. |
| `roster` | `array[object]` | Compact roster list: `[{"rfid": "CARD-001", "serial": "202401"}, ...]`. |
| `attendances` | `array[string]` | List of student serial numbers already recorded present in this session. |

##### Failure Response (`action: "CONN_ACK"`, `status: "UNAUTHORIZED"`):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CONN_ACK"` |
| `status` | `string` | `"UNAUTHORIZED"` |

#### Further Requests / Next Actions Triggered
- **On `AUTHENTICATED` with active session**: ESP32 loads `roster` and `attendances` into RAM, sets `active_session` and `last_session_id`, and sounds a double ready chime (Green LED flash).
- **On `AUTHENTICATED` with `active_session: null`**: ESP32 enters **Idle Mode** (slow pulsing blue/white LED), awaiting remote session selection (`START_SESSION`).
- **On `UNAUTHORIZED`**: ESP32 blinks red LED rapidly and enters a disconnected lock state.

#### Interactive Connection Session Assignment (`ConnectEspSessionDialog`)
When an ESP32 connects (via BLE or Serial):
1. If one or more active sessions are currently running on the Laptop, the desktop application displays the modal **`ConnectEspSessionDialog`**:
   - Allows the operator to assign a specific running session to the newly connected scanner, or select `"None (Connect as Idle)"`.
   - **Full-Row Clickable**: The whole card row (background, padding, badge, or text) is selectable to choose that option, with dynamic emerald green visual border highlight (`#10b981`) and hand cursor.
   - **Real-Time Pruning**: Includes 1-second countdown badges (`⏱ XXh YYm remaining`), automatically pruning sessions that expire or are closed elsewhere in real time.
2. If the user assigns a session, that session is immediately provisioned in `CONN_ACK["active_session"]`.
3. If `"None (Connect as Idle)"` is chosen (or no active sessions exist), `CONN_ACK["active_session"] = null`, and the scanner boots into Idle mode.

#### Wire Example (Online with Active Session Selected)
**Request (ESP32 $\to$ Laptop):**
```json
{
  "action": "CONN_REQ",
  "device_type": "ESP32",
  "token": "er_secure_token_2026"
}
```

**Response (Laptop $\to$ ESP32):**
```json
{
  "action": "CONN_ACK",
  "status": "AUTHENTICATED",
  "token": "er_secure_token_2026",
  "device_type": "ESP32",
  "active_session": {
    "session_id": "550e8400-e29b-41d4-a716-446655440000",
    "display_title": "Operating Systems - Room ED03 (2 hours set duration)",
    "scheduled_end": 1700007200,
    "roster": [
      {"rfid": "CARD-001", "serial": "202401"},
      {"rfid": "CARD-002", "serial": "202402"},
      {"rfid": "CARD-003", "serial": "202403"}
    ],
    "attendances": ["202401"]
  }
}
```

#### Wire Example (Online with No Active Session Selected)
**Response (Laptop $\to$ ESP32):**
```json
{
  "action": "CONN_ACK",
  "status": "AUTHENTICATED",
  "token": "er_secure_token_2026",
  "device_type": "ESP32",
  "active_session": null
}
```

---

### 3.2 `SCAN` (Live RFID Card Tap Ingestion)

#### Description
Submits an RFID scan event directly to the Laptop backend for database recording, UI dashboard display, and cross-device propagation.

> [!NOTE]
> **Autonomous Local Validation Precedes Ingestion**: Before transmitting the `SCAN` frame, the ESP32 performs local validation using its in-RAM compact roster and active attendances set.
> - **First-Time Valid Scan**: Immediately emits **Green LED + Success Beep**, adds the student serial to local `active_attendances`, and transmits the `SCAN` frame.
> - **Duplicate Tap**: Immediately emits **Yellow LED + Double Beep**. The ESP32 still transmits the `SCAN` frame so the Laptop UI logs the duplicate attempt in real time.
> - **Unregistered Card / Idle State**: Immediately emits **Red LED + Error Tone**. Transmits the frame if online so the operator sees the unregistered tap.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"SCAN"` | Must be exactly `"SCAN"`. |
| `rfid` | `string` | **Yes** | — | Scanned RFID card UID (e.g. `"CARD-001"`). |
| `session_id` | `string` \| `null` | No | Current server selection | Target session UUID (or `last_session_id`). |
| `student_serial` | `string` \| `null` | No | Server resolves via card | Student serial if resolved locally by ESP32. |
| `scan_time` | `integer` | No | Server current epoch | Unix epoch timestamp when card tapped. |
| `source` | `string` | No | `"ESP32"` | Origin identifier. Must be `"ESP32"`. |

#### Accepted Responses (`action: "SCAN_ACK"`)
| Status | Additional Fields | Description | Microcontroller Feedback |
| :--- | :--- | :--- | :--- |
| `OK` / `RECORDED` | `student_name`, `student_serial`, `scan_time`, `session_id`, `attendance_id` | Check-in recorded in master SQLite DB. | Confirms local Green LED |
| `DUPLICATE` | `student_name`, `student_serial`, `message` | Student already recorded present in this session. | Confirms local Yellow LED |
| `LATE_REJECTED` | `session_id`, `scan_time`, `message` | Scan occurred after session `scheduled_end`. | Red LED + Error Beep |
| `UNREGISTERED` | `rfid`, `message` | Card UID is not assigned to any registered student. | Red LED + Error Beep |
| `NO_ACTIVE_SESSION`| `message` | No active session selected on server or scanner. | Red LED + Error Beep |
| `ERROR` | `message` | Internal backend error. | Red LED |

#### Further Requests / Next Actions Triggered
- On `OK`: Laptop publishes `ScanReceivedEvent`. Master SQLite DB stores attendance. Laptop broadcasts `ATTENDANCE_RECORDED` to all other ESP32 workers assigned to this session and connected Phone clients.
- On `DUPLICATE`: Laptop logs the duplicate event and updates the live attendance feed.

#### Wire Example (First-Time Valid Scan)
**Request (ESP32 $\to$ Laptop):**
```json
{
  "action": "SCAN",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "rfid": "CARD-002",
  "scan_time": 1700001500,
  "source": "ESP32"
}
```

**Response (Laptop $\to$ ESP32):**
```json
{
  "action": "SCAN_ACK",
  "status": "OK",
  "student_name": "Bob Smith",
  "student_serial": "202402",
  "scan_time": 1700001500,
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "attendance_id": "att-bob-002"
}
```

#### Wire Example (Duplicate Scan)
**Request (ESP32 $\to$ Laptop):**
```json
{
  "action": "SCAN",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "rfid": "CARD-002",
  "scan_time": 1700001530,
  "source": "ESP32"
}
```

**Response (Laptop $\to$ ESP32):**
```json
{
  "action": "SCAN_ACK",
  "status": "DUPLICATE",
  "student_name": "Bob Smith",
  "student_serial": "202402",
  "message": "Student has already been checked in for this session."
}
```

---

### 3.3 Offline Stream Buffer Flush

#### Description
When the physical USB cable is unplugged or the laptop connection is temporarily severed, the ESP32 operates autonomously in disconnected mode:
1. Card taps are checked against the in-RAM `roster` and `active_attendances`.
2. First-time valid taps produce the **Green LED / Success Beep** and append an entry to the internal FIFO queue: `[{"rfid": str, "scan_time": int}]`.
3. When the connection is re-established and authenticated, the ESP32 streams the queued scans sequentially across the serial link.
4. If the active session has ended in the interim, the ESP32 supplies `last_session_id` so the Laptop can resolve and validate the scan timestamps against the session's actual `scheduled_end`.

#### Stream Wire Example
```json
{"action": "SCAN", "session_id": "550e8400-e29b-41d4-a716-446655440000", "rfid": "CARD-004", "scan_time": 1700001600, "source": "ESP32"}
{"action": "SCAN", "session_id": "550e8400-e29b-41d4-a716-446655440000", "rfid": "CARD-005", "scan_time": 1700001610, "source": "ESP32"}
```

---

### 3.4 `GET_COMPACT_ROSTER` (Query Compact Student-to-RFID Map)

#### Description
Allows the microcontroller to poll or refresh its complete in-memory compact roster without requiring a session restart.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"GET_COMPACT_ROSTER"` | Must be exactly `"GET_COMPACT_ROSTER"`. |

#### Accepted Responses
| Field | Type | Description |
| :--- | :--- | :--- |
| `status` | `string` | `"SUCCESS"` |
| `roster` | `array[object]` | Array of compact card objects: `[{"rfid": "...", "serial": "..."}, ...]`. |

#### Wire Example
**Request (ESP32 $\to$ Laptop):**
```json
{"action": "GET_COMPACT_ROSTER"}
```

**Response (Laptop $\to$ ESP32):**
```json
{
  "status": "SUCCESS",
  "roster": [
    {"rfid": "CARD-001", "serial": "202401"},
    {"rfid": "CARD-002", "serial": "202402"},
    {"rfid": "CARD-003", "serial": "202403"}
  ]
}
```

---

### 3.5 `DISCONNECT` (Graceful Connection Teardown Handshake)

#### Description
Initiates a graceful client-side disconnection. When received over serial (or BLE), the Laptop replies with `DISCONNECT_ACK`, waits ~100ms for transmission buffer flushing, and cleanly terminates the connection worker or link layer connection.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"DISCONNECT"` | Must be exactly `"DISCONNECT"`. |

#### Accepted Responses (`action: "DISCONNECT_ACK"`)
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"DISCONNECT_ACK"` |
| `status` | `string` | `"SUCCESS"` |

#### Wire Example
**Request (ESP32 $\to$ Laptop):**
```json
{"action": "DISCONNECT"}
```

**Response (Laptop $\to$ ESP32):**
```json
{
  "action": "DISCONNECT_ACK",
  "status": "SUCCESS"
}
```

---

## 4. Laptop $\to$ ESP32 Outbound Broadcasts & Commands

These asynchronous push commands are transmitted by the Laptop over the serial port to control microcontroller state.

---

### 4.1 `START_SESSION` (Remote Session Activation & Provisioning)

#### Trigger
Emitted when an active session is started or selected on the Laptop.
- **Decoupled Multi-ESP Targeting**: Each connected ESP32 reader can independently run a different session or remain Idle.
- When $\ge 2$ ESP32 devices are connected, the desktop displays **`TargetDevicesDialog`**, allowing the operator to selectively pick which connected scanners receive and run that session.
- When an ESP connects while active sessions exist, **`ConnectEspSessionDialog`** provisions the selected session directly on connection.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"START_SESSION"` |
| `session_id` | `string` | UUID of the session to run on the scanner. |
| `display_title` | `string` | Human-readable title (e.g. `"Networks - Room PR01 (2 hours set duration)"`). |
| `scheduled_end` | `integer` | Expiration epoch timestamp (`started_at + duration * 3600`). |
| `roster` | `array[object]` | Compact list of active cards: `[{"rfid": "...", "serial": "..."}]`. |
| `attendances` | `array[string]` | List of student serial numbers already recorded present in this session. |

#### ESP32 Client Actions Triggered
1. Stores `active_session = {"session_id": ..., "display_title": ..., "scheduled_end": ...}`.
2. Updates `last_session_id = session_id`.
3. Populates in-memory lookup table: `self.roster = {entry["rfid"]: entry["serial"]}`.
4. Initializes local set: `self.active_attendances = set(attendances)`.
5. Emits **Ready Chime + Brief Green Flash**, transitioning from Idle to Active scanning mode.

#### Wire Example
**Laptop Push Broadcast $\to$ ESP32:**
```json
{
  "action": "START_SESSION",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "display_title": "Operating Systems - Room ED03 (2 hours set duration)",
  "scheduled_end": 1700007200,
  "roster": [
    {"rfid": "CARD-001", "serial": "202401"},
    {"rfid": "CARD-002", "serial": "202402"},
    {"rfid": "CARD-003", "serial": "202403"}
  ],
  "attendances": ["202401"]
}
```

---

### 4.2 `END_SESSION` (Remote Session Termination & Device Unbinding)

#### Trigger
Emitted by the Laptop to an assigned ESP32 reader under any of the following conditions:
1. **`Unbind Session` Action**: The operator clicks the `Unbind Session` button on an ESP32 card in the Main tab. The Laptop sends `END_SESSION` specifically to that individual ESP32 reader to clear the session from its local RAM memory and revert it to Idle state, without terminating or unbinding the session on other ESP readers or the desktop.
2. **Session Expiration**: The running session reaches its `scheduled_end` timestamp.
3. **Session Stopped / Closed**: The operator actively closes or stops the session in the desktop application (e.g. from the Main tab or Active Sessions dialog).

In all cases, the assigned ESP32 reader receives `{"action": "END_SESSION", "session_id": "..."}`, resets its local RAM state, and enters Idle mode. The left sidebar and Main tab reflect this transition immediately.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"END_SESSION"` |
| `session_id` | `string` | UUID of the ended/unbound session. |

#### ESP32 Client Actions Triggered
1. Sets `last_session_id = session_id` (retains reference for any in-flight / offline taps).
2. Clears `active_session = None`.
3. Clears `active_attendances.clear()`.
4. Transitions status LED to **Idle Mode** (slow pulsing blue/white).
5. Sounds two low descending tones indicating the scanner is no longer accepting live check-ins.

#### Wire Example
**Laptop Push Broadcast $\to$ ESP32:**
```json
{
  "action": "END_SESSION",
  "session_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

---

### 4.3 `ATTENDANCE_RECORDED` (Live Cross-Device Attendance Propagation)

#### Trigger
Emitted whenever an attendance scan is recorded in the master database (from a second ESP32 scanner running the same session, a Mobile Phone app, or the Laptop Attendance tab).

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"ATTENDANCE_RECORDED"` |
| `session_id` | `string` | Active session UUID. |
| `student_serial` | `string` | Registration serial of the student checked in. |
| `rfid` | `string` | Scanned card UID. |
| `student_name` | `string` | Full name of the attendee. |
| `faculty` | `string` | Student faculty. |
| `scan_time` | `integer` | Epoch timestamp of check-in. |
| `source` | `string` | Scan origin (`"ESP32"`, `"PHONE"`, or `"MANUAL"`). |

#### ESP32 Client Actions Triggered
1. Checks if `session_id` matches its current `active_session["session_id"]`.
2. If matched: adds `student_serial` to local RAM `active_attendances` set!
3. **Cross-Scanner Duplicate Protection**: Any subsequent card tap of this student on THIS physical scanner will immediately trigger the **Yellow LED / Double Beep** autonomous duplicate response with zero network latency.

#### Wire Example
**Laptop Push Broadcast $\to$ ESP32:**
```json
{
  "action": "ATTENDANCE_RECORDED",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "student_serial": "202403",
  "rfid": "CARD-003",
  "student_name": "Charlie Brown",
  "faculty": "Computer Science",
  "scan_time": 1700001550,
  "source": "ESP32"
}
```

---

### 4.4 `ATTENDANCE_REMOVED` (Live Attendance Cancellation)

#### Trigger
Emitted when an operator deletes an attendance record from the Laptop UI (Sessions drawer or Attendance tab).

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"ATTENDANCE_REMOVED"` |
| `session_id` | `string` | Active session UUID. |
| `student_serial` | `string` | Student registration serial whose attendance was deleted. |
| `attendance_id` | `string` | Removed attendance record UUID. |

#### ESP32 Client Actions Triggered
1. If `student_serial` exists in local RAM `active_attendances`: removes it (`self.active_attendances.remove(student_serial)`).
2. Allows the student to re-scan their card and receive a valid Green check-in.

#### Wire Example
**Laptop Push Broadcast $\to$ ESP32:**
```json
{
  "action": "ATTENDANCE_REMOVED",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "student_serial": "202403",
  "attendance_id": "att-charlie-003"
}
```

---

### 4.5 `ROSTER_UPDATED` (Live Roster Dynamic Sync)

#### Trigger
Emitted when a new student is registered or an RFID tag is assigned/rebound on the Laptop while the ESP32 is connected.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"ROSTER_UPDATED"` |
| `roster` | `array[object]` | Updated compact roster: `[{"rfid": "...", "serial": "..."}, ...]`. |

#### ESP32 Client Actions Triggered
1. Replaces local RAM lookup table: `self.roster = {entry["rfid"]: entry["serial"] for entry in roster}`.
2. The scanner immediately recognizes the newly registered card without a power cycle or session restart.

#### Wire Example
**Laptop Push Broadcast $\to$ ESP32:**
```json
{
  "action": "ROSTER_UPDATED",
  "roster": [
    {"rfid": "CARD-001", "serial": "202401"},
    {"rfid": "CARD-002", "serial": "202402"},
    {"rfid": "CARD-003", "serial": "202403"},
    {"rfid": "CARD-888", "serial": "202488"}
  ]
}
```

---

## 5. End-to-End Multi-Step Conversational Workflows

### 5.1 ESP32 Boot $\to$ Handshake $\to$ Session Provisioning $\to$ Idle vs Active

```mermaid
sequenceDiagram
    autonumber
    participant ESP as ESP32 Microcontroller
    participant PC as Laptop Backend

    Note over ESP: Hardware Power-On / USB Insertion
    ESP->>PC: {"action": "CONN_REQ", "device_type": "ESP32", "token": "er_secure_token_2026"}
    
    alt Laptop has an Active Session
        PC-->>ESP: {"action": "CONN_ACK", "status": "AUTHENTICATED", "active_session": {"session_id": "S1", "display_title": "CS101", "scheduled_end": 1700007200, "roster": [...], "attendances": [...]}}
        Note over ESP: Loads roster & attendances into RAM<br/>Flashes Green LED + Double Ready Beep
    else Laptop is Idle (No Active Session)
        PC-->>ESP: {"action": "CONN_ACK", "status": "AUTHENTICATED", "active_session": null}
        Note over ESP: Enters Idle State<br/>Slow blue/white LED pulse
        
        Note over PC: Later: Operator selects session in Laptop UI
        PC->>ESP: {"action": "START_SESSION", "session_id": "S2", "display_title": "Networks", "scheduled_end": 1700010000, "roster": [...], "attendances": ["202401"]}
        Note over ESP: Transitions to Active<br/>Flashes Green LED + Ready Beep
    end
```

---

### 5.2 Autonomous Local RFID Card Tap Sequences

#### Case A: First-Time Valid Card Tap
```
[User Taps Card]
       │
       ▼
ESP32 RAM Check:
  1. Card in Roster?        ──► YES (Serial: "202401")
  2. In Active Attendances? ──► NO
       │
       ▼
Hardware Feedback:
  - GREEN LED ON (500 ms)
  - SUCCESS BEEP (2 kHz tone, 150 ms)
  - Add "202401" to RAM active_attendances
       │
       ▼
Serial Wire (ESP32 ──► Laptop):
{"action": "SCAN", "session_id": "S1", "rfid": "CARD-001", "scan_time": 1700001200, "source": "ESP32"}
       │
       ▼
Serial Wire (Laptop ──► ESP32):
{"action": "SCAN_ACK", "status": "OK", "student_name": "Alice Johnson", "student_serial": "202401", ...}
```

#### Case B: Autonomous Duplicate Card Tap
```
[User Taps Same Card Again]
       │
       ▼
ESP32 RAM Check:
  1. Card in Roster?        ──► YES (Serial: "202401")
  2. In Active Attendances? ──► YES (Duplicate!)
       │
       ▼
Hardware Feedback (Zero Round-Trip Latency):
  - YELLOW LED FLASH
  - DOUBLE BEEP (short double pulses)
       │
       ▼
Serial Wire (ESP32 ──► Laptop - for logging only):
{"action": "SCAN", "session_id": "S1", "rfid": "CARD-001", "scan_time": 1700001230, "source": "ESP32"}
       │
       ▼
Serial Wire (Laptop ──► ESP32):
{"action": "SCAN_ACK", "status": "DUPLICATE", "student_name": "Alice Johnson", "student_serial": "202401", ...}
```

#### Case C: Unregistered Card Tap
```
[Unknown Card Tapped]
       │
       ▼
ESP32 RAM Check:
  1. Card in Roster? ──► NO (Not recognized)
       │
       ▼
Hardware Feedback:
  - RED LED FLASH (500 ms)
  - LOW ERROR TONE (400 Hz, 400 ms)
       │
       ▼
Serial Wire (ESP32 ──► Laptop):
{"action": "SCAN", "session_id": "S1", "rfid": "UNKNOWN-99", "scan_time": 1700001300, "source": "ESP32"}
       │
       ▼
Serial Wire (Laptop ──► ESP32):
{"action": "SCAN_ACK", "status": "UNREGISTERED", "rfid": "UNKNOWN-99", "message": "Card 'UNKNOWN-99' is not registered..."}
```

---

### 5.3 Live Cross-Device Attendance Propagation

```mermaid
sequenceDiagram
    autonumber
    participant ESP1 as ESP #1 (Scanner A)
    participant PC as Laptop Server
    participant ESP2 as ESP #2 (Scanner B / Phone)

    Note over ESP1,ESP2: Devices active on same session S1
    Note over ESP1: Alice taps CARD-001 at Scanner A
    Note over ESP1: Green LED / Beep (autonomous check in RAM)
    ESP1->>PC: {"action": "SCAN", "session_id": "S1", "rfid": "CARD-001", "scan_time": 1700001000, "source": "ESP32"}
    PC-->>ESP1: {"action": "SCAN_ACK", "status": "OK", "student_name": "Alice"}

    Note over PC,ESP2: Laptop broadcasts scan to all devices running Session S1
    PC->>ESP2: {"action": "ATTENDANCE_RECORDED", "session_id": "S1", "student_serial": "202401", "rfid": "CARD-001", "student_name": "Alice", ...}
    Note over ESP2: ESP #2 adds "202401" into local active_attendances set

    Note over ESP2: Later: Alice taps CARD-001 at Scanner B
    Note over ESP2: Instant Yellow LED / Double Beep! (Duplicate detected in local RAM)
    ESP2->>PC: {"action": "SCAN", "session_id": "S1", "rfid": "CARD-001", "scan_time": 1700001060, "source": "ESP32"}
    PC-->>ESP2: {"action": "SCAN_ACK", "status": "DUPLICATE", "student_name": "Alice"}
```

---

### 5.4 Offline Classroom Operation $\to$ Reconnect $\to$ Stream Flush

```mermaid
sequenceDiagram
    autonumber
    participant ESP as ESP32 Desk Scanner
    participant PC as Laptop Server

    Note over ESP,PC: USB cable unplugged / Disconnected state
    Note over ESP: Student 1 taps -> Green LED -> Buffers {"rfid": "CARD-1", "scan_time": 1700002000}
    Note over ESP: Student 2 taps -> Green LED -> Buffers {"rfid": "CARD-2", "scan_time": 1700002015}

    Note over ESP,PC: USB reconnected
    ESP->>PC: {"action": "CONN_REQ", "device_type": "ESP32", "token": "er_secure_token_2026"}
    PC-->>ESP: {"action": "CONN_ACK", "status": "AUTHENTICATED", "active_session": ...}

    Note over ESP: ESP flushes buffered scans sequentially
    ESP->>PC: {"action": "SCAN", "session_id": "S1", "rfid": "CARD-1", "scan_time": 1700002000, "source": "ESP32"}
    PC-->>ESP: {"action": "SCAN_ACK", "status": "OK", "student_serial": "202401"}

    ESP->>PC: {"action": "SCAN", "session_id": "S1", "rfid": "CARD-2", "scan_time": 1700002015, "source": "ESP32"}
    PC-->>ESP: {"action": "SCAN_ACK", "status": "OK", "student_serial": "202402"}
    Note over ESP: Buffer cleared
```

---

### 5.5 Multi-ESP Session Targeting & Individual Unbind Flow

```mermaid
sequenceDiagram
    autonumber
    participant ESP1 as ESP #1 (Room Scanner A)
    participant PC as Laptop Server
    participant ESP2 as ESP #2 (Room Scanner B)

    Note over ESP1,ESP2: Both ESP readers connected; ESP1 assigned S1, ESP2 assigned S2
    Note over PC: User clicks "Unbind Session" on ESP #1 card in Main tab
    PC->>ESP1: {"action": "END_SESSION", "session_id": "S1"}
    Note over ESP1: ESP #1 clears active_session & active_attendances from RAM
    Note over ESP1: ESP #1 enters Idle state (slow pulsing blue/white LED)
    Note over PC: Sidebar & Main tab immediately update ESP #1 status to Idle
    Note over ESP2,PC: ESP #2 remains active on Session S2 completely unaffected
```

---

## 6. Protocol Action Summary Matrix

| Action | Direction | Payload Parameters | Response Action / Status | Microcontroller / Hardware Feedback |
| :--- | :--- | :--- | :--- | :--- |
| `CONN_REQ` | ESP32 $\to$ Laptop | `token`, `device_type: "ESP32"` | `CONN_ACK` (`AUTHENTICATED` / `UNAUTHORIZED`) | On `AUTHENTICATED`: loads session & roster, double ready beep; On `UNAUTHORIZED`: red LED lock |
| `SCAN` | ESP32 $\to$ Laptop | `rfid`, `session_id`, `student_serial`, `scan_time`, `source: "ESP32"` | `SCAN_ACK` (`OK` / `DUPLICATE` / `LATE_REJECTED` / `UNREGISTERED` / `NO_ACTIVE_SESSION`) | `OK`: Green LED + Beep; `DUPLICATE`: Yellow LED + Double Beep; `UNREGISTERED` / `LATE`: Red LED + Error Tone |
| `GET_COMPACT_ROSTER` | ESP32 $\to$ Laptop | None | `SUCCESS` with `roster: [{"rfid": ..., "serial": ...}]` | Reloads compact roster into RAM lookup table |
| `START_SESSION` | Laptop $\to$ ESP32 | `session_id`, `display_title`, `scheduled_end`, `roster`, `attendances` | Fire-and-forget push command | Loads roster and attendances into RAM; Green LED ready flash; enters Active mode |
| `END_SESSION` | Laptop $\to$ ESP32 | `session_id` | Fire-and-forget push command | Clears `active_session` and `active_attendances` from RAM; retains `last_session_id`; enters Idle mode. Triggered on timeout, session close, or operator clicking `Unbind Session`. |
| `ATTENDANCE_RECORDED` | Laptop $\to$ ESP32 | `session_id`, `student_serial`, `rfid`, `student_name`, `faculty`, `scan_time`, `source` | Fire-and-forget push command | Adds `student_serial` to local RAM `active_attendances` set (cross-scanner duplicate sync) |
| `ATTENDANCE_REMOVED` | Laptop $\to$ ESP32 | `session_id`, `student_serial`, `attendance_id` | Fire-and-forget push command | Removes `student_serial` from local RAM `active_attendances` set (enables re-check-in) |
| `ROSTER_UPDATED` | Laptop $\to$ ESP32 | `roster: [{"rfid": ..., "serial": ...}]` | Fire-and-forget push command | Updates in-memory `roster` hash table immediately with new student/card mappings |
