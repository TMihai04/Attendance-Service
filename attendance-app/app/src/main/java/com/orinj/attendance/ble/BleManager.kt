package com.orinj.attendance.ble

import android.Manifest
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothGattServer
import android.bluetooth.BluetoothGattServerCallback
import android.bluetooth.BluetoothGattService
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.bluetooth.le.BluetoothLeAdvertiser
import android.content.Context
import android.os.Build
import android.os.ParcelUuid
import android.util.Log
import androidx.annotation.RequiresPermission
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.google.gson.JsonParseException
import com.orinj.attendance.ble.message.MessageDeserializer
import com.orinj.attendance.ble.request.AuthRequest
import com.orinj.attendance.ble.request.LaptopAnnounce
import java.util.UUID

object BleManager {
    val TAG = "BleManager"
    var isAdvertising: Boolean by mutableStateOf(false)
    var isConnected: Boolean by mutableStateOf(false)

    private var bluetoothManager: BluetoothManager? = null
    private var bluetoothAdapter: BluetoothAdapter? = null
    private var advertiser: BluetoothLeAdvertiser? = null
    private var gattServer: BluetoothGattServer? = null

    private val SERVICE_UUID = UUID.fromString("6E400001-B5A3-F393-E0A9-E50E24DCCA9E")
    private val CHARACTERISTIC_UUID_RX = UUID.fromString("6E400002-B5A3-F393-E0A9-E50E24DCCA9E")
    private val CHARACTERISTIC_UUID_TX = UUID.fromString("6E400003-B5A3-F393-E0A9-E50E24DCCA9E")
    private val CCCD_UUID = UUID.fromString("00002902-0000-1000-8000-00805F9B34FB")
    private val parcelServiceUuid = ParcelUuid(SERVICE_UUID)

    private var connectedDevice: BluetoothDevice? = null
    private var hasDeviceAnnouncedItself: Boolean = false
    private var isAuthenticated: Boolean = false

    private val advertiseCallback = object : AdvertiseCallback() {
        override fun onStartSuccess(settingsInEffect: AdvertiseSettings?) {
            super.onStartSuccess(settingsInEffect)

            Log.d(TAG, "Successfully started advertiser")
            isAdvertising = true
        }

        override fun onStartFailure(errorCode: Int) {
            super.onStartFailure(errorCode)

            Log.w(TAG, "Failed to start advertiser")
            isAdvertising = false
        }
    }

    private val serverCallback = object : BluetoothGattServerCallback() {
        override fun onServiceAdded(status: Int, service: BluetoothGattService?) {
            super.onServiceAdded(status, service)

            Log.d(TAG, "Added service - ${service?.uuid}")

            gattServer?.services?.forEach { svc ->
                Log.d(TAG, "SVC ${svc.uuid}")
                svc.characteristics.forEach { ch ->
                    Log.d(TAG, "  CHAR ${ch.uuid} props=${ch.properties} perms=${ch.permissions}")
                }
            }

            if (status == BluetoothGatt.GATT_SUCCESS) {
                startAdvertising()
            }
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onConnectionStateChange(device: BluetoothDevice?, status: Int, newState: Int) {
            super.onConnectionStateChange(device, status, newState)

            if (device == null) return

            Log.d(TAG, "status GATT_SUCCESS: ${status == BluetoothGatt.GATT_SUCCESS}")
            Log.d(TAG, "status: $status")
            Log.d(TAG, "state: $newState")
            when (newState) {
                BluetoothProfile.STATE_CONNECTED -> {
                    if (connectedDevice == device) return
                    if (connectedDevice != null) {
                        gattServer?.cancelConnection(device)
                        return
                    }
                    Log.d(TAG, "Connected a device")

                    isConnected = true
                    connectedDevice = device
                    gattServer?.connect(device, false)
                    stopAdvertising()
                }
                BluetoothProfile.STATE_DISCONNECTED -> {
                    Log.d(TAG, "Disconnected a device")
                    if (connectedDevice == device) {
                        isConnected = false
                        connectedDevice = null
                        hasDeviceAnnouncedItself = false
                        isAuthenticated = false
                        Log.d(TAG, bluetoothManager?.getConnectedDevices(BluetoothGatt.GATT_SERVER)?.map { it.address }?.joinToString { it } ?: "null-devices")
                    }
                }
            }
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onDescriptorWriteRequest(
            device: BluetoothDevice?,
            requestId: Int,
            descriptor: BluetoothGattDescriptor?,
            preparedWrite: Boolean,
            responseNeeded: Boolean,
            offset: Int,
            value: ByteArray?
        ) {
            super.onDescriptorWriteRequest(
                device,
                requestId,
                descriptor,
                preparedWrite,
                responseNeeded,
                offset,
                value
            )

            if (device == null) return

            if (CCCD_UUID == descriptor?.uuid) {
                if (responseNeeded) {
                    gattServer?.sendResponse(
                        device,
                        requestId,
                        BluetoothGatt.GATT_SUCCESS,
                        offset,
                        byteArrayOf(0x00.toByte())
                    )
                }
            } else {
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_REQUEST_NOT_SUPPORTED,
                    offset,
                    null
                )
            }
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onDescriptorReadRequest(
            device: BluetoothDevice?,
            requestId: Int,
            offset: Int,
            descriptor: BluetoothGattDescriptor?
        ) {
            super.onDescriptorReadRequest(device, requestId, offset, descriptor)

            if (device == null) return

            if (CCCD_UUID == descriptor?.uuid) {
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_SUCCESS,
                    offset,
                    BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                )
            } else {
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_REQUEST_NOT_SUPPORTED,
                    offset,
                    null
                )
            }
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onCharacteristicReadRequest(
            device: BluetoothDevice?,
            requestId: Int,
            offset: Int,
            characteristic: BluetoothGattCharacteristic?
        ) {
            super.onCharacteristicReadRequest(device, requestId, offset, characteristic)

            Log.d(TAG, "r: $requestId, of: $offset, ch: ${characteristic?.service?.uuid}")

            if (device == null) return

            if (characteristic?.uuid != CHARACTERISTIC_UUID_TX) {
                Log.w(TAG, "Tried reading unavailable characteristic - ${characteristic?.uuid}")
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_REQUEST_NOT_SUPPORTED,
                    offset,
                    null
                )
            }

            gattServer?.sendResponse(
                device,
                requestId,
                BluetoothGatt.GATT_SUCCESS,
                offset,
                null
            )
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onCharacteristicWriteRequest(
            device: BluetoothDevice?,
            requestId: Int,
            characteristic: BluetoothGattCharacteristic?,
            preparedWrite: Boolean,
            responseNeeded: Boolean,
            offset: Int,
            value: ByteArray?
        ) {
            super.onCharacteristicWriteRequest(
                device,
                requestId,
                characteristic,
                preparedWrite,
                responseNeeded,
                offset,
                value
            )

            if (device == null) return

            if (characteristic == null || characteristic.uuid != CHARACTERISTIC_UUID_RX) {
                Log.w(TAG, "Tried writing unavailable characteristic - ${characteristic?.uuid}")
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_REQUEST_NOT_SUPPORTED,
                    offset,
                    null
                )
            }

            // Might not be needed if `responseNeeded` is always false
            if (responseNeeded) {
                Log.d(TAG, "Sent back response in CharacteristicWriteRequest()")
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_SUCCESS,
                    offset,
                    null
                )
            }

            val jsonString = value?.decodeToString()
            Log.d(TAG, "r=$requestId, ch=${characteristic?.uuid}, pw=$preparedWrite, rn=$responseNeeded, of=$offset, v=$jsonString")

            // TODO: Move other comm logic elsewhere (background)
            try {
                val json = MessageDeserializer.fromJson(jsonString ?: "{\"action\": \"NULL\"}")
                if (!hasDeviceAnnouncedItself && json !is LaptopAnnounce) {
                    Log.w(TAG, "First device message is not 'LAPTOP_ANNOUNCE'")
                    disconnectDevice()
                } else {
                    if (!isAuthenticated) {
                        Log.d(TAG, "Connected device announced itself")
                        hasDeviceAnnouncedItself = true

                        val authReqJson = AuthRequest().toJson()
                        val charRx = gattServer?.getService(SERVICE_UUID)
                            ?.getCharacteristic(CHARACTERISTIC_UUID_TX)!!
                        Log.d(TAG, "Sending: $authReqJson")
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                            gattServer?.notifyCharacteristicChanged(
                                device,
                                charRx,
                                false,
                                authReqJson.encodeToByteArray()
                            )
                        } else {
                            @Suppress("DEPRECATION")
                            characteristic!!.value = authReqJson.encodeToByteArray()
                            @Suppress("DEPRECATION")
                            gattServer?.notifyCharacteristicChanged(
                                device,
                                charRx,
                                false
                            )
                        }

                        isAuthenticated = true
                    } else {
                        val jsonObject = MessageDeserializer.fromJson(jsonString!!)
                        Log.d(TAG, "jsonObject: ${jsonObject::class.simpleName}")
                    }
                }
            } catch (e: JsonParseException) {
                disconnectDevice()
                e.message?.let { Log.e(TAG, it) }
            }
        }

        override fun onNotificationSent(device: BluetoothDevice?, status: Int) {
            super.onNotificationSent(device, status)

            if (device == null) return

            if (status == BluetoothGatt.GATT_SUCCESS) {
                Log.d(TAG, "Successfully sent notification")
            } else {
                Log.w(TAG, "Failed to send notification")
            }
        }
    }

    fun init(context: Context) {
        bluetoothManager = context.getSystemService(BluetoothManager::class.java)
        bluetoothAdapter = bluetoothManager?.adapter
        advertiser = bluetoothAdapter?.bluetoothLeAdvertiser

        if (bluetoothAdapter == null) Log.w(TAG, "BluetoothAdapter is null")
        if (advertiser == null) Log.w(TAG, "bluetoothLeAdvertiser is null")
    }

    fun canAdvertise(): Boolean = bluetoothAdapter?.isEnabled == true && advertiser != null && !isConnected

    fun startAdvertising() {
        if (!canAdvertise()) return

        val settings = AdvertiseSettings.Builder()
            .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY)
            .setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_MEDIUM)
            .setConnectable(true)
            .setTimeout(0)
            .build()

        val data = AdvertiseData.Builder()
            .setIncludeDeviceName(false)
            .addServiceUuid(parcelServiceUuid)
            .build()

        // TODO: Generate app uuid on first start-up and use it along the device name
        val scanResponse = AdvertiseData.Builder()
            .setIncludeDeviceName(true)
            .build()

        try {
            advertiser?.startAdvertising(settings, data, scanResponse, advertiseCallback)
        } catch (e: SecurityException) {
            e.message?.let { Log.e(TAG, it) }
        }
    }

    fun stopAdvertising() {
        try {
            advertiser?.stopAdvertising(advertiseCallback)
        } catch (e: SecurityException) {
            e.message?.let { Log.e(TAG, it) }
        }
        isAdvertising = false

        Log.d(TAG, "Advertising stopped")
    }

    fun startGattServer(context: Context) {
        Log.d(TAG, "Starting GATT server")

        if (gattServer != null) {
            startAdvertising()
            return
        }

        Log.d(TAG, "Initializing GATT server")
        try {
            val characteristicRx = BluetoothGattCharacteristic(
                CHARACTERISTIC_UUID_RX,
                BluetoothGattCharacteristic.PROPERTY_WRITE or
                        BluetoothGattCharacteristic.PROPERTY_WRITE_NO_RESPONSE,
                BluetoothGattCharacteristic.PERMISSION_WRITE
            )

            val descriptorTx = BluetoothGattDescriptor(
                CCCD_UUID,
                BluetoothGattDescriptor.PERMISSION_READ or
                        BluetoothGattDescriptor.PERMISSION_WRITE
            )
            val characteristicTx = BluetoothGattCharacteristic(
                CHARACTERISTIC_UUID_TX,
                BluetoothGattCharacteristic.PROPERTY_READ or
                        BluetoothGattCharacteristic.PROPERTY_NOTIFY,
                BluetoothGattCharacteristic.PERMISSION_READ
            ).apply { addDescriptor(descriptorTx) }

            val service = BluetoothGattService(
                SERVICE_UUID,
                BluetoothGattService.SERVICE_TYPE_PRIMARY
            ).apply {
                addCharacteristic(characteristicRx)
                addCharacteristic(characteristicTx)
            }

            gattServer = bluetoothManager?.openGattServer(context, serverCallback)?.apply {
                clearServices()
                addService(service)
            }
        } catch (e: SecurityException) {
            e.message?.let { Log.e(TAG, it) }
        }
    }

    fun stopGattServer() {
        Log.d(TAG, "Stopping GATT server")

        disconnectDevice()
        try {
            gattServer?.close()
            gattServer = null
        } catch (e: SecurityException) {
            e.message?.let { Log.e(TAG, it) }
        }

        isConnected = false
    }

    fun disconnectDevice() {
        Log.d(TAG, "Disconnecting device")

        connectedDevice?.let { it ->
            Log.d(TAG, "Changing device flags")

            try {
                Log.d(TAG, "Canceling device connection from server")
                gattServer?.cancelConnection(it)
            } catch (e: SecurityException) {
                e.message?.let { Log.e(TAG, it) }
            }
        }
    }
}