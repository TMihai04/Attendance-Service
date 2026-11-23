package com.orinj.attendance.ble.request.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class LaptopAnnounce(
    @SerializedName("action") val action: String = Constants.BleAction.LAPTOP_ANNOUNCE,
    @SerializedName("laptop_name") val laptopName: String,
    @SerializedName("room") val room: String,
    @SerializedName("timestamp") val timestamp: Long,
) : MessageJSONable()