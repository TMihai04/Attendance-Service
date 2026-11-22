package com.orinj.attendance.ble.request.peripheric

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class DisconnectRequest(
    @SerializedName("action") val action: String = Constants.BleAction.DISCONNECT_REQ
): MessageJSONable()