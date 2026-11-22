package com.orinj.attendance.ble.response.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class DeleteAckResponse(
    @SerializedName("action") val action: String = Constants.BleAction.DELETE_ACK,
    @SerializedName("status") val status: String,
    @SerializedName("message") val message: String,
    @SerializedName("purged_count") val count: Int,
): MessageJSONable()