package com.orinj.attendance.persistence.dao

import androidx.room.Dao
import androidx.room.Delete
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Update
import com.orinj.attendance.persistence.entity.AttendanceCount
import com.orinj.attendance.utils.Constants
import kotlinx.coroutines.flow.Flow

@Dao
interface AttendanceCountDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(attendanceCount: AttendanceCount): Long

    @Update
    suspend fun update(attendanceCount: AttendanceCount)

    @Delete
    suspend fun delete(attendanceCount: AttendanceCount)

    @Query("select * from ${Constants.Db.ATTENDANCE_COUNTS_TABLE_NAME} where studentId = :studentId")
    fun getAllAttendanceCountsByStudentId(studentId: String): Flow<List<AttendanceCount>>
}