package com.orinj.attendance.utils

import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.ui.components.viewmodel.state.CourseScheduleState

fun Course.toState() = CourseScheduleState(
    subject = subject,
    type = type,
    room = room,
    day = startInHours / 24 + 1,
    hour = startInHours % 24,
    duration = duration,
    weekParity = weekParity,
)