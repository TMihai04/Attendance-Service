package com.orinj.attendance.persistence.dao

import androidx.room.Dao
import androidx.room.Delete
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction
import androidx.room.Update
import androidx.room.Upsert
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.persistence.entity.CourseWithSessions
import com.orinj.attendance.persistence.entity.Session
import com.orinj.attendance.utils.Constants
import kotlinx.coroutines.flow.Flow

@Dao
interface CourseDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(course: Course): Long

    @Update
    suspend fun update(course: Course)

    @Upsert
    suspend fun upsert(course: Course)

    @Delete
    suspend fun delete(course: Course)

    @Query("delete from ${Constants.Db.COURSES_TABLE_NAME}")
    suspend fun deleteAllCourses()

    @Query("select * from ${Constants.Db.COURSES_TABLE_NAME} where id = :id")
    fun getCourse(id: String): Flow<Course>

    @Query("select * from ${Constants.Db.COURSES_TABLE_NAME} order by startInHours asc, subject asc")
    fun getAllCourses(): Flow<List<Course>>

    @Query("select * from ${Constants.Db.COURSES_TABLE_NAME} where startInHours >= (:day - 1) * 24 and startInHours < :day * 24 order by startInHours asc, duration asc")
    fun getCoursesFromDay(day: Int): Flow<List<Course>>

    @Transaction
    @Query("select * from ${Constants.Db.COURSES_TABLE_NAME} where id = :id")
    fun getCourseWithSessions(id: String): Flow<CourseWithSessions>

    @Query("""
        select ${Constants.Db.COURSES_TABLE_NAME}.*, ${Constants.Db.SESSIONS_TABLE_NAME}.*
        from ${Constants.Db.COURSES_TABLE_NAME}
        join ${Constants.Db.SESSIONS_TABLE_NAME} on ${Constants.Db.COURSES_TABLE_NAME}.id = ${Constants.Db.SESSIONS_TABLE_NAME}.courseId
        where ${Constants.Db.SESSIONS_TABLE_NAME}.expiresAt > :nowUtc
        order by ${Constants.Db.COURSES_TABLE_NAME}.subject asc, ${Constants.Db.SESSIONS_TABLE_NAME}.createdAt desc
    """)
    fun getCoursesWithActiveSessions(nowUtc: Long): Flow<Map<Course, List<Session>>>

    @Query("""
        select ${Constants.Db.COURSES_TABLE_NAME}.*, ${Constants.Db.SESSIONS_TABLE_NAME}.*
        from ${Constants.Db.COURSES_TABLE_NAME}
        join ${Constants.Db.SESSIONS_TABLE_NAME} on ${Constants.Db.COURSES_TABLE_NAME}.id = ${Constants.Db.SESSIONS_TABLE_NAME}.courseId
        where ${Constants.Db.SESSIONS_TABLE_NAME}.expiresAt <= :nowUtc
        order by ${Constants.Db.COURSES_TABLE_NAME}.subject asc, ${Constants.Db.SESSIONS_TABLE_NAME}.createdAt desc
    """)
    fun getCoursesWithExpiredSessions(nowUtc: Long): Flow<Map<Course, List<Session>>>
}