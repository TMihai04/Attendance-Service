package com.orinj.attendance.persistence.entity

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.getUtcNow

@Entity(
    tableName = Constants.Db.SESSIONS_TABLE_NAME,
    primaryKeys = ["id"],
    foreignKeys = [
        ForeignKey(
            entity = Course::class,
            parentColumns = ["id"],
            childColumns = ["courseId"],
            onDelete = ForeignKey.CASCADE
        )
    ],
    indices = [
        Index("courseId")
    ]
)
data class Session(
    var id: String,
    var courseId: String,
    var durationInHours: Int,
    var expiresAt: Long,
    var updatedAt: Long = getUtcNow(),
    var createdAt: Long = getUtcNow(),
)
