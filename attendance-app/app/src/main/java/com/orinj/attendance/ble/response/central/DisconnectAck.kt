package com.orinj.attendance.ble.response.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class DisconnectAck(
    @SerializedName("action") val action: String = Constants.BleAction.DISCONNECT_ACK,
    @SerializedName("status") val status: String,
): MessageJSONable()