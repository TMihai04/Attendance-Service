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

    opt Direct Session Push (Phone ends session while connected)
        Phone->>Port: SESSION_PUSH (session_id + class_id + attendances)
        Port->>Disp: dispatch(SESSION_PUSH)
        Disp->>Serv: SyncService.process_session_push()
        Serv->>Bus: SyncCompletedEvent
        Disp-->>Phone: {"action": "SESSION_PUSH_ACK", "status": "SUCCESS", "message": "...", "attendance_metrics": {...}}
    end
```

### 1.1 Physical & Virtual Transport Mechanics
- **Transport Mediums**:
  1. **Bluetooth Low Energy (BLE - Primary Production Transport)**: Custom Transparent UART GATT service (Service `0e262960-...`, RX `0e262961-...`, TX `0e262962-...`) using Central (Laptop) and Peripheral (Phone GATT Server) roles. See [`BLE_setup.md`](BLE_setup.md) for full architectural details and Kotlin implementation.
     - **Discovery & Click-to-Connect Architecture**:
       - The Phone advertises the primary GATT Service UUID (`0e262960-ebfc-4437-9142-ae016b51a917`) and optionally its local name. No custom manufacturer data or legacy markers are required, completely eliminating 31-byte legacy advertisement packet size constraints (such as `Legacy advertising data too big`).
       - **Android BLE Advertiser Implementation**:
         ```kotlin
         val settings = AdvertiseSettings.Builder()
             .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY)
             .setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_HIGH)
             .setConnectable(true)
             .build()

         val data = AdvertiseData.Builder()
             .setIncludeDeviceName(true)
             .addServiceUuid(ParcelUuid(UUID.fromString("0e262960-ebfc-4437-9142-ae016b51a917")))
             .build()
         ```
       - **Ready to Connect Discovery & Post-Handshake Classification**: When the Laptop's BLE transport detects the Phone advertising `COMMS_UUID`, it places the device into the **"Ready to connect"** section of the sidebar displaying its advertised local name (or `BLE Device (xx:xx)` if unnamed). The Laptop **never automatically connects** in the background. Connection is initiated explicitly when the operator clicks `+ Connect`.
       - Upon connection, the Laptop sends `LAPTOP_ANNOUNCE`. The Phone responds with `CONN_REQ` specifying `device_type: "PHONE"`. Once authenticated, the Laptop authoritatively moves the device from **Ready to connect** into the **Phones** list.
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
Responses contain at minimum a `status` field, which strictly adheres to one of three possible values:
- `SUCCESS`: The request was successfully executed and processed.
- `ERROR`: The request failed validation, authorization, or internal execution. A descriptive `message` field is included.
- `AUTHENTICATED`: Specifically returned by `CONN_ACK` upon successful authentication handshake.

```json
{
  "status": "SUCCESS",
  "message": "Optional human-readable diagnostic message",
  ...<response_fields>
}
```

### 2.3 Global Error Schema
When a request fails dispatcher validation or execution, the Laptop replies with:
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
| `ERROR` | Invalid token or missing device type | Returned inside `CONN_ACK` envelope with `{"action": "CONN_ACK", "status": "ERROR", "message": "UNAUTHORIZED"}` |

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

##### Failure Response (`action: "CONN_ACK"`, `status: "ERROR"`):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"CONN_ACK"` |
| `status` | `string` | `"ERROR"` |
| `message` | `string` | `"UNAUTHORIZED"` |

#### Further Requests / Next Actions Triggered
- **On `AUTHENTICATED`**: The Phone is authenticated. It can trigger **Phase 1 Synchronization (`SYNC_PUSH`)** to reconcile offline logs, and optionally send `AUTO_SYNC_ON` to subscribe to real-time events.
- **On `ERROR`**: The Phone halts communication and prompts the user or retries with the correct token.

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
  "server_db_id": "550e8400-e29b-41d4-a716-446655440000",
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
Sends active/closed sessions created on the Phone, any unsynced attendance scans recorded on the Phone, and student records (unified array for both new registrations and profile updates with multi-card association) from the Phone to the Laptop. In return, receives master server reference entity deltas (`Classes`, `Students`, `RFIDs`), tombstones to delete, and aggregated student attendance metrics. Note that Laptop sessions and raw attendances are **never** pushed to the Phone. The Phone does not maintain `Subjects` or `Rooms` tables.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"SYNC_PUSH"` | Must be exactly `"SYNC_PUSH"`. |
| `device_id` | `string` | No | Hardware address / Port | Client device identifier for multi-device sync and tombstone tracking. |
| `device_name` | `string` | No | `null` | Optional human-readable device model / alias. |
| `last_sync_timestamp` | `integer` | No | `0` | Unix timestamp of previous sync. Laptop returns records modified after this time. |
| `server_db_id` | `string` | No | `null` | Database generation UUID received from the previous `SYNC_REPLY`. Must strictly match the Laptop's current `db_instance_id` (Option B): if omitted, `null`, or mismatched, all inbound items in the `SYNC_PUSH` are rejected and a full resync is triggered. |
| `sessions` | `array[object]` | No | `[]` | Active or closed sessions created on the phone: `[{"session_id": "<id>", "class_id": "<cid>", "started_at": <epoch>, "scheduled_end": <epoch>, "created_at": <epoch>, "updated_at": <epoch>}]`. |
| `attendances` | `array[object]` | No | `[]` | Unsynced attendance scans recorded on the phone: `[{"session_id": "<id>", "student_serial": "<serial>", "scan_time": <epoch>}]`. **The phone must only send unsynced attendances, not all attendances** (in case some scans were already transmitted in a previous sync while a session was still active). Identifies present students directly by `student_serial` (or `student_serial_number`); `rfid` is optional and not expected from the phone. |
| `students` | `array[object]` | No | `[]` | Unified array of student models for both new registrations and profile edits: `[{"student_serial_number": "<id>", "student_name": "<name>", "faculty": "<fac>", "rfids": ["<tag1>", "<tag2>"], "created_at": <epoch>, "updated_at": <epoch>}]`. Multi-card associations supported via `rfids` list (with fallback to single `rfid` string). Evaluated with First-Write-Wins on RFIDs and Last-Write-Wins on profile fields. When students are added or updated here, the Laptop emits `STUDENT_UPDATED` broadcasts to connected devices. |
| `modified_entries` | `object` | No | `{}` | *Legacy backward-compatibility fallback:* Container for modified records: `{"students": [...]}`. |
| `new_students` | `array[object]` | No | `[]` | *Legacy backward-compatibility fallback:* Offline student registrations: `[{"rfid": "<tag>", "student_serial_number": "<id>", "student_name": "<name>", "faculty": "<fac>", "registered_at": <epoch>}]`. |

#### Accepted Responses
##### Success Response (`action: "SYNC_REPLY"`, `status: "SUCCESS"`):
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SYNC_REPLY"` |
| `status` | `string` | `"SUCCESS"` |
| `server_timestamp` | `integer` | Current Unix epoch on the Laptop. Used by Phone as its next `last_sync_timestamp`. |
| `server_db_id` | `string` | Current database generation UUID on the Laptop. Stored by the Phone and echoed on future `SYNC_PUSH` requests. |
| `sessions_accepted` | `integer` | Count of phone sessions successfully ingested into master database. |
| `attendances_accepted` | `integer` | Count of unsynced scans successfully stored in master database. |
| `rejected_registrations` | `array[string]` | Flat list of RFID strings rejected either because the RFID already belonged to another student or because `server_db_id` was missing/mismatched: `["CARD-CONFLICT-01"]`. |
| `dropped_attendances` | `array[string]` | Flat list of attendance ID strings received from the phone for scans dropped due to `server_db_id` mismatch, invalid timestamp (`scan_time < started_at`), late scan rejection (`scan_time > scheduled_end`), or non-existent session ID: `["att-uuid-late-001"]`. |
| `server_updates` | `object` | Contains reference entities modified on server: `classes`, `students`, `rfids` (Phone does not maintain a `Subjects` or `Rooms` table; subject changes propagate to `classes`). Computed as a pre-modification snapshot prior to applying inbound push data to prevent echoing. The `pending_delete` field is omitted from all objects, and soft-deleted entities are strictly excluded. When `full_resync_required` is `true`, this contains the complete active master database. |
| `tombstones_to_delete` | `object` | IDs flagged as `pending_delete`: `{"classes": [...], "students": [...], "rfids": [...]}`. Sent as empty arrays when `full_resync_required` is `true`. |
| `attendance_metrics` | `object` | Student attendance counts per subject and class type: `{"<serial>": {"<subject>": {"course": X, "lab": Y, "seminar": Z}}}`. |
| `full_resync_required` | `boolean` | Flagged `true` if: (1) `server_db_id` is omitted, `null`, or differs from the Laptop's current database generation UUID (which rejects all inbound push items, populates `dropped_attendances`/`rejected_registrations`, and triggers `ScansDroppedEvent` on Desktop when non-empty), (2) device has not synced in $> 30$ days, (3) the Laptop loaded/imported a new database, or (4) the Laptop performed a hard delete / complete wipe of the database (or any table). When `true`, `server_updates` delivers the complete active master database with empty tombstones (`status: "SUCCESS"`) so the phone clears and reloads its local reference mirror cleanly without needing a secondary request. |

#### Further Requests / Next Actions Triggered
- Upon receiving `SYNC_REPLY`, the Phone:
  1. If `full_resync_required` is `true`, clears local reference mirror tables (and any stale synced session/metric state from the previous database) and stores the new `server_db_id`.
  2. Applies `server_updates` (`Classes`, `Students`, `RFIDs`) to its local SQLite database.
  3. Stores `attendance_metrics` locally to show student attendance progress offline.
  4. **Purges closed synced sessions and synced attendances** (while retaining any still-active session on the phone until it ends when `full_resync_required` is `false`).
  5. Displays any `rejected_registrations` / `dropped_attendances` warnings to the user (the Laptop also displays a `ScansDroppedEvent` warning popup whenever items are dropped or rejected).
  6. **Sends Phase 2 `DELETE_ACK`** to confirm tombstone deletion.

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "SYNC_PUSH",
  "device_id": "Pixel-8-Pro",
  "device_name": "Pixel 8 Pro (Teacher Room 101)",
  "last_sync_timestamp": 1700000000,
  "server_db_id": "550e8400-e29b-41d4-a716-446655440000",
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
      "student_serial": "100401",
      "scan_time": 1700003700
    },
    {
      "session_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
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
  "server_db_id": "550e8400-e29b-41d4-a716-446655440000",
  "sessions_accepted": 1,
  "attendances_accepted": 2,
  "dropped_attendances": [
    "att-local-402"
  ],
  "rejected_registrations": [
    "CARD-CONFLICT-01"
  ],
  "server_updates": {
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
        "updated_at": 1700003800
      }
    ],
    "students": [
      {
        "student_serial_number": "100123",
        "student_name": "Mihai Ionescu",
        "faculty": "AC",
        "created_at": 1700000000,
        "updated_at": 1700003800
      }
    ],
    "rfids": [
      {
        "rfid": "CARD-CONFLICT-01",
        "student_serial_number": "100123",
        "created_at": 1700000000,
        "updated_at": 1700003800
      }
    ]
  },
  "tombstones_to_delete": {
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
    "classes": [
      "c7a10001-0000-0000-0000-000000000099"
    ],
    "students": [
      "100999"
    ],
    "rfids": [
      "CARD-EXPIRED-77"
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
| `deleted_confirmed` | `object` \| `array[string]` | **Yes** | — | Confirmed purged IDs: structured dict (`{"students": [...], "rfids": [...], "classes": [...]}`) or a flat list of ID strings. *Note: `sessions` and `attendances` are not included as they are not mirrored entities.* |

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
    "classes": ["c7a10001-0000-0000-0000-000000000099"],
    "students": ["100999"],
    "rfids": ["CARD-999"]
  }
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "DELETE_ACK",
  "status": "SUCCESS",
  "message": "Successfully purged 5 confirmed tombstone(s).",
  "purged_count": 5
}
```

---

### 3.4 `AUTO_SYNC_ON` & `AUTO_SYNC_OFF` (Live Broadcast Subscription)

#### Description
Subscribes or unsubscribes the Mobile Phone from unsolicited real-time live event broadcasts published by the Laptop (`ATTENDANCE_RECORDED`, `ATTENDANCE_REMOVED`, `STUDENT_UPDATED`, `CLASS_UPDATED`, `CLASS_DELETED`).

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

### 3.5 `REGISTER_STUDENT` (Live Student Card Registration)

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

##### Card Already Registered to this Student:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"REGISTER_STUDENT"` |
| `status` | `string` | `"ERROR"` |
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
- Laptop pushes `STUDENT_UPDATED` broadcast to connected Phones (with `AUTO_SYNC_ON` enabled) and to ESP32s.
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
  "message": "Student card registered successfully."
}
```

**Next Follow-up Notification (Laptop $\to$ Phone Outbound Broadcast if `AUTO_SYNC` enabled):**
```json
{
  "action": "STUDENT_UPDATED",
  "rfids": ["CARD-888"],
  "student_serial": "202488",
  "student_name": "David Miller",
  "faculty": "Robotics"
}
```

---

### 3.6 `SEARCH_CLASSES` (OPTIONAL - Timetable Query with Filters)

#### Description
Filters timetable classes by query terms, room, subject, type, or day of week. *(Note: Because timetable classes are mirrored in `Phone_Classes` via `SYNC_PUSH` and `CLASS_UPDATED`, the phone can perform search queries locally on its local SQLite mirror. This remote RPC is optional).*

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

### 3.7 `DISCONNECT` (Graceful Connection Teardown)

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

### 3.8 `SESSION_PUSH` (Direct Session & Attendance Push)

#### Description
Directly pushes a completed Phone session (with its Phone-generated UUID) and all recorded attendances to the Laptop without executing a full 2-phase `SYNC_PUSH`/`DELETE_ACK` delta cycle. The Laptop treats all session metadata and attendance records sent in `SESSION_PUSH` as authoritative, creates the `ClassSessions` entry if it does not already exist, records all attendances without session-window rejections, and responds with `SESSION_PUSH_ACK` containing updated attendance metrics scoped **only** to that session's subject.

> [!NOTE]
> **Sync Cursor Isolation**: Unlike `SYNC_PUSH`, `SESSION_PUSH` does **not** advance the device's `SyncedDevices.last_sync_timestamp` cursor, ensuring the Phone still receives any server-side entity updates and tombstones on its next `SYNC_PUSH`.

#### Parameters
| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `action` | `string` | **Yes** | `"SESSION_PUSH"` | Must be exactly `"SESSION_PUSH"`. |
| `session_id` | `string` | **Yes** | — | Phone-generated session UUID. |
| `class_id` | `string` | **Yes** | — | Timetable class UUID (used to create the session and identify its subject for metrics). |
| `started_at` | `integer` | No | Min `scan_time` (or server epoch) | Session start UNIX epoch timestamp. |
| `scheduled_end` | `integer` | No | Max `scan_time` (or server epoch) | Session end UNIX epoch timestamp. |
| `created_at` | `integer` | No | `started_at` | Creation timestamp (UNIX epoch). |
| `updated_at` | `integer` | No | `scheduled_end` | Last modification timestamp (UNIX epoch). |
| `attendances` | `array[object]` | **Yes** | — | Attendance entries recorded for this session: `[{"attendance_id": "<optional-uuid>", "student_serial": "<serial>", "scan_time": <epoch>}]` (`student_serial_number` and `rfid`/`scanned_rfid` also accepted). |

#### Accepted Responses (`action: "SESSION_PUSH_ACK"`)
##### Success:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SESSION_PUSH_ACK"` |
| `status` | `string` | `"SUCCESS"` |
| `message` | `string` | Human-readable ingestion summary (accepted & duplicate counts). |
| `attendance_metrics` | `object` | Attendance counts per student filtered strictly to this session's subject, preserving the same structure as `SYNC_REPLY`: `{"<serial>": {"<subject_name>": {"course": X, "lab": Y, ...}}}`. |

##### Failure:
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"SESSION_PUSH_ACK"` |
| `status` | `string` | `"ERROR"` |
| `message` | `string` | Validation or database failure description (e.g., missing fields, malformed entry, or unknown `class_id`). |

#### Phone Client Actions Triggered
- On `SUCCESS`: Updates `Phone_AttendanceMetrics` for that subject only (preserving metrics for all other subjects) and considers the closed session delivered.
- On `ERROR` or disconnection: Retains the closed session and its unsynced attendances locally for retry or fallback via `SYNC_PUSH`.

#### Wire Example
**Request (Phone $\to$ Laptop):**
```json
{
  "action": "SESSION_PUSH",
  "session_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "class_id": "c7a10001-0000-0000-0000-000000000002",
  "started_at": 1700000000,
  "scheduled_end": 1700003900,
  "attendances": [
    {
      "attendance_id": "att-001",
      "student_serial": "202401",
      "scan_time": 1700000200
    }
  ]
}
```

**Response (Laptop $\to$ Phone):**
```json
{
  "action": "SESSION_PUSH_ACK",
  "status": "SUCCESS",
  "message": "Ingested session '9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d' (Networks): 1 attendance(s) added, 0 duplicate(s).",
  "attendance_metrics": {
    "202401": {
      "Networks": {
        "lab": 4
      }
    }
  }
}
```

---

## 4. Laptop $\to$ Phone Outbound Broadcasts

These asynchronous push notifications are published by the Laptop over the serial/TCP connection when backend events occur.

> [!NOTE]
> **Decoupled Session Architecture**: In the modern architecture, Laptop session selection and termination specifically control physical ESP32 desk scanners and are **not** broadcast to Mobile Phone clients. The Mobile Phone operates as an autonomous field terminal maintaining its own local session lifecycle in `Phone_ClassSessions`, pushing closed sessions via `SESSION_PUSH` or synchronizing them via `SYNC_PUSH`.

> [!IMPORTANT]
> **Pub/Sub Subscription Required (`AUTO_SYNC_ON`)**:
> Outbound broadcasts are only forwarded to Mobile Phone clients that have explicitly subscribed by sending `{"action": "AUTO_SYNC_ON"}`. By default upon connection (or after sending `{"action": "AUTO_SYNC_OFF"}`), unsolicited live push notifications are suppressed for that phone, saving battery life and BLE bandwidth while still allowing all interactive request/response operations.

---

### 4.1 `STUDENT_UPDATED` (Live Profile & Card Registration Broadcast)

#### Trigger
Emitted when a student is registered via `REGISTER_STUDENT`, edited in the Laptop Desktop UI, or modified via a Phone's `SYNC_PUSH`. Only forwarded to connected Phones that have explicitly enabled `AUTO_SYNC_ON` (`AUTO_SYNC` defaults to `false`).

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"STUDENT_UPDATED"` |
| `rfids` | `array[string]` | Authoritative list of assigned RFID card UIDs for this student. |
| `student_serial` | `string` | Student serial number. |
| `student_name` | `string` | Updated full name. |
| `faculty` | `string` | Updated faculty. |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
1. Upserts record in local `Phone_Students` table.
2. Synchronizes assigned card mappings in local `Phone_RFIDs` table to match `rfids`.
3. Local lookups immediately recognize the updated student profile and cards.

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "STUDENT_UPDATED",
  "rfids": ["CARD-777", "CARD-777-ALT"],
  "student_serial": "202477",
  "student_name": "Elena Rostova",
  "faculty": "Applied Electronics"
}
```

---

### 4.2 `STUDENT_DELETED` (Live Student Deletion Broadcast)

#### Trigger
Emitted for each deleted student when a student is deleted from the Laptop UI, when soft-erasing the `Students` table with tombstones (`erase_students(complete_wipe=False)` / `erase_all_tables(complete_wipe=False)`), or during a non-preserved Soft Archive & Reset. Only forwarded to connected Phones with `AUTO_SYNC` enabled (`AUTO_SYNC_ON`).

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"STUDENT_DELETED"` |
| `student_serial` | `string` | Student serial number of the deleted student. |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
1. Deletes record from local `Phone_Students` table (`WHERE student_serial_number = :student_serial`).
2. Cascades deletion to remove all associated card mappings in `Phone_RFIDs` (`WHERE student_serial_number = :student_serial`).

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "STUDENT_DELETED",
  "student_serial": "202488"
}
```

---

### 4.3 `RFID_DELETED` (Live RFID Card Unassignment Broadcast)

#### Trigger
Emitted for each removed card when an RFID tag is unassigned on the Laptop UI (e.g. user pressed `x` on the RFID card chip in the Students view), when soft-erasing the `RFIDs` table or standalone `Students` table with tombstones (`erase_rfids(complete_wipe=False)` / `erase_students(complete_wipe=False)` / `erase_all_tables(complete_wipe=False)`), or during a non-preserved Soft Archive & Reset. Only forwarded to connected Phones with `AUTO_SYNC` enabled (`AUTO_SYNC_ON`).

#### Parameters / Payload
| Field | Type | Description |
| :--- | :--- | :--- |
| `action` | `string` | `"RFID_DELETED"` |
| `rfid` | `string` | UID of the removed/unassigned RFID tag. |

#### Accepted Responses
- Fire-and-forget push; no wire response required.

#### Phone Client Actions Triggered
1. Deletes the card entry from local `Phone_RFIDs` table (`WHERE rfid = :rfid`).

#### Wire Example
**Laptop Push Broadcast $\to$ Phone:**
```json
{
  "action": "RFID_DELETED",
  "rfid": "CARD-888"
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
Emitted for each deleted class when a timetable class is deleted on the Laptop, when soft-deleting/erasing subjects or rooms, or when soft-erasing the `Classes` table with tombstones (`erase_classes(complete_wipe=False)` / `erase_all_tables(complete_wipe=False)` / Soft Archive & Reset). Only forwarded to connected Phones with `AUTO_SYNC` enabled (`AUTO_SYNC_ON`).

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

### 4.6 `SYNC_REPLY` (Proactive Full Resync Push on Hard Wipe / Reset / Import)

#### Trigger
Unconditionally pushed by the Laptop when a hard database operation completes (`erase_* (complete_wipe=True)`, `erase_all_tables(complete_wipe=True)`, Full Reset after archive export, `delete_subject(..., complete_wipe=True)`, `delete_room(..., complete_wipe=True)`, or `import_database`). Forwarded **only** to connected, authenticated Phones that have `AUTO_SYNC` enabled (`AUTO_SYNC_ON`). *(Connected phones with `AUTO_SYNC` disabled do not receive this push and will perform a full resync on their next `SYNC_PUSH`.)*

#### Parameters / Payload
Identical schema to Section 3.2's `SYNC_REPLY` with:
- `action`: `"SYNC_REPLY"`
- `status`: `"SUCCESS"`
- `sessions_accepted`: `0`, `attendances_accepted`: `0`, `dropped_attendances`: `[]`, `rejected_registrations`: `[]`
- `tombstones_to_delete`: `{"classes": [], "students": [], "rfids": []}`
- `full_resync_required`: `true`
- `server_db_id`: Newly rotated desktop database generation UUID
- `server_updates` & `attendance_metrics`: Complete active remaining snapshot (empty lists/maps on full wipe, or preserved/imported active records)

#### Phone Client Actions Triggered & Response
1. Drops its local mirror tables and stale synced state (`full_resync_required: true`), stores the new `server_db_id`, and loads `server_updates` and `attendance_metrics`.
2. Sends a standard `DELETE_ACK` back to the Laptop so `SyncedDevices` records the phone's alignment with the new `db_instance_id`.

---

## 5. End-to-End Multi-Step Conversational Workflows

### 5.1 Initial Connect $\to$ 2-Phase Synchronization Handshake

```mermaid
sequenceDiagram
    autonumber
    participant P as Mobile Phone App
    participant L as Laptop App

    Note over P,L: Step 0: BLE Discovery & Operator Click-to-Connect
    Note over P: Phone advertises primary GATT Service UUID (COMMS_UUID)
    Note over L: Laptop discovers peripheral into "Ready to connect";<br/>Operator clicks "+ Connect" -> establishes link layer & sends LAPTOP_ANNOUNCE

    Note over P,L: Step 1: Decoupled Authentication Handshake
    P->>L: {"action": "CONN_REQ", "token": "er_secure_token_2026", "device_type": "PHONE", "device_id": "Pixel-8"}
    L-->>P: {"action": "CONN_ACK", "status": "AUTHENTICATED", "token": "...", "device_type": "PHONE"}

    opt Optional Real-Time Broadcast Subscription
        P->>L: {"action": "AUTO_SYNC_ON"}
        L-->>P: {"action": "AUTO_SYNC_ACK", "status": "SUCCESS", "auto_sync": true}
    end

    Note over P,L: Step 2: Phase 1 Synchronization (Push & Pull)
    P->>L: {"action": "SYNC_PUSH", "device_id": "Pixel-8", "last_sync_timestamp": 1700000000, "server_db_id": "...", "sessions": [...], "attendances": [...], "students": [...]}
    L->>L: Verify server_db_id (Option B); reject all & full_resync if mismatch, else apply LWW/FWW & update SyncedDevices
    L-->>P: {"action": "SYNC_REPLY", "status": "SUCCESS", "server_timestamp": 1700001000, "server_db_id": "...", "sessions_accepted": 1, "attendances_accepted": 1, "dropped_attendances": [...], "rejected_registrations": [...], "server_updates": {...}, "tombstones_to_delete": {...}, "full_resync_required": false}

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
     "server_db_id": "550e8400-e29b-41d4-a716-446655440000",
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
     "server_db_id": "550e8400-e29b-41d4-a716-446655440000",
     "sessions_accepted": 1,
     "attendances_accepted": 1,
     "dropped_attendances": [
       "att-late-99"
     ],
     "rejected_registrations": [
       "CARD-CONFLICT"
     ],
     "server_updates": {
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
           "updated_at": 1700001000
         }
       ],
       "students": [
         {
           "student_serial_number": "202401",
           "student_name": "Alice Cooper",
           "faculty": "AC",
           "created_at": 1700000000,
           "updated_at": 1700001000
         }
       ],
       "rfids": [
         {
           "rfid": "CARD-01",
           "student_serial_number": "202401",
           "created_at": 1700000000,
           "updated_at": 1700001000
         }
       ]
     },
     "tombstones_to_delete": {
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
       "classes": ["C-OLD"],
       "students": ["9999"],
       "rfids": ["CARD-OLD"]
     }
   }
   ```
7. **Laptop checks active 30-day minimum sync timestamp, purges eligible tombstones, and confirms**:
   ```json
   {
     "action": "DELETE_ACK",
     "status": "SUCCESS",
     "message": "Successfully purged 3 confirmed tombstone(s).",
     "purged_count": 3
   }
   ```

---

### 5.2 Phone-Recorded Scans $\to$ Session Push or Synchronization

Whether the Phone is offline or connected during an active session:
1. Scans are recorded and verified locally on the Phone.
2. Unregistered cards and duplicate taps are rejected immediately on the Phone.
3. **Connected Session End (`SESSION_PUSH`)**: When a session finishes while connected & authenticated, the Phone sends `SESSION_PUSH` (`session_id`, `class_id`, `attendances`). The Laptop trusts the Phone's session metadata and attendance records unconditionally, writes the session and attendances into the master database, refreshes Desktop UI views, and responds with `SESSION_PUSH_ACK` containing updated `attendance_metrics` filtered strictly to that session's subject.
4. **Offline / Fallback Sync (`SYNC_PUSH`)**: If disconnected when the session ends (or for deferred batch sync), the Phone retains the session and transmits **only unsynced attendances** in its next `SYNC_PUSH` (never re-sending scans that were already delivered earlier):
   - In `SYNC_PUSH`, the Laptop still validates session window timestamps ($T_{\text{started\_at}} \le T_{\text{scan}} \le T_{\text{scheduled\_end}}$) and reports rejected attendance IDs in `dropped_attendances`:
     ```json
     [
       "att-uuid-late-99"
     ]
     ```

---

## 6. Protocol Action Summary Matrix

| Action | Direction | Request Parameters | Response Action / Status | Follow-Up Action / Broadcast |
| :--- | :--- | :--- | :--- | :--- |
| `CONN_REQ` | Phone $\to$ Laptop | `token`, `device_type`, `device_id` | `CONN_ACK` (`AUTHENTICATED` / `ERROR`) | Minimal auth. Phone may sync or send `AUTO_SYNC_ON` |
| `AUTO_SYNC_ON` | Phone $\to$ Laptop | — | `AUTO_SYNC_ACK` (`status: "SUCCESS"`, `auto_sync: true`) | Subscribes phone to live event broadcast stream |
| `AUTO_SYNC_OFF`| Phone $\to$ Laptop | — | `AUTO_SYNC_ACK` (`status: "SUCCESS"`, `auto_sync: false`) | Mutes unsolicited live pushes while keeping request channel open |
| `SESSION_PUSH` | Phone $\to$ Laptop | `session_id`, `class_id`, optional `started_at`/`scheduled_end`, `attendances` | `SESSION_PUSH_ACK` (`SUCCESS` with `message` & subject-only `attendance_metrics` / `ERROR`) | Creates session (if new), saves attendances unconditionally, emits `SyncCompletedEvent`; Phone updates subject metrics & purges delivered closed session |
| `SYNC_PUSH` | Phone $\to$ Laptop | `device_id`, `last_sync_timestamp`, `server_db_id`, `sessions`, `attendances` (unsynced only), `students` (or legacy `modified_entries`, `new_students`) | `SYNC_REPLY` (`SUCCESS` with deltas/full snapshot, rejections, tombstones, `server_db_id` & `full_resync_required`) | If `server_db_id` mismatches or is missing (Option B), rejects all pushed items into `dropped_attendances`/`rejected_registrations` (+ `ScansDroppedEvent`) and sends full DB (`full_resync_required: true`). Otherwise applies push, updates local mirror, purges closed synced sessions & sends `DELETE_ACK`; Laptop broadcasts `STUDENT_UPDATED` for modified students |
| `DELETE_ACK` | Phone $\to$ Laptop | `device_id`, `deleted_confirmed` | `DELETE_ACK` (`status: "SUCCESS"` with `purged_count`) | Evaluates 30d active min_sync, purges eligible tombstones; emits `SyncCompletedEvent` |
| `REGISTER_STUDENT` | Phone $\to$ Laptop | `rfid`, `student_serial_number`, `student_name`, `faculty` | `REGISTER_STUDENT` (`SUCCESS` (`action`, `status`, `message`) / `ERROR`) | On `SUCCESS`: broadcasts `STUDENT_UPDATED` to Phones (`AUTO_SYNC_ON`) and ESP32s |
| `SEARCH_CLASSES (OPTIONAL)` | Phone $\to$ Laptop | `query_str`, `subject_query`, `room_query`, `class_type`, `day_name` | `SEARCH_CLASSES` (`status: "SUCCESS"`, `classes`) | Updates timetable search results (optional; phone can query local mirror) |
| `DISCONNECT` | Phone $\to$ Laptop | — | `DISCONNECT_ACK` (`status: "SUCCESS"`) | Graceful link layer termination |
| `STUDENT_UPDATED` | Laptop $\to$ Phone | `rfids`, `student_serial`, `student_name`, `faculty` | None (Broadcast push) | Upserts record into `Phone_Students` & synchronizes `Phone_RFIDs` to match `rfids` |
| `STUDENT_DELETED` | Laptop $\to$ Phone | `student_serial` | None (Broadcast push) | Deletes record from `Phone_Students` and cascades in `Phone_RFIDs` (also emitted per item on soft table erase) |
| `RFID_DELETED` | Laptop $\to$ Phone | `rfid` | None (Broadcast push) | Deletes card entry from `Phone_RFIDs` (also emitted per item on soft table erase) |
| `CLASS_UPDATED` | Laptop $\to$ Phone | `class_id`, `subject_name`, `class_type`, `class_room`, `scheduled_start_hours`, `standard_duration_hours`, `week_parity`, `color` | None (Broadcast push) | Upserts class in `Phone_Classes` mirror (also triggered by subject color changes) |
| `CLASS_DELETED` | Laptop $\to$ Phone | `class_id` | None (Broadcast push) | Removes class from `Phone_Classes` mirror (also triggered by subject deletions & soft table erase; `AUTO_SYNC_ON` only) |
| `SYNC_REPLY` (Push) | Laptop $\to$ Phone | `server_db_id`, `server_updates`, `attendance_metrics`, `full_resync_required: true` | Phone sends `DELETE_ACK` | Pushed on hard wipes, full Archive & Reset, and DB imports exclusively to `AUTO_SYNC_ON` phones to immediately drop and reload local mirror |
