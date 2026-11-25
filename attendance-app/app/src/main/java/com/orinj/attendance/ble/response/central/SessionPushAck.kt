package com.orinj.attendance.ble.response.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.AttendanceCount
import com.orinj.attendance.utils.Constants

data class SessionPushAck(
    @SerializedName("action") val action: String = Constants.BleAction.SESSION_PUSH_ACK,
    @SerializedName("status") val status: String,
    @SerializedName("message") val message: String,
    @SerializedName("attendance_metrics") val attendanceMetrics: Map<String, Map<String, MetricObject>>,
): MessageJSONable() {
    data class MetricObject(
        @SerializedName("course") val course: Int = 0,
        @SerializedName("lab") val lab: Int = 0,
        @SerializedName("seminar") val seminar: Int = 0,
    ): MessageJSONable()
}


fun SessionPushAck.MetricObject.toEntity(serial: String, subject: String) = AttendanceCount(
    studentId = serial,
    subject = subject,
    courseCount = course,
    labCount = lab,
    seminarCount = seminar
)
