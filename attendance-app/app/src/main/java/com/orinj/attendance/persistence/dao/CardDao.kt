package com.orinj.attendance.persistence.dao

import androidx.room.Dao
import androidx.room.Delete
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Update
import androidx.room.Upsert
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.utils.Constants
import kotlinx.coroutines.flow.Flow

@Dao
interface CardDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(card: Card): Long

    @Update
    suspend fun update(card: Card)

    @Upsert
    suspend fun upsert(card: Card)

    @Delete
    suspend fun delete(card: Card)

    @Query("select * from ${Constants.Db.CARDS_TABLE_NAME} where rfid = :rfid")
    fun getCard(rfid: String): Flow<Card>

    @Query("select * from ${Constants.Db.CARDS_TABLE_NAME} where studentId = :studentId")
    fun getCardsByStudentId(studentId: String): Flow<List<Card>>

    @Query("select * from ${Constants.Db.CARDS_TABLE_NAME}")
    fun getAllCards(): Flow<List<Card>>

    @Query("""
        select ${Constants.Db.CARDS_TABLE_NAME}.*, ${Constants.Db.STUDENTS_TABLE_NAME}.*
        from ${Constants.Db.CARDS_TABLE_NAME}
        join ${Constants.Db.STUDENTS_TABLE_NAME} on ${Constants.Db.CARDS_TABLE_NAME}.studentId = ${Constants.Db.STUDENTS_TABLE_NAME}.serial
        where ${Constants.Db.CARDS_TABLE_NAME}.rfid = :rfid
    """)
    fun getCardWithStudent(rfid: String): Flow<Map<Card, Student>>
}