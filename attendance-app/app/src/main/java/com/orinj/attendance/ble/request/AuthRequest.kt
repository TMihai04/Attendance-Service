package com.orinj.attendance.ble.request

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class AuthRequest(
    @SerializedName("action") val action: String = Constants.BleAction.CONN_REQ,
    @SerializedName("token") val token: String = "er_secure_token_2026",
    @SerializedName("device_type") val deviceTpe: String = "PHONE",
    @SerializedName("device_id") val deviceId: String = "Pula pizda coaiele"
): MessageJSONable()
