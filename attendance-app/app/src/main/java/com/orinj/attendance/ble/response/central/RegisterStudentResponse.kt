package com.orinj.attendance.ble.response.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class RegisterStudentResponse(
    @SerializedName("action") val action: String = Constants.BleAction.REGISTER_STUDENT,
    @SerializedName("status") val status: String,
    @SerializedName("message") val message: String,
): MessageJSONable()
