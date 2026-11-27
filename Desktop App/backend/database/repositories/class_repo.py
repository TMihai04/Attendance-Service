"""Repository for Classes table operations."""

import time
from typing import List, Optional
from backend.core.time_utils import DAYS_OF_WEEK
from backend.database.models import ClassModel
from backend.database.repositories.base_repo import BaseRepository


class ClassRepository(BaseRepository):
    """Encapsulates all database operations for the Classes table."""

    def create(self, item: ClassModel) -> ClassModel:
        query = """
        INSERT INTO Classes (
            class_id, subject_name, class_type, class_room,
            scheduled_start_hours, standard_duration_hours,
            week_parity, created_at, updated_at, pending_delete
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        now = int(time.time())
        created_at = item.created_at or now
        updated_at = item.updated_at or now
        clean_subject = item.subject_name.strip()

        # Check if parent subject exists in Subjects table (case-insensitive)
        existing_subject = self._query_one(
            "SELECT subject_name FROM Subjects WHERE subject_name = ? COLLATE NOCASE",
            (clean_subject,),
        )
        if existing_subject:
            clean_subject = existing_subject["subject_name"]
        else:
            color = getattr(item, "color", None) or "#2563eb"
            self._execute(
                """
                INSERT OR IGNORE INTO Subjects (subject_name, color, created_at, updated_at, pending_delete)
                VALUES (?, ?, ?, ?, 0)
                """,
                (clean_subject, color, created_at, updated_at),
            )

        item.subject_name = clean_subject

        self._execute(
            query,
            (
                item.class_id,
                clean_subject,
                item.class_type,
                item.class_room.strip(),
                item.scheduled_start_hours,
                item.standard_duration_hours,
                item.week_parity,
                created_at,
                updated_at,
                int(item.pending_delete),
            ),
        )
        # Ensure room is recorded in Rooms table
        if item.class_room.strip():
            self._execute(
                "INSERT OR IGNORE INTO Rooms (room_name, created_at) VALUES (?, ?)",
                (item.class_room.strip(), created_at),
            )
        item.created_at = created_at
        item.updated_at = updated_at
        return item

    def get_by_id(self, class_id: str, include_deleted: bool = False) -> Optional[ClassModel]:
        query = """
        SELECT c.*, COALESCE(s.color, '#2563eb') AS color, COALESCE(s.color, '#2563eb') AS subject_color
        FROM Classes c
        LEFT JOIN Subjects s ON c.subject_name = s.subject_name COLLATE NOCASE
        WHERE c.class_id = ?
        """
        if not include_deleted:
            query += " AND c.pending_delete = 0"
        row = self._query_one(query, (class_id,))
        return ClassModel.from_row(row) if row else None

    def get_all(self, include_deleted: bool = False) -> List[ClassModel]:
        query = """
        SELECT c.*, COALESCE(s.color, '#2563eb') AS color, COALESCE(s.color, '#2563eb') AS subject_color
        FROM Classes c
        LEFT JOIN Subjects s ON c.subject_name = s.subject_name COLLATE NOCASE
        """
        if not include_deleted:
            query += " WHERE c.pending_delete = 0"
        query += " ORDER BY c.scheduled_start_hours ASC"
        rows = self._query_all(query)
        return [ClassModel.from_row(r) for r in rows]

    def get_classes_in_room(
        self,
        class_room: str,
        include_deleted: bool = False,
        exclude_class_id: Optional[str] = None,
    ) -> List[ClassModel]:
        """Returns all classes scheduled in a specific room."""
        clauses = ["c.class_room = ?"]
        params = [class_room.strip()]
        if not include_deleted:
            clauses.append("c.pending_delete = 0")
        if exclude_class_id:
            clauses.append("c.class_id != ?")
            params.append(exclude_class_id)

        sql = f"""
        SELECT c.*, COALESCE(s.color, '#2563eb') AS color, COALESCE(s.color, '#2563eb') AS subject_color
        FROM Classes c
        LEFT JOIN Subjects s ON c.subject_name = s.subject_name COLLATE NOCASE
        WHERE {' AND '.join(clauses)}
        ORDER BY c.scheduled_start_hours ASC
        """
        rows = self._query_all(sql, tuple(params))
        return [ClassModel.from_row(r) for r in rows]

    def get_all_rooms(self) -> List[str]:
        """Returns a sorted list of unique room names across Rooms and Classes."""
        query = """
        SELECT room_name AS room FROM Rooms
        UNION
        SELECT DISTINCT class_room AS room FROM Classes WHERE pending_delete = 0 AND trim(class_room) != ''
        ORDER BY room COLLATE NOCASE ASC
        """
        rows = self._query_all(query)
        return [r["room"] for r in rows if r["room"]]

    def create_room(self, room_name: str) -> bool:
        """Persists a new room name in the Rooms table."""
        clean = room_name.strip()
        if not clean:
            return False
        import time
        now = int(time.time())
        query = "INSERT OR IGNORE INTO Rooms (room_name, created_at) VALUES (?, ?)"
        self._execute(query, (clean, now))
        return True

    def find_matching_schedule(
        self, current_hours: float, parity: str = "all", tolerance: float = 2.0
    ) -> List[ClassModel]:
        """
        Finds classes that:
        1. Are currently ongoing (regardless of duration or when started).
        2. Ended within the last 2 hours.
        3. Are scheduled to start in the next 2 hours.
        """
        query = """
        SELECT c.*, COALESCE(s.color, '#2563eb') AS color, COALESCE(s.color, '#2563eb') AS subject_color
        FROM Classes c
        LEFT JOIN Subjects s ON c.subject_name = s.subject_name COLLATE NOCASE
        WHERE c.pending_delete = 0
          AND (
            -- 1. Currently taking place
            (c.scheduled_start_hours <= ? AND (c.scheduled_start_hours + c.standard_duration_hours) >= ?)
            OR
            -- 2. Ended in the last tolerance hours
            ((c.scheduled_start_hours + c.standard_duration_hours) >= ? - ? AND (c.scheduled_start_hours + c.standard_duration_hours) <= ?)
            OR
            -- 3. Scheduled to start in the next tolerance hours
            (c.scheduled_start_hours >= ? AND c.scheduled_start_hours <= ? + ?)
          )
          AND (c.week_parity = 'all' OR c.week_parity = ? OR ? = 'all')
        ORDER BY c.scheduled_start_hours ASC
        """
        rows = self._query_all(
            query,
            (
                current_hours, current_hours,
                current_hours, tolerance, current_hours,
                current_hours, current_hours, tolerance,
                parity, parity,
            ),
        )
        return [ClassModel.from_row(r) for r in rows]

    def search_classes(
        self,
        query_str: Optional[str] = None,
        subject_query: Optional[str] = None,
        room_query: Optional[str] = None,
        class_type: Optional[str] = None,
        day_name: Optional[str] = None,
        include_deleted: bool = False,
    ) -> List[ClassModel]:
        """
        Reactive multi-field search for classes.
        """
        clauses = []
        params = []

        if not include_deleted:
            clauses.append("c.pending_delete = 0")

        if query_str and query_str.strip():
            clauses.append("(c.subject_name LIKE ? OR c.class_room LIKE ?)")
            wildcard = f"%{query_str.strip()}%"
            params.extend([wildcard, wildcard])

        if subject_query and subject_query.strip():
            clauses.append("c.subject_name LIKE ?")
            params.append(f"%{subject_query.strip()}%")

        if room_query and room_query.strip():
            clauses.append("c.class_room LIKE ?")
            params.append(f"%{room_query.strip()}%")

        if class_type and class_type.strip():
            clauses.append("c.class_type = ?")
            params.append(class_type.strip().lower())

        if day_name and day_name.strip():
            day_str = day_name.strip().capitalize()
            if day_str in DAYS_OF_WEEK:
                day_idx = DAYS_OF_WEEK.index(day_str)
                start_h = day_idx * 24.0
                end_h = start_h + 24.0
                clauses.append("c.scheduled_start_hours >= ? AND c.scheduled_start_hours < ?")
                params.extend([start_h, end_h])

        sql = """
        SELECT c.*, COALESCE(s.color, '#2563eb') AS color, COALESCE(s.color, '#2563eb') AS subject_color
        FROM Classes c
        LEFT JOIN Subjects s ON c.subject_name = s.subject_name COLLATE NOCASE
        """
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY c.scheduled_start_hours ASC"

        rows = self._query_all(sql, tuple(params))
        return [ClassModel.from_row(r) for r in rows]

    def update(self, item: ClassModel) -> bool:
        query = """
        UPDATE Classes SET
            subject_name = ?,
            class_type = ?,
            class_room = ?,
            scheduled_start_hours = ?,
            standard_duration_hours = ?,
            week_parity = ?,
            updated_at = ?,
            pending_delete = ?
        WHERE class_id = ?
        """
        updated_at = item.updated_at or int(time.time())
        clean_subject = item.subject_name.strip()
        item.subject_name = clean_subject
        color = getattr(item, "color", None) or "#2563eb"

        # Ensure parent subject exists in Subjects table for foreign key constraint
        existing_subject = self._query_one(
            "SELECT subject_name FROM Subjects WHERE subject_name = ? COLLATE NOCASE",
            (clean_subject,),
        )
        if existing_subject:
            clean_subject = existing_subject["subject_name"]
        else:
            color = getattr(item, "color", None) or "#2563eb"
            self._execute(
                """
                INSERT OR IGNORE INTO Subjects (subject_name, color, created_at, updated_at, pending_delete)
                VALUES (?, ?, ?, ?, 0)
                """,
                (clean_subject, color, updated_at, updated_at),
            )
        item.subject_name = clean_subject

        cursor = self._execute(
            query,
            (
                clean_subject,
                item.class_type,
                item.class_room.strip(),
                item.scheduled_start_hours,
                item.standard_duration_hours,
                item.week_parity,
                updated_at,
                int(item.pending_delete),
                item.class_id,
            ),
        )
        item.updated_at = updated_at
        return cursor.rowcount > 0

    def mark_pending_delete(self, class_id: str, updated_at: Optional[int] = None) -> bool:
        updated_at = updated_at or int(time.time())
        # 1. Cascade tombstone to attendances for all sessions of this class
        self._execute(
            """
            UPDATE Attendances SET pending_delete = 1, updated_at = ?
            WHERE session_id IN (
                SELECT session_id FROM ClassSessions WHERE class_id = ?
            ) AND pending_delete = 0
            """,
            (updated_at, class_id),
        )
        # 2. Cascade tombstone to sessions of this class
        self._execute(
            "UPDATE ClassSessions SET pending_delete = 1, updated_at = ? WHERE class_id = ? AND pending_delete = 0",
            (updated_at, class_id),
        )
        # 3. Mark class as pending_delete
        query = "UPDATE Classes SET pending_delete = 1, updated_at = ? WHERE class_id = ?"
        cursor = self._execute(query, (updated_at, class_id))
        return cursor.rowcount > 0

    def hard_delete(self, class_id: str) -> bool:
        self._execute(
            """
            DELETE FROM Attendances
            WHERE session_id IN (
                SELECT session_id FROM ClassSessions WHERE class_id = ?
            )
            """,
            (class_id,),
        )
        self._execute("DELETE FROM ClassSessions WHERE class_id = ?", (class_id,))
        query = "DELETE FROM Classes WHERE class_id = ?"
        cursor = self._execute(query, (class_id,))
        return cursor.rowcount > 0

    def purge_tombstones_before(self, cutoff_timestamp: int) -> int:
        """Permanently purges classes marked pending_delete with updated_at <= cutoff_timestamp."""
        query = "DELETE FROM Classes WHERE pending_delete = 1 AND updated_at <= ?"
        cursor = self._execute(query, (cutoff_timestamp,))
        return cursor.rowcount

    def delete_by_subject(self, subject_name: str, complete_wipe: bool = False, updated_at: Optional[int] = None) -> int:
        """Deletes or marks pending_delete all classes belonging to a subject, cascading to sessions and attendances."""
        clean = subject_name.strip()
        if not clean:
            return 0
        if complete_wipe:
            self._execute(
                """
                DELETE FROM Attendances
                WHERE session_id IN (
                    SELECT session_id FROM ClassSessions WHERE class_id IN (
                        SELECT class_id FROM Classes WHERE subject_name = ? COLLATE NOCASE
                    )
                )
                """,
                (clean,),
            )
            self._execute(
                """
                DELETE FROM ClassSessions
                WHERE class_id IN (
                    SELECT class_id FROM Classes WHERE subject_name = ? COLLATE NOCASE
                )
                """,
                (clean,),
            )
            query = "DELETE FROM Classes WHERE subject_name = ? COLLATE NOCASE"
            cursor = self._execute(query, (clean,))
            return cursor.rowcount
        else:
            updated_at = updated_at or int(time.time())
            # 1. Cascade tombstone to attendances for all sessions of classes belonging to this subject
            self._execute(
                """
                UPDATE Attendances SET pending_delete = 1, updated_at = ?
                WHERE session_id IN (
                    SELECT session_id FROM ClassSessions WHERE class_id IN (
                        SELECT class_id FROM Classes WHERE subject_name = ? COLLATE NOCASE
                    )
                ) AND pending_delete = 0
                """,
                (updated_at, clean),
            )
            # 2. Cascade tombstone to sessions for all classes belonging to this subject
            self._execute(
                """
                UPDATE ClassSessions SET pending_delete = 1, updated_at = ?
                WHERE class_id IN (
                    SELECT class_id FROM Classes WHERE subject_name = ? COLLATE NOCASE
                ) AND pending_delete = 0
                """,
                (updated_at, clean),
            )
            # 3. Mark classes as pending_delete
            query = "UPDATE Classes SET pending_delete = 1, updated_at = ? WHERE subject_name = ? COLLATE NOCASE AND pending_delete = 0"
            cursor = self._execute(query, (updated_at, clean))
            return cursor.rowcount

    def delete_by_room(self, room_name: str, complete_wipe: bool = False, updated_at: Optional[int] = None) -> int:
        """Deletes or marks pending_delete all classes in a room, cascading to sessions and attendances."""
        clean = room_name.strip()
        if not clean:
            return 0
        if complete_wipe:
            self._execute(
                """
                DELETE FROM Attendances
                WHERE session_id IN (
                    SELECT session_id FROM ClassSessions WHERE class_id IN (
                        SELECT class_id FROM Classes WHERE class_room = ? COLLATE NOCASE
                    )
                )
                """,
                (clean,),
            )
            self._execute(
                """
                DELETE FROM ClassSessions
                WHERE class_id IN (
                    SELECT class_id FROM Classes WHERE class_room = ? COLLATE NOCASE
                )
                """,
                (clean,),
            )
            query = "DELETE FROM Classes WHERE class_room = ? COLLATE NOCASE"
            cursor = self._execute(query, (clean,))
            return cursor.rowcount
        else:
            updated_at = updated_at or int(time.time())
            # 1. Cascade tombstone to attendances for all sessions of classes in this room
            self._execute(
                """
                UPDATE Attendances SET pending_delete = 1, updated_at = ?
                WHERE session_id IN (
                    SELECT session_id FROM ClassSessions WHERE class_id IN (
                        SELECT class_id FROM Classes WHERE class_room = ? COLLATE NOCASE
                    )
                ) AND pending_delete = 0
                """,
                (updated_at, clean),
            )
            # 2. Cascade tombstone to sessions for all classes in this room
            self._execute(
                """
                UPDATE ClassSessions SET pending_delete = 1, updated_at = ?
                WHERE class_id IN (
                    SELECT class_id FROM Classes WHERE class_room = ? COLLATE NOCASE
                ) AND pending_delete = 0
                """,
                (updated_at, clean),
            )
            # 3. Mark classes as pending_delete
            query = "UPDATE Classes SET pending_delete = 1, updated_at = ? WHERE class_room = ? COLLATE NOCASE AND pending_delete = 0"
            cursor = self._execute(query, (updated_at, clean))
            return cursor.rowcount

    def delete_room(self, room_name: str) -> bool:
        """Removes a classroom name from the Rooms table."""
        clean = room_name.strip()
        if not clean:
            return False
        cursor = self._execute("DELETE FROM Rooms WHERE room_name = ? COLLATE NOCASE", (clean,))
        return cursor.rowcount > 0

    def truncate_classes(self) -> int:
        """Completely purges all rows from the Classes table without cascading."""
        cursor = self._execute_without_fk("DELETE FROM Classes")
        return cursor.rowcount

    def mark_all_pending_delete(self, updated_at: Optional[int] = None) -> int:
        """Marks all active classes as pending delete for future phone sync."""
        updated_at = updated_at or int(time.time())
        query = "UPDATE Classes SET pending_delete = 1, updated_at = ? WHERE pending_delete = 0"
        cursor = self._execute(query, (updated_at,))
        return cursor.rowcount

    def get_by_subject(self, subject_name: str, include_deleted: bool = False) -> List[ClassModel]:
        """Returns all classes associated with a specific subject name."""
        clauses = ["c.subject_name = ? COLLATE NOCASE"]
        params = [subject_name.strip()]
        if not include_deleted:
            clauses.append("c.pending_delete = 0")
        sql = f"""
        SELECT c.*, COALESCE(s.color, '#2563eb') AS color, COALESCE(s.color, '#2563eb') AS subject_color
        FROM Classes c
        LEFT JOIN Subjects s ON c.subject_name = s.subject_name COLLATE NOCASE
        WHERE {' AND '.join(clauses)}
        ORDER BY c.scheduled_start_hours ASC
        """
        rows = self._query_all(sql, tuple(params))
        return [ClassModel.from_row(r) for r in rows]

    def update_timestamp_by_subject(self, subject_name: str, updated_at: Optional[int] = None) -> int:
        """Updates updated_at for all active classes belonging to a subject."""
        clean = subject_name.strip()
        if not clean:
            return 0
        updated_at = updated_at or int(time.time())
        query = "UPDATE Classes SET updated_at = ? WHERE subject_name = ? COLLATE NOCASE AND pending_delete = 0"
        cursor = self._execute(query, (updated_at, clean))
        return cursor.rowcount

    def get_modified_since(self, timestamp: int) -> List[ClassModel]:
        query = """
        SELECT c.*, COALESCE(s.color, '#2563eb') AS color, COALESCE(s.color, '#2563eb') AS subject_color
        FROM Classes c
        LEFT JOIN Subjects s ON c.subject_name = s.subject_name COLLATE NOCASE
        WHERE c.updated_at > ?
        ORDER BY c.updated_at ASC
        """
        rows = self._query_all(query, (timestamp,))
        return [ClassModel.from_row(r) for r in rows]

    def get_pending_deletion_ids(self) -> List[str]:
        query = "SELECT class_id FROM Classes WHERE pending_delete = 1"
        rows = self._query_all(query)
        return [r["class_id"] for r in rows]

    def get_all_session_ids(self) -> List[str]:
        """Returns session_ids referencing any non-deleted class in Classes."""
        rows = self._query_all("SELECT session_id FROM ClassSessions")
        return [r["session_id"] for r in rows]

    def get_session_ids_by_subject(self, subject_name: str) -> List[str]:
        """Returns all session_ids belonging to classes of the given subject."""
        clean = subject_name.strip()
        if not clean:
            return []
        rows = self._query_all(
            """
            SELECT session_id FROM ClassSessions
            WHERE class_id IN (SELECT class_id FROM Classes WHERE subject_name = ? COLLATE NOCASE)
            """,
            (clean,),
        )
        return [r["session_id"] for r in rows]

    def get_session_ids_by_room(self, room_name: str) -> List[str]:
        """Returns all session_ids belonging to classes in the given room."""
        clean = room_name.strip()
        if not clean:
            return []
        rows = self._query_all(
            """
            SELECT session_id FROM ClassSessions
            WHERE class_id IN (SELECT class_id FROM Classes WHERE class_room = ? COLLATE NOCASE)
            """,
            (clean,),
        )
        return [r["session_id"] for r in rows]
