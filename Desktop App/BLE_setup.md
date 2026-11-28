# Bluetooth Low Energy (BLE) Device Setup & Implementation Guide

This guide provides the complete specification and implementation reference for enabling wireless Bluetooth Low Energy (BLE) communication with the **RFID Attendance Manager Laptop Application** (`main.py` / `backend/app.py`).

It covers:
1. **Architecture & BLE Topology**: How devices discover, connect, and negotiate bandwidth.
2. **ESP32 Desk Scanner Implementation** (C++ / Arduino IDE / PlatformIO).
3. **Android Mobile Application Implementation** (Native Kotlin / Jetpack / Android BLE APIs).
4. **Wire Framing, Buffering & MTU Chunking**: Safe transmission of JSON payloads over BLE.
5. **Security Handshake & Protocol Flow**.

---

## 1. BLE Architecture & Topology

The attendance system uses a **Central / Peripheral (GATT Client / GATT Server)** topology:

```
┌──────────────────────────────────────┐                   ┌──────────────────────────────────────┐
│      ESP32 Desk Scanner (C++)        │                   │         Android Phone (Kotlin)       │
│      GATT Server (Peripheral)        │                   │         GATT Server (Peripheral)     │
│   Advertises: COMMS_UUID / Name      │                   │   Advertises: COMMS_UUID / Name      │
└──────────────────┬───────────────────┘                   └──────────────────┬───────────────────┘
                   │                                                          │
                   │                         BLE Wireless                     │
                   └───────────────────────────────┬──────────────────────────┘
                                                   │
                                                   ▼
                                  ┌─────────────────────────────────┐
                                  │       Laptop PC (Python)        │
                                  │       GATT Client (Central)     │
                                  │       Runs `BLEManager`         │
                                  │       (Powered by `bleak`)      │
                                  └─────────────────────────────────┘
```

### 1.1 Why This Topology?
- **True Multi-Point Concurrency**: The laptop connects to multiple peripherals simultaneously without the Windows Bluetooth kernel serial locks (`BTHENUM.SYS`) or 15-second COM-port hangs associated with legacy Bluetooth Classic (SPP).
- **Zero COM Port Configuration**: Neither the user nor the firmware needs to configure virtual COM port numbers (`COM3`, `COM4`, etc.). Discovery and connection happen dynamically over the air.
- **Unchanged Application Protocol**: Once connected, both devices exchange the **exact same newline-delimited JSON payloads** used by the USB serial transport.

---

## 2. GATT Profile & UUID Specification

Both the ESP32 and the Android Phone host a **Transparent UART-over-BLE GATT Service** consisting of two characteristics:

```mermaid
classDiagram
    class AttendanceBleService {
        UUID: COMMS_UUID (0e262960-ebfc-4437-9142-ae016b51a917)
    }
    class RxCharacteristic {
        UUID: COMMS_CHAR_RX_UUID (0e262961-ebfc-4437-9142-ae016b51a917)
        Properties: WRITE | WRITE_WITHOUT_RESPONSE
        Permissions: WRITE
        Direction: Laptop -> Device (Laptop writes commands)
    }
    class TxCharacteristic {
        UUID: COMMS_CHAR_TX_UUID (0e262962-ebfc-4437-9142-ae016b51a917)
        Properties: NOTIFY | READ
        Permissions: READ
        Descriptors: CCCD 0x2902 (READ | WRITE)
        Direction: Device -> Laptop (Device notifies laptop)
    }
    AttendanceBleService *-- RxCharacteristic
    AttendanceBleService *-- TxCharacteristic
```

### 2.1 UUID Reference Table

| Entity | Active Configuration (Custom UART Service) | Standard Fallback Option | Description |
| :--- | :--- | :--- | :--- |
| **Primary Service** | `0e262960-ebfc-4437-9142-ae016b51a917` | `0000ffe0-0000-1000-8000-00805f9b34fb` | Advertised by the device. Primary container for comms. |
| **RX Characteristic** | `0e262961-ebfc-4437-9142-ae016b51a917` | `0000ffe1-0000-1000-8000-00805f9b34fb` | **Write** property (Laptop prefers `WRITE` with response when supported, falling back to `WRITE_WITHOUT_RESPONSE`). Laptop sends commands to device here. |
| **TX Characteristic** | `0e262962-ebfc-4437-9142-ae016b51a917` | `0000ffe1-0000-1000-8000-00805f9b34fb` | **Notify** property. Device pushes scans & events to laptop here. |
| **Client Config (CCCD)** | `00002902-0000-1000-8000-00805f9b34fb` | `00002902-0000-1000-8000-00805f9b34fb` | Standard BLE descriptor enabling notifications on TX. |

> [!NOTE]
> The laptop reads `COMMS_UUID`, `COMMS_CHAR_RX_UUID`, and `COMMS_CHAR_TX_UUID` from `backend/core/config.py`. The active configuration uses the custom Transparent UART Service UUIDs (`0e262960-...`, `0e262961-...`, `0e262962-...`). If placeholders are detected, it automatically falls back to development UUIDs (`0000ffe0-...`). Laptop display name and room can also be configured dynamically inside the **Advanced** tab and persisted to `settings.json`.

### 2.2 Device Discovery & Advertisement Rules
The laptop's scanner discovers nearby devices **by the advertised `COMMS_UUID`**:
- The device **must** include the `SERVICE_UUID` (`COMMS_UUID`) in its BLE advertisement packet (`addServiceUUID(SERVICE_UUID)` on ESP32, or `addServiceUuid(ParcelUuid(SERVICE_UUID))` on Android).
- **No Custom Manufacturer Data Required**: Devices do not need custom manufacturer data markers. Squeezing custom markers into the standard 31-byte legacy advertisement packet risks exceeding the payload budget (causing `Legacy advertising data too big` on Android) or active scan response drops on Windows. All peripherals broadcasting `COMMS_UUID` are discovered seamlessly.
- **Unified "Ready to connect" Discovery Architecture**:
  - All unassigned discovered peripherals initially appear under the **Ready to connect** section in the sidebar with a `+ Connect` action (or `Connecting... [✕]` when a connection attempt is in flight).
  - The laptop **never connects automatically** in the background to either ESP32s or Phones.
  - **Device Naming Prior to Connection**: The UI renders the advertised local name (`adv.local_name` / `d.name`) if broadcast by the peripheral. If no local name is advertised, it falls back to a clean device label derived from its Bluetooth address: `BLE Device (xx:xx)` using the last octets of the MAC address.
- **Authoritative Classification upon Connection**:
  - When the operator clicks `+ Connect`, the laptop temporarily pauses new background BLE scans during the connection/authentication handshake, queries fresh uncached GATT services (`use_cached_services=False` on Windows), subscribes to TX notifications, and sequentially writes `LAPTOP_ANNOUNCE` (preferring acknowledged `WRITE` with response whenever RX exposes `PROPERTY_WRITE`).
  - The device responds with `CONN_REQ` including its authoritative `"device_type"` (`"ESP32"` or `"PHONE"`) and `"device_id"`.
  - Once authenticated, the laptop automatically moves the device from **Ready to connect** into its designated section (**Phones** or **ESP32s**). Newly connected ESP32 scanners always start in **Idle** mode (`"active_session": null` on `CONN_ACK`) until the operator manually binds a session to them.
- **Three-Section Hardware Sidebar**:
  1. **Phones**: Connected and authenticated mobile clients (green card with `✕` disconnect button).
  2. **ESP32s**: Connected and authenticated RFID desk scanners (green card with assigned session badge and `✕` disconnect button).
  3. **Ready to connect**: All nearby discovered peripherals advertising `COMMS_UUID` awaiting operator connection (gray card with `+ Connect` action).
- **Manual Disconnect**: When an operator clicks disconnect (`✕`) on any active device, the BLE link terminates cleanly and the stale discovery entry is removed immediately (reappearing in **Ready to connect** only if/when the peripheral starts advertising again). It will never reconnect automatically.

---

## 3. Framing, Buffering & MTU Handling

### 3.1 Newline Framing (`\n`)
Every JSON payload transmitted over BLE **must terminate with a single newline character (`\n`)**:
```json
{"action": "CONN_REQ", "token": "er_secure_token_2026", "device_type": "ESP32", "device_id": "ESP32-01"}\n
```

### 3.2 Maximum Transmission Unit (MTU)
- The default BLE Attribute MTU is **23 bytes** (yielding a maximum payload of **20 bytes** per write/notification).
- Large payloads (such as `SYNC_PUSH`, `START_SESSION` with rosters, or `CONN_ACK`) exceed 20 bytes.
- **Rules for Both Devices**:
  1. **Request a High MTU**: During connection establishment, request an MTU of **517 bytes** (`ATT_MTU = 512 + 5`).
  2. **Stream Buffering**: Both sides must treat the BLE characteristic as an asynchronous stream. If a payload exceeds the negotiated MTU, it is sent in sequential fragments. The receiver concatenates fragments into an accumulator buffer and extracts complete messages whenever `\n` is found.

---

## 4. ESP32 Implementation (C++ / Arduino IDE)

This implementation uses the official ESP32 BLE library included with the ESP32 Arduino Core (version 2.0+ or 3.0+).

### 4.1 Complete ESP32 Source Code (`esp32_ble_scanner.ino`)

```cpp
#include <Arduino.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>

// -----------------------------------------------------------------------------
// BLE Configuration (Must match laptop backend/core/config.py)
// -----------------------------------------------------------------------------
#define DEVICE_NAME            "ESP32-Reader-1"
#define SERVICE_UUID           "0e262960-ebfc-4437-9142-ae016b51a917"
#define CHARACTERISTIC_RX_UUID "0e262961-ebfc-4437-9142-ae016b51a917"
#define CHARACTERISTIC_TX_UUID "0e262962-ebfc-4437-9142-ae016b51a917"

// Pre-shared security token configured in backend/core/config.py
const char* AUTH_TOKEN = "er_secure_token_2026";

// -----------------------------------------------------------------------------
// State Variables
// -----------------------------------------------------------------------------
BLEServer* pServer = nullptr;
BLECharacteristic* pTxChar = nullptr;
BLECharacteristic* pRxChar = nullptr;

bool isConnected = false;
bool isAuthenticated = false;
String rxBuffer = "";

// Forward declarations
void handleInboundMessage(const String& jsonLine);
void sendJsonLine(const String& payload);

// -----------------------------------------------------------------------------
// Tri-State Advertisement Status Payloads (0xFFFF = Custom, 0x01 = Version)
// Byte 3: 0x00 = FREE (Available, renders Gray on laptops), 0x01 = BUSY (Renders Red)
// -----------------------------------------------------------------------------
const uint8_t ADV_STATUS_FREE[4] = {0xFF, 0xFF, 0x01, 0x00};
const uint8_t ADV_STATUS_BUSY[4] = {0xFF, 0xFF, 0x01, 0x01};

void updateAdvertisementStatus(bool isBusy) {
    BLEAdvertising* pAdvertising = BLEDevice::getAdvertising();
    pAdvertising->stop();

    BLEAdvertisementData advData;
    advData.setFlags(0x06); // General Discoverable + BR_EDR_NOT_SUPPORTED
    advData.setCompleteServices(BLEUUID(SERVICE_UUID));

    const uint8_t* payload = isBusy ? ADV_STATUS_BUSY : ADV_STATUS_FREE;
    advData.setManufacturerData(std::string((char*)payload, 4));

    pAdvertising->setAdvertisementData(advData);
    pAdvertising->start();
}

// -----------------------------------------------------------------------------
// BLE Server Callbacks (Connection Lifecycle & Tri-State Broadcast)
// -----------------------------------------------------------------------------
class ServerCallbacks : public BLEServerCallbacks {
    void onConnect(BLEServer* pServer, esp_ble_gatts_cb_param_t *param) override {
        isConnected = true;
        isAuthenticated = false;
        rxBuffer = "";
        Serial.println("[BLE] Laptop connected! Updating advertisement to BUSY (Red for other laptops)...");
        
        // Re-advertise with BUSY status so adjacent laptops lock it
        updateAdvertisementStatus(true);
    }

    void onDisconnect(BLEServer* pServer) override {
        isConnected = false;
        isAuthenticated = false;
        rxBuffer = "";
        Serial.println("[BLE] Laptop disconnected. Re-advertising as FREE (Gray for all laptops)...");

        // Revert advertisement to FREE
        updateAdvertisementStatus(false);
    }
};

// -----------------------------------------------------------------------------
// BLE RX Callback (Receiving Data from Laptop)
// -----------------------------------------------------------------------------
class RxCallbacks : public BLECharacteristicCallbacks {
    void onWrite(BLECharacteristic* pChar) override {
        String chunk = pChar->getValue();
        if (chunk.length() == 0) return;

        rxBuffer += chunk;

        // Process all complete lines terminated by '\n'
        int nlIndex;
        while ((nlIndex = rxBuffer.indexOf('\n')) != -1) {
            String line = rxBuffer.substring(0, nlIndex);
            rxBuffer = rxBuffer.substring(nlIndex + 1);
            line.trim();
            if (line.length() > 0) {
                handleInboundMessage(line);
            }
        }
    }
};

// -----------------------------------------------------------------------------
// Outbound Transmission Helper
// -----------------------------------------------------------------------------
void sendJsonLine(const String& payload) {
    if (!isConnected || pTxChar == nullptr) {
        Serial.println("[BLE] Cannot send: Laptop not connected.");
        return;
    }

    String line = payload + "\n";
    const uint8_t* data = (const uint8_t*)line.c_str();
    size_t length = line.length();

    // Chunking: Send in slices of 500 bytes (safely within negotiated 517 MTU)
    const size_t CHUNK_SIZE = 500;
    size_t offset = 0;

    while (offset < length) {
        size_t currentChunk = (length - offset > CHUNK_SIZE) ? CHUNK_SIZE : (length - offset);
        pTxChar->setValue((uint8_t*)(data + offset), currentChunk);
        pTxChar->notify();
        offset += currentChunk;
        delay(5); // Brief yield to prevent radio congestion
    }
}

// -----------------------------------------------------------------------------
// Message Parser & Application Logic
// -----------------------------------------------------------------------------
void handleInboundMessage(const String& jsonLine) {
    Serial.print("[RX from Laptop] ");
    Serial.println(jsonLine);

    // Simple parsing for demonstration; in production use ArduinoJson
    if (jsonLine.indexOf("\"action\":\"CONN_ACK\"") != -1) {
        if (jsonLine.indexOf("\"status\":\"AUTHENTICATED\"") != -1) {
            isAuthenticated = true;
            Serial.println("[AUTH] Successfully authenticated with Laptop!");
        } else {
            Serial.println("[AUTH ERROR] Unauthorized token. Check AUTH_TOKEN!");
        }
    } else if (jsonLine.indexOf("\"action\":\"START_SESSION\"") != -1) {
        Serial.println("[SESSION] Active class session pushed to ESP32!");
    } else if (jsonLine.indexOf("\"action\":\"END_SESSION\"") != -1) {
        Serial.println("[SESSION] Session ended. Entering Idle mode.");
    } else if (jsonLine.indexOf("\"action\":\"SCAN_ACK\"") != -1) {
        Serial.println("[ACK] Card scan processed by Laptop.");
    }
}

// -----------------------------------------------------------------------------
// Card Tap Simulation / Hardware Interrupt
// -----------------------------------------------------------------------------
void reportCardScan(const char* rfid, unsigned long timestampSeconds = 0) {
    if (!isAuthenticated) {
        Serial.println("[SCAN] Tap buffered or ignored (Not authenticated).");
        return;
    }

    String scanJson = "{";
    scanJson += "\"action\":\"SCAN\",";
    scanJson += "\"rfid\":\"" + String(rfid) + "\",";
    scanJson += "\"source\":\"ESP32\"";
    if (timestampSeconds > 0) {
        scanJson += ",\"scan_time\":" + String(timestampSeconds);
    }
    scanJson += "}";

    sendJsonLine(scanJson);
}

// -----------------------------------------------------------------------------
// Arduino Setup & Loop
// -----------------------------------------------------------------------------
void setup() {
    Serial.begin(115200);
    delay(1000);
    Serial.println("\n--- Starting ESP32 BLE Attendance Reader ---");

    // 1. Initialize BLE Controller & Stack
    BLEDevice::init(DEVICE_NAME);
    BLEDevice::setMTU(517); // Request maximum 517 byte MTU for fast JSON throughput

    // 2. Create GATT Server
    pServer = BLEDevice::createServer();
    pServer->setCallbacks(new ServerCallbacks());

    // 3. Create Primary Attendance Service
    BLEService* pService = pServer->createService(SERVICE_UUID);

    // 4. Create TX Characteristic (Laptop listens to notifications)
    pTxChar = pService->createCharacteristic(
        CHARACTERISTIC_TX_UUID,
        BLECharacteristic::PROPERTY_NOTIFY
    );
    pTxChar->addDescriptor(new BLE2902()); // Client Characteristic Configuration Descriptor

    // 5. Create RX Characteristic (Laptop writes commands)
    pRxChar = pService->createCharacteristic(
        CHARACTERISTIC_RX_UUID,
        BLECharacteristic::PROPERTY_WRITE | BLECharacteristic::PROPERTY_WRITE_NR
    );
    pRxChar->setCallbacks(new RxCallbacks());

    // 6. Start Service & Advertising
    pService->start();

    BLEAdvertising* pAdvertising = BLEDevice::getAdvertising();
    pAdvertising->addServiceUUID(SERVICE_UUID);
    pAdvertising->setScanResponse(true);
    pAdvertising->setMinPreferred(0x06); // Functions that help with iPhone connections
    pAdvertising->setMinPreferred(0x12);
    BLEDevice::startAdvertising();

    Serial.println("[BLE] Advertising started. Ready for Laptop connection.");
}

void loop() {
    // Once connected, immediately send the authentication handshake
    static bool handshakeSent = false;

    if (isConnected && !handshakeSent) {
        delay(200); // Allow laptop time to complete GATT discovery and subscribe to TX
        
        String connReq = "{";
        connReq += "\"action\":\"CONN_REQ\",";
        connReq += "\"token\":\"" + String(AUTH_TOKEN) + "\",";
        connReq += "\"device_type\":\"ESP32\",";
        connReq += "\"device_id\":\"" + String(DEVICE_NAME) + "\"";
        connReq += "}";

        Serial.println("[BLE] Sending CONN_REQ handshake...");
        sendJsonLine(connReq);
        handshakeSent = true;
    }

    if (!isConnected) {
        handshakeSent = false;
    }

    // Example: Read serial input from USB to test card scans manually
    if (Serial.available()) {
        String card = Serial.readStringUntil('\n');
        card.trim();
        if (card.length() > 0) {
            reportCardScan(card.c_str());
        }
    }

    delay(20);
}
```

---

## 5. Android Mobile Application Implementation (Kotlin)

On Android, the phone acts as a **GATT Server and BLE Peripheral Advertiser** using Android's native `BluetoothGattServer` and `BluetoothLeAdvertiser` APIs.

### 5.1 AndroidManifest.xml Permissions
For Android 12+ (API level 31+), declare modern Bluetooth permissions:

```xml
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="com.example.attendance">

    <!-- BLE Hardware Feature Requirement -->
    <uses-feature android:name="android.hardware.bluetooth_le" android:required="true" />

    <!-- Android 12+ (API 31+) Permissions -->
    <uses-permission android:name="android.permission.BLUETOOTH_ADVERTISE" />
    <uses-permission android:name="android.permission.BLUETOOTH_CONNECT" />

    <!-- Legacy Permissions for Android 11 and lower -->
    <uses-permission android:name="android.permission.BLUETOOTH" android:maxSdkVersion="30" />
    <uses-permission android:name="android.permission.BLUETOOTH_ADMIN" android:maxSdkVersion="30" />
    <uses-permission android:name="android.permission.ACCESS_FINE_LOCATION" android:maxSdkVersion="30" />

</manifest>
```

### 5.2 Complete Android BLE Manager in Kotlin (`AttendanceBleServer.kt`)

```kotlin
package com.example.attendance.ble

import android.annotation.SuppressLint
import android.bluetooth.*
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.bluetooth.le.BluetoothLeAdvertiser
import android.content.Context
import android.os.ParcelUuid
import android.util.Log
import org.json.JSONObject
import java.nio.charset.StandardCharsets
import java.util.*

class AttendanceBleServer(
    private val context: Context,
    private val onMessageReceived: (JSONObject) -> Unit
) {
    companion object {
        private const val TAG = "AttendanceBleServer"

        // Active Custom Transparent UART Service UUID configuration (matches laptop backend/core/config.py)
        val SERVICE_UUID: UUID = UUID.fromString("0e262960-ebfc-4437-9142-ae016b51a917")
        val RX_CHAR_UUID: UUID = UUID.fromString("0e262961-ebfc-4437-9142-ae016b51a917") // Laptop writes to Phone
        val TX_CHAR_UUID: UUID = UUID.fromString("0e262962-ebfc-4437-9142-ae016b51a917") // Phone notifies Laptop
        val CCCD_UUID: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")

        const val AUTH_TOKEN = "er_secure_token_2026"
        const val DEVICE_NAME = "Phone-Android"
    }

    private val bluetoothManager = context.getSystemService(Context.BLUETOOTH_SERVICE) as BluetoothManager
    private val bluetoothAdapter = bluetoothManager.adapter
    private var gattServer: BluetoothGattServer? = null
    private var advertiser: BluetoothLeAdvertiser? = null

    private var connectedDevice: BluetoothDevice? = null
    private var isSubscribed = false
    private val rxAccumulator = StringBuilder()

    // -------------------------------------------------------------------------
    // Start / Stop Lifecycle
    // -------------------------------------------------------------------------
    @SuppressLint("MissingPermission")
    fun start() {
        if (bluetoothAdapter == null || !bluetoothAdapter.isEnabled) {
            Log.e(TAG, "Bluetooth adapter is disabled or unavailable.")
            return
        }

        setupGattServer()
        startAdvertising()
    }

    @SuppressLint("MissingPermission")
    fun stop() {
        stopAdvertising()
        gattServer?.clearServices()
        gattServer?.close()
        gattServer = null
        connectedDevice = null
        isSubscribed = false
        Log.i(TAG, "BLE Server stopped.")
    }

    // -------------------------------------------------------------------------
    // GATT Server Setup
    // -------------------------------------------------------------------------
    @SuppressLint("MissingPermission")
    private fun setupGattServer() {
        gattServer = bluetoothManager.openGattServer(context, gattServerCallback)

        val service = BluetoothGattService(SERVICE_UUID, BluetoothGattService.SERVICE_TYPE_PRIMARY)

        // 1. RX Characteristic: Laptop writes commands to Phone
        val rxChar = BluetoothGattCharacteristic(
            RX_CHAR_UUID,
            BluetoothGattCharacteristic.PROPERTY_WRITE or
            BluetoothGattCharacteristic.PROPERTY_WRITE_NO_RESPONSE,
            BluetoothGattCharacteristic.PERMISSION_WRITE
        )

        // 2. TX Characteristic: Phone pushes notifications & events to Laptop
        val txChar = BluetoothGattCharacteristic(
            TX_CHAR_UUID,
            BluetoothGattCharacteristic.PROPERTY_NOTIFY or BluetoothGattCharacteristic.PROPERTY_READ,
            BluetoothGattCharacteristic.PERMISSION_READ
        )

        // Add 0x2902 CCCD Descriptor so laptop can subscribe to TX notifications
        val cccd = BluetoothGattDescriptor(
            CCCD_UUID,
            BluetoothGattDescriptor.PERMISSION_WRITE or BluetoothGattDescriptor.PERMISSION_READ
        )
        txChar.addDescriptor(cccd)

        service.addCharacteristic(rxChar)
        service.addCharacteristic(txChar)
        gattServer?.addService(service)
        Log.i(TAG, "GATT Server configured with Service UUID: $SERVICE_UUID (RX=$RX_CHAR_UUID, TX=$TX_CHAR_UUID)")
    }

    // -------------------------------------------------------------------------
    // BLE Advertising
    // -------------------------------------------------------------------------
    @SuppressLint("MissingPermission")
    private fun startAdvertising() {
        advertiser = bluetoothAdapter.bluetoothLeAdvertiser
        if (advertiser == null) {
            Log.e(TAG, "Device does not support BLE Peripheral advertising.")
            return
        }

        val settings = AdvertiseSettings.Builder()
            .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_BALANCED)
            .setConnectable(true)
            .setTimeout(0) // Advertise indefinitely
            .setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_HIGH)
            .build()

        val data = AdvertiseData.Builder()
            .setIncludeDeviceName(true)
            .addServiceUuid(ParcelUuid(SERVICE_UUID))
            .build()

        // Set adapter name to ensure discovery by laptop filter
        bluetoothAdapter.name = DEVICE_NAME

        advertiser?.startAdvertising(settings, data, advertiseCallback)
    }

    @SuppressLint("MissingPermission")
    private fun stopAdvertising() {
        advertiser?.stopAdvertising(advertiseCallback)
    }

    private val advertiseCallback = object : AdvertiseCallback() {
        override fun onStartSuccess(settingsInEffect: AdvertiseSettings?) {
            Log.i(TAG, "BLE Advertising started successfully as '$DEVICE_NAME'")
        }

        override fun onStartFailure(errorCode: Int) {
            Log.e(TAG, "BLE Advertising failed with error code: $errorCode")
        }
    }

    // -------------------------------------------------------------------------
    // GATT Server Callback (Connection & IO Handlers)
    // -------------------------------------------------------------------------
    private val gattServerCallback = object : BluetoothGattServerCallback() {

        @SuppressLint("MissingPermission")
        override fun onConnectionStateChange(device: BluetoothDevice, status: Int, newState: Int) {
            if (newState == BluetoothProfile.STATE_CONNECTED) {
                Log.i(TAG, "Laptop connected: ${device.address}")
                connectedDevice = device
                rxAccumulator.clear()
                // IMPORTANT: Do NOT call gattServer?.connect(device, false) here!
                // Calling connect() registers a persistent client-side handle in Android's Bluetooth stack,
                // which prevents immediate disconnection and causes 20-30s supervision timeouts.
            } else if (newState == BluetoothProfile.STATE_DISCONNECTED) {
                Log.i(TAG, "Laptop disconnected.")
                connectedDevice = null
                isSubscribed = false
                rxAccumulator.clear()
                // Restart advertising to allow automatic reconnection
                startAdvertising()
            }
        }

        @SuppressLint("MissingPermission")
        override fun onDescriptorReadRequest(
            device: BluetoothDevice,
            requestId: Int,
            offset: Int,
            descriptor: BluetoothGattDescriptor
        ) {
            if (descriptor.uuid == CCCD_UUID) {
                val value = if (isSubscribed) {
                    BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                } else {
                    BluetoothGattDescriptor.DISABLE_NOTIFICATION_VALUE
                }
                gattServer?.sendResponse(device, requestId, BluetoothGatt.GATT_SUCCESS, offset, value)
            } else {
                gattServer?.sendResponse(device, requestId, BluetoothGatt.GATT_SUCCESS, offset, null)
            }
        }

        @SuppressLint("MissingPermission")
        override fun onDescriptorWriteRequest(
            device: BluetoothDevice,
            requestId: Int,
            descriptor: BluetoothGattDescriptor,
            preparedWrite: Boolean,
            responseNeeded: Boolean,
            offset: Int,
            value: ByteArray?
        ) {
            if (descriptor.uuid == CCCD_UUID) {
                isSubscribed = Arrays.equals(value, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE)
                Log.i(TAG, "Laptop notification subscription state: $isSubscribed")

                if (responseNeeded) {
                    gattServer?.sendResponse(device, requestId, BluetoothGatt.GATT_SUCCESS, 0, null)
                }

                // When laptop subscribes, immediately send authentication handshake
                if (isSubscribed) {
                    sendHandshake()
                }
            }
        }

        @SuppressLint("MissingPermission")
        override fun onCharacteristicReadRequest(
            device: BluetoothDevice,
            requestId: Int,
            offset: Int,
            characteristic: BluetoothGattCharacteristic
        ) {
            gattServer?.sendResponse(device, requestId, BluetoothGatt.GATT_SUCCESS, offset, characteristic.value)
        }

        @SuppressLint("MissingPermission")
        override fun onCharacteristicWriteRequest(
            device: BluetoothDevice,
            requestId: Int,
            characteristic: BluetoothGattCharacteristic,
            preparedWrite: Boolean,
            responseNeeded: Boolean,
            offset: Int,
            value: ByteArray?
        ) {
            if (responseNeeded) {
                gattServer?.sendResponse(device, requestId, BluetoothGatt.GATT_SUCCESS, 0, null)
            }

            if (value != null && value.isNotEmpty()) {
                val chunk = String(value, StandardCharsets.UTF_8)
                rxAccumulator.append(chunk)

                // Process complete lines delimited by '\n'
                var nlIndex = rxAccumulator.indexOf("\n")
                while (nlIndex != -1) {
                    val line = rxAccumulator.substring(0, nlIndex).trim()
                    rxAccumulator.delete(0, nlIndex + 1)

                    if (line.isNotEmpty()) {
                        try {
                            val json = JSONObject(line)
                            onMessageReceived(json)
                        } catch (e: Exception) {
                            Log.e(TAG, "Malformed JSON received: $line", e)
                        }
                    }
                    nlIndex = rxAccumulator.indexOf("\n")
                }
            }
        }
    }

    private fun onMessageReceived(json: JSONObject) {
        val action = json.optString("action")
        when (action) {
            "LAPTOP_ANNOUNCE" -> {
                val laptopName = json.optString("laptop_name", "Teacher Laptop")
                val room = json.optString("room", "Unknown Room")
                Log.i(TAG, "Received LAPTOP_ANNOUNCE: $laptopName in Room $room")
                // Option B: Surface consent dialog to user. If accepted, send handshake:
                sendHandshake()
            }
            "CONN_ACK" -> {
                val status = json.optString("status")
                if (status == "AUTHENTICATED") {
                    Log.i(TAG, "Authenticated successfully with Laptop (minimal auth: 0 session data leaked)!")
                    // Option A: Enable real-time live event broadcasts from laptop
                    // sendAutoSyncOn()
                    // Option B: Trigger 2-phase offline database synchronization
                    // sendSyncPush(...)
                }
            }
            "AUTO_SYNC_ACK" -> {
                val autoSync = json.optBoolean("auto_sync", false)
                Log.i(TAG, "Laptop AUTO_SYNC status updated: $autoSync")
            }
            "DISCONNECT_ACK" -> {
                Log.i(TAG, "Laptop acknowledged DISCONNECT. Cleaning up link...")
                connectedDevice?.let { dev ->
                    try {
                        gattServer?.cancelConnection(dev)
                    } catch (e: SecurityException) {
                        Log.e(TAG, "SecurityException on cancelConnection", e)
                    }
                }
                connectedDevice = null
                isSubscribed = false
                startAdvertising()
            }
        }
    }

    // -------------------------------------------------------------------------
    // Outbound Message Sending
    // -------------------------------------------------------------------------
    @SuppressLint("MissingPermission")
    fun sendJson(payload: JSONObject) {
        val device = connectedDevice
        val server = gattServer
        if (device == null || server == null || !isSubscribed) {
            Log.w(TAG, "Cannot send JSON: Laptop is not connected or not subscribed.")
            return
        }

        val service = server.getService(SERVICE_UUID) ?: return
        val txChar = service.getCharacteristic(TX_CHAR_UUID) ?: return

        val line = payload.toString() + "\n"
        val bytes = line.toByteArray(StandardCharsets.UTF_8)

        // Safe chunking in 500-byte slices
        val chunkSize = 500
        var offset = 0

        while (offset < bytes.size) {
            val length = Math.min(bytes.size - offset, chunkSize)
            val chunk = ByteArray(length)
            System.arraycopy(bytes, offset, chunk, 0, length)

            txChar.value = chunk
            server.notifyCharacteristicChanged(device, txChar, false)
            offset += length

            Thread.sleep(10) // Brief yield between chunks
        }
    }

    // -------------------------------------------------------------------------
    // Handshake & Application Protocol Actions
    // -------------------------------------------------------------------------
    private fun sendHandshake() {
        val handshake = JSONObject().apply {
            put("action", "CONN_REQ")
            put("token", AUTH_TOKEN)
            put("device_type", "PHONE")
            put("device_id", DEVICE_NAME)
        }
        Log.i(TAG, "Sending CONN_REQ to Laptop...")
        sendJson(handshake)
    }

    fun sendAutoSyncOn() {
        val obj = JSONObject().apply {
            put("action", "AUTO_SYNC_ON")
        }
        sendJson(obj)
    }

    fun sendAutoSyncOff() {
        val obj = JSONObject().apply {
            put("action", "AUTO_SYNC_OFF")
        }
        sendJson(obj)
    }

    fun sendSyncPush(lastSyncTimestamp: Long, offlineSessions: List<JSONObject>, offlineAttendances: List<JSONObject>) {
        val pushObj = JSONObject().apply {
            put("action", "SYNC_PUSH")
            put("device_id", DEVICE_NAME)
            put("last_sync_timestamp", lastSyncTimestamp)
            put("sessions", offlineSessions)
            put("attendances", offlineAttendances)
        }
        sendJson(pushObj)
    }

    fun sendDeleteAck(confirmedIds: List<String>) {
        val ackObj = JSONObject().apply {
            put("action", "DELETE_ACK")
            put("device_id", DEVICE_NAME)
            put("deleted_confirmed", confirmedIds)
        }
        sendJson(ackObj)
    }

    // -------------------------------------------------------------------------
    // Graceful Disconnection (Bypasses 20-30s supervision timeout)
    // -------------------------------------------------------------------------
    @SuppressLint("MissingPermission")
    fun requestDisconnect() {
        if (connectedDevice == null) {
            Log.w(TAG, "No device connected to disconnect.")
            return
        }
        Log.i(TAG, "Requesting graceful disconnect from Laptop...")
        val disconnectPayload = JSONObject().apply {
            put("action", "DISCONNECT")
        }
        sendJson(disconnectPayload)
        // Note: The Laptop will reply with {"action": "DISCONNECT_ACK"} and immediately sever the Link Layer connection.
    }
}
```

### 5.3 Android Background Service & App Swipe Lifecycle (`onTaskRemoved`)

When running inside an Android `Service`, swiping away the app from the recent apps screen destroys the foreground activity hierarchy. To ensure the BLE link is torn down cleanly in $< 100\text{ ms}$ instead of stranding the connection in a 20–30 second Bluetooth supervision timeout:

```kotlin
package com.example.attendance.ble

import android.app.Service
import android.content.Intent
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.util.Log

class AttendanceBleService : Service() {
    companion object {
        private const val TAG = "AttendanceBleService"
    }

    private var bleServer: AttendanceBleServer? = null

    override fun onCreate() {
        super.onCreate()
        bleServer = AttendanceBleServer(this) { json ->
            Log.d(TAG, "Inbound packet from laptop: $json")
        }
        bleServer?.start()
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        super.onTaskRemoved(rootIntent)
        Log.i(TAG, "App swiped away by user. Sending DISCONNECT notification to Laptop...")

        // Gracefully notify laptop so it issues LL_TERMINATE_IND immediately
        bleServer?.requestDisconnect()

        // Yield ~150ms for the radio TX FIFO to flush over BLE before closing the server
        Handler(Looper.getMainLooper()).postDelayed({
            bleServer?.stop()
            stopSelf()
        }, 150)
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
```

---

## 6. End-to-End Handshake & Lifecycle Sequence

```mermaid
sequenceDiagram
    autonumber
    participant Dev as Peripheral (ESP32 / Android Phone)
    participant BLE as Laptop BLEManager (bleak)
    participant Disp as ActionDispatcher
    participant App as Backend State & SQLite

    Note over Dev: 1. Setup GATT Service (COMMS_UUID)<br/>2. Start Advertising (Status: 0x00 FREE)
    
    BLE->>Dev: Scan detects advertised COMMS_UUID (Discovered into 'Ready to connect')
    Note over BLE: Operator clicks '+ Connect' on discovered device
    BLE->>Dev: Connect (BleakClient.connect)
    BLE->>Dev: Write to CCCD (0x2902) to subscribe to TX notifications
    BLE->>Dev: Write to RX: {"action": "LAPTOP_ANNOUNCE", "laptop_name": "Prof-Laptop", "room": "PR301"}\n

    Note over Dev: Phone prompts teacher: Accept / Decline<br/>(ESP32 updates status to 0x01 BUSY)
    Dev->>BLE: {"action": "CONN_REQ", "token": "er_secure_token_2026", "device_type": "PHONE", "device_id": "Pixel-8"}\n
    
    BLE->>Disp: dispatch(CONN_REQ)
    Disp->>App: Validate HMAC token
    App-->>Disp: Authenticated (classified by device_type -> moved to Phones or ESP32s)
    Disp-->>BLE: CONN_ACK payload
    BLE->>Dev: Write to RX: {"action": "CONN_ACK", "status": "AUTHENTICATED", "device_type": "PHONE"}\n

    opt Optional Real-Time Broadcast Subscription (Phone)
        Dev->>BLE: Write to TX: {"action": "AUTO_SYNC_ON"}\n
        BLE->>Disp: dispatch(AUTO_SYNC_ON)
        Disp-->>BLE: {"action": "AUTO_SYNC_ACK", "status": "SUCCESS", "auto_sync": true}
        BLE->>Dev: Write to RX: {"action": "AUTO_SYNC_ACK", "status": "SUCCESS", "auto_sync": true}\n
    end

    Note over Dev,App: 2-Phase Synchronization (Phone) / Live Scans (ESP32)
    Dev->>BLE: Write to TX: {"action": "SYNC_PUSH", "device_id": "Pixel-8", ...}\n
    BLE->>Disp: dispatch(SYNC_PUSH)
    Disp->>App: SyncService.process_sync_push() (Updates SyncedDevices)
    App-->>Disp: SYNC_REPLY payload (Server deltas + tombstones)
    Disp-->>BLE: SYNC_REPLY payload
    BLE->>Dev: Write to RX: {"action": "SYNC_REPLY", ...}\n

    Dev->>BLE: Write to TX: {"action": "DELETE_ACK", "device_id": "Pixel-8", ...}\n
    BLE->>Disp: dispatch(DELETE_ACK)
    Disp->>App: SyncService.process_delete_ack() (Purges tombstones older than active min_sync, 30d TTL)
    App-->>Disp: {"status": "SUCCESS", "purged_count": N}
    Disp-->>BLE: DELETE_ACK confirmation
    BLE->>Dev: Write to RX: {"status": "SUCCESS", "purged_count": N}\n

    Note over Dev,App: Normal Operation: Direct Session Push (Phone) & Scans (ESP32)
    opt Phone Direct Session Push
        Dev->>BLE: Write to TX: {"action": "SESSION_PUSH", "session_id": "...", "class_id": "...", "attendances": [...]}\n
        BLE->>Disp: dispatch(SESSION_PUSH)
        Disp->>App: SyncService.process_session_push() (Creates session, records attendances, fetches subject metrics)
        Disp-->>BLE: {"action": "SESSION_PUSH_ACK", "status": "SUCCESS", "message": "...", "attendance_metrics": {...}}
        BLE->>Dev: Write to RX: {"action": "SESSION_PUSH_ACK", ...}\n
    end
    Dev->>BLE: Write to TX: {"action": "SCAN", "rfid": "CARD-001", "source": "ESP32"}\n
    BLE->>Disp: dispatch(SCAN)
    Disp->>App: AttendanceService.record_scan()
    App-->>Disp: Scan result (OK / DUPLICATE / UNREGISTERED / LATE_REJECTED)
    Disp-->>BLE: SCAN_ACK payload
    BLE->>Dev: Write to RX: {"action": "SCAN_ACK", "status": "OK", "student_name": "Ion Popescu"}\n

    opt Graceful Disconnection Handshake (Bypasses 20-30s Supervision Timeout)
        Dev->>BLE: Write to TX: {"action": "DISCONNECT"}\n
        BLE->>Disp: dispatch(DISCONNECT)
        Disp-->>BLE: {"action": "DISCONNECT_ACK", "status": "SUCCESS"}
        BLE->>Dev: Write to RX: {"action": "DISCONNECT_ACK", "status": "SUCCESS"}\n
        BLE->>Dev: LL_TERMINATE_IND (BleakClient.disconnect in <100ms)
        Dev->>Dev: Reverts to DISCONNECTED state, restarts advertising
    end
```

---

## 7. Troubleshooting & Verification Checklist

| Symptom | Cause | Solution |
| :--- | :--- | :--- |
| **Laptop scanner does not find the device** | Service UUID is not included in the advertisement packet, or Bluetooth is disabled. | Ensure `pAdvertising->addServiceUUID(SERVICE_UUID)` is called on ESP32 or `addServiceUuid(...)` is in the Android advertise data. |
| **Laptop connects but immediately disconnects** | `CONN_REQ` was not sent, or token was invalid. | Verify that the device pushes `CONN_REQ` with token `er_secure_token_2026` right after notifications are enabled on the CCCD descriptor. |
| **JSON messages truncated or dropped** | Message exceeded BLE MTU and was not chunked, or was missing trailing `\n`. | Always append `\n` to every JSON payload. Call `BLEDevice::setMTU(517)` on ESP32 or chunk transmissions into $\le 500$ byte slices. |
| **Phone disconnect hangs for 20–30 seconds before unblocking** | Device called `gattServer.connect(device, false)` on incoming Central connection, or connection dropped abruptly without handshake. | Never call `gattServer.connect()` for incoming connections; implement the `DISCONNECT` $\to$ `DISCONNECT_ACK` handshake so the Laptop terminates the BLE Link Layer instantly. |
| **Windows BLE adapter error in logs** | Bluetooth adapter turned off or Windows Bluetooth radio disabled. | Enable Bluetooth in Windows Settings. Ensure no other application has locked the Bluetooth adapter in exclusive mode. |
