package com.orinj.attendance.persistence

import android.content.Context
import androidx.room.AutoMigration
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import com.orinj.attendance.persistence.dao.AttendanceCountDao
import com.orinj.attendance.persistence.dao.AttendanceDao
import com.orinj.attendance.persistence.dao.CardDao
import com.orinj.attendance.persistence.dao.CourseDao
import com.orinj.attendance.persistence.dao.SessionDao
import com.orinj.attendance.persistence.dao.StudentDao
import com.orinj.attendance.persistence.entity.Attendance
import com.orinj.attendance.persistence.entity.AttendanceCount
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.persistence.entity.Session
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.utils.Constants

@Database(
    entities = [Card::class, Student::class, Attendance::class, Course::class, Session::class, AttendanceCount::class],
    version = 1,
    exportSchema = false,
)
abstract class LocalDatabase: RoomDatabase() {
    abstract fun cardDao(): CardDao

    abstract fun studentDao(): StudentDao

    abstract fun attendanceDao(): AttendanceDao

    abstract fun sessionDao(): SessionDao

    abstract fun courseDao(): CourseDao

    abstract fun attendanceCountDao(): AttendanceCountDao

    companion object {
        @Volatile private var instance: LocalDatabase? = null

        fun getDatabase(ctx: Context): LocalDatabase {
            return instance ?: synchronized(this) {
                Room.databaseBuilder(ctx, LocalDatabase::class.java, Constants.Db.DATABASE_NAME)
                    .build()
                    .also { instance = it }
            }
        }
    }
}