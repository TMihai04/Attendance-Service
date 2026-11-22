package com.orinj.attendance.persistence.dao

import androidx.room.Dao
import androidx.room.Delete
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Update
import com.orinj.attendance.persistence.entity.Attendance
import com.orinj.attendance.utils.Constants
import kotlinx.coroutines.flow.Flow

@Dao
interface AttendanceDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(attendance: Attendance): Long

    @Update
    suspend fun update(attendance: Attendance)

    @Delete
    suspend fun delete(attendance: Attendance)

    @Query("select * from ${Constants.Db.ATTENDANCES_TABLE_NAME} where sessionId = :sessionId")
    fun getSessionAttendances(sessionId: String): Flow<List<Attendance>>

    @Query("select * from ${Constants.Db.ATTENDANCES_TABLE_NAME} where updatedAt >= :timestamp")
    fun getAttendancesAfterTimestamp(timestamp: Long): Flow<List<Attendance>>
}