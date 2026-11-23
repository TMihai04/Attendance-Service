package com.orinj.attendance.persistence.dao

import androidx.room.Dao
import androidx.room.Delete
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Update
import com.orinj.attendance.persistence.entity.Session
import com.orinj.attendance.utils.Constants
import kotlinx.coroutines.flow.Flow

@Dao
interface SessionDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(session: Session): Long

    @Update
    suspend fun update(session: Session)

    @Delete
    suspend fun delete(session: Session)

    @Query("select * from ${Constants.Db.SESSIONS_TABLE_NAME} where id = :id")
    fun getSession(id: String): Flow<Session>

    @Query("select * from ${Constants.Db.SESSIONS_TABLE_NAME} order by expiresAt desc, createdAt desc")
    fun getAllSessions(): Flow<List<Session>>

    @Query("select * from ${Constants.Db.SESSIONS_TABLE_NAME} where courseId = :courseId")
    fun getSessionsForCourse(courseId: String): Flow<List<Session>>

    @Query("select * from ${Constants.Db.SESSIONS_TABLE_NAME} where updatedAt >= :timestamp")
    fun getSessionsAfterTimestamp(timestamp: Long): Flow<List<Session>>
}