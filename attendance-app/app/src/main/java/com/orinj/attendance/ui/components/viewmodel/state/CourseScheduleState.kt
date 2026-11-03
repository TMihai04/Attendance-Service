package com.orinj.attendance.ui.components.viewmodel.state

data class CourseScheduleState(
    var subject: String,
    var type: String,
    var room: String,
    var day: Int,
    var hour: Int,
    var duration: Int,
    var weekParity: Boolean?,
) {
    val isValid: Boolean = isSubjectValid() &&
            isTypeValid() &&
            isRoomValid() &&
            isDayValid() &&
            isHourValid() &&
            isDurationValid()

    companion object {
        fun getEmpty() = CourseScheduleState("", "", "", 0, -1, 0, null)
    }

    fun isSubjectValid() = subject.isNotEmpty()

    fun isTypeValid() = type.isNotEmpty()

    fun isRoomValid() = room.isNotEmpty()

    fun isDayValid() = day in 1..7

    fun isHourValid() = hour in 0..23

    fun isDurationValid() = duration > 0
}
