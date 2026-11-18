package com.orinj.attendance.ble

import android.Manifest
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGattServer
import android.os.Build
import android.util.Log
import androidx.annotation.RequiresPermission
import com.google.gson.JsonParseException
import com.orinj.attendance.ble.message.MessageDeserializer
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.ble.request.AuthRequest
import com.orinj.attendance.ble.request.DisconnectRequest
import com.orinj.attendance.ble.request.LaptopAnnounce
import com.orinj.attendance.ble.response.AuthAck
import java.util.UUID

class BleBackgroundWorker(
    private val gattServer: BluetoothGattServer,
    private val appId: String,
    serviceUuid: UUID,
    characteristicUuid: UUID,
) {
    val TAG = "BleBackgroundWorker"
    private val characteristic = gattServer
        .getService(serviceUuid)
        .getCharacteristic(characteristicUuid)

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    fun handleRequest(device: BluetoothDevice, payload: ByteArray?) : MessageJSONable? {
        val jsonString = payload?.decodeToString()
        if (jsonString == null) {
            disconnectDevice(device)
            return null
        }

        var message: MessageJSONable
        try {
            message = MessageDeserializer.fromJson(jsonString)
        } catch (e: JsonParseException) {
            e.message?.let { Log.e(TAG, it) }
            disconnectDevice(device)
            return null
        }

        // Handle requests
        when (message) {
            is LaptopAnnounce -> sendAuthenticateDevice(device)
        }

        return message
    }

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    fun sendRequest(device: BluetoothDevice, message: MessageJSONable) {
        sendMessage(
            device,
            message
        )
    }

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    fun disconnectDevice(device: BluetoothDevice) {
        sendMessage(
            device,
            DisconnectRequest()
        )
    }

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    private fun sendMessage(device: BluetoothDevice, jsonable: MessageJSONable) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            gattServer.notifyCharacteristicChanged(
                device,
                characteristic,
                false,
                jsonable.toJson().encodeToByteArray()
            )
        } else {
            @Suppress("DEPRECATION")
            characteristic.value = jsonable.toJson().encodeToByteArray()
            @Suppress("DEPRECATION")
            gattServer.notifyCharacteristicChanged(
                device,
                characteristic,
                false
            )
        }
    }

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    private fun sendAuthenticateDevice(device: BluetoothDevice) {
        sendMessage(
            device,
            AuthRequest( // TODO: Change hardcoded values to be fetched
                token = "er_secure_token_2026",
                deviceId = appId,
                deviceName = "sex Banias x Iovinici"
            )
        )
    }
}