package com.orinj.attendance.ui.components.viewmodel.state

import com.orinj.attendance.persistence.entity.Course
import java.util.UUID

data class AttendanceSessionState(
    var course: Course?,
    var durationInHours: Int
) {
    val isValid: Boolean = isCourseValid() && isDurationValid()

    companion object {
        fun getEmpty() = AttendanceSessionState(null, 0)
    }

    fun isCourseValid() = course != null

    fun isDurationValid() = durationInHours > 0
}
