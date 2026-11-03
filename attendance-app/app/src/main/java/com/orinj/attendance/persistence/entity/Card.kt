package com.orinj.attendance.persistence.entity

import androidx.room.Entity
import androidx.room.ForeignKey
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.getUtcNow

@Entity(
    tableName = Constants.Db.CARDS_TABLE_NAME,
    primaryKeys = ["rfid"],
    foreignKeys = [
        ForeignKey(
            entity = Student::class,
            parentColumns = ["serial"],
            childColumns = ["studentId"],
            onDelete = ForeignKey.CASCADE,
        )
    ],
)
data class Card(
    var rfid: String,
    var studentId: String,
    var updatedAt: Long = getUtcNow(),
    var createdAt: Long = getUtcNow(),
)
