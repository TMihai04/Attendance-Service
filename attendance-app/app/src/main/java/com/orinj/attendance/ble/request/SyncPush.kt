package com.orinj.attendance.ble.request

import android.os.Build
import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class SyncPush(
    @SerializedName("action") val action: String = Constants.BleAction.SYNC_PUSH,
    @SerializedName("device_id") val deviceId: String = Build.MODEL,
    @SerializedName("last_sync_timestamp") val listSyncTimestamp: Long,
    @SerializedName("sessions") val sessions: List<SessionObject>,
    @SerializedName("attendances") val attendances: List<AttendanceObject>,
    @SerializedName("students") val students: List<StudentObject>,
): MessageJSONable() {
    data class SessionObject(
        @SerializedName("session_id") val id: String,
        @SerializedName("class_id") val courseId: String,
        @SerializedName("started_at") val startedAt: Long,
        @SerializedName("scheduled_end") val expiresAt: Long,
        @SerializedName("created_at") val createdAt: Long,
        @SerializedName("updated_at") val updatedAt: Long,
    ): MessageJSONable()

    data class AttendanceObject(
        @SerializedName("session_id") val sessionId: String,
        @SerializedName("student_serial") val studentId: String,
        @SerializedName("scan_time") val createdAt: Long,
    ): MessageJSONable()

    data class StudentObject(
        @SerializedName("rfids") val rfids: List<String>,
        @SerializedName("student_serial_number") val serial: String,
        @SerializedName("student_name") val name: String,
        @SerializedName("faculty") val faculty: String,
        @SerializedName("created_at") val createdAt: Long,
        @SerializedName("updated_at") val updatedAt: Long,
    ): MessageJSONable()
}