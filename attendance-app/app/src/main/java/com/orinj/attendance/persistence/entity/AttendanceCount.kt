package com.orinj.attendance.persistence.entity

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.getUtcNow

@Entity(
    tableName = Constants.Db.ATTENDANCE_COUNTS_TABLE_NAME,
    primaryKeys = ["id"],
    foreignKeys = [
        ForeignKey(
            entity = Student::class,
            parentColumns = ["serial"],
            childColumns = ["studentId"],
            onDelete = ForeignKey.CASCADE,
        )
    ],
    indices = [
        Index(value = ["studentId"])
    ]
)
data class AttendanceCount(
    val id: String,
    val studentId: String,
    val subject: String,
    val type: String,
    val count: Int,
    val updatedAt: Long = getUtcNow(),
    val createdAt: Long = getUtcNow(),
)
