package com.orinj.attendance.ble.request.peripheric

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.utils.Constants

data class RegisterStudent(
    @SerializedName("action") val action: String = Constants.BleAction.REGISTER_STUDENT,
    @SerializedName("rfid") val rfid: String,
    @SerializedName("student_serial_number") val serial: String,
    @SerializedName("student_name") val name: String,
    @SerializedName("faculty") val faculty: String,
): MessageJSONable() {
    companion object {
        fun fromData(student: Student, card: Card): RegisterStudent = RegisterStudent(
            rfid = card.rfid,
            serial = student.serial,
            name = student.name,
            faculty = student.faculty,
        )
    }
}
