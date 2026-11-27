package com.orinj.attendance.persistence

import android.util.Log
import com.orinj.attendance.ble.BleManager
import com.orinj.attendance.ble.request.peripheric.RegisterStudent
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
import com.orinj.attendance.persistence.entity.CourseWithSessions
import com.orinj.attendance.persistence.entity.Session
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.utils.getUtcNow
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.first
import kotlin.math.min

class OfflineDataRepository(
    private val cardDao: CardDao,
    private val studentDao: StudentDao,
    private val attendanceDao: AttendanceDao,
    private val courseDao: CourseDao,
    private val sessionDao: SessionDao,
    private val attendanceCountDao: AttendanceCountDao,
): DataRepository {
    val TAG = "DataRepository"

    // Card operations
    override suspend fun insertCard(card: Card): Long = cardDao.insert(card)

    override suspend fun updateCard(card: Card) = cardDao.update(card.copy(updatedAt = getUtcNow()))

    override suspend fun upsertCard(card: Card) = cardDao.upsert(card)

    override suspend fun deleteCard(card: Card) = cardDao.delete(card)

    override fun getCardWithStudent(rfid: String): Flow<Map<Card, Student>> = cardDao.getCardWithStudent(rfid)

    // Student operations
    override suspend fun insertStudent(student: Student) = studentDao.insert(student)

    override suspend fun insertStudentAndCard(student: Student, card: Card): Long {
        val result0 = studentDao.insert(student)

        val result1 = cardDao.insert(card)
        if (result1 == -1L) {
            if (result0 != -1L) {
                studentDao.delete(student)
            }
            return -1L
        }

        // Perform ble operation if auto-sync is enabled
        if (BleManager.isAutoSyncEnabled.first()) {
            try {
                val result = BleManager.sendMessage(
                    RegisterStudent.fromData(student, card)
                )

                if (!result) {
                    Log.w(TAG, "Failed to send `REGISTER_STUDENT` message to external device")
                }
            } catch (e: SecurityException) {
                e.message?.let { Log.e(TAG, it) }
            }
        }

        return result1
    }

    override suspend fun updateStudent(student: Student) = studentDao.update(student.copy(updatedAt = getUtcNow()))

    override suspend fun upsertStudent(student: Student) = studentDao.upsert(student)

    override suspend fun deleteStudent(student: Student) = studentDao.delete(student)

    override suspend fun deleteAllStudents() = studentDao.deleteAllStudents()

    override fun getStudent(serial: String) = studentDao.getStudentById(serial)

    override fun getStudentEntries(serial: String): Flow<List<Student>> = studentDao.getStudentEntriesBySerial(serial)

    override fun getAllStudentsWithFaculty(): Flow<Map<String, List<Student>>> = studentDao.getAllStudentsWithFaculty()

    override fun getStudentsWithCardAfterTimestamp(timestamp: Long): Flow<Map<Student, List<Card>>> = studentDao.getStudentsWithCardAfterTimestamp(timestamp)

    // Attendance operations
    override suspend fun insertAttendance(attendance: Attendance): Long = attendanceDao.insert(attendance)

    override suspend fun updateAttendance(attendance: Attendance) = attendanceDao.update(attendance.copy(updatedAt = getUtcNow()))

    override suspend fun deleteAttendance(attendance: Attendance) = attendanceDao.delete(attendance)

    override fun getAttendancesAfterTimestamp(timestamp: Long): Flow<List<Attendance>> = attendanceDao.getAttendancesAfterTimestamp(timestamp)

    // Attendance count operations
    override suspend fun insertAttendanceCount(attendanceCount: AttendanceCount): Long = attendanceCountDao.insert(attendanceCount)

    override suspend fun updateAttendanceCount(attendanceCount: AttendanceCount) = attendanceCountDao.update(attendanceCount.copy(updatedAt = getUtcNow()))

    override suspend fun upsertAttendanceCount(attendanceCount: AttendanceCount) = attendanceCountDao.upsert(attendanceCount)

    override suspend fun deleteAttendanceCount(attendanceCount: AttendanceCount) = attendanceCountDao.delete(attendanceCount)

    override fun getAllAttendanceCountsByStudentId(serial: String): Flow<List<AttendanceCount>> = attendanceCountDao.getAllAttendanceCountsByStudentId(serial)

    // Course operations
    override suspend fun insertCourse(course: Course): Long = courseDao.insert(course)

    override suspend fun updateCourse(course: Course) = courseDao.update(course.copy(updatedAt = getUtcNow()))

    override suspend fun upsertCourse(course: Course) = courseDao.upsert(course)

    override suspend fun deleteCourse(course: Course) = courseDao.delete(course)

    override suspend fun deleteAllCourses() = courseDao.deleteAllCourses()

    override fun getCourse(id: String): Flow<Course> = courseDao.getCourse(id)

    override fun getCourseWithSessions(id: String): Flow<CourseWithSessions> = courseDao.getCourseWithSessions(id)

    override fun getAllCourses(): Flow<List<Course>> = courseDao.getAllCourses()

    override fun getCoursesForDay(day: Int): Flow<List<Course>> = courseDao.getCoursesFromDay(day)

    override fun getCourseWithActiveSessions(utcNow: Long): Flow<Map<Course, List<Session>>> = courseDao.getCoursesWithActiveSessions(utcNow)

    override fun getCourseWithExpiredSessions(utcNow: Long): Flow<Map<Course, List<Session>>> = courseDao.getCoursesWithExpiredSessions(utcNow)

    // Session operations
    override suspend fun insertSession(session: Session): Long = sessionDao.insert(session)

    override suspend fun updateSession(session: Session) = sessionDao.update(session.copy(updatedAt = getUtcNow()))

    override suspend fun deleteSession(session: Session) = sessionDao.delete(session)

    override fun getSession(id: String): Flow<Session> = sessionDao.getSession(id)

    override fun getAllSessions(): Flow<List<Session>> = sessionDao.getAllSessions()

    override fun getSessionsForCourse(courseId: String): Flow<List<Session>> = sessionDao.getSessionsForCourse(courseId)

    override fun getSessionsAfterTimestamp(timestamp: Long): Flow<List<Session>> = sessionDao.getSessionsAfterTimestamp(timestamp)

    override fun getExpiredSessionsWithAttendance(timestamp: Long): Flow<Map<Session, List<Attendance>>> = sessionDao.getExpiredSessionsWithAttendance(timestamp)
}