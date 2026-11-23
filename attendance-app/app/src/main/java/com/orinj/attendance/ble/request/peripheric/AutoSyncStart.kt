package com.orinj.attendance.ble.request.peripheric

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class AutoSyncStart(
    @SerializedName("action")  val action: String = Constants.BleAction.AUTO_SYNC_ON
): MessageJSONable()
