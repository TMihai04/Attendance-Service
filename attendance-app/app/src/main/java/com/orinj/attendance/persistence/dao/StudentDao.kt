package com.orinj.attendance.persistence.dao

import androidx.room.Dao
import androidx.room.Delete
import androidx.room.Insert
import androidx.room.MapColumn
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction
import androidx.room.Update
import androidx.room.Upsert
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.utils.Constants
import kotlinx.coroutines.flow.Flow

@Dao
interface StudentDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(student: Student): Long

    @Update
    suspend fun update(student: Student)

    @Upsert
    suspend fun upsert(student: Student)

    @Delete
    suspend fun delete(student: Student)

    @Query("delete from ${Constants.Db.STUDENTS_TABLE_NAME}")
    suspend fun deleteAllStudents()

    @Query("select * from ${Constants.Db.STUDENTS_TABLE_NAME} where serial = :serial")
    fun getStudentById(serial: String): Flow<Student>

    @Query("select * from ${Constants.Db.STUDENTS_TABLE_NAME} where serial = :serial")
    fun getStudentEntriesBySerial(serial: String): Flow<List<Student>>

    @Query("""
        select * from ${Constants.Db.STUDENTS_TABLE_NAME}
        order by faculty asc, serial asc
    """)
    fun getAllStudentsWithFaculty(): Flow<Map<@MapColumn(columnName = "faculty") String, List<Student>>>

    @Query("""
        select ${Constants.Db.STUDENTS_TABLE_NAME}.*, ${Constants.Db.CARDS_TABLE_NAME}.*
        from ${Constants.Db.STUDENTS_TABLE_NAME}
        join ${Constants.Db.CARDS_TABLE_NAME} on ${Constants.Db.STUDENTS_TABLE_NAME}.serial = ${Constants.Db.CARDS_TABLE_NAME}.studentId
        where ${Constants.Db.STUDENTS_TABLE_NAME}.updatedAt >= :timestamp or ${Constants.Db.CARDS_TABLE_NAME}.updatedAt >= :timestamp
    """)
    fun getStudentsWithCardAfterTimestamp(timestamp: Long): Flow<Map<Student, List<Card>>>
}