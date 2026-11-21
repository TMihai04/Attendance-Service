# Mobile Phone & Laptop Communication Protocol Specification

This document provides the definitive, exhaustive specification for the bidirectional communication protocol between the **Mobile Phone Application** (or `emulators/phone_emulator.py`) and the **Laptop Desktop Application** (`main.py` / `backend/app.py`).

---

## 1. Architecture & Transport Layer

```mermaid
sequenceDiagram
    autonumber
    participant Phone as Mobile Phone App / Emulator
    participant Port as Serial Worker / TCP Bridge (8888)
    participant Disp as ActionDispatcher
    participant Serv as Backend Services (Session, Sync, Attendance, etc.)
    participant Bus as EventBus / SQLite DB

    Note over Phone,Port: Transport: Newline-Delimited JSON over Serial/TCP
    Phone->>Port: CONN_REQ (HMAC Token + Device Type + Device ID)
    Port->>Disp: dispatch(CONN_REQ)
    Disp->>Serv: Validate HMAC & Device Type
    Serv-->>Disp: Authenticated / Unauthorized
    Disp-->>Port: CONN_ACK payload
    Port-->>Phone: {"action": "CONN_ACK", "status": "AUTHENTICATED", "device_type": "PHONE", "token": "..."}
    
    opt Optional Live Broadcast Subscription
        Phone->>Port: {"action": "AUTO_SYNC_ON"}
        Port-->>Phone: {"action": "AUTO_SYNC_ACK", "status": "SUCCESS", "auto_sync": true}
    end

    Note over Phone,Port: Established Channel - Ready for 2-Phase Sync & Remote Control
    Phone->>Port: SYNC_PUSH (Device ID + Offline Scans + Mod Entries)
    Port->>Disp: dispatch(SYNC_PUSH)
    Disp->>Serv: SyncService.process_sync_push() (Updates SyncedDevices)
    Serv-->>Disp: SYNC_REPLY (Server Updates + Tombstones + Full Resync Flag if Stale)
    Disp-->>Phone: {"action": "SYNC_REPLY", ...}

    Phone->>Port: DELETE_ACK (Device ID + Confirmed Tombstone IDs)
    Port->>Disp: dispatch(DELETE_ACK)
    Disp->>Serv: SyncService.process_delete_ack() (Purges tombstones older than 30d active min_sync)
    Serv->>Bus: SyncCompletedEvent
    Disp-->>Phone: {"status": "SUCCESS", "purged_count": N}
```

### 1.1 Physical & Virtual Transport Mechanics
- **Transport Mediums**:
  1. **Bluetooth Low Energy (BLE - Primary Production Transport)**: Transparent UART GATT service (Nordic UART Service NUS profile: Service `6e400001-...`, RX `6e400002-...`, TX `6e400003-...`) using Central (Laptop) and Peripheral (Phone GATT Server) roles. See [`BLE_setup.md`](BLE_setup.md) for full architectural details and Kotlin implementation.
  2. **TCP Socket Bridge (Development & Emulator)**: Connects to `127.0.0.1:8888` via TCP stream. Used by `emulators/phone_emulator.py` without requiring virtual COM port drivers or Bluetooth dongles.
  3. **Serial Connection**: Standard COM port (`COMx` on Windows, `/dev/ttyUSBx` or `/dev/rfcommx` on Linux) at **115200 baud**, 8 data bits, no parity, 1 stop bit (8-N-1).
- **Line Framing**: Every message is serialized as a single UTF-8 encoded **JSON object terminated by a single newline character (`\n`)**.
- **Pre-Handshake Silent Gating**:
  - Before a valid `CONN_REQ` is processed and authenticated, the Laptop silently discards any incoming traffic (protecting against bootloader noise, pairing garbage, or unauthorized clients).
  - Unauthenticated requests do not receive error responses, preventing credential harvesting.
- **Shared Secret / Authentication Token**:
  - Validated using constant-time string comparison (`hmac.compare_digest`).
  - System default token: `"er_secure_token_2026"`.

---

## 2. Global Protocol Conventions & Envelopes

### 2.1 Request Format (Client $\to$ Server or Server $\to$ Client)
Every request payload is a JSON object containing at minimum the `action` string:
```json
{
  "action": "<ACTION_NAME>",
  ...<payload_parameters>
}
```

### 2.2 Response Format
Responses contain at minimum a `status` field:
- `SUCCESS` / `OK` / `AUTHENTICATED`: Request completed successfully.
- `ERROR` / `UNAUTHORIZED` / `DUPLICATE` / `LATE_REJECTED` / `UNREGISTERED` / `NO_ACTIVE_SESSION`: Structured error conditions.

```json
{
  "status": "SUCCESS",
  "message": "Optional human-readable diagnostic message",
  ...<response_fields>
}
```

### 2.3 Global Error Schema
When a request fails dispatcher validation, the Laptop replies with:
```json
{
  "status": "ERROR",
  "message": "Detailed description of validation failure or internal error"
}
```

Common error scenarios:
| Status | Scenario | Example Message |
| :--- | :--- | :--- |
| `ERROR` | Missing required `action` field | `"Missing required 'action' field."` |
| `ERROR` | Unknown/unsupported action | `"Unsupported or unknown action: 'UNKNOWN_CMD'."` |
| `ERROR` | Malformed JSON syntax | `"Malformed JSON: Expecting value: line 1 column 1 (char 0)"` |
| `ERROR` | Missing mandatory parameters | `"Missing 'class_id' in START_SESSION request."` |
| `UNAUTHORIZED` | Invalid token or missing device type | Returned inside `CONN_ACK` envelope with zero data leakage |

---

## 3. Phone $\to$ Laptop Requests

This section documents all commands initiated by the Mobile Phone and sent to the Laptop.

---

### 3.1 `CONN_REQ` (Connection & Authentication Handshake)

#### Description
Initiates device authentication upon opening the connection port. Gated by the Laptop until verified.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"CONN_REQ"` | Must be exactly `"CONN_REQ"`. |
| `token` | `string` | **Yes** | — | Device authentication token (`"er_secure_token_2026"`). |
| `device_type` | `string` | **Yes** | — | Device identifier. Must be `"PHONE"`. |
| `device_id` | `string` | No | Hardware address / Port | Client device UUID / name for identification. |

#### Accepted Responses
##### Success Response (`action: "CONN_ACK"`, `status: "AUTHENTICATED"`):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CONN_ACK"` |
| `status` | `string` | `"AUTHENTICATED"` |
| `token` | `string` | Echoes back the authenticated token. |
| `device_type` | `string` | Echoes back `"PHONE"`. |

> [!NOTE]
> **Decoupled Authentication & Minimal `CONN_ACK`**: In this architecture, authentication is strictly decoupled from data transmission. To prevent BLE packet fragmentation and bandwidth overhead, `CONN_ACK` for Mobile Phones contains **zero** session data (no `active_sessions`, no `selected_session_id`). The Phone is responsible for initiating a `SYNC_PUSH` if it needs to exchange database deltas, or querying `GET_ACTIVE_SESSIONS` if it needs to inspect server sessions.

##### Failure Response (`action: "CONN_ACK"`, `status: "UNAUTHORIZED"`):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CONN_ACK"` |
| `status` | `string` | `"UNAUTHORIZED"` |

#### Further Requests / Next Actions Triggered
- **On `AUTHENTICATED`**: The Phone is authenticated. It can trigger **Phase 1 Synchronization (`SYNC_PUSH`)** to reconcile offline logs, and optionally send `AUTO_SYNC_ON` to subscribe to real-time events.
- **On `UNAUTHORIZED`**: The Phone halts communication and prompts the user or retries with the correct token.

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{"action": "CONN_REQ", "token": "er_secure_token_2026", "device_type": "PHONE", "device_id": "Pixel-8-Pro"}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "CONN_ACK",
  "status": "AUTHENTICATED",
  "token": "er_secure_token_2026",
  "device_type": "PHONE"
}
```

**Next Follow-up Request (Phone $\to$ Laptop):**
```json
{
  "action": "SYNC_PUSH",
  "device_id": "Pixel-8-Pro",
  "device_name": "Pixel 8 Pro (Teacher Room 101)",
  "last_sync_timestamp": 1700000000,
  "sessions": [
    {
      "session_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
      "class_id": "c7a10001-0000-0000-0000-000000000002",
      "started_at": 1700000000,
      "scheduled_end": 1700007200,
      "created_at": 1700000000,
      "updated_at": 1700007200
    }
  ],
  "attendances": [
    {
      "session_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
      "rfid": "CARD-401",
      "student_serial": "100401",
      "scan_time": 1700003700
    }
  ],
  "students": [
    {
      "student_serial_number": "100401",
      "student_name": "Filip M",
      "faculty": "AC",
      "rfids": ["CARD-401", "CARD-BACKUP-401"],
      "created_at": 1700000000,
      "updated_at": 1700003600
    }
  ]
}
```

---

### 3.2 `SYNC_PUSH` (2-Phase Synchronization - Phase 1)

#### Description
Sends all buffered offline closed sessions, attendances, and student records (unified array for both new offline student registrations and profile updates with multi-card association) from the Phone to the Laptop. In return, receives master server reference entity deltas (`Subjects`, `Classes`, `Students`, `RFIDs`), tombstones to delete, and aggregated student attendance metrics. Note that Laptop sessions and raw attendances are **never** pushed to the Phone.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"SYNC_PUSH"` | Must be exactly `"SYNC_PUSH"`. |
| `device_id` | `string` | No | Hardware address / Port | Client device identifier for multi-device sync and tombstone tracking. |
| `device_name` | `string` | No | `null` | Optional human-readable device model / alias. |
| `last_sync_timestamp` | `integer` | No | `0` | Unix timestamp of previous sync. Laptop returns records modified after this time. |
| `sessions` | `array[object]` | No | `[]` | Completed/closed sessions created on the phone: `[{"session_id": "<id>", "class_id": "<cid>", "started_at": <epoch>, "scheduled_end": <epoch>, "created_at": <epoch>, "updated_at": <epoch>}]`. |
| `attendances` | `array[object]` | No | `[]` | Scans recorded in closed sessions: `[{"session_id": "<id>", "rfid": "<tag>", "student_serial": "<serial>", "scan_time": <epoch>}]`. Accepts `rfid` / `scanned_rfid` and `student_serial` / `student_serial_number`. |
| `students` | `array[object]` | No | `[]` | Unified array of student models for both new offline registrations and profile edits: `[{"student_serial_number": "<id>", "student_name": "<name>", "faculty": "<fac>", "rfids": ["<tag1>", "<tag2>"], "created_at": <epoch>, "updated_at": <epoch>}]`. Multi-card associations supported via `rfids` list (with fallback to single `rfid` string). Evaluated with First-Write-Wins on RFIDs and Last-Write-Wins on profile fields. |
| `modified_entries` | `object` | No | `{}` | *Legacy backward-compatibility fallback:* Container for modified records: `{"students": [...]}`. |
| `new_students` | `array[object]` | No | `[]` | *Legacy backward-compatibility fallback:* Offline student registrations: `[{"rfid": "<tag>", "student_serial_number": "<id>", "student_name": "<name>", "faculty": "<fac>", "registered_at": <epoch>}]`. |

#### Accepted Responses
##### Success Response (`action: "SYNC_REPLY"`, `status: "SUCCESS"`):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SYNC_REPLY"` |
| `status` | `string` | `"SUCCESS"` |
| `server_timestamp` | `integer` | Current Unix epoch on the Laptop. Used by Phone as its next `last_sync_timestamp`. |
| `sessions_accepted` | `integer` | Count of offline sessions successfully ingested into master database. |
| `attendances_accepted` | `integer` | Count of offline scans successfully stored in master database. |
| `rejected_registrations` | `array[object]` | Registrations rejected because RFID already belonged to another student: `[{"rfid": "...", "student_serial": "...", "reason": "..."}]`. |
| `dropped_attendances` | `array[object]` | Scans dropped due to late scan rejection (`scan_time > scheduled_end`) or invalid session ID. |
| `server_updates` | `object` | Contains reference entities modified on server: `subjects`, `classes`, `students`, `rfids`. |
| `tombstones_to_delete` | `object` | IDs flagged as `pending_delete`: `{"subjects": [...], "classes": [...], "students": [...], "rfids": [...]}`. |
| `attendance_metrics` | `object` | Student attendance counts per subject and class type: `{"<serial>": {"<subject>": {"course": X, "lab": Y, "seminar": Z}}}`. |
| `full_resync_required` | `boolean` | *Optional.* Flagged `true` if device has not synced in $> 30$ days (or is unknown). Indicates older tombstones were purged; phone should clear its mirror and re-populate. |

#### Further Requests / Next Actions Triggered
- Upon receiving `SYNC_REPLY`, the Phone:
  1. If `full_resync_required` is `true`, clears local reference mirror tables.
  2. Applies `server_updates` (`Subjects`, `Classes`, `Students`, `RFIDs`) to its local SQLite database.
  3. Stores `attendance_metrics` locally to show student attendance progress offline.
  4. **Purges synced closed sessions and attendances** from its local database (active sessions stay open).
  5. Displays any `rejected_registrations` warnings to the user.
  6. **Sends Phase 2 `DELETE_ACK`** to confirm tombstone deletion.

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "SYNC_PUSH",
  "device_id": "Pixel-8-Pro",
  "device_name": "Pixel 8 Pro (Teacher Room 101)",
  "last_sync_timestamp": 1700000000,
  "sessions": [
    {
      "session_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
      "class_id": "c7a10001-0000-0000-0000-000000000002",
      "started_at": 1700000000,
      "scheduled_end": 1700007200,
      "created_at": 1700000000,
      "updated_at": 1700007200
    }
  ],
  "attendances": [
    {
      "session_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
      "rfid": "CARD-401",
      "student_serial": "100401",
      "scan_time": 1700003700
    },
    {
      "session_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
      "rfid": "CARD-402",
      "student_serial": "100402",
      "scan_time": 1700003750
    }
  ],
  "students": [
    {
      "student_serial_number": "100401",
      "student_name": "Filip M",
      "faculty": "AC",
      "rfids": ["CARD-401", "CARD-BACKUP-401"],
      "created_at": 1700000000,
      "updated_at": 1700003600
    },
    {
      "student_serial_number": "100555",
      "student_name": "Andrei Popa",
      "faculty": "ETTI",
      "rfids": ["CARD-NEW-99"],
      "created_at": 1700003600,
      "updated_at": 1700003600
    }
  ]
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "SYNC_REPLY",
  "status": "SUCCESS",
  "server_timestamp": 1700003800,
  "sessions_accepted": 1,
  "attendances_accepted": 2,
  "dropped_attendances": [
    {
      "student_serial": "202499",
      "rfid": "CARD-LATE-99",
      "scan_time": 1700008000,
      "reason": "Scan occurred at 1700008000, after session ended at 1700007200."
    }
  ],
  "rejected_registrations": [
    {
      "rfid": "CARD-CONFLICT-01",
      "student_serial": "100777",
      "student_name": "Elena Radu",
      "reason": "RFID 'CARD-CONFLICT-01' already belongs to student Mihai Ionescu (100123)."
    }
  ],
  "server_updates": {
    "subjects": [
      {
        "subject_name": "Distributed Systems",
        "color": "#3b82f6",
        "created_at": 1700000000,
        "updated_at": 1700003800,
        "pending_delete": false
      }
    ],
    "classes": [
      {
        "class_id": "c7a10001-0000-0000-0000-000000000002",
        "subject_name": "Distributed Systems",
        "class_type": "course",
        "class_room": "PR301",
        "scheduled_start_hours": 10.0,
        "standard_duration_hours": 2.0,
        "week_parity": "all",
        "color": "#3b82f6",
        "created_at": 1700000000,
        "updated_at": 1700003800,
        "pending_delete": false
      }
    ],
    "students": [
      {
        "student_serial_number": "100123",
        "student_name": "Mihai Ionescu",
        "faculty": "AC",
        "created_at": 1700000000,
        "updated_at": 1700003800,
        "pending_delete": false
      }
    ],
    "rfids": [
      {
        "rfid": "CARD-CONFLICT-01",
        "student_serial_number": "100123",
        "created_at": 1700000000,
        "updated_at": 1700003800,
        "pending_delete": false
      }
    ]
  },
  "tombstones_to_delete": {
    "subjects": [
      "Legacy Algorithms"
    ],
    "classes": [
      "c7a10001-0000-0000-0000-000000000099"
    ],
    "students": [
      "100999"
    ],
    "rfids": [
      "CARD-EXPIRED-77"
    ]
  },
  "attendance_metrics": {
    "100401": {
      "Distributed Systems": { "course": 5, "lab": 4, "seminar": 0 },
      "Computer Networks": { "course": 3, "lab": 2, "seminar": 1 }
    },
    "100123": {
      "Distributed Systems": { "course": 6, "lab": 4, "seminar": 0 }
    }
  },
  "full_resync_required": false
}
```

**Next Follow-up Request (Phone $\to$ Laptop):**
```json
{
  "action": "DELETE_ACK",
  "device_id": "Pixel-8-Pro",
  "deleted_confirmed": {
    "subjects": [
      "Legacy Algorithms"
    ],
    "classes": [
      "c7a10001-0000-0000-0000-000000000099"
    ],
    "students": [
      "100999"
    ],
    "rfids": [
      "CARD-EXPIRED-77"
    ],
    "sessions": [
      "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d"
    ],
    "attendances": [
      "att-local-401",
      "att-local-402"
    ]
  }
}
```

---

### 3.3 `DELETE_ACK` (2-Phase Synchronization - Phase 2)

#### Description
Informs the Laptop that the Phone has applied deletions to its local SQLite mirror. The Laptop proceeds to evaluate multi-device tombstone preservation and execute hard-delete purges on the master SQLite database.

> [!IMPORTANT]
> **Multi-Device Tombstone Preservation & 30-Day Eviction**:
> The Laptop tracks all active mobile devices in a `SyncedDevices` database table. When a device sends `DELETE_ACK`, the Laptop does **not** immediately hard-delete tombstones globally. Instead, it computes `min_sync`: the earliest sync timestamp across all devices active within the last 30 days (`now - 30 * 86400`).
> Only tombstones with `updated_at <= min_sync` are purged from the database. If another active device has not synced since the tombstone was created, the tombstone remains preserved on the Laptop so that device will receive it. Abandoned or stale devices ($>30$ days offline) are automatically evicted from the `min_sync` calculation so they never block garbage collection indefinitely.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"DELETE_ACK"` | Must be exactly `"DELETE_ACK"`. |
| `device_id` | `string` | No | Hardware address / Port | Client device identifier for multi-device sync and tombstone tracking. |
| `deleted_confirmed` | `object` \| `array[string]` | **Yes** | — | Confirmed purged IDs: structured dict (`{"students": [...], "rfids": [...], "classes": [...], "sessions": [...], "attendances": [...]}`) or a flat list of ID strings. |

#### Accepted Responses (`action: "DELETE_ACK"`)
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"DELETE_ACK"` |
| `status` | `string` | `"SUCCESS"` |
| `purged_count` | `integer` | Count of records permanently purged from SQLite across all active devices. |
| `message` | `string` | E.g., `"Successfully purged N confirmed tombstone(s)."` |

#### Further Requests / Next Actions Triggered
- 2-Phase synchronization handshake is complete.
- Laptop publishes `SyncCompletedEvent`. Both devices are fully synchronized.

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "DELETE_ACK",
  "device_id": "Pixel-8-Pro",
  "deleted_confirmed": {
    "subjects": ["Legacy Algorithms"],
    "classes": ["c7a10001-0000-0000-0000-000000000099"],
    "students": ["100999"],
    "rfids": ["CARD-999"],
    "sessions": ["9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d"],
    "attendances": ["att-old-01"]
  }
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "DELETE_ACK",
  "status": "SUCCESS",
  "message": "Successfully purged 6 confirmed tombstone(s).",
  "purged_count": 6
}
```

---

### 3.4 `AUTO_SYNC_ON` & `AUTO_SYNC_OFF` (Live Broadcast Subscription)

#### Description
Subscribes or unsubscribes the Mobile Phone from unsolicited real-time live event broadcasts published by the Laptop (`ATTENDANCE_RECORDED`, `ATTENDANCE_REMOVED`, `STUDENT_UPDATED`, `SUBJECT_UPDATED`, `SUBJECT_DELETED`, `CLASS_UPDATED`, `CLASS_DELETED`).

* **Initial Connection State**: `auto_sync_enabled = False` (quiet mode).
* **Behavior when `AUTO_SYNC_OFF`**: The Laptop **suppresses all unsolicited live event pushes** to that phone. The connection remains alive and the Laptop continues answering all direct phone requests (`SYNC_PUSH`, `START_SESSION`, `SELECT_SESSION`, etc.).
* **Behavior when `AUTO_SYNC_ON`**: The Phone joins the real-time event pub/sub pool and receives instant broadcast notifications whenever attendances are tapped or entities change on the Laptop.

#### Parameters (`AUTO_SYNC_ON`)
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"AUTO_SYNC_ON"` | Must be exactly `"AUTO_SYNC_ON"`. |

#### Parameters (`AUTO_SYNC_OFF`)
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"AUTO_SYNC_OFF"` | Must be exactly `"AUTO_SYNC_OFF"`. |

#### Accepted Responses
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"AUTO_SYNC_ACK"` |
| `status` | `string` | `"SUCCESS"` |
| `auto_sync` | `boolean` | `true` if subscribed, `false` if muted. |

#### Wire Examples
**Enable Subscription (Phone $\to$ Laptop):**
```json
{"action": "AUTO_SYNC_ON"}
```
**Response (Laptop $\to$ Phone):**
```json
{"action": "AUTO_SYNC_ACK", "status": "SUCCESS", "auto_sync": true}
```

**Disable Subscription (Phone $\to$ Laptop):**
```json
{"action": "AUTO_SYNC_OFF"}
```
**Response (Laptop $\to$ Phone):**
```json
{"action": "AUTO_SYNC_ACK", "status": "SUCCESS", "auto_sync": false}
```

---

### 3.5 `START_SESSION` (Remote Session Creation)

#### Description
Remotely opens a new active class session for a timetable class.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"START_SESSION"` | Must be exactly `"START_SESSION"`. |
| `class_id` | `string` | **Yes** | — | Target timetable class UUID. |
| `duration_hours` | `float` | No | `2.0` | Session duration in hours. If omitted, uses class's `standard_duration_hours`. |

#### Accepted Responses (`action: "START_SESSION"`)
##### Success:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"START_SESSION"` |
| `status` | `string` | `"SUCCESS"` |
| `session_id` | `string` | Newly created session UUID. |
| `class_id` | `string` | Timetable class UUID. |
| `started_at` | `integer` | Session start epoch timestamp. |
| `scheduled_end` | `integer` | Scheduled expiration epoch timestamp (`started_at + duration * 3600`). |
| `display_title` | `string` | E.g., `"Operating Systems - Room ED03 (2 hours set duration)"`. |

##### Failure:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"START_SESSION"` |
| `status` | `string` | `"ERROR"` |
| `message` | `string` | Error detail (e.g. `"Class with ID 'xyz' does not exist."`). |

#### Further Requests / Next Actions Triggered
- If no active session was currently selected, the Laptop auto-selects this new session for connected ESP32 desk scanners.
- Laptop pushes `START_SESSION` (with compact roster and existing attendances) to physical ESP32 desk scanner(s).
- Note: Outbound session selection broadcasts are **not** sent to Phone clients; Mobile Phones operate autonomously and sync their local session logs during `SYNC_PUSH`.

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "START_SESSION",
  "class_id": "c7a10001-0000-0000-0000-000000000002",
  "duration_hours": 2.0
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "START_SESSION",
  "status": "SUCCESS",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "class_id": "c7a10001-0000-0000-0000-000000000002",
  "started_at": 1700000000,
  "scheduled_end": 1700007200,
  "display_title": "Operating Systems - Room ED03 (2 hours set duration)"
}
```

---

### 3.6 `SELECT_SESSION` (Remote Session Selection & Target Switch)

#### Description
Selects or unselects the active session target for real-time ESP32 scans.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"SELECT_SESSION"` | Must be exactly `"SELECT_SESSION"`. |
| `session_id` | `string` \| `null` | **Yes** | — | Session UUID to select, or `null` to clear active selection. |
| `timestamp` | `integer` | No | Current epoch | Timestamp of the selection event (used for LWW). |

#### Accepted Responses (`action: "SELECT_SESSION"`)
##### Success (Selecting):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SELECT_SESSION"` |
| `status` | `string` | `"SUCCESS"` |
| `session_id` | `string` | Selected session UUID. |
| `selected_at` | `integer` | Selection timestamp. |
| `display_title` | `string` | Display name of the selected session. |

##### Success (Unselecting / Clearing):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SELECT_SESSION"` |
| `status` | `string` | `"SUCCESS"` |
| `selected_session_id` | `null` | Confirms session target is cleared. |
| `selected_at` | `integer` | Unselection timestamp. |

##### Failure:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SELECT_SESSION"` |
| `status` | `string` | `"ERROR"` |
| `message` | `string` | E.g., `"Cannot select session '...': session is expired, closed, or does not exist."` |

#### Further Requests / Next Actions Triggered
- Laptop updates active session target and provisions connected ESP32 desk scanner(s) with `START_SESSION` and compact roster.
- If unselecting, Laptop emits `SessionUnselectedEvent` and transitions assigned ESP32 desk scanners to Idle mode via `END_SESSION` (`{"action": "END_SESSION", "session_id": "..."}`), clearing their RAM memory.

#### Wire Example (Select)
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "SELECT_SESSION",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "timestamp": 1700001200
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "SELECT_SESSION",
  "status": "SUCCESS",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "selected_at": 1700001200,
  "display_title": "Operating Systems - Room ED03 (2 hours set duration)"
}
```

#### Wire Example (Unselect)
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "SELECT_SESSION",
  "session_id": null,
  "timestamp": 1700001500
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "SELECT_SESSION",
  "status": "SUCCESS",
  "selected_session_id": null,
  "selected_at": 1700001500
}
```

---

### 3.7 `CLOSE_SESSION` / `END_SESSION` (Remote Session Closure)

#### Description
Terminates an active session immediately by updating `scheduled_end = now()`. Accepts either `CLOSE_SESSION` or `END_SESSION`.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"CLOSE_SESSION"` or `"END_SESSION"` | Action identifier. |
| `session_id` | `string` | **Yes** | — | UUID of the session to terminate. |

#### Accepted Responses (`action: "CLOSE_SESSION"`)
##### Success:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CLOSE_SESSION"` |
| `status` | `string` | `"SUCCESS"` |
| `session_id` | `string` | Closed session UUID. |

##### Failure:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CLOSE_SESSION"` |
| `status` | `string` | `"ERROR"` |
| `message` | `string` | E.g., `"Session 'xyz' not found or already closed."` |

#### Further Requests / Next Actions Triggered
- Laptop broadcasts `END_SESSION` (`{"action": "END_SESSION", "session_id": "..."}`) to all ESP32 desk scanner(s) running that session, clearing their local RAM memory and resetting them to Idle mode.
- In the desktop application, the left sidebar and Main tab connected ESP lists immediately revert the readers' status from active to `Idle`.
- **Fallback Selection Trigger**: If the terminated session was the currently selected target, the Laptop automatically selects the remaining active session with the **soonest scheduled end time**, or clears the selection if no sessions remain active.

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "CLOSE_SESSION",
  "session_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "CLOSE_SESSION",
  "status": "SUCCESS",
  "session_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

---

### 3.8 `REOPEN_SESSION` (Remote Session Extension / Reopening - Permanently Disabled)

#### Description
> [!IMPORTANT]
> **Permanently Disabled**: In accordance with the system integrity constraints, reopening previously ended or expired sessions is permanently disabled. Any attempt to invoke this action receives an immediate structured error response.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"REOPEN_SESSION"` | Must be exactly `"REOPEN_SESSION"`. |
| `session_id` | `string` | **Yes** | — | UUID of the closed/expired session. |
| `additional_hours` | `float` | No | `0.5` | Requested extension (ignored). |

#### Accepted Responses (`action: "REOPEN_SESSION"`)
##### Always Rejected (`status: "ERROR"`):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"REOPEN_SESSION"` |
| `status` | `string` | `"ERROR"` |
| `message` | `string` | `"Reopening sessions is permanently disabled."` |

#### Further Requests / Next Actions Triggered
- None. The request is rejected without modifying session state.

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "REOPEN_SESSION",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "additional_hours": 1.0
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "REOPEN_SESSION",
  "status": "ERROR",
  "message": "Reopening sessions is permanently disabled."
}
```

---

### 3.9 `SCAN` (Live Attendance Ingestion)

#### Description
Submits an RFID scan directly to the Laptop in real time.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"SCAN"` | Must be exactly `"SCAN"`. |
| `rfid` | `string` | **Yes** | — | Scanned RFID card UID (e.g. `"CARD-101"`). |
| `session_id` | `string` \| `null` | No | Current server selection | Target session UUID. |
| `student_serial` | `string` \| `null` | No | Looked up on server | Student serial number if resolved locally on phone. |
| `scan_time` | `integer` \| `null` | No | Server current epoch | Unix epoch timestamp when card tapped. |
| `source` | `string` | No | `"ESP32"` | Source identifier (`"PHONE"`). |

#### Accepted Responses (`action: "SCAN_ACK"`)
| Status | Additional Fields | Description |
| :--- | :--- | :--- |
| `OK` | `student_name`, `student_serial`, `scan_time`, `session_id`, `attendance_id` | Check-in recorded successfully. |
| `DUPLICATE` | `student_name`, `student_serial`, `message` | Student has already checked in for this session. |
| `LATE_REJECTED` | `session_id`, `scan_time`, `message` | Scan occurred after session `scheduled_end`. |
| `UNREGISTERED` | `rfid`, `message` | Card UID is not assigned to any registered student. |
| `NO_ACTIVE_SESSION`| `message` | No target session provided and no active target selected on server. |
| `ERROR` | `message` | General error message. |

#### Further Requests / Next Actions Triggered
- On `OK`: Laptop publishes `ScanReceivedEvent` and broadcasts `ATTENDANCE_RECORDED` to all connected devices (Phone, ESP32).
- Phone updates its local `Phone_Attendances` table.

#### Wire Example (Successful Scan)
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "SCAN",
  "rfid": "CARD-001",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "scan_time": 1700002000,
  "source": "PHONE"
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "SCAN_ACK",
  "status": "OK",
  "student_name": "Alice Johnson",
  "student_serial": "202401",
  "scan_time": 1700002000,
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "attendance_id": "att-alice-001"
}
```

**Next Follow-up Notification (Laptop $\to$ Phone Outbound Broadcast):**
```json
{
  "action": "ATTENDANCE_RECORDED",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "student_serial": "202401",
  "rfid": "CARD-001",
  "student_name": "Alice Johnson",
  "faculty": "Computer Science",
  "scan_time": 1700002000,
  "source": "PHONE"
}
```

---

### 3.10 `REGISTER_STUDENT` (Live Student Card Registration)

#### Description
Registers a new student profile or assigns an additional RFID card to an existing student. **Only permitted while online/connected** to prevent card collisions.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"REGISTER_STUDENT"` | Must be exactly `"REGISTER_STUDENT"`. |
| `rfid` | `string` | **Yes** | — | RFID card UID. |
| `student_serial_number` | `string` | **Yes** | — | Unique student registration serial (or `student_serial`). |
| `student_name` | `string` | **Yes** | — | Student's full name. |
| `faculty` | `string` | **Yes** | — | Faculty / Department. |

#### Accepted Responses (`action: "REGISTER_STUDENT"`)
##### Success:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"REGISTER_STUDENT"` |
| `status` | `string` | `"SUCCESS"` |
| `message` | `string` | `"Student card registered successfully."` |
| `student` | `object` | Registered student record: `{"student_serial_number": "...", "student_name": "...", "faculty": "..."}`. |
| `rfid` | `string` | Registered RFID card UID. |

##### Card Already Registered to this Student:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"REGISTER_STUDENT"` |
| `status` | `string` | `"ALREADY_REGISTERED"` |
| `message` | `string` | `"This RFID card is already assigned to this student."` |
| `student` | `object` | Student details. |

##### Collision / Card Bound to Another Student:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"REGISTER_STUDENT"` |
| `status` | `string` | `"ERROR"` |
| `message` | `string` | `"RFID is already assigned to another student: <Name> (<Serial>)."` |

#### Further Requests / Next Actions Triggered
- On `SUCCESS`: Laptop publishes `StudentRegisteredEvent`.
- Laptop pushes `STUDENT_UPDATED` broadcast to Phone and `ROSTER_UPDATED` to ESP32.
- Phone updates local `Phone_Students` and `Phone_RFIDs` tables.

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "REGISTER_STUDENT",
  "rfid": "CARD-888",
  "student_serial_number": "202488",
  "student_name": "David Miller",
  "faculty": "Robotics"
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "REGISTER_STUDENT",
  "status": "SUCCESS",
  "message": "Student card registered successfully.",
  "student": {
    "student_serial_number": "202488",
    "student_name": "David Miller",
    "faculty": "Robotics",
    "created_at": 1700000000,
    "updated_at": 1700000000,
    "pending_delete": false
  },
  "rfid": "CARD-888"
}
```

**Next Follow-up Notification (Laptop $\to$ Phone Outbound Broadcast):**
```json
{
  "action": "STUDENT_UPDATED",
  "rfid": "CARD-888",
  "student_serial": "202488",
  "student_name": "David Miller",
  "faculty": "Robotics"
}
```

---

### 3.11 `GET_SELECTED_SESSION` (Query Active Target Session)

#### Description
Queries the current active session designated for RFID attendance scans.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"GET_SELECTED_SESSION"` | Must be exactly `"GET_SELECTED_SESSION"`. |

#### Accepted Responses (`action: "GET_SELECTED_SESSION"`)
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"GET_SELECTED_SESSION"` |
| `status` | `string` | `"SUCCESS"` |
| `selected_session_id` | `string` \| `null` | Active session UUID or `null` if none selected. |
| `selected_at` | `integer` | Epoch timestamp of selection. |
| `display_title` | `string` \| `null` | Display name of the active session. |

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{"action": "GET_SELECTED_SESSION"}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "GET_SELECTED_SESSION",
  "status": "SUCCESS",
  "selected_session_id": "550e8400-e29b-41d4-a716-446655440000",
  "selected_at": 1700001200,
  "display_title": "Operating Systems - Room ED03 (2 hours set duration)"
}
```

---

### 3.12 `GET_ACTIVE_SESSIONS` (Query All Running Sessions)

#### Description
Returns all concurrent sessions where current time $\le$ `scheduled_end`.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"GET_ACTIVE_SESSIONS"` | Must be exactly `"GET_ACTIVE_SESSIONS"`. |

#### Accepted Responses (`action: "GET_ACTIVE_SESSIONS"`)
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"GET_ACTIVE_SESSIONS"` |
| `status` | `string` | `"SUCCESS"` |
| `active_sessions` | `array[object]` | List of session objects (`session_id`, `class_id`, `started_at`, `scheduled_end`, `set_hours`, `display_title`, `subject_name`, `class_type`, `class_room`, `color`, `is_selected`). |

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{"action": "GET_ACTIVE_SESSIONS"}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "GET_ACTIVE_SESSIONS",
  "status": "SUCCESS",
  "active_sessions": [
    {
      "session_id": "550e8400-e29b-41d4-a716-446655440000",
      "class_id": "c7a10001-0000-0000-0000-000000000002",
      "created_at": 1700000000,
      "started_at": 1700000000,
      "scheduled_end": 1700007200,
      "set_hours": 2,
      "display_title": "Operating Systems - Room ED03 (2 hours set duration)",
      "subject_name": "Operating Systems",
      "class_type": "laboratory",
      "class_room": "ED03",
      "color": "#10b981",
      "is_selected": true
    }
  ]
}
```

---

### 3.13 `SEARCH_CLASSES` (Timetable Query with Filters)

#### Description
Filters timetable classes by query terms, room, subject, type, or day of week.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"SEARCH_CLASSES"` | Must be exactly `"SEARCH_CLASSES"`. |
| `query_str` | `string` | No | `null` | Multi-field wildcard search term. |
| `subject_query` | `string` | No | `null` | Subject name filter. |
| `room_query` | `string` | No | `null` | Room name filter. |
| `class_type` | `string` | No | `null` | Class type (`"course"`, `"seminar"`, `"laboratory"`, `"project"`). |
| `day_name` | `string` | No | `null` | Day of week (`"Monday"`, `"Tuesday"`, etc.). |

#### Accepted Responses (`action: "SEARCH_CLASSES"`)
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SEARCH_CLASSES"` |
| `status` | `string` | `"SUCCESS"` |
| `classes` | `array[object]` | Array of matching class objects (`class_id`, `subject_name`, `class_type`, `class_room`, `scheduled_start_hours`, `standard_duration_hours`, `week_parity`, `color`, `day_name`, `start_time_str`). |

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "SEARCH_CLASSES",
  "subject_query": "Algorithms",
  "class_type": "course"
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "SEARCH_CLASSES",
  "status": "SUCCESS",
  "classes": [
    {
      "class_id": "c7a10001-0000-0000-0000-000000000003",
      "subject_name": "Algorithms & Data Structures",
      "class_type": "course",
      "class_room": "EC01",
      "scheduled_start_hours": 10.0,
      "standard_duration_hours": 2.0,
      "week_parity": "all",
      "color": "#ef4444",
      "day_name": "Monday",
      "start_time_str": "10:00"
    }
  ]
}
```

---

### 3.14 `SUGGEST_CLASSES` (Smart Timetable Auto-Suggestions)

#### Description
Returns timetable classes scheduled to start near the current time (within `tolerance_hours`).

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"SUGGEST_CLASSES"` | Must be exactly `"SUGGEST_CLASSES"`. |
| `tolerance_hours` | `float` | No | `1.0` | Search tolerance window in hours. |
| `current_hours` | `float` | No | Current wall clock | Hours since Monday 00:00 (for simulation). |

#### Accepted Responses (`action: "SUGGEST_CLASSES"`)
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SUGGEST_CLASSES"` |
| `status` | `string` | `"SUCCESS"` |
| `suggestions` | `array[object]` | Suggested classes with human-readable day and start time strings. |

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "SUGGEST_CLASSES",
  "tolerance_hours": 1.5
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "SUGGEST_CLASSES",
  "status": "SUCCESS",
  "suggestions": [
    {
      "class_id": "c7a10001-0000-0000-0000-000000000003",
      "subject_name": "Algorithms & Data Structures",
      "class_type": "course",
      "class_room": "EC01",
      "scheduled_start_hours": 10.0,
      "standard_duration_hours": 2.0,
      "week_parity": "all",
      "day_name": "Monday",
      "start_time_str": "10:00"
    }
  ]
}
```

---

### 3.15 `GET_COMPACT_ROSTER` (Query Compact Student-to-RFID Map)

#### Description
Retrieves a lightweight mapping of all registered RFID tags and student names.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"GET_COMPACT_ROSTER"` | Must be exactly `"GET_COMPACT_ROSTER"`. |

#### Accepted Responses (`action: "GET_COMPACT_ROSTER"`)
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"GET_COMPACT_ROSTER"` |
| `status` | `string` | `"SUCCESS"` |
| `roster` | `array[object]` | Compact list of objects: `[{"rfid": "...", "student_serial_number": "...", "student_name": "..."}]`. |

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{"action": "GET_COMPACT_ROSTER"}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "GET_COMPACT_ROSTER",
  "status": "SUCCESS",
  "roster": [
    {
      "rfid": "CARD-001",
      "student_serial_number": "202401",
      "student_name": "Alice Johnson"
    },
    {
      "rfid": "CARD-002",
      "student_serial_number": "202402",
      "student_name": "Bob Smith"
    }
  ]
}
```
      "student_serial_number": "202402",
      "student_name": "Bob Smith"
    }
  ]
}
```

---

### 3.16 `DISCONNECT` (Graceful Connection Teardown)

#### Description
Initiates a graceful client-side disconnection. When received, the Laptop sends `DISCONNECT_ACK` back to the Phone, waits ~100ms for packet transmission, and immediately severs the Link Layer connection (`LL_TERMINATE_IND`). This cleanly bypasses the 20–30s BLE supervision timeout.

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
**Request (Phone $\to$ Laptop):**
```json
{"action": "DISCONNECT"}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "DISCONNECT_ACK",
  "status": "SUCCESS"
}
```

---

## 4. Laptop $\to$ Phone Outbound Broadcasts

These asynchronous push notifications are published by the Laptop over the serial/TCP connection when backend events occur.

> [!NOTE]
> **Decoupled Session Architecture**: In the modern architecture, Laptop session selection and termination specifically control physical ESP32 desk scanners and are **not** broadcast to Mobile Phone clients. The Mobile Phone operates as an autonomous field terminal maintaining its own local session lifecycle in `Phone_ClassSessions`, which is synchronized upon closure via `SYNC_PUSH`.

> [!IMPORTANT]
> **Pub/Sub Subscription Required (`AUTO_SYNC_ON`)**:
> Outbound broadcasts are only forwarded to Mobile Phone clients that have explicitly subscribed by sending `{"action": "AUTO_SYNC_ON"}`. By default upon connection (or after sending `{"action": "AUTO_SYNC_OFF"}`), unsolicited live push notifications are suppressed for that phone, saving battery life and BLE bandwidth while still allowing all interactive request/response operations.

---

### 4.1 `ATTENDANCE_RECORDED` (Live Scan Broadcast)

#### Trigger
Emitted whenever an attendance scan is successfully recorded on Laptop UI, ESP32, or Phone.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"ATTENDANCE_RECORDED"` |
| `session_id` | `string` | Target session UUID. |
| `student_serial` | `string` | Student registration serial number. |
| `rfid` | `string` | Scanned card UID. |
| `student_name` | `string` | Full name of the attendee. |
| `faculty` | `string` | Faculty of the student. |
| `scan_time` | `integer` | Unix epoch timestamp of the check-in. |
| `source` | `string` | Origin (`"ESP32"`, `"PHONE"`, or `"MANUAL"`). |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
1. Inserts or updates record in local `Phone_Attendances` table (`ON CONFLICT DO UPDATE`).
2. Ensures student record exists in `Phone_Students`.
3. Displays live attendee toast/notification in Phone UI.

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "ATTENDANCE_RECORDED",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "student_serial": "202401",
  "rfid": "CARD-001",
  "student_name": "Alice Johnson",
  "faculty": "Computer Science",
  "scan_time": 1700002150,
  "source": "ESP32"
}
```

---

### 4.2 `STUDENT_UPDATED` (Live Profile & Card Registration Broadcast)

#### Trigger
Emitted when a new student profile is registered or an existing student's details/cards are updated on the Laptop.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"STUDENT_UPDATED"` |
| `rfid` | `string` | Assigned RFID card UID. |
| `student_serial` | `string` | Student serial number. |
| `student_name` | `string` | Updated full name. |
| `faculty` | `string` | Updated faculty. |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
1. Upserts record in local `Phone_Students` table.
2. Upserts record in local `Phone_RFIDs` table.
3. Local lookups immediately recognize the newly registered card.

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "STUDENT_UPDATED",
  "rfid": "CARD-777",
  "student_serial": "202477",
  "student_name": "Elena Rostova",
  "faculty": "Applied Electronics"
}
```

---

### 4.3 `ATTENDANCE_REMOVED` (Live Attendance Deletion Broadcast)

#### Trigger
Emitted when an attendance record is removed / deleted from the Laptop UI (Attendance tab or Sessions drawer).

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"ATTENDANCE_REMOVED"` |
| `session_id` | `string` | Target session UUID. |
| `student_serial` | `string` | Student serial number whose attendance was removed. |
| `attendance_id` | `string` | ID of the removed attendance record. |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
- Deletes the matching `(session_id, student_serial)` from `Phone_Attendances` in the local SQLite mirror.

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "ATTENDANCE_REMOVED",
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "student_serial": "202401",
  "attendance_id": "att-alice-001"
}
```

---

### 4.4 `CLASS_UPDATED` (Live Timetable Class Created/Updated Broadcast)

#### Trigger
Emitted when a new timetable class is created or updated on the Laptop.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CLASS_UPDATED"` |
| `class_id` | `string` | Timetable class UUID. |
| `subject_name` | `string` | Subject name. |
| `class_type` | `string` | Class type (`course`, `lab`, `seminar`, `project`). |
| `class_room` | `string` | Assigned room. |
| `scheduled_start_hours` | `float` | Scheduled start hours since Monday 00:00. |
| `standard_duration_hours` | `float` | Standard duration in hours. |
| `week_parity` | `string` | Parity (`all`, `odd`, `even`). |
| `color` | `string` | Hex display color code. |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
- Upserts the class into `Phone_Classes` in the local SQLite mirror, ensuring the mobile timetable stays synchronized live.

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "CLASS_UPDATED",
  "class_id": "c7a10001-0000-0000-0000-000000000005",
  "subject_name": "Machine Learning",
  "class_type": "course",
  "class_room": "PR02",
  "scheduled_start_hours": 14.0,
  "standard_duration_hours": 2.0,
  "week_parity": "all",
  "color": "#8b5cf6"
}
```

---

### 4.5 `CLASS_DELETED` (Live Timetable Class Deletion Broadcast)

#### Trigger
Emitted when a timetable class is deleted on the Laptop.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CLASS_DELETED"` |
| `class_id` | `string` | Deleted timetable class UUID. |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
- Deletes the class from `Phone_Classes` in the local SQLite mirror.

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "CLASS_DELETED",
  "class_id": "c7a10001-0000-0000-0000-000000000005"
}
```

---

### 4.6 `SUBJECT_UPDATED` (Live Subject Color Updated Broadcast)

#### Trigger
Emitted when a subject's theme color is updated on the Laptop.

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SUBJECT_UPDATED"` |
| `subject_name` | `string` | Subject name. |
| `color` | `string` | New hex theme color code. |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
- Updates the subject color in `Phone_Subjects` and cascades the new color to all matching classes in `Phone_Classes`.

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "SUBJECT_UPDATED",
  "subject_name": "Distributed Systems",
  "color": "#10b981"
}
```

---

### 4.7 `SUBJECT_DELETED` (Live Subject Deletion Broadcast)

#### Trigger
Emitted when a subject is deleted from the Laptop (cascade deleting its associated classes).

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SUBJECT_DELETED"` |
| `subject_name` | `string` | Deleted subject name. |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
- Deletes the subject from `Phone_Subjects` and cascade deletes associated classes from `Phone_Classes`.

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "SUBJECT_DELETED",
  "subject_name": "Distributed Systems"
}
```

---

## 5. End-to-End Multi-Step Conversational Workflows

### 5.1 Initial Connect $\to$ 2-Phase Synchronization Handshake

```mermaid
sequenceDiagram
    autonumber
    participant P as Mobile Phone App
    participant L as Laptop App

    Note over P,L: Step 1: Decoupled Authentication Handshake
    P->>L: {"action": "CONN_REQ", "token": "er_secure_token_2026", "device_type": "PHONE", "device_id": "Pixel-8"}
    L-->>P: {"action": "CONN_ACK", "status": "AUTHENTICATED", "token": "...", "device_type": "PHONE"}

    opt Optional Real-Time Broadcast Subscription
        P->>L: {"action": "AUTO_SYNC_ON"}
        L-->>P: {"action": "AUTO_SYNC_ACK", "status": "SUCCESS", "auto_sync": true}
    end

    Note over P,L: Step 2: Phase 1 Synchronization (Push & Pull)
    P->>L: {"action": "SYNC_PUSH", "device_id": "Pixel-8", "last_sync_timestamp": 1700000000, "sessions": [...], "attendances": [...], "modified_entries": {...}}
    L->>L: Update SyncedDevices(Pixel-8, timestamp)
    L-->>P: {"action": "SYNC_REPLY", "status": "SUCCESS", "server_timestamp": 1700001000, "sessions_accepted": 1, "attendances_accepted": 1, "server_updates": {...}, "tombstones_to_delete": {...}}

    Note over P,L: Step 3: Local Mirror Updates & Phase 2 Multi-Device Purge Confirmation
    P->>P: Apply server updates & purge local tombstones
    P->>L: {"action": "DELETE_ACK", "device_id": "Pixel-8", "deleted_confirmed": {"students": ["ST-DEL"], ...}}
    L->>L: Compute active min_sync (30d TTL); purge tombstones with updated_at <= min_sync
    L-->>P: {"status": "SUCCESS", "purged_count": 1, "message": "Successfully purged 1 confirmed tombstone(s)."}
```

#### Step-by-Step Payload Walkthrough
1. **Phone sends `CONN_REQ`**:
   ```json
   {"action": "CONN_REQ", "token": "er_secure_token_2026", "device_type": "PHONE", "device_id": "Pixel-8"}
   ```
2. **Laptop replies with minimal `CONN_ACK`**:
   ```json
   {"action": "CONN_ACK", "status": "AUTHENTICATED", "token": "er_secure_token_2026", "device_type": "PHONE"}
   ```
3. *(Optional)* **Phone enables real-time broadcasts**:
   ```json
   {"action": "AUTO_SYNC_ON"}
   ```
   **Laptop acknowledges**:
   ```json
   {"action": "AUTO_SYNC_ACK", "status": "SUCCESS", "auto_sync": true}
   ```
4. **Phone sends `SYNC_PUSH` (Phase 1)**:
   ```json
   {
     "action": "SYNC_PUSH",
     "device_id": "Pixel-8",
     "device_name": "Pixel 8 (Teacher Room 101)",
     "last_sync_timestamp": 1700000000,
     "sessions": [
       {
         "session_id": "S1",
         "class_id": "c7a10001-0000-0000-0000-000000000002",
         "started_at": 1700000000,
         "scheduled_end": 1700007200,
         "created_at": 1700000000,
         "updated_at": 1700007200
       }
     ],
     "attendances": [
       {
         "session_id": "S1",
         "rfid": "CARD-01",
         "student_serial": "202401",
         "scan_time": 1700000200
       }
     ],
     "students": [
       {
         "student_serial_number": "202401",
         "student_name": "Alice Cooper",
         "faculty": "AC",
         "rfids": ["CARD-01", "CARD-BACKUP-01"],
         "created_at": 1700000000,
         "updated_at": 1700000200
       }
     ]
   }
   ```
5. **Laptop replies with `SYNC_REPLY`**:
   ```json
   {
     "action": "SYNC_REPLY",
     "status": "SUCCESS",
     "server_timestamp": 1700001000,
     "sessions_accepted": 1,
     "attendances_accepted": 1,
     "dropped_attendances": [
       {
         "student_serial": "202499",
         "rfid": "CARD-LATE",
         "scan_time": 1700008000,
         "reason": "Scan occurred after session ended."
       }
     ],
     "rejected_registrations": [
       {
         "rfid": "CARD-CONFLICT",
         "student_serial": "202488",
         "student_name": "Bob",
         "reason": "RFID already assigned."
       }
     ],
     "server_updates": {
       "subjects": [
         {
           "subject_name": "Networks",
           "color": "#10b981",
           "created_at": 1700000000,
           "updated_at": 1700001000,
           "pending_delete": false
         }
       ],
       "classes": [
         {
           "class_id": "C1",
           "subject_name": "Networks",
           "class_type": "lab",
           "class_room": "PR01",
           "scheduled_start_hours": 12.0,
           "standard_duration_hours": 2.0,
           "week_parity": "all",
           "color": "#10b981",
           "created_at": 1700000000,
           "updated_at": 1700001000,
           "pending_delete": false
         }
       ],
       "students": [
         {
           "student_serial_number": "202401",
           "student_name": "Alice Cooper",
           "faculty": "AC",
           "created_at": 1700000000,
           "updated_at": 1700001000,
           "pending_delete": false
         }
       ],
       "rfids": [
         {
           "rfid": "CARD-01",
           "student_serial_number": "202401",
           "created_at": 1700000000,
           "updated_at": 1700001000,
           "pending_delete": false
         }
       ]
     },
     "tombstones_to_delete": {
       "subjects": ["Old Subject"],
       "classes": ["C-OLD"],
       "students": ["9999"],
       "rfids": ["CARD-OLD"]
     },
     "attendance_metrics": {
       "202401": {
         "Networks": { "course": 4, "lab": 3, "seminar": 0 }
       }
     },
     "full_resync_required": false
   }
   ```
6. **Phone purges local tombstones and sends `DELETE_ACK` (Phase 2)**:
   ```json
   {
     "action": "DELETE_ACK",
     "device_id": "Pixel-8",
     "deleted_confirmed": {
       "subjects": ["Old Subject"],
       "classes": ["C-OLD"],
       "students": ["9999"],
       "rfids": ["CARD-OLD"],
       "sessions": ["S-CLOSED"],
       "attendances": ["att-old-01"]
     }
   }
   ```
7. **Laptop checks active 30-day minimum sync timestamp, purges eligible tombstones, and confirms**:
   ```json
   {
     "status": "SUCCESS",
     "message": "Successfully purged 6 confirmed tombstone(s).",
     "purged_count": 6
   }
   ```

---

### 5.2 Remote Session Creation $\to$ Auto-Selection $\to$ Live Attendance Scan

```mermaid
sequenceDiagram
    autonumber
    participant P as Mobile Phone App
    participant L as Laptop App
    participant E as ESP32 Desk Scanner

    Note over P,L: 1. Phone asks for suggestions & starts session
    P->>L: {"action": "SUGGEST_CLASSES", "tolerance_hours": 1.0}
    L-->>P: {"action": "SUGGEST_CLASSES", "status": "SUCCESS", "suggestions": [{"class_id": "C1", "subject_name": "Networks"}]}

    P->>L: {"action": "START_SESSION", "class_id": "C1", "duration_hours": 2.0}
    L-->>P: {"action": "START_SESSION", "status": "SUCCESS", "session_id": "S2", "display_title": "Networks - Room PR01 (2 hours set duration)", "scheduled_end": 1700007200}

    Note over L,E: 2. Laptop provisions session directly to ESP32 desk scanner(s)
    L->>E: {"action": "START_SESSION", "session_id": "S2", "display_title": "Networks - Room PR01 (2 hours set duration)", "scheduled_end": 1700007200, "roster": [{"rfid": "CARD-101", "student_serial_number": "202401", "student_name": "Alice"}], "attendances": ["202401"]}

    Note over P,L: 3. Student taps card on Phone
    P->>L: {"action": "SCAN", "rfid": "CARD-101", "session_id": "S2", "scan_time": 1700001000, "source": "PHONE"}
    L-->>P: {"action": "SCAN_ACK", "status": "OK", "student_name": "Bob Smith", "student_serial": "202402"}

    par Real-Time Scan Propagation to Phone
        L->>P: {"action": "ATTENDANCE_RECORDED", "session_id": "S2", "student_serial": "202402", "rfid": "CARD-101", "student_name": "Bob Smith", "faculty": "AC", "scan_time": 1700001000, "source": "PHONE"}
    and Real-Time Scan Propagation to ESP32
        L->>E: {"action": "ATTENDANCE_RECORDED", "session_id": "S2", "student_serial": "202402", "rfid": "CARD-101", "student_name": "Bob Smith", "faculty": "AC", "scan_time": 1700001000, "source": "PHONE"}
    end
```

---

### 5.3 Offline Scans $\to$ Reconnection Reconcile $\to$ Late Scan Dropper

When the Phone is disconnected from the Laptop:
1. Scans are validated against the local `Phone_RFIDs` mirror.
2. Verified scans are queued in `Phone_OfflineScans`.
3. Unregistered cards and duplicate taps are rejected immediately on the Phone.
4. Upon reconnecting, the Phone transmits queued scans in `SYNC_PUSH`.
5. **Laptop Late Scan Filter**:
   - If a scan occurred at $T_{\text{scan}} \le T_{\text{scheduled\_end}}$, the Laptop records the scan and returns `attendances_accepted += 1`.
   - If $T_{\text{scan}} > T_{\text{scheduled\_end}}$, the scan is **dropped**, and reported in `dropped_attendances`:
     ```json
     {
       "student_serial": "202499",
       "rfid": "CARD-99",
       "scan_time": 1700008000,
       "reason": "Scan occurred at 1700008000, after session ended at 1700007200."
     }
     ```

---

## 6. Protocol Action Summary Matrix

| Action | Direction | Request Parameters | Response Action / Status | Follow-Up Action / Broadcast |
| :--- | :--- | :--- | :--- | :--- |
| `CONN_REQ` | Phone $\to$ Laptop | `token`, `device_type`, `device_id` | `CONN_ACK` (`AUTHENTICATED` / `UNAUTHORIZED`) | Minimal auth (no sessions). Phone may sync or send `AUTO_SYNC_ON` |
| `AUTO_SYNC_ON` | Phone $\to$ Laptop | — | `AUTO_SYNC_ACK` (`status: "SUCCESS"`, `auto_sync: true`) | Subscribes phone to live event broadcast stream |
| `AUTO_SYNC_OFF`| Phone $\to$ Laptop | — | `AUTO_SYNC_ACK` (`status: "SUCCESS"`, `auto_sync: false`) | Mutes unsolicited live pushes while keeping request channel open |
| `SYNC_PUSH` | Phone $\to$ Laptop | `device_id`, `last_sync_timestamp`, `sessions`, `attendances`, `students` (or legacy `modified_entries`, `new_students`) | `SYNC_REPLY` (`SUCCESS` with deltas, tombstones & `full_resync_required` if stale) | Phone updates local mirror & sends `DELETE_ACK` |
| `DELETE_ACK` | Phone $\to$ Laptop | `device_id`, `deleted_confirmed` | `DELETE_ACK` (`status: "SUCCESS"` with `purged_count`) | Evaluates 30d active min_sync, purges eligible tombstones; emits `SyncCompletedEvent` |
| `START_SESSION` | Phone $\to$ Laptop | `class_id`, `duration_hours` | `START_SESSION` (`SUCCESS` / `ERROR`, `session_id`, `display_title`) | Auto-selects for ESP32; provisions connected ESP32s |
| `SELECT_SESSION` | Phone $\to$ Laptop | `session_id`, `timestamp` | `SELECT_SESSION` (`SUCCESS` / `ERROR`, `session_id`, `display_title`) | Updates server selection; pushes `START_SESSION` to ESP32 |
| `CLOSE_SESSION` | Phone $\to$ Laptop | `session_id` | `CLOSE_SESSION` (`SUCCESS` / `ERROR`, `session_id`) | Pushes `END_SESSION` to ESP32; runs fallback selection |
| `REOPEN_SESSION` | Phone $\to$ Laptop | `session_id`, `additional_hours` | `REOPEN_SESSION` (`status: "ERROR"`) | Permanently disabled; request rejected |
| `SCAN` | Phone $\to$ Laptop | `rfid`, `session_id`, `student_serial`, `scan_time`, `source` | `SCAN_ACK` (`OK` / `DUPLICATE` / `LATE_REJECTED` / `UNREGISTERED`) | On `OK`: broadcasts `ATTENDANCE_RECORDED` to Phone & ESP32 |
| `REGISTER_STUDENT` | Phone $\to$ Laptop | `rfid`, `student_serial_number`, `student_name`, `faculty` | `REGISTER_STUDENT` (`SUCCESS` / `ALREADY_REGISTERED` / `ERROR`) | On `SUCCESS`: broadcasts `STUDENT_UPDATED` to Phone, `ROSTER_UPDATED` to ESP32 |
| `GET_SELECTED_SESSION`| Phone $\to$ Laptop | — | `GET_SELECTED_SESSION` (`status: "SUCCESS"`, `selected_session_id`, `display_title`) | Returns current server selection |
| `GET_ACTIVE_SESSIONS` | Phone $\to$ Laptop | — | `GET_ACTIVE_SESSIONS` (`status: "SUCCESS"`, `active_sessions`) | Updates active sessions list |
| `SEARCH_CLASSES` | Phone $\to$ Laptop | `query_str`, `subject_query`, `room_query`, `class_type`, `day_name` | `SEARCH_CLASSES` (`status: "SUCCESS"`, `classes`) | Updates timetable search results |
| `SUGGEST_CLASSES` | Phone $\to$ Laptop | `tolerance_hours`, `current_hours` | `SUGGEST_CLASSES` (`status: "SUCCESS"`, `suggestions`) | Displays class suggestions to user |
| `GET_COMPACT_ROSTER`| Phone $\to$ Laptop | — | `GET_COMPACT_ROSTER` (`status: "SUCCESS"`, `roster`) | Caches compact roster |
| `ATTENDANCE_RECORDED`| Laptop $\to$ Phone & ESP32 | `session_id`, `student_serial`, `rfid`, `student_name`, `faculty`, `scan_time`, `source` | None (Broadcast push) | Upserts record into `Phone_Attendances` / ESP32 RAM |
| `ATTENDANCE_REMOVED` | Laptop $\to$ Phone & ESP32 | `session_id`, `student_serial`, `attendance_id` | None (Broadcast push) | Removes attendance record in local mirror / ESP32 RAM |
| `STUDENT_UPDATED` | Laptop $\to$ Phone | `rfid`, `student_serial`, `student_name`, `faculty` | None (Broadcast push) | Upserts record into `Phone_Students` & `RFIDs` |
| `CLASS_UPDATED` | Laptop $\to$ Phone | `class_id`, `subject_name`, `class_type`, `class_room`, `scheduled_start_hours`, `standard_duration_hours`, `week_parity`, `color` | None (Broadcast push) | Upserts class in `Phone_Classes` mirror |
| `CLASS_DELETED` | Laptop $\to$ Phone | `class_id` | None (Broadcast push) | Removes class from `Phone_Classes` mirror |
| `SUBJECT_UPDATED` | Laptop $\to$ Phone | `subject_name`, `color` | None (Broadcast push) | Updates subject color in `Phone_Subjects` & cascades to classes |
| `SUBJECT_DELETED` | Laptop $\to$ Phone | `subject_name` | None (Broadcast push) | Deletes subject and cascade deletes classes in `Phone_Classes` |
