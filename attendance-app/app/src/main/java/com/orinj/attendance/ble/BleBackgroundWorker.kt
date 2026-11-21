package com.orinj.attendance.ble

import android.Manifest
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGattServer
import android.content.Context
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
import com.orinj.attendance.ble.response.SyncReply
import com.orinj.attendance.persistence.DataRepository
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.runBlocking
import java.util.UUID
import kotlin.math.min
import kotlin.reflect.KClass

class BleBackgroundWorker(
    private val methods: Map<KClass<out MessageJSONable>, (MessageJSONable) -> Unit>,
    private val gattServer: BluetoothGattServer,
    private val appId: String,
    serviceUuid: UUID,
    characteristicUuid: UUID,
) {
    val TAG = "BleBackgroundWorker"
    private val characteristic = gattServer
        .getService(serviceUuid)
        .getCharacteristic(characteristicUuid)

    private var requestChunked: String = ""

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    fun handleRequest(
        device: BluetoothDevice,
        offset: Int,
        payload: ByteArray?
    ) : MessageJSONable? {
        val jsonString = payload?.decodeToString()
        if (jsonString == null) {
            disconnectDevice(device)
            requestChunked = ""
            return null
        }

        var message: MessageJSONable
        try {
            try {
                message = MessageDeserializer.fromJson(jsonString)
                requestChunked = ""
            } catch (_: JsonParseException) {
                requestChunked += jsonString
                message = MessageDeserializer.fromJson(requestChunked)
            }
        } catch (e: JsonParseException) {
            e.message?.let {
                 if (it.startsWith("Unknown action:")) {
                     Log.e(TAG, it)
                 } else {
                     Log.d(TAG, "Received chunked message, waiting for next chunk")
                 }
            }
            return null
        }

        // Handle requests
        methods[message::class]?.invoke(message)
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
        val jsonString = jsonable.toJson()
        Log.d(TAG, "Sending message: $jsonString")

        val payload = jsonString.encodeToByteArray()

        for (i in 0..<payload.size step 512) {
            val chunk = if (payload.size <= 512) {
                payload
            } else {
                payload.slice(i..<min(i + 512, payload.size)).toByteArray()
            }

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                gattServer.notifyCharacteristicChanged(
                    device,
                    characteristic,
                    false,
                    chunk
                )
            } else {
                @Suppress("DEPRECATION")
                characteristic.value = chunk
                @Suppress("DEPRECATION")
                gattServer.notifyCharacteristicChanged(
                    device,
                    characteristic,
                    false
                )
            }
        }
    }

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    private fun sendAuthenticateDevice(device: BluetoothDevice) {
        sendMessage(
            device,
            AuthRequest(deviceId = appId)
        )
    }

    private fun syncPhaseOne(device: BluetoothDevice) {

    }
}