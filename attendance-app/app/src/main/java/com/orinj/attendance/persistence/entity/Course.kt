package com.orinj.attendance.persistence.entity

import androidx.room.Entity
import androidx.room.Index
import androidx.room.PrimaryKey
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.getUtcNow
import java.time.DayOfWeek
import java.util.Date

@Entity(
    tableName = Constants.Db.COURSES_TABLE_NAME,
    primaryKeys = ["id"],
)
data class Course(
    var id: String,
    var subject: String,
    var type: String,
    var room: String,
    var weekParity: Boolean?,
    var startInHours: Int, // Hours from the beginning of Monday when this course takes place (eg. Tuesday 8am -> 24 + 8 = 32)
    var duration: Int,
    var updatedAt: Long = getUtcNow(),
    var createdAt: Long = getUtcNow(),
)