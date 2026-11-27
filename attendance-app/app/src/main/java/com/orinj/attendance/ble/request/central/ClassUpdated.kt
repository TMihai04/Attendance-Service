package com.orinj.attendance.ble.request.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.utils.Constants

data class ClassUpdated(
    @SerializedName("action") val action: String = Constants.BleAction.CLASS_UPDATED,
    @SerializedName("class_id") val id: String,
    @SerializedName("subject_name") val subject: String,
    @SerializedName("class_type") val type: String,
    @SerializedName("class_room") val room: String,
    @SerializedName("scheduled_start_hours") val startInHours: Float,
    @SerializedName("standard_duration_hours") val duration: Float,
    @SerializedName("week_parity") val weekParity: String,
    @SerializedName("color") val color: String,
): MessageJSONable() {
    fun toEntity(): Course = Course(
        id = id,
        subject = subject,
        type = type,
        room = room,
        weekParity = when (weekParity) {
            "even" -> false
            "odd" -> true
            else -> null
        },
        startInHours = startInHours.toInt(),
        duration = duration.toInt(),
    )
}
