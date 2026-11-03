package com.orinj.attendance.ui.components.viewmodel.state

data class NfcRegisterState(
    var studentName: String,
    var serial: String,
    var faculty: String
) {
    val isValid: Boolean = studentName.isNotEmpty() && serial.isNotEmpty() && faculty.isNotEmpty()

    companion object {
        fun getEmpty() = NfcRegisterState("", "", "")
    }
}