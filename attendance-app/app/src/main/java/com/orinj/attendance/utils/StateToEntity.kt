package com.orinj.attendance.utils

import com.orinj.attendance.persistence.entity.Attendance
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.persistence.entity.Session
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.ui.components.viewmodel.state.AttendanceSessionState
import com.orinj.attendance.ui.components.viewmodel.state.CourseScheduleState
import com.orinj.attendance.ui.components.viewmodel.state.NfcAttendanceState
import com.orinj.attendance.ui.components.viewmodel.state.NfcRegisterState
import java.util.UUID

fun NfcRegisterState.toEntity(): Student {
    return Student(
        serial = serial,
        name = studentName,
        faculty = faculty,
    )
}


fun CourseScheduleState.toEntity(id: String = UUID.randomUUID().toString()): Course {
    return Course(
        id = id,
        subject = subject,
        type = type,
        room = room,
        startInHours = (day - 1) * 24 + hour,
        duration = duration,
        weekParity = weekParity
    )
}


fun AttendanceSessionState.toEntity(): Session {
    return Session(
        id = getUUID4(),
        courseId = course?.id ?: "null",
        durationInHours = durationInHours,
        expiresAt = getUtcNow() + durationInHours * 60 * 60,
    )
}


fun NfcAttendanceState.toEntity(student: Student): Attendance {
    return Attendance(
        id = getUUID4(),
        sessionId = session?.id ?: "null",
        studentId = student.serial,
        updatedAt = getUtcNow(),
        createdAt = getUtcNow(),
    )
}