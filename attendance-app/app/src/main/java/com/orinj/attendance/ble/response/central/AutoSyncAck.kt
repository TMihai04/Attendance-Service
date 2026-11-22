package com.orinj.attendance.ble.response.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class AutoSyncAck(
    @SerializedName("action") val action: String = Constants.BleAction.AUTO_SYNC_ACK,
    @SerializedName("status") val status: String,
    @SerializedName("auto_sync") val autoSync: Boolean,
): MessageJSONable()
