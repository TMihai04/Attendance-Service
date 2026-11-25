package com.orinj.attendance.ble.request.peripheric

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.utils.Constants

// TODO: Not present in the docs
data class ScanNotification(
    @SerializedName("action") val action: String = Constants.BleAction.SCAN,
    @SerializedName("rfid") val rfid: String, // TODO: This should be `studentId`
    @SerializedName("session_id") val sessionId: String,
    @SerializedName("scan_time") val scanTime: Long,
    @SerializedName("source") val source: String = Constants.BleAction.SOURCE,
): MessageJSONable() {
    companion object {
        fun fromData(rfid: String, sessionId: String, scanTime: Long): ScanNotification = ScanNotification(
            rfid = rfid,
            sessionId = sessionId,
            scanTime = scanTime
        )
    }
}
