package com.orinj.attendance.ble.request.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.utils.Constants

data class ClassDeleted(
    @SerializedName("action") val action: String = Constants.BleAction.CLASS_DELETED,
    @SerializedName("class_id") val id: String,
): MessageJSONable() {
    fun toEntity(): Course = Course(
        id = id,
        subject = "",
        type = "",
        room = "",
        weekParity = null,
        startInHours = -1,
        duration = -1,
    )
}
