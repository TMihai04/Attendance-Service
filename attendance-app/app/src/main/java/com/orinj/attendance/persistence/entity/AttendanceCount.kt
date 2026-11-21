package com.orinj.attendance.persistence.entity

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.getUtcNow

@Entity(
    tableName = Constants.Db.ATTENDANCE_COUNTS_TABLE_NAME,
    primaryKeys = ["studentId", "subject"],
    foreignKeys = [
        ForeignKey(
            entity = Student::class,
            parentColumns = ["serial"],
            childColumns = ["studentId"],
            onDelete = ForeignKey.CASCADE,
        )
    ],
    indices = [
        Index("studentId", unique = false)
    ]
)
data class AttendanceCount(
    val studentId: String,
    val subject: String,
    val courseCount: Int,
    val labCount: Int,
    val seminarCount: Int,
    val updatedAt: Long = getUtcNow(),
    val createdAt: Long = getUtcNow(),
)
