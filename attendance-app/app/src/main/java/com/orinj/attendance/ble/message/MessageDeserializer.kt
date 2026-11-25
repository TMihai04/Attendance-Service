package com.orinj.attendance.ble.message

import android.util.Log
import com.google.gson.GsonBuilder
import com.google.gson.JsonDeserializationContext
import com.google.gson.JsonDeserializer
import com.google.gson.JsonElement
import com.google.gson.JsonParseException
import com.orinj.attendance.ble.request.central.ClassDeleted
import com.orinj.attendance.ble.request.central.ClassUpdated
import com.orinj.attendance.ble.request.central.LaptopAnnounce
import com.orinj.attendance.ble.request.central.RfidDeleted
import com.orinj.attendance.ble.request.central.StudentDeleted
import com.orinj.attendance.ble.request.central.StudentUpdated
import com.orinj.attendance.ble.request.peripheric.AuthRequest
import com.orinj.attendance.ble.request.peripheric.DisconnectRequest
import com.orinj.attendance.ble.response.central.AuthAck
import com.orinj.attendance.ble.response.central.AutoSyncAck
import com.orinj.attendance.ble.response.central.ErrorResponse
import com.orinj.attendance.ble.response.central.DeleteAckResponse
import com.orinj.attendance.ble.response.central.DisconnectAck
import com.orinj.attendance.ble.response.central.RegisterStudentResponse
import com.orinj.attendance.ble.response.central.SessionPushAck
import com.orinj.attendance.ble.response.central.SyncReply
import com.orinj.attendance.utils.Constants
import java.lang.reflect.Type

class MessageDeserializer : JsonDeserializer<MessageJSONable> {
    override fun deserialize(
        json: JsonElement?,
        typeOfT: Type?,
        context: JsonDeserializationContext?
    ): MessageJSONable? {
        val obj = json?.asJsonObject
        val clazz = when (obj?.get("status")?.asString) {
            // Error response
            Constants.BleAction.STATUS_ERROR -> ErrorResponse::class.java

            // Auth response
            Constants.BleAction.STATUS_AUTHENTICATED -> AuthAck::class.java

            // Response from central to any request made by the peripheral
            Constants.BleAction.STATUS_SUCCESS -> when (val action = obj.get("action")?.asString) {
                Constants.BleAction.SYNC_REPLY -> SyncReply::class.java
                Constants.BleAction.DELETE_ACK -> DeleteAckResponse::class.java
                Constants.BleAction.DISCONNECT_ACK -> DisconnectAck::class.java
                Constants.BleAction.AUTO_SYNC_ACK -> AutoSyncAck::class.java
                Constants.BleAction.REGISTER_STUDENT -> RegisterStudentResponse::class.java
                Constants.BleAction.SESSION_PUSH_ACK -> SessionPushAck::class.java
                else -> {
                    Log.e("BleParser", "action: $action")
                    throw JsonParseException("Unknown action: $action")
                }
            }

            // Requests initiated by central
            null -> when (val action = obj?.get("action")?.asString) {
                Constants.BleAction.LAPTOP_ANNOUNCE -> LaptopAnnounce::class.java
                Constants.BleAction.STUDENT_UPDATED -> StudentUpdated::class.java
                Constants.BleAction.STUDENT_DELETED -> StudentDeleted::class.java
                Constants.BleAction.RFID_DELETED -> RfidDeleted::class.java
                Constants.BleAction.CLASS_UPDATED -> ClassUpdated::class.java
                Constants.BleAction.CLASS_DELETED -> ClassDeleted::class.java
                else -> {
                    Log.e("BleParser", "action: $action")
                    throw JsonParseException("Unknown action: $action")
                }
            }

            else -> {
                Log.e("BleParser", "Incomplete message")
                throw JsonParseException("Incomplete message")
            }
        }

        return context?.deserialize(obj, clazz)
    }

    companion object {
        private val gson = GsonBuilder()
            .registerTypeAdapter(MessageJSONable::class.java, MessageDeserializer())
            .create()

        fun fromJson(json: String): MessageJSONable = gson.fromJson(json, MessageJSONable::class.java)
    }
}