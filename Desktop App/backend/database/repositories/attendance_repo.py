"""Repository for Attendances table operations."""

import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple
from backend.core.time_utils import hours_since_monday_to_display
from backend.database.models import AttendanceModel
from backend.database.repositories.base_repo import BaseRepository


class AttendanceRepository(BaseRepository):
    """Encapsulates all database operations for the Attendances table."""

    def record_attendance(self, item: AttendanceModel) -> Tuple[bool, str]:
        """
        Attempts to insert an attendance record.
        Returns:
            (True, "OK") on success.
            (False, "DUPLICATE") if student serial already scanned for this session.
            (False, error_message) on foreign key violation or other failure.
        """
        # Check if record already exists for this session and student
        existing = self._query_one(
            "SELECT attendance_id, pending_delete FROM Attendances WHERE session_id = ? AND student_serial_number = ?",
            (item.session_id, item.student_serial_number),
        )
        if existing:
            if not existing["pending_delete"]:
                return False, "DUPLICATE"
            # It was soft-deleted: resurrect with new scan time and clear pending_delete
            now = int(time.time())
            updated_at = item.updated_at or now
            update_query = """
            UPDATE Attendances
            SET scan_time = ?, updated_at = ?, pending_delete = 0
            WHERE attendance_id = ?
            """
            self._execute(update_query, (item.scan_time, updated_at, existing["attendance_id"]))
            item.attendance_id = existing["attendance_id"]
            item.updated_at = updated_at
            item.pending_delete = False
            return True, "OK"

        query = """
        INSERT INTO Attendances (
            attendance_id, session_id, student_serial_number,
            scan_time, created_at, updated_at, pending_delete
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """
        now = int(time.time())
        created_at = item.created_at or item.scan_time or now
        updated_at = item.updated_at or now
        try:
            self._execute(
                query,
                (
                    item.attendance_id,
                    item.session_id,
                    item.student_serial_number,
                    item.scan_time,
                    created_at,
                    updated_at,
                    int(item.pending_delete),
                ),
            )
            item.created_at = created_at
            item.updated_at = updated_at
            return True, "OK"
        except sqlite3.IntegrityError as e:
            err_msg = str(e).lower()
            if "unique" in err_msg:
                return False, "DUPLICATE"
            if "foreign key" in err_msg:
                return False, "FOREIGN_KEY_FAILED"
            return False, str(e)

    def get_by_id(
        self, attendance_id: str, include_deleted: bool = False
    ) -> Optional[AttendanceModel]:
        query = "SELECT * FROM Attendances WHERE attendance_id = ?"
        if not include_deleted:
            query += " AND pending_delete = 0"
        row = self._query_one(query, (attendance_id,))
        return AttendanceModel.from_row(row) if row else None

    def get_by_session(
        self, session_id: str, include_deleted: bool = False
    ) -> List[AttendanceModel]:
        query = """
        SELECT a.* FROM Attendances a
        LEFT JOIN Students s ON a.student_serial_number = s.student_serial_number
        WHERE a.session_id = ?
        """
        if not include_deleted:
            query += " AND a.pending_delete = 0 AND (s.pending_delete IS NULL OR s.pending_delete = 0)"
        query += " ORDER BY a.scan_time ASC"
        rows = self._query_all(query, (session_id,))
        return [AttendanceModel.from_row(r) for r in rows]

    def has_student_attended(self, session_id: str, serial: str) -> bool:
        query = """
        SELECT 1 FROM Attendances 
        WHERE session_id = ? AND student_serial_number = ? AND pending_delete = 0
        LIMIT 1
        """
        row = self._query_one(query, (session_id, serial))
        return row is not None

    def get_session_roster_with_student_info(
        self, session_id: str
    ) -> List[Dict[str, Any]]:
        """
        Returns all attendances for a session enriched with student name and faculty.
        """
        query = """
        SELECT 
            a.attendance_id,
            a.session_id,
            a.student_serial_number,
            a.scan_time,
            s.student_name,
            s.faculty
        FROM Attendances a
        JOIN Students s ON a.student_serial_number = s.student_serial_number
        WHERE a.session_id = ? AND a.pending_delete = 0
        ORDER BY a.scan_time ASC
        """
        rows = self._query_all(query, (session_id,))
        return [dict(r) for r in rows]

    def get_class_attendance_summary(self, class_id: str) -> List[Dict[str, Any]]:
        """
        Aggregates attendance counts per student for a given class.
        Groups by student_serial_number so multiple cards never double-count.
        """
        query = """
        SELECT 
            s.student_serial_number,
            s.student_name,
            s.faculty,
            COUNT(DISTINCT a.session_id) AS sessions_attended
        FROM Students s
        LEFT JOIN Attendances a 
            ON s.student_serial_number = a.student_serial_number 
            AND a.pending_delete = 0
            AND a.session_id IN (
                SELECT session_id FROM ClassSessions 
                WHERE class_id = ? AND pending_delete = 0
            )
        WHERE s.pending_delete = 0
        GROUP BY s.student_serial_number
        ORDER BY s.student_name ASC
        """
        rows = self._query_all(query, (class_id,))
        return [dict(r) for r in rows]

    def get_student_class_history(
        self, class_id: str, student_serial: str
    ) -> Dict[str, Any]:
        """
        Returns a single student's attendance history for a specific class:
        total held sessions, total attended, percentage, and session-by-session history.
        """
        # 1. Fetch student info
        student_query = """
        SELECT student_serial_number, student_name, faculty 
        FROM Students 
        WHERE student_serial_number = ? AND pending_delete = 0 
        LIMIT 1
        """
        s_row = self._query_one(student_query, (student_serial,))
        student_name = s_row["student_name"] if s_row else "Unknown"
        faculty = s_row["faculty"] if s_row else "Unknown"

        # 2. Fetch all held sessions for this class
        sessions_query = """
        SELECT session_id, started_at, scheduled_end 
        FROM ClassSessions 
        WHERE class_id = ? AND pending_delete = 0 
        ORDER BY started_at ASC
        """
        sessions = self._query_all(sessions_query, (class_id,))

        # 3. Fetch all attendances of this student in this class
        att_query = """
        SELECT a.session_id, a.scan_time 
        FROM Attendances a
        JOIN ClassSessions cs ON a.session_id = cs.session_id
        WHERE cs.class_id = ? AND a.student_serial_number = ? AND a.pending_delete = 0
        """
        att_rows = self._query_all(att_query, (class_id, student_serial))
        attended_map = {r["session_id"]: r for r in att_rows}

        # 4. Build session-by-session breakdown
        history = []
        for sess in sessions:
            sess_id = sess["session_id"]
            was_attended = sess_id in attended_map
            history.append({
                "session_id": sess_id,
                "started_at": sess["started_at"],
                "scheduled_end": sess["scheduled_end"],
                "attended": was_attended,
                "scan_time": attended_map[sess_id]["scan_time"] if was_attended else None,
            })

        total_held = len(sessions)
        total_attended = len(attended_map)
        rate = (total_attended / total_held * 100.0) if total_held > 0 else 0.0

        return {
            "student_serial_number": student_serial,
            "student_name": student_name,
            "faculty": faculty,
            "class_id": class_id,
            "total_held_sessions": total_held,
            "total_attended": total_attended,
            "attendance_rate": round(rate, 2),
            "history": history,
        }

    def get_student_all_attendances(self, student_serial: str) -> List[Dict[str, Any]]:
        """
        Returns every single attendance record for a student across all subjects.
        """
        query = """
        SELECT 
            a.attendance_id,
            a.session_id,
            a.student_serial_number,
            s.student_name,
            s.faculty,
            a.scan_time,
            c.class_id,
            c.subject_name,
            c.class_type,
            c.class_room,
            cs.started_at
        FROM Attendances a
        JOIN ClassSessions cs ON a.session_id = cs.session_id
        JOIN Classes c ON cs.class_id = c.class_id
        JOIN Students s ON a.student_serial_number = s.student_serial_number
        WHERE a.student_serial_number = ? 
          AND a.pending_delete = 0
          AND s.pending_delete = 0
          AND cs.pending_delete = 0
          AND c.pending_delete = 0
        ORDER BY a.scan_time DESC
        """
        rows = self._query_all(query, (student_serial,))
        return [dict(r) for r in rows]

    def search_attendances(
        self,
        student_query: Optional[str] = None,
        serial_query: Optional[str] = None,
        name_query: Optional[str] = None,
        faculty_query: Optional[str] = None,
        faculty: Optional[str] = None,
        rfid_query: Optional[str] = None,
        subject_query: Optional[str] = None,
        room_query: Optional[str] = None,
        class_type: Optional[str] = None,
        from_timestamp: Optional[int] = None,
        to_timestamp: Optional[int] = None,
        include_deleted: bool = False,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        """
        Master cross-entity reactive search:
        Simultaneously filters attendances across Student, Serial, Class, Room, Type, and Time.
        """
        clauses = []
        if not include_deleted:
            clauses.extend([
                "a.pending_delete = 0",
                "s.pending_delete = 0",
                "cs.pending_delete = 0",
                "c.pending_delete = 0",
            ])
        params = []

        if student_query and student_query.strip():
            wildcard = f"%{student_query.strip()}%"
            clauses.append("(s.student_name LIKE ? OR s.student_serial_number LIKE ?)")
            params.extend([wildcard, wildcard])

        if name_query and name_query.strip():
            clauses.append("s.student_name LIKE ?")
            params.append(f"%{name_query.strip()}%")

        if serial_query and serial_query.strip():
            clauses.append("a.student_serial_number LIKE ?")
            params.append(f"%{serial_query.strip()}%")

        fac = faculty_query or faculty
        if fac and fac.strip():
            clauses.append("s.faculty LIKE ?")
            params.append(f"%{fac.strip()}%")

        if subject_query and subject_query.strip():
            clauses.append("c.subject_name LIKE ?")
            params.append(f"%{subject_query.strip()}%")

        if room_query and room_query.strip():
            clauses.append("c.class_room LIKE ?")
            params.append(f"%{room_query.strip()}%")

        if class_type and class_type.strip():
            clauses.append("c.class_type = ?")
            params.append(class_type.strip().lower())

        if from_timestamp is not None:
            clauses.append("a.scan_time >= ?")
            params.append(from_timestamp)

        if to_timestamp is not None:
            clauses.append("a.scan_time <= ?")
            params.append(to_timestamp)

        sql = f"""
        SELECT 
            a.attendance_id,
            a.session_id,
            a.student_serial_number,
            s.student_name,
            s.faculty,
            a.scan_time,
            c.class_id,
            c.subject_name,
            c.class_type,
            c.class_room,
            c.scheduled_start_hours,
            cs.started_at,
            cs.scheduled_end
        FROM Attendances a
        JOIN ClassSessions cs ON a.session_id = cs.session_id
        JOIN Classes c ON cs.class_id = c.class_id
        JOIN Students s ON a.student_serial_number = s.student_serial_number
        WHERE {" AND ".join(clauses)}
        ORDER BY a.scan_time DESC
        LIMIT ?
        """
        params.append(limit)

        rows = self._query_all(sql, tuple(params))
        results = []
        for r in rows:
            day_str, time_str = hours_since_monday_to_display(r["scheduled_start_hours"])
            display_title = (
                f"{r['subject_name']} {r['class_type'].capitalize()} - "
                f"Room {r['class_room']} ({day_str} {time_str})"
            )
            item = dict(r)
            item["display_title"] = display_title
            results.append(item)
        return results

    def mark_pending_delete(
        self, attendance_id: str, updated_at: Optional[int] = None
    ) -> bool:
        updated_at = updated_at or int(time.time())
        query = "UPDATE Attendances SET pending_delete = 1, updated_at = ? WHERE attendance_id = ?"
        cursor = self._execute(query, (updated_at, attendance_id))
        return cursor.rowcount > 0

    def mark_pending_delete_by_student(
        self, serial: str, updated_at: Optional[int] = None
    ) -> int:
        """Marks all attendances for a student serial as pending delete."""
        updated_at = updated_at or int(time.time())
        query = "UPDATE Attendances SET pending_delete = 1, updated_at = ? WHERE student_serial_number = ?"
        cursor = self._execute(query, (updated_at, serial))
        return cursor.rowcount

    def hard_delete(self, attendance_id: str) -> bool:
        query = "DELETE FROM Attendances WHERE attendance_id = ?"
        cursor = self._execute(query, (attendance_id,))
        return cursor.rowcount > 0

    def purge_tombstones_before(self, cutoff_timestamp: int) -> int:
        """Permanently purges attendances marked pending_delete with updated_at <= cutoff_timestamp."""
        query = "DELETE FROM Attendances WHERE pending_delete = 1 AND updated_at <= ?"
        cursor = self._execute(query, (cutoff_timestamp,))
        return cursor.rowcount

    def truncate_attendances(self) -> int:
        """Completely purges all rows from the Attendances table without cascading."""
        cursor = self._execute_without_fk("DELETE FROM Attendances")
        return cursor.rowcount

    def mark_all_pending_delete(self, updated_at: Optional[int] = None) -> int:
        """Marks all active attendances as pending delete for future phone sync."""
        updated_at = updated_at or int(time.time())
        query = "UPDATE Attendances SET pending_delete = 1, updated_at = ? WHERE pending_delete = 0"
        cursor = self._execute(query, (updated_at,))
        return cursor.rowcount

    def get_modified_since(self, timestamp: int) -> List[AttendanceModel]:
        query = "SELECT * FROM Attendances WHERE updated_at > ? ORDER BY updated_at ASC"
        rows = self._query_all(query, (timestamp,))
        return [AttendanceModel.from_row(r) for r in rows]

    def get_all_student_attendance_metrics(
        self, subject_name: Optional[str] = None
    ) -> Dict[str, Dict[str, Dict[str, int]]]:
        """
        Calculates student attendance counts per subject and class type (Option A).
        If subject_name is provided, filters counts to that subject only.
        Returns:
            {
                student_serial_number: {
                    subject_name: {
                        "course": count,
                        "lab": count,
                        "seminar": count
                    }
                }
            }
        """
        params: Tuple[Any, ...] = ()
        subject_filter = ""
        if subject_name is not None:
            subject_filter = " AND c.subject_name = ?"
            params = (subject_name,)

        query = f"""
        SELECT 
            a.student_serial_number,
            c.subject_name,
            c.class_type,
            COUNT(a.attendance_id) AS attendance_count
        FROM Attendances a
        JOIN ClassSessions s ON a.session_id = s.session_id
        JOIN Classes c ON s.class_id = c.class_id
        WHERE a.pending_delete = 0 AND s.pending_delete = 0 AND c.pending_delete = 0{subject_filter}
        GROUP BY a.student_serial_number, c.subject_name, c.class_type
        """
        rows = self._query_all(query, params)
        metrics: Dict[str, Dict[str, Dict[str, int]]] = {}
        for r in rows:
            serial = r["student_serial_number"]
            subject = r["subject_name"]
            c_type = r["class_type"].lower()
            cnt = int(r["attendance_count"])

            if serial not in metrics:
                metrics[serial] = {}
            if subject not in metrics[serial]:
                metrics[serial][subject] = {}
            metrics[serial][subject][c_type] = cnt
        return metrics

    def get_pending_deletion_ids(self) -> List[str]:
        query = "SELECT attendance_id FROM Attendances WHERE pending_delete = 1"
        rows = self._query_all(query)
        return [r["attendance_id"] for r in rows]
