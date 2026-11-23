# ESP32 Desk Scanner & Laptop Communication Protocol Specification

This document provides the definitive, exhaustive specification for the bidirectional communication protocol between the physical **ESP32 RFID Desk Scanner** (or [`emulators/esp32_emulator.py`](file:///c:/Users/deepo/Desktop/Poli%20Stuff/An4/Sem1/ER/Attendance-Service/Desktop%20App/ignore/emulators/esp32_emulator.py)) and the **Laptop Desktop Application** ([`main.py`](file:///c:/Users/deepo/Desktop/Poli%20Stuff/An4/Sem1/ER/Attendance-Service/Desktop%20App/main.py) / [`backend/app.py`](file:///c:/Users/deepo/Desktop/Poli%20Stuff/An4/Sem1/ER/Attendance-Service/Desktop%20App/backend/app.py)).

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
    Note over ESP: Loads in-memory roster (Zero PII: Card UID -> Serial).<br/>Flushes offline buffer via single BUFFER_FLUSH packet.

    Note over ESP,Port: Normal Online Operation (Laptop Authority for Attendances)
    Note over ESP: Student taps card -> ESP forwards to Laptop
    ESP->>Port: SCAN (rfid, session_id, student_serial, scan_time, source="ESP32")
    Port->>Disp: dispatch(SCAN)
    Disp->>Serv: AttendanceService.record_scan()
    Serv->>Bus: ScanReceivedEvent (persisted to master SQLite DB)
    Serv-->>Disp: Scan result (OK / DUPLICATE / LATE_REJECTED / UNREGISTERED)
    Disp-->>Port: SCAN_ACK payload
    alt Valid First-Time Scan
        Port-->>ESP: {"action": "SCAN_ACK", "status": "SUCCESS", "student_serial": "...", ...}
        Note over ESP: Green LED + Success Beep
    else Duplicate Scan
        Port-->>ESP: {"action": "SCAN_ACK", "status": "ERROR", "reason": "DUPLICATE", ...}
        Note over ESP: Yellow LED + Double Beep
    else Unregistered or Late Scan
        Port-->>ESP: {"action": "SCAN_ACK", "status": "ERROR", "reason": "UNREGISTERED", ...}
        Note over ESP: Red LED + Error Beep
    end

    Note over Bus,ESP: Real-Time Dynamic Roster Updates
    Bus-->>Port: Student/RFID added or modified
    Port-->>ESP: {"action": "STUDENT_UPDATED", "student_serial": "...", "rfids": ["..."]}
    Note over ESP: Upserts student RFIDs in RAM roster

    Bus-->>Port: Student deleted
    Port-->>ESP: {"action": "STUDENT_DELETED", "student_serial": "..."}
    Note over ESP: Purges student RFIDs from RAM roster
```

### 1.1 Microcontroller Constraints & Architectural Principles
The ESP32 is a resource-constrained embedded microcontroller (typically 520 KB SRAM, dual Tensilica Xtensa 32-bit cores, SPI/I2C RC522 RFID reader, status LEDs, and a piezoelectric buzzer). Unlike mobile smartphones or desktop computers:
1. **Zero Database Overhead & Zero PII Storage**: The ESP32 does not run an embedded database engine (no SQLite). Furthermore, to comply with strict data-minimization and privacy standards, the ESP32 stores **zero Personally Identifiable Information (PII)**:
   - No student names, faculties, or group numbers are transmitted or stored on the microcontroller.
   - The ESP32 holds strictly an in-RAM compact lookup table mapping `card_uid` $\to$ `student_serial_number` (e.g. `{"CARD-001": "202401", "CARD-002": "202402"}`).
2. **Online vs. Offline Separation of Concerns**:
   - **While Connected (Online)**: The ESP32 **does not hold attendances in RAM**. Deduplication and validation are performed authoritatively by the Laptop backend. When a card is tapped, the ESP32 transmits a `SCAN` request and renders immediate audio/visual feedback based on the incoming `SCAN_ACK`:
     - `status: "SUCCESS"` $\implies$ **Green LED + Success Beep**.
     - `status: "ERROR"`, `reason: "DUPLICATE"` $\implies$ **Yellow LED + Double Beep**.
     - `status: "ERROR"` (other reason) $\implies$ **Red LED + Error Tone**.
   - **While Disconnected (Offline)**: If the physical connection to the Laptop is severed, the ESP32 falls back to autonomous offline operation:
     - Buffers valid taps into an in-RAM `offline_buffer`: `[{"rfid": str, "student_serial": str, "scan_time": int}]`.
     - Validates duplicates locally strictly against the current entries in its `offline_buffer`. If a card (or serial) is already in the `offline_buffer`, emits **Yellow LED + Double Beep**. If not present and card is in the local roster, emits **Green LED + Success Beep** and appends to the buffer.
   - **On Connection / Reconnection**: Upon authenticating (`CONN_ACK` with `AUTHENTICATED`), the ESP32 loads the latest session and roster from `active_session`, sequentially flushes all scans accumulated in its `offline_buffer` to the Laptop, and clears the buffer.
3. **Dynamic Incremental Roster Synchronization**:
   - Bulk roster dumps during a session (`ROSTER_UPDATED`) and client-polled roster requests (`GET_COMPACT_ROSTER`) are removed.
   - Instead, the Laptop pushes lightweight, incremental events:
     - `STUDENT_UPDATED`: Upserts a student's card associations (adds the student if absent, or replaces their registered RFIDs).
     - `STUDENT_DELETED`: Removes a student and all their associated RFIDs from the in-RAM roster.
4. **Standardized Response Statuses**: All response frames across the protocol strictly fall into three standard status strings:
   - `SUCCESS`: Operation completed successfully.
   - `ERROR`: Handshake failure, protocol validation error, or business logic rejection (with details in `reason` and `message`).
   - `AUTHENTICATED`: Successful handshake authentication.

### 1.2 Physical & Virtual Transport Mechanics
- **Transport Mediums**:
  1. **Bluetooth Low Energy (BLE - Primary Wireless Transport)**: Transparent UART GATT service (Nordic UART Service NUS profile: Service `6e400001-...`, RX `6e400002-...`, TX `6e400003-...`) using Central (Laptop) and Peripheral (ESP32 GATT Server) roles.
     - **Discovery & Connection Policy**: The ESP32 advertises the NUS service UUID without the Phone manufacturer identification marker (`0x6969` / `"source:PHONE"`). The Laptop **never automatically connects** to ESP32 devices upon detecting their BLE advertisements. Instead, discovered ESPs are listed under "Discovered Nearby ESPs" (gray badge) in the sidebar. The Laptop connects **strictly upon explicit operator click**. When disconnected manually via the UI (`✕`), the ESP connection drops cleanly and returns to the discovered list without auto-reconnecting.
  2. **Serial Connection (USB Hardware Transport)**: Silicon Labs CP2102 or CH340 USB-to-UART bridge running at **115200 baud**, 8 data bits, no parity, 1 stop bit (8-N-1). Enabled via `--serial` CLI flag or `ENABLE_SERIAL=true` in `.env`.
  3. **TCP Socket Bridge (Testing & Emulator)**: Connects to `127.0.0.1:8888` via TCP stream. Used by [`emulators/esp32_emulator.py`](file:///c:/Users/deepo/Desktop/Poli%20Stuff/An4/Sem1/ER/Attendance-Service/Desktop%20App/ignore/emulators/esp32_emulator.py).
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
All response statuses strictly adhere to the tri-state status standard:
- `AUTHENTICATED`: Successful handshake authentication (`CONN_ACK`).
- `SUCCESS`: Command or transaction executed successfully (`SCAN_ACK`, `DISCONNECT_ACK`, etc.).
- `ERROR`: Operation failed, card rejected, or handshake unauthorized. Additional diagnostic details are provided in `reason` and `message`.

```json
{
  "action": "<ACTION_ACK>",
  "status": "SUCCESS" | "ERROR" | "AUTHENTICATED",
  "reason": "DUPLICATE",
  "message": "Optional diagnostic description",
  ...<response_fields>
}
```

### 2.3 Global Error & Rejection Codes
When a request fails dispatcher validation or business rule checks, the Laptop returns `status: "ERROR"` with a specific `reason`:

| Reason Code | Scenario | Microcontroller Feedback |
| :--- | :--- | :--- |
| `UNAUTHORIZED` | Invalid HMAC token or unrecognized device type in `CONN_REQ` | Halts; red LED remains solid |
| `DUPLICATE` | Student has already checked into this session | Yellow LED + Double Beep |
| `UNREGISTERED` | Card UID not mapped to any student serial | Red LED + Error Beep |
| `NO_ACTIVE_SESSION` | Scan submitted while scanner or server is Idle | Red LED + Error Beep |
| `Invalid timestamp` | Scan timestamp is earlier than session `started_at` (live `SCAN`) | Red LED + Error Tone |
| `INVALID_TIMESTAMP` | At least one scan in `BUFFER_FLUSH` has a timestamp earlier than session `started_at` | Red LED + Error Tone |
| `LATE_REJECTED` | Scan occurred after session `scheduled_end` | Red LED + Long Error Tone |
| `ERROR` | Malformed JSON or unhandled internal backend exception | Red LED + Error Tone |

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
| `roster` | `array[object]` | Compact roster list: `[{"rfid": "CARD-001", "serial": "202401"}, ...]`. Contains strictly card UID and student serial (zero PII). |

> [!IMPORTANT]
> The `active_session` dictionary does **not** include an `attendances` list. While connected, the ESP32 does not track attendances in RAM.

##### Failure Response (`action: "CONN_ACK"`, `status: "ERROR"`):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CONN_ACK"` |
| `status` | `string` | `"ERROR"` |
| `message` | `string` | `"UNAUTHORIZED"` |

#### Microcontroller Behavior on Handshake
- **On `AUTHENTICATED` with active session**:
  1. Loads `roster` into in-RAM lookup table (`self.roster[rfid] = serial`).
  2. Stores `active_session` and `last_session_id`.
  3. If `offline_buffer` contains scans from a prior offline period, flushes all buffered scans sequentially to the Laptop.
  4. Emits a double ready chime (Green LED flash).
- **On `AUTHENTICATED` with `active_session: null`**:
  1. Sets `active_session = None`.
  2. If `offline_buffer` has entries, flushes them using `last_session_id`.
  3. Enters **Idle Mode** (slow pulsing blue/white LED), awaiting remote session selection (`START_SESSION`).
- **On `ERROR` (`UNAUTHORIZED`)**: ESP32 blinks red LED rapidly and halts.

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
    ]
  }
}
```

---

### 3.2 `SCAN` (Live RFID Card Tap Ingestion)

#### Description
Submits an RFID scan event directly to the Laptop backend for database recording, UI dashboard display, and cross-device propagation.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"SCAN"` | Must be exactly `"SCAN"`. |
| `rfid` | `string` | **Yes** | — | Scanned RFID card UID (e.g. `"CARD-001"`). |
| `session_id` | `string` \| `null` | No | Current server selection | Target session UUID (or `last_session_id`). |
| `student_serial` | `string` \| `null` | No | Server resolves via card | Student serial if resolved locally from in-RAM roster. |
| `scan_time` | `integer` | No | Server current epoch | Unix epoch timestamp when card tapped. Note: For live `SCAN` requests arriving at the Laptop, the server authoritatively overwrites `scan_time` to the current system epoch (`time.time()`), preventing uncalibrated microcontroller clocks from corrupting records. |
| `source` | `string` | No | `"ESP32"` | Origin identifier. Must be `"ESP32"`. |

#### Accepted Responses (`action: "SCAN_ACK"`)
The response status is strictly `"SUCCESS"` or `"ERROR"`:

| Status | Reason | Additional Fields | Description | Microcontroller Feedback |
| :--- | :--- | :--- | :--- | :--- |
| `SUCCESS` | — | `student_name`, `student_serial`, `scan_time`, `session_id`, `attendance_id` | Check-in recorded in master SQLite DB. | Green LED + Success Beep |
| `ERROR` | `DUPLICATE` | `student_name`, `student_serial`, `message` | Student has already checked into this session. | Yellow LED + Double Beep |
| `ERROR` | `UNREGISTERED` | `rfid`, `message` | Card UID is not assigned to any registered student. | Red LED + Error Beep |
| `ERROR` | `Invalid timestamp` | `session_id`, `scan_time`, `message` | Scan timestamp is earlier than session `started_at`. | Red LED + Error Tone |
| `ERROR` | `LATE_REJECTED` | `session_id`, `scan_time`, `message` | Scan occurred after session `scheduled_end`. | Red LED + Error Tone |
| `ERROR` | `NO_ACTIVE_SESSION`| `message` | No active session selected on server or scanner. | Red LED + Error Beep |
| `ERROR` | `ERROR` | `message` | Internal backend error. | Red LED |

#### Wire Example (First-Time Valid Scan)
**Request (ESP32 $\to$ Laptop):**
```json
{
  "action": "SCAN",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "rfid": "CARD-002",
  "student_serial": "202402",
  "scan_time": 1700001500,
  "source": "ESP32"
}
```

**Response (Laptop $\to$ ESP32):**
```json
{
  "action": "SCAN_ACK",
  "status": "SUCCESS",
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
  "student_serial": "202402",
  "scan_time": 1700001530,
  "source": "ESP32"
}
```

**Response (Laptop $\to$ ESP32):**
```json
{
  "action": "SCAN_ACK",
  "status": "ERROR",
  "reason": "DUPLICATE",
  "student_name": "Bob Smith",
  "student_serial": "202402",
  "message": "Student has already been checked in for this session."
}
```

---

### 3.3 `BUFFER_FLUSH` (Batched Offline Scan Ingestion)

#### Description
When disconnected from the Laptop PC, the ESP32 operates autonomously:
1. Card taps are checked against the in-RAM `roster` (`card_uid` $\to$ `student_serial`).
2. Taps are deduplicated locally against the current entries in `offline_buffer`.
3. If already buffered: emits **Yellow LED + Double Beep** (duplicate).
4. If valid and not yet buffered: emits **Green LED + Success Beep** and appends to `offline_buffer`:
   `{"student_serial": str, "scan_time": int}`.
5. When the connection is re-established and authenticated, the ESP32 transmits the entire accumulated buffer in a **single `BUFFER_FLUSH` packet** (Option A: compact list of `[student_serial, scan_time]` tuples), eliminating redundant message headers and round-trip ACK flooding over serial/BLE.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"BUFFER_FLUSH"` | Must be exactly `"BUFFER_FLUSH"`. |
| `session_id` | `string` \| `null` | No | Current server selection | Target session UUID (or `last_session_id`). |
| `scans` | `array[array]` | **Yes** | — | List of scans as 2-element tuples: `[["<student_serial>", <scan_time>], ...]`. |
| `source` | `string` | No | `"ESP32"` | Origin identifier. Must be `"ESP32"`. |

#### Accepted Responses (`action: "BUFFER_FLUSH_ACK"`)
| Status | Reason | Additional Fields | Description | Microcontroller Feedback |
| :--- | :--- | :--- | :--- | :--- |
| `SUCCESS` | — | `processed_count`, `accepted_count`, `duplicate_count`, `rejected_count`, `session_id` | All buffered scans evaluated and recorded in master SQLite DB. | Green LED + Success Beep |
| `ERROR` | `INVALID_TIMESTAMP` | `processed_count`, `accepted_count`, `duplicate_count`, `rejected_count`, `session_id`, `message` | At least one scan had a timestamp earlier than session `started_at`. Valid scans in the batch are still recorded in SQLite DB. | Red LED + Error Tone |
| `ERROR` | `NO_ACTIVE_SESSION` / `MALFORMED_PAYLOAD` | `message` | Missing or invalid session ID, or malformed payload. | Red LED + Error Beep |

#### Wire Example (All Scans Valid)
**Request (ESP32 $\to$ Laptop):**
```json
{
  "action": "BUFFER_FLUSH",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "source": "ESP32",
  "scans": [
    ["202404", 1700001600],
    ["202405", 1700001610]
  ]
}
```

**Response (Laptop $\to$ ESP32):**
```json
{
  "action": "BUFFER_FLUSH_ACK",
  "status": "SUCCESS",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "processed_count": 2,
  "accepted_count": 2,
  "duplicate_count": 0,
  "rejected_count": 0
}
```

#### Wire Example (Timestamp Error Encountered in Batch)
**Request (ESP32 $\to$ Laptop):**
```json
{
  "action": "BUFFER_FLUSH",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "source": "ESP32",
  "scans": [
    ["202404", 1700001600],
    ["202405", 946677961]
  ]
}
```

**Response (Laptop $\to$ ESP32):**
```json
{
  "action": "BUFFER_FLUSH_ACK",
  "status": "ERROR",
  "reason": "INVALID_TIMESTAMP",
  "message": "At least one scan was sent with a timestamp earlier than the session start timestamp.",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "processed_count": 2,
  "accepted_count": 1,
  "duplicate_count": 0,
  "rejected_count": 1
}
```

---

### 3.4 `DISCONNECT` (Graceful Connection Teardown Handshake)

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

These asynchronous push commands are transmitted by the Laptop over the serial/BLE link to configure microcontroller state in real time.

---

### 4.1 `START_SESSION` (Remote Session Activation & Provisioning)

#### Trigger
Emitted when an active session is explicitly provisioned to one or more connected ESP32 readers on the Laptop.
- **No Automatic Session Broadcast**: Creating or starting a session on the Laptop does **not** automatically push `START_SESSION` to idle ESP readers. Sessions are dispatched strictly when explicitly bound/provisioned by the operator.
- **Decoupled Multi-ESP Targeting**: Each connected ESP32 reader can independently run a different session or remain Idle.
- When $\ge 2$ ESP32 devices are connected, the desktop displays **`TargetDevicesDialog`**, allowing the operator to selectively pick which connected scanners receive and run that session.
- When an ESP connects while active sessions exist, **`ConnectEspSessionDialog`** provisions the selected session directly on connection.
- **Session Binding & Management from Sessions Tab**:
  - The Sessions tab (`SessionsView`) displays bound ESP devices directly on active session cards (`🔗 Bound: <devices>`).
  - Active session cards provide a **`Bind ESP`** (or **`Manage ESPs`**) button to open `TargetDevicesDialog` and dynamically assign/unassign connected ESP readers. Deselected ESP readers receive `END_SESSION` and revert to Idle.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"START_SESSION"` |
| `session_id` | `string` | UUID of the session to run on the scanner. |
| `display_title` | `string` | Human-readable title (e.g. `"Networks - Room PR01 (2 hours set duration)"`). |
| `scheduled_end` | `integer` | Expiration epoch timestamp (`started_at + duration * 3600`). |
| `roster` | `array[object]` | Compact list of active cards: `[{"rfid": "...", "serial": "..."}]` (zero PII). |

> [!NOTE]
> `START_SESSION` contains strictly the session details and the compact `roster`. It does **not** contain an `attendances` array, as the ESP32 does not track attendances online.

#### ESP32 Client Actions Triggered
1. Stores `active_session = {"session_id": ..., "display_title": ..., "scheduled_end": ...}`.
2. Updates `last_session_id = session_id`.
3. Populates in-memory lookup table: `self.roster = {entry["rfid"]: entry["serial"]}`.
4. Emits **Ready Chime + Brief Green Flash**, transitioning from Idle to Active scanning mode.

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
  ]
}
```

---

### 4.2 `END_SESSION` (Remote Session Termination & Device Unbinding)

#### Trigger
Emitted by the Laptop to an assigned ESP32 reader under any of the following conditions:
1. **`Unbind Session` Action from Main Tab**: The operator clicks the `Unbind Session` button on an ESP32 card in the Main tab. The Laptop sends `END_SESSION` specifically to that individual ESP32 reader to clear the session from its local RAM memory and revert it to Idle state, without terminating or unbinding the session on other ESP readers or the desktop.
2. **`Unbind ESP` Action from Sessions Tab**: The operator clicks the `Unbind ESP` button on an active session card in the Sessions tab (`SessionsView`). The Laptop sends `END_SESSION` to all ESP readers currently running that session, reverting them to Idle.
3. **Desubscription via `TargetDevicesDialog`**: When updating device assignments via `Manage ESPs`, any ESP reader that is unselected is sent `END_SESSION` to clear its active session and revert to Idle.
4. **Session Expiration**: The running session reaches its `scheduled_end` timestamp.
5. **Session Stopped / Closed**: The operator actively closes or stops the session in the desktop application (e.g. from the Main tab or Active Sessions dialog).

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"END_SESSION"` |
| `session_id` | `string` | UUID of the ended/unbound session. |

#### ESP32 Client Actions Triggered
1. Sets `last_session_id = session_id` (retains reference for any in-flight / offline taps).
2. Clears `active_session = None`.
3. Transitions status LED to **Idle Mode** (slow pulsing blue/white).
4. Sounds two low descending tones indicating the scanner is no longer accepting live check-ins.

#### Wire Example
**Laptop Push Broadcast $\to$ ESP32:**
```json
{
  "action": "END_SESSION",
  "session_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

---

### 4.3 `STUDENT_UPDATED` (Incremental Roster Upsert)

#### Trigger
Emitted when a student is registered, an existing student's RFID card is added/updated, or an RFID card is unassigned on the Laptop desktop application while the ESP32 is connected.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"STUDENT_UPDATED"` |
| `student_serial` | `string` | Student registration serial number (e.g. `"202401"`). |
| `rfids` | `array[string]` | Complete current list of RFID card UIDs assigned to this student. Contains zero PII. |

#### ESP32 Client Actions Triggered
1. **Purges Old Card Associations**: Removes any existing card mappings in `self.roster` currently pointing to `student_serial`.
2. **Maps New Card Associations**: Iterates through `rfids` and sets `self.roster[rfid.upper()] = student_serial`.
3. The scanner immediately recognizes newly assigned cards (or stops recognizing deleted cards) without requiring a power cycle or session restart.

#### Wire Example
**Laptop Push Broadcast $\to$ ESP32:**
```json
{
  "action": "STUDENT_UPDATED",
  "student_serial": "202401",
  "rfids": ["CARD-001", "CARD-001-ALT"]
}
```

---

### 4.4 `STUDENT_DELETED` (Incremental Roster Student Deletion)

#### Trigger
Emitted when a student is deleted from the Students registry tab on the Laptop desktop application while the ESP32 is connected.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"STUDENT_DELETED"` |
| `student_serial` | `string` | Student registration serial number being deleted. |

#### ESP32 Client Actions Triggered
1. Prunes all card mappings in `self.roster` where the assigned serial matches `student_serial`:
   `self.roster = {k: v for k, v in self.roster.items() if v != student_serial}`.
2. Any subsequent tap of a card formerly assigned to this student will be rejected as `UNREGISTERED` (**Red LED + Error Tone**).

#### Wire Example
**Laptop Push Broadcast $\to$ ESP32:**
```json
{
  "action": "STUDENT_DELETED",
  "student_serial": "202401"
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
    
    alt Laptop has an Active Session Selected
        PC-->>ESP: {"action": "CONN_ACK", "status": "AUTHENTICATED", "active_session": {"session_id": "S1", "display_title": "CS101", "scheduled_end": 1700007200, "roster": [...]}}
        Note over ESP: Loads in-RAM roster (Zero PII)<br/>Flashes Green LED + Double Ready Beep
    else Laptop is Idle (No Active Session)
        PC-->>ESP: {"action": "CONN_ACK", "status": "AUTHENTICATED", "active_session": null}
        Note over ESP: Enters Idle State<br/>Slow blue/white LED pulse
        
        Note over PC: Later: Operator selects session in Laptop UI
        PC->>ESP: {"action": "START_SESSION", "session_id": "S2", "display_title": "Networks", "scheduled_end": 1700010000, "roster": [...]}
        Note over ESP: Transitions to Active<br/>Flashes Green LED + Ready Beep
    end
```

---

### 5.2 Online Card Tap Sequences (Laptop Deduplication)

#### Case A: First-Time Valid Card Tap
```
[User Taps Card]
       │
       ▼
ESP32 (Online):
  Transmits SCAN to Laptop
       │
       ▼
Serial Wire (ESP32 ──► Laptop):
{"action": "SCAN", "session_id": "S1", "rfid": "CARD-001", "student_serial": "202401", "scan_time": 1700001200, "source": "ESP32"}
       │
       ▼
Laptop Backend:
  1. Validates session S1 is active
  2. Resolves student "202401"
  3. Records attendance in SQLite DB
       │
       ▼
Serial Wire (Laptop ──► ESP32):
{"action": "SCAN_ACK", "status": "SUCCESS", "student_name": "Alice Johnson", "student_serial": "202401", ...}
       │
       ▼
ESP32 Hardware Feedback:
  - GREEN LED ON (500 ms)
  - SUCCESS BEEP (2 kHz tone, 150 ms)
```

#### Case B: Duplicate Card Tap
```
[User Taps Same Card Again]
       │
       ▼
ESP32 (Online):
  Transmits SCAN to Laptop
       │
       ▼
Serial Wire (ESP32 ──► Laptop):
{"action": "SCAN", "session_id": "S1", "rfid": "CARD-001", "student_serial": "202401", "scan_time": 1700001230, "source": "ESP32"}
       │
       ▼
Laptop Backend:
  Detects duplicate attendance for student "202401" in session S1
       │
       ▼
Serial Wire (Laptop ──► ESP32):
{"action": "SCAN_ACK", "status": "ERROR", "reason": "DUPLICATE", "student_name": "Alice Johnson", "student_serial": "202401", ...}
       │
       ▼
ESP32 Hardware Feedback:
  - YELLOW LED FLASH
  - DOUBLE BEEP (short double pulses)
```

#### Case C: Unregistered Card Tap
```
[Unknown Card Tapped]
       │
       ▼
ESP32 (Online):
  Transmits SCAN to Laptop
       │
       ▼
Serial Wire (ESP32 ──► Laptop):
{"action": "SCAN", "session_id": "S1", "rfid": "UNKNOWN-99", "scan_time": 1700001300, "source": "ESP32"}
       │
       ▼
Laptop Backend:
  Card UID "UNKNOWN-99" has no assigned student in registry
       │
       ▼
Serial Wire (Laptop ──► ESP32):
{"action": "SCAN_ACK", "status": "ERROR", "reason": "UNREGISTERED", "message": "Card 'UNKNOWN-99' is not registered..."}
       │
       ▼
ESP32 Hardware Feedback:
  - RED LED FLASH (500 ms)
  - LOW ERROR TONE (400 Hz, 400 ms)
```

---

### 5.3 Offline Classroom Operation $\to$ Reconnect $\to$ Single-Packet Batch Buffer Flush

```mermaid
sequenceDiagram
    autonumber
    participant ESP as ESP32 Desk Scanner
    participant PC as Laptop Server

    Note over ESP,PC: USB cable unplugged / Disconnected state
    Note over ESP: Student 1 taps -> Green LED -> Buffers ["202401", 1700002000]
    Note over ESP: Student 1 taps again -> Yellow LED / Double Beep (detected in offline buffer!)
    Note over ESP: Student 2 taps -> Green LED -> Buffers ["202402", 1700002015]

    Note over ESP,PC: Connection re-established
    ESP->>PC: {"action": "CONN_REQ", "device_type": "ESP32", "token": "er_secure_token_2026"}
    PC-->>ESP: {"action": "CONN_ACK", "status": "AUTHENTICATED", "active_session": ...}

    Note over ESP: ESP flushes accumulated buffer in ONE single batch
    ESP->>PC: {"action": "BUFFER_FLUSH", "session_id": "S1", "source": "ESP32", "scans": [["202401", 1700002000], ["202402", 1700002015]]}
    PC-->>ESP: {"action": "BUFFER_FLUSH_ACK", "status": "SUCCESS", "session_id": "S1", "processed_count": 2, "accepted_count": 2, "duplicate_count": 0}
    Note over ESP: Buffer cleared<br/>Green LED + Success Beep
```

---

### 5.4 Multi-ESP Session Targeting & Individual Unbind Flow

```mermaid
sequenceDiagram
    autonumber
    participant ESP1 as ESP #1 (Room Scanner A)
    participant PC as Laptop Server
    participant ESP2 as ESP #2 (Room Scanner B)

    Note over ESP1,ESP2: Both ESP readers connected; ESP1 assigned S1, ESP2 assigned S2
    Note over PC: User clicks "Unbind Session" on ESP #1 card in Main tab
    PC->>ESP1: {"action": "END_SESSION", "session_id": "S1"}
    Note over ESP1: ESP #1 clears active_session from RAM
    Note over ESP1: ESP #1 enters Idle state (slow pulsing blue/white LED)
    Note over PC: Sidebar & Main tab immediately update ESP #1 status to Idle
    Note over ESP2,PC: ESP #2 remains active on Session S2 completely unaffected
```

---

## 6. Protocol Action Summary Matrix

| Action | Direction | Payload Parameters | Response Action / Status | Microcontroller / Hardware Feedback |
| :--- | :--- | :--- | :--- | :--- |
| `CONN_REQ` | ESP32 $\to$ Laptop | `token`, `device_type: "ESP32"` | `CONN_ACK` (`status: "AUTHENTICATED"` / `status: "ERROR"`) | On `AUTHENTICATED`: loads session & roster, flushes offline buffer, double ready beep; On `ERROR`: red LED lock |
| `SCAN` | ESP32 $\to$ Laptop | `rfid`, `session_id`, `student_serial`, `scan_time`, `source: "ESP32"` | `SCAN_ACK` (`status: "SUCCESS"` / `status: "ERROR"`) | `SUCCESS`: Green LED + Beep; `ERROR` (`reason: "DUPLICATE"`): Yellow LED + Double Beep; `ERROR` (other): Red LED + Error Tone |
| `BUFFER_FLUSH` | ESP32 $\to$ Laptop | `session_id`, `scans: [["serial", ts], ...]`, `source: "ESP32"` | `BUFFER_FLUSH_ACK` (`status: "SUCCESS"` / `status: "ERROR"`) | Single-packet batch ingestion of offline scans; clears local buffer on success |
| `DISCONNECT` | ESP32 $\to$ Laptop | None | `DISCONNECT_ACK` (`status: "SUCCESS"`) | Graceful teardown of serial/BLE transport connection |
| `START_SESSION` | Laptop $\to$ ESP32 | `session_id`, `display_title`, `scheduled_end`, `roster` | Fire-and-forget push command | Loads roster into RAM (no attendances); Green LED ready flash; enters Active mode |
| `END_SESSION` | Laptop $\to$ ESP32 | `session_id` | Fire-and-forget push command | Clears `active_session` from RAM; retains `last_session_id`; enters Idle mode. Triggered on timeout, session close, or operator clicking `Unbind Session`. |
| `STUDENT_UPDATED` | Laptop $\to$ ESP32 | `student_serial`, `rfids: ["CARD-...", ...]` | Fire-and-forget push command | Upserts student RFIDs in RAM roster (zero PII) |
| `STUDENT_DELETED` | Laptop $\to$ ESP32 | `student_serial` | Fire-and-forget push command | Purges all cards belonging to student from RAM roster |
