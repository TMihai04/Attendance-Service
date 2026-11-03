package com.orinj.attendance.persistence.entity

import androidx.room.Entity
import androidx.room.Index
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.getUtcNow

@Entity(
    tableName = Constants.Db.STUDENTS_TABLE_NAME,
    primaryKeys = ["serial"],
)
data class Student(
    var serial: String,
    var name: String,
    var faculty: String,
    var updatedAt: Long = getUtcNow(),
    var createdAt: Long = getUtcNow(),
)