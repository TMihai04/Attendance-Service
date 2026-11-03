package com.orinj.attendance.persistence.entity

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.getUtcNow

@Entity(
    tableName = Constants.Db.ATTENDANCES_TABLE_NAME,
    primaryKeys = ["id"],
    foreignKeys = [
        ForeignKey(
            entity = Student::class,
            parentColumns = ["serial"],
            childColumns = ["studentId"],
            onDelete = ForeignKey.CASCADE
        ),
        ForeignKey(
            entity = Session::class,
            parentColumns = ["id"],
            childColumns = ["sessionId"],
            onDelete = ForeignKey.CASCADE
        )
    ],
    indices = [
        Index(value = ["sessionId", "studentId"], unique = true),
    ]
)
data class Attendance(
    var id: String,
    var sessionId: String,
    var studentId: String,
    var updatedAt: Long = getUtcNow(),
    var createdAt: Long = getUtcNow(),
)