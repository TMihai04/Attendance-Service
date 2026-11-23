package com.orinj.attendance.ble.response.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class ErrorResponse(
    @SerializedName("action") val action: String,
    @SerializedName("status") val status: String = Constants.BleAction.STATUS_ERROR,
    @SerializedName("message") val message: String,
): MessageJSONable()