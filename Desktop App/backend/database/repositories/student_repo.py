"""Repository for Students and RFIDs tables operations."""

import time
from typing import Any, Dict, List, Optional
from backend.database.models import RFIDModel, StudentModel
from backend.database.repositories.base_repo import BaseRepository


class StudentRepository(BaseRepository):
    """Encapsulates all database operations for the Students and RFIDs tables."""

    def create(self, item: StudentModel) -> StudentModel:
        """Inserts a new student record into Students table."""
        return self.create_student(item)

    def create_student(self, item: StudentModel) -> StudentModel:
        query = """
        INSERT INTO Students (
            student_serial_number, student_name, faculty,
            created_at, updated_at, pending_delete
        ) VALUES (?, ?, ?, ?, ?, ?)
        """
        now = int(time.time())
        created_at = item.created_at or now
        updated_at = item.updated_at or now
        self._execute(
            query,
            (
                item.student_serial_number,
                item.student_name,
                item.faculty,
                created_at,
                updated_at,
                int(item.pending_delete),
            ),
        )
        item.created_at = created_at
        item.updated_at = updated_at
        return item

    def create_rfid(self, item: RFIDModel) -> RFIDModel:
        """Inserts a new RFID card record into RFIDs table."""
        query = """
        INSERT INTO RFIDs (
            RFID, student_serial_number, created_at, updated_at, pending_delete
        ) VALUES (?, ?, ?, ?, ?)
        """
        now = int(time.time())
        created_at = item.created_at or now
        updated_at = item.updated_at or now
        self._execute(
            query,
            (
                item.rfid,
                item.student_serial_number,
                created_at,
                updated_at,
                int(item.pending_delete),
            ),
        )
        item.created_at = created_at
        item.updated_at = updated_at
        return item

    def get_by_rfid(self, rfid: str, include_deleted: bool = False) -> Optional[StudentModel]:
        """
        Looks up a card in RFIDs and returns the linked StudentModel.
        """
        query = """
        SELECT s.student_serial_number, s.student_name, s.faculty, s.created_at, s.updated_at,
               (r.pending_delete OR s.pending_delete) AS pending_delete
        FROM RFIDs r
        JOIN Students s ON r.student_serial_number = s.student_serial_number
        WHERE r.RFID = ?
        """
        if not include_deleted:
            query += " AND r.pending_delete = 0 AND s.pending_delete = 0"
        row = self._query_one(query, (rfid,))
        return StudentModel.from_row(row) if row else None


    def get_rfid_record(self, rfid: str, include_deleted: bool = False) -> Optional[RFIDModel]:
        """Returns the RFIDModel record for a given RFID tag."""
        query = "SELECT * FROM RFIDs WHERE RFID = ?"
        if not include_deleted:
            query += " AND pending_delete = 0"
        row = self._query_one(query, (rfid,))
        return RFIDModel.from_row(row) if row else None

    def get_student_by_serial(self, serial: str, include_deleted: bool = False) -> Optional[StudentModel]:
        """Returns the StudentModel for a student serial number."""
        query = "SELECT * FROM Students WHERE student_serial_number = ?"
        if not include_deleted:
            query += " AND pending_delete = 0"
        row = self._query_one(query, (serial,))
        return StudentModel.from_row(row) if row else None

    def get_by_serial(self, serial: str, include_deleted: bool = False) -> List[RFIDModel]:
        """Returns all RFID card records registered to a student serial number."""
        query = "SELECT * FROM RFIDs WHERE student_serial_number = ?"
        if not include_deleted:
            query += " AND pending_delete = 0"
        rows = self._query_all(query, (serial,))
        return [RFIDModel.from_row(r) for r in rows]

    def get_rfids_for_student(self, serial: str, include_deleted: bool = False) -> List[str]:
        """Returns all active RFID tags registered to a student serial number."""
        query = "SELECT RFID FROM RFIDs WHERE student_serial_number = ?"
        if not include_deleted:
            query += " AND pending_delete = 0"
        rows = self._query_all(query, (serial,))
        return [r["RFID"] for r in rows]

    def get_all_rfids(self, include_deleted: bool = False) -> List[RFIDModel]:
        """Returns RFID card records across the database."""
        query = "SELECT * FROM RFIDs"
        if not include_deleted:
            query += " WHERE pending_delete = 0"
        rows = self._query_all(query)
        return [RFIDModel.from_row(r) for r in rows]

    def get_all(self, include_deleted: bool = False) -> List[StudentModel]:
        query = "SELECT * FROM Students"
        if not include_deleted:
            query += " WHERE pending_delete = 0"
        query += " ORDER BY student_name ASC"
        rows = self._query_all(query)
        return [StudentModel.from_row(r) for r in rows]

    def get_distinct_students(self, include_deleted: bool = False) -> List[Dict[str, Any]]:
        """
        Returns a list of distinct student identities, aggregating all active RFIDs
        registered to each student serial number.
        """
        return self.search_students(query=None, faculty=None, include_deleted=include_deleted)

    def search_students(
        self,
        query: Optional[str] = None,
        serial_query: Optional[str] = None,
        name_query: Optional[str] = None,
        faculty_query: Optional[str] = None,
        faculty: Optional[str] = None,
        rfid_query: Optional[str] = None,
        include_deleted: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Reactive multi-field student search:
        - query matches substring across student_name, student_serial_number, or RFID.
        - serial_query, name_query, faculty_query, rfid_query match specific fields.
        - Returns all matching distinct students, aggregating multiple RFIDs into a list.
        """
        clauses = []
        params = []

        if not include_deleted:
            clauses.append("s.pending_delete = 0")

        if query and query.strip():
            wildcard = f"%{query.strip()}%"
            clauses.append("(s.student_name LIKE ? OR s.student_serial_number LIKE ? OR r.RFID LIKE ?)")
            params.extend([wildcard, wildcard, wildcard])

        if name_query and name_query.strip():
            clauses.append("s.student_name LIKE ?")
            params.append(f"%{name_query.strip()}%")

        if serial_query and serial_query.strip():
            clauses.append("s.student_serial_number LIKE ?")
            params.append(f"%{serial_query.strip()}%")

        fac = faculty_query or faculty
        if fac and fac.strip():
            clauses.append("s.faculty LIKE ?")
            params.append(f"%{fac.strip()}%")

        if rfid_query and rfid_query.strip():
            clauses.append("r.RFID LIKE ?")
            params.append(f"%{rfid_query.strip()}%")

        rfid_join_cond = "s.student_serial_number = r.student_serial_number"
        if not include_deleted:
            rfid_join_cond += " AND r.pending_delete = 0"

        sql = f"""
        SELECT 
            s.student_serial_number,
            s.student_name,
            s.faculty,
            GROUP_CONCAT(r.RFID) AS rfids,
            s.created_at,
            s.updated_at
        FROM Students s
        LEFT JOIN RFIDs r ON {rfid_join_cond}
        """
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " GROUP BY s.student_serial_number ORDER BY s.student_name ASC"

        rows = self._query_all(sql, tuple(params))
        result = []
        for r in rows:
            rfid_list = [rfid.strip() for rfid in r["rfids"].split(",")] if r["rfids"] else []
            result.append({
                "student_serial_number": r["student_serial_number"],
                "student_name": r["student_name"],
                "faculty": r["faculty"],
                "rfids": rfid_list,
                "rfid_list": rfid_list,
                "created_at": r["created_at"] if "created_at" in r.keys() else r["updated_at"],
                "updated_at": r["updated_at"],
            })
        return result

    def get_inactive_students(self) -> List[StudentModel]:
        """
        Returns all active students who do not have a single recorded attendance
        in any session (excluding soft-deleted attendances).
        """
        query = """
        SELECT * FROM Students
        WHERE pending_delete = 0
          AND student_serial_number NOT IN (
              SELECT DISTINCT student_serial_number
              FROM Attendances
              WHERE pending_delete = 0
          )
        ORDER BY student_name COLLATE NOCASE ASC
        """
        rows = self._query_all(query)
        return [StudentModel.from_row(r) for r in rows]

    def prune_inactive_students(self, updated_at: Optional[int] = None) -> List[str]:
        """
        Marks all inactive students (0 attendances) and their associated RFIDs as pending_delete.
        Returns the list of pruned student serial numbers.
        """
        inactive = self.get_inactive_students()
        if not inactive:
            return []

        now = updated_at or int(time.time())
        serials = [s.student_serial_number for s in inactive]
        placeholders = ",".join("?" for _ in serials)

        self._execute(
            f"UPDATE Students SET pending_delete = 1, updated_at = ? WHERE student_serial_number IN ({placeholders})",
            tuple([now] + serials),
        )
        self._execute(
            f"UPDATE RFIDs SET pending_delete = 1, updated_at = ? WHERE student_serial_number IN ({placeholders})",
            tuple([now] + serials),
        )
        return serials

    def update_student_profile(
        self, serial: str, name: str, faculty: str, updated_at: Optional[int] = None
    ) -> int:
        """
        Updates name and faculty for the student profile in Students table.
        """
        updated_at = updated_at or int(time.time())
        query = """
        UPDATE Students 
        SET student_name = ?, faculty = ?, updated_at = ?
        WHERE student_serial_number = ?
        """
        cursor = self._execute(query, (name, faculty, updated_at, serial))
        return cursor.rowcount

    def update_student_details(
        self, serial: str, name: str, faculty: str, updated_at: Optional[int] = None
    ) -> int:
        return self.update_student_profile(serial, name, faculty, updated_at)

    def restore_student(
        self, serial: str, name: str, faculty: str, updated_at: Optional[int] = None
    ) -> bool:
        """Restores a soft-deleted student and updates their profile details."""
        updated_at = updated_at or int(time.time())
        query = """
        UPDATE Students 
        SET student_name = ?, faculty = ?, updated_at = ?, pending_delete = 0
        WHERE student_serial_number = ?
        """
        cursor = self._execute(query, (name, faculty, updated_at, serial))
        return cursor.rowcount > 0

    def restore_rfid(
        self, rfid: str, serial: str, updated_at: Optional[int] = None
    ) -> bool:
        """Restores a soft-deleted RFID record and rebinds it to a student serial."""
        updated_at = updated_at or int(time.time())
        query = """
        UPDATE RFIDs 
        SET student_serial_number = ?, updated_at = ?, pending_delete = 0
        WHERE RFID = ?
        """
        cursor = self._execute(query, (serial, updated_at, rfid))
        return cursor.rowcount > 0

    def mark_pending_delete(self, rfid: str, updated_at: Optional[int] = None) -> bool:
        """Marks a specific RFID card as pending delete."""
        updated_at = updated_at or int(time.time())
        query = "UPDATE RFIDs SET pending_delete = 1, updated_at = ? WHERE RFID = ?"
        cursor = self._execute(query, (updated_at, rfid))
        return cursor.rowcount > 0

    def mark_student_pending_delete_by_serial(
        self, serial: str, updated_at: Optional[int] = None
    ) -> int:
        """Marks a student and all their cards as pending delete."""
        updated_at = updated_at or int(time.time())
        self._execute("UPDATE Students SET pending_delete = 1, updated_at = ? WHERE student_serial_number = ?", (updated_at, serial))
        cursor = self._execute("UPDATE RFIDs SET pending_delete = 1, updated_at = ? WHERE student_serial_number = ?", (updated_at, serial))
        return cursor.rowcount

    def sync_pending_deletes_consistency(self) -> None:
        """
        Ensures consistency: if a student has all registered RFIDs marked pending_delete,
        mark the student record in Students as pending_delete = 1 as well.
        """
        query = """
        UPDATE Students
        SET pending_delete = 1
        WHERE student_serial_number IN (
            SELECT s.student_serial_number
            FROM Students s
            LEFT JOIN RFIDs r ON s.student_serial_number = r.student_serial_number AND r.pending_delete = 0
            WHERE s.pending_delete = 0
            GROUP BY s.student_serial_number
            HAVING COUNT(r.RFID) = 0
        )
        """
        self._execute(query)

    def hard_delete(self, rfid: str) -> bool:
        """Deletes an RFID card record."""
        query = "DELETE FROM RFIDs WHERE RFID = ?"
        cursor = self._execute(query, (rfid,))
        return cursor.rowcount > 0

    def hard_delete_student(self, serial: str) -> bool:
        """Deletes a student record (cascades to RFIDs and Attendances)."""
        query = "DELETE FROM Students WHERE student_serial_number = ?"
        cursor = self._execute(query, (serial,))
        return cursor.rowcount > 0

    def purge_tombstones_before(self, cutoff_timestamp: int) -> int:
        """Permanently purges students and RFIDs marked pending_delete with updated_at <= cutoff_timestamp."""
        q_rfids = "DELETE FROM RFIDs WHERE pending_delete = 1 AND updated_at <= ?"
        c_rfids = self._execute(q_rfids, (cutoff_timestamp,))
        q_students = "DELETE FROM Students WHERE pending_delete = 1 AND updated_at <= ?"
        c_students = self._execute(q_students, (cutoff_timestamp,))
        return c_rfids.rowcount + c_students.rowcount

    def truncate_students(self) -> int:
        """Completely purges all rows from the Students table without cascading."""
        cursor = self._execute_without_fk("DELETE FROM Students")
        return cursor.rowcount

    def truncate_rfids(self) -> int:
        """Completely purges all rows from the RFIDs table without cascading."""
        cursor = self._execute_without_fk("DELETE FROM RFIDs")
        return cursor.rowcount

    def mark_all_students_pending_delete(self, updated_at: Optional[int] = None) -> int:
        """Marks all active students as pending delete for future phone sync."""
        updated_at = updated_at or int(time.time())
        query = "UPDATE Students SET pending_delete = 1, updated_at = ? WHERE pending_delete = 0"
        cursor = self._execute(query, (updated_at,))
        return cursor.rowcount

    def mark_all_rfids_pending_delete(self, updated_at: Optional[int] = None) -> int:
        """Marks all active RFIDs as pending delete for future phone sync."""
        updated_at = updated_at or int(time.time())
        query = "UPDATE RFIDs SET pending_delete = 1, updated_at = ? WHERE pending_delete = 0"
        cursor = self._execute(query, (updated_at,))
        return cursor.rowcount

    def mark_rfids_pending_delete_for_deleted_students(self, updated_at: Optional[int] = None) -> int:
        """Marks active RFIDs as pending delete when their owning student is pending_delete."""
        updated_at = updated_at or int(time.time())
        query = """
        UPDATE RFIDs
        SET pending_delete = 1, updated_at = ?
        WHERE pending_delete = 0
          AND student_serial_number IN (
              SELECT student_serial_number FROM Students WHERE pending_delete = 1
          )
        """
        cursor = self._execute(query, (updated_at,))
        return cursor.rowcount

    def get_compact_roster(self) -> List[Dict[str, str]]:
        """
        Returns a compact list of active cards: [{"rfid": ..., "serial": ...}]
        for provisioning the ESP32 scanner's in-memory lookup table.
        """
        query = """
        SELECT r.RFID, r.student_serial_number 
        FROM RFIDs r
        JOIN Students s ON r.student_serial_number = s.student_serial_number 
        WHERE r.pending_delete = 0 AND s.pending_delete = 0
        """
        rows = self._query_all(query)
        return [{"rfid": r["RFID"], "serial": r["student_serial_number"]} for r in rows]

    def get_modified_since(self, timestamp: int) -> List[StudentModel]:
        query = "SELECT * FROM Students WHERE updated_at > ? ORDER BY updated_at ASC"
        rows = self._query_all(query, (timestamp,))
        return [StudentModel.from_row(r) for r in rows]

    def get_modified_rfids_since(self, timestamp: int) -> List[RFIDModel]:
        query = "SELECT * FROM RFIDs WHERE updated_at > ? ORDER BY updated_at ASC"
        rows = self._query_all(query, (timestamp,))
        return [RFIDModel.from_row(r) for r in rows]

    def get_pending_deletion_rfids(self) -> List[str]:
        query = "SELECT RFID FROM RFIDs WHERE pending_delete = 1"
        rows = self._query_all(query)
        return [r["RFID"] for r in rows]

    def get_pending_deletion_serials(self) -> List[str]:
        query = "SELECT student_serial_number FROM Students WHERE pending_delete = 1"
        rows = self._query_all(query)
        return [r["student_serial_number"] for r in rows]
