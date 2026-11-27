package com.orinj.attendance.ble.response.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.AttendanceCount
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.utils.Constants

data class SyncReply(
    @SerializedName("action") val action: String = Constants.BleAction.SYNC_REPLY,
    @SerializedName("status") val status: String,
    @SerializedName("server_timestamp") val serverTimestamp: Long,
    @SerializedName("sessions_accepted") val sessionsAccepted: Int,
    @SerializedName("attendances_accepted") val attendancesAccepted: Int,
    @SerializedName("dropped_attendances") val rejectedAttendances: List<String>,
    @SerializedName("rejected_registrations") val rejectedRegistrations: List<String>,
    @SerializedName("server_updates") val serverUpdates: ServerUpdateObject,
    @SerializedName("tombstones_to_delete") val tombstones: TombstoneObject,
    @SerializedName("attendance_metrics") val attendanceMetrics: Map<String, Map<String, MetricObject>>,
    @SerializedName("full_resync_required") val fullResyncRequired: Boolean = false,
    @SerializedName("server_db_id") val serverDbId: String,
): MessageJSONable() {
    data class ServerUpdateObject(
        @SerializedName("classes") val classes: List<ClassObject>,
        @SerializedName("students") val students: List<StudentObject>,
        @SerializedName("rfids") val rfids: List<CardObject>,
    ): MessageJSONable() {
        data class ClassObject(
            @SerializedName("class_id") val id: String,
            @SerializedName("subject_name") val subject: String,
            @SerializedName("class_type") val type: String,
            @SerializedName("class_room") val room: String,
            @SerializedName("scheduled_start_hours") val startInHours: Float,
            @SerializedName("standard_duration_hours") val duration: Float,
            @SerializedName("week_parity") val weekParity: String,
            @SerializedName("color") val color: String,
            @SerializedName("created_at") val createdAt: Long,
            @SerializedName("updated_at") val updatedAt: Long,
        ): MessageJSONable()

        data class StudentObject(
            @SerializedName("student_serial_number") val serial: String,
            @SerializedName("student_name") val name: String,
            @SerializedName("faculty") val faculty: String,
            @SerializedName("created_at") val createdAt: Long,
            @SerializedName("updated_at") val updatedAt: Long,
        ): MessageJSONable()

        data class CardObject(
            @SerializedName("rfid") val rfid: String,
            @SerializedName("student_serial_number") val serial: String,
            @SerializedName("created_at") val createdAt: Long,
            @SerializedName("updated_at") val updatedAt: Long,
        ): MessageJSONable()
    }

    data class TombstoneObject(
        @SerializedName("classes") val classes: List<String>,
        @SerializedName("students") val students: List<String>,
        @SerializedName("rfids") val rfids: List<String>,
    ): MessageJSONable()

    data class MetricObject(
        @SerializedName("course") val course: Int = 0,
        @SerializedName("lab") val lab: Int = 0,
        @SerializedName("seminar") val seminar: Int = 0,
    ): MessageJSONable()
}


fun SyncReply.ServerUpdateObject.ClassObject.toEntity() = Course(
    id = id,
    subject = subject,
    type = type,
    room = room,
    weekParity = when (weekParity) {
        "odd" -> true
        "even" -> false
        else -> null
    },
    startInHours = startInHours.toInt(),
    duration = duration.toInt(),
    updatedAt = updatedAt,
    createdAt = createdAt,
)

fun SyncReply.ServerUpdateObject.StudentObject.toEntity() = Student(
    serial = serial,
    name = name,
    faculty = faculty,
    updatedAt = updatedAt,
    createdAt = createdAt,
)


fun SyncReply.ServerUpdateObject.CardObject.toEntity() = Card(
    rfid = rfid,
    studentId = serial,
    updatedAt = updatedAt,
    createdAt = createdAt,
)


fun SyncReply.MetricObject.toEntity(serial: String, subject: String) = AttendanceCount(
    studentId = serial,
    subject = subject,
    courseCount = course,
    labCount = lab,
    seminarCount = seminar
)
