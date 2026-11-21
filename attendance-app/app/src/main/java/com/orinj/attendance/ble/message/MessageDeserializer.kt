package com.orinj.attendance.ble.message

import com.google.gson.GsonBuilder
import com.google.gson.JsonDeserializationContext
import com.google.gson.JsonDeserializer
import com.google.gson.JsonElement
import com.google.gson.JsonParseException
import com.orinj.attendance.ble.request.AuthRequest
import com.orinj.attendance.ble.request.DisconnectRequest
import com.orinj.attendance.ble.request.LaptopAnnounce
import com.orinj.attendance.ble.response.AuthAck
import com.orinj.attendance.ble.response.DeleteAckResponse
import com.orinj.attendance.ble.response.DisconnectAck
import com.orinj.attendance.ble.response.SyncReply
import com.orinj.attendance.utils.Constants
import java.lang.reflect.Type

class MessageDeserializer : JsonDeserializer<MessageJSONable> {
    override fun deserialize(
        json: JsonElement?,
        typeOfT: Type?,
        context: JsonDeserializationContext?
    ): MessageJSONable? {
        val obj = json?.asJsonObject
        val clazz = when (val action = obj?.get("action")?.asString) {
            Constants.BleAction.LAPTOP_ANNOUNCE -> LaptopAnnounce::class.java
            Constants.BleAction.CONN_REQ -> AuthRequest::class.java
            Constants.BleAction.CONN_ACK -> AuthAck::class.java
            Constants.BleAction.DISCONNECT_REQ -> DisconnectRequest::class.java
            Constants.BleAction.DISCONNECT_ACK -> DisconnectAck::class.java
            Constants.BleAction.SYNC_REPLY -> SyncReply::class.java
            Constants.BleAction.DELETE_ACK -> DeleteAckResponse::class.java
            else -> throw JsonParseException("Unknown action: $action") // TODO: Filter for the `status` field as well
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