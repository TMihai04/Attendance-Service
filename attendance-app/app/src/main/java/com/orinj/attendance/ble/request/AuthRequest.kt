package com.orinj.attendance.ble.request

import android.os.Build
import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants
import kotlinx.coroutines.runBlocking

data class AuthRequest(
    @SerializedName("action") val action: String = Constants.BleAction.CONN_REQ,
    @SerializedName("device_type") val deviceType: String = "PHONE",
    @SerializedName("token") val token: String = "er_secure_token_2026",
    @SerializedName("device_name") val deviceName: String = Build.MODEL,
    @SerializedName("device_id") val deviceId: String,
): MessageJSONable()
