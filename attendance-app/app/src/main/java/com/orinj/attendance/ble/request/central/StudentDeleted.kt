package com.orinj.attendance.ble.request.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.utils.Constants

data class StudentDeleted(
    @SerializedName("action") val action: String = Constants.BleAction.STUDENT_DELETED,
    @SerializedName("student_serial") val serial: String,
): MessageJSONable() {
    fun toEntity(): Student = Student(
        serial = serial,
        name = "",
        faculty = "",
    )
}
