package com.orinj.attendance.persistence

import com.orinj.attendance.persistence.entity.Attendance
import com.orinj.attendance.persistence.entity.AttendanceCount
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.persistence.entity.CourseWithSessions
import com.orinj.attendance.persistence.entity.Session
import com.orinj.attendance.persistence.entity.Student
import kotlinx.coroutines.flow.Flow

interface DataRepository {
    // Card methods
    suspend fun insertCard(card: Card): Long

    suspend fun updateCard(card: Card)

    suspend fun upsertCard(card: Card)

    suspend fun deleteCard(card: Card)

    fun getCardWithStudent(rfid: String): Flow<Map<Card, Student>>

    // Student methods
    suspend fun insertStudent(student: Student): Long

    fun getStudent(serial: String): Flow<Student>

    fun getStudentEntries(serial: String): Flow<List<Student>>

    fun getAllStudentsWithFaculty(): Flow<Map<String, List<Student>>>

    suspend fun updateStudent(student: Student)

    suspend fun upsertStudent(student: Student)

    suspend fun deleteStudent(student: Student)

    suspend fun deleteAllStudents()

    suspend fun insertStudentAndCard(student: Student, card: Card): Long

    fun getStudentsWithCardAfterTimestamp(timestamp: Long): Flow<Map<Student, List<Card>>>

    // Attendance methods
    suspend fun insertAttendance(attendance: Attendance): Long

    suspend fun updateAttendance(attendance: Attendance)

    suspend fun deleteAttendance(attendance: Attendance)

    fun getAttendancesAfterTimestamp(timestamp: Long): Flow<List<Attendance>>

    // Attendance count methods

    suspend fun insertAttendanceCount(attendanceCount: AttendanceCount): Long

    suspend fun updateAttendanceCount(attendanceCount: AttendanceCount)

    suspend fun upsertAttendanceCount(attendanceCount: AttendanceCount)

    suspend fun deleteAttendanceCount(attendanceCount: AttendanceCount)

    fun getAllAttendanceCountsByStudentId(serial: String): Flow<List<AttendanceCount>>

    // Course methods
    suspend fun insertCourse(course: Course): Long

    suspend fun updateCourse(course: Course)

    suspend fun upsertCourse(course: Course)

    suspend fun deleteCourse(course: Course)

    suspend fun deleteAllCourses()

    fun getCourse(id: String): Flow<Course>

    fun getCourseWithSessions(id: String): Flow<CourseWithSessions>

    fun getAllCourses(): Flow<List<Course>>

    fun getCoursesForDay(day: Int): Flow<List<Course>>

    fun getCourseWithActiveSessions(utcNow: Long): Flow<Map<Course, List<Session>>>

    fun getCourseWithExpiredSessions(utcNow: Long): Flow<Map<Course, List<Session>>>

    // Session methods
    suspend fun insertSession(session: Session): Long

    suspend fun updateSession(session: Session)

    suspend fun deleteSession(session: Session)

    fun getSession(id: String): Flow<Session>

    fun getAllSessions(): Flow<List<Session>>

    fun getSessionsForCourse(courseId: String): Flow<List<Session>>

    fun getSessionsAfterTimestamp(timestamp: Long): Flow<List<Session>>

    fun getExpiredSessionsWithAttendance(timestamp: Long): Flow<Map<Session, List<Attendance>>>
}