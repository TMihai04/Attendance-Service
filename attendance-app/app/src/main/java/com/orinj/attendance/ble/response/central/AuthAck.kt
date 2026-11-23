package com.orinj.attendance.ble.response.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class AuthAck(
    @SerializedName("action") val action: String = Constants.BleAction.CONN_ACK,
    @SerializedName("status") val status: String,
    @SerializedName("token") val token: String,
    @SerializedName("device_type") val deviceType: String,
): MessageJSONable()