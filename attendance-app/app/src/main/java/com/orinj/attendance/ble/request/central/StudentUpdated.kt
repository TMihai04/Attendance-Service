package com.orinj.attendance.ble.request.central

import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.utils.Constants

data class StudentUpdated(
    @SerializedName("action") val action: String = Constants.BleAction.STUDENT_UPDATED,
    @SerializedName("rfids") val rfids: List<String>,
    @SerializedName("student_serial") val serial: String,
    @SerializedName("student_name") val name: String,
    @SerializedName("faculty") val faculty: String,
): MessageJSONable() {
    fun toEntities(): Pair<Student, List<Card>> = Pair(
        Student(
            serial = serial,
            name = name,
            faculty = faculty,
        ),
        rfids.map {
            Card(
                rfid = it,
                studentId = serial,
            )
        }
    )
}
