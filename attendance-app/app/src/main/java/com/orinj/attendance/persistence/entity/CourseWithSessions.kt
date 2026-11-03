package com.orinj.attendance.persistence.entity

import androidx.room.Embedded
import androidx.room.Relation

data class CourseWithSessions(
    @Embedded
    val course: Course,
    @Relation(
        parentColumn = "id",
        entityColumn = "courseId"
    )
    val sessions: List<Session>
)
