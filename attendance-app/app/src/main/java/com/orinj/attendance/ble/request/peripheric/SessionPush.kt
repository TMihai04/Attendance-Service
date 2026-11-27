package com.orinj.attendance.ble.request.peripheric

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.Attendance
import com.orinj.attendance.persistence.entity.Session
import com.orinj.attendance.utils.Constants

data class SessionPush(
    @SerializedName("action") val action: String = Constants.BleAction.SESSION_PUSH,
    @SerializedName("session_id") val id: String,
    @SerializedName("class_id") val courseId: String,
    @SerializedName("started_at") val createdAt: Long,
    @SerializedName("scheduled_end") val expiresAt: Long,
    @SerializedName("attendances") val attendances: List<AttendanceObject>
): MessageJSONable() {
    data class AttendanceObject(
        @SerializedName("attendance_id") val id: String,
        @SerializedName("student_serial") val serial: String,
        @SerializedName("scan_time") val createdAt: Long,
    ): MessageJSONable()

    companion object {
        fun fromData(session: Session, attendances: List<Attendance>): SessionPush = SessionPush(
            id = session.id,
            courseId = session.courseId,
            createdAt = session.createdAt,
            expiresAt = session.expiresAt,
            attendances = attendances.map {
                AttendanceObject(
                    id = it.id,
                    serial = it.studentId,
                    createdAt = it.createdAt,
                )
            },
        )
    }
}
