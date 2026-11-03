package com.orinj.attendance.ui.components.viewmodel.state

import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.persistence.entity.Session

data class NfcAttendanceState(
    var session: Session?,
    var course: Course?,
) {
    val isValid: Boolean = session != null && course != null

    companion object {
        fun getEmpty() = NfcAttendanceState(null, null)
    }
}
