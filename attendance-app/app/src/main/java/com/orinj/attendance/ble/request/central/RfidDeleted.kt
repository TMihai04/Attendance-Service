package com.orinj.attendance.ble.request.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.utils.Constants

data class RfidDeleted(
    @SerializedName("action") val action: String = Constants.BleAction.RFID_DELETED,
    @SerializedName("rfid") val rfid: String,
): MessageJSONable() {
    fun toEntity(): Card = Card(
        rfid = rfid,
        studentId = ""
    )
}
