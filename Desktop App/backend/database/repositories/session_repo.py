"""Repository for ClassSessions table operations."""

import time
from typing import Any, Dict, List, Optional
from backend.core.time_utils import DAYS_OF_WEEK, hours_since_monday_to_display
from backend.database.models import ClassSessionModel
from backend.database.repositories.base_repo import BaseRepository


class SessionRepository(BaseRepository):
    """Encapsulates all database operations for the ClassSessions table."""

    def create(self, item: ClassSessionModel) -> ClassSessionModel:
        query = """
        INSERT INTO ClassSessions (
            session_id, class_id, created_at, started_at, scheduled_end,
            updated_at, pending_delete
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """
        updated_at = item.updated_at or int(time.time())
        created_at = item.created_at or item.started_at or int(time.time())
        self._execute(
            query,
            (
                item.session_id,
                item.class_id,
                created_at,
                item.started_at,
                item.scheduled_end,
                updated_at,
                int(item.pending_delete),
            ),
        )
        item.created_at = created_at
        item.updated_at = updated_at
        return item

    def update(self, item: ClassSessionModel) -> bool:
        """Updates an existing session record in the ClassSessions table."""
        query = """
        UPDATE ClassSessions SET
            class_id = ?,
            started_at = ?,
            scheduled_end = ?,
            updated_at = ?,
            pending_delete = ?
        WHERE session_id = ?
        """
        updated_at = item.updated_at or int(time.time())
        cursor = self._execute(
            query,
            (
                item.class_id,
                item.started_at,
                item.scheduled_end,
                updated_at,
                int(item.pending_delete),
                item.session_id,
            ),
        )
        item.updated_at = updated_at
        return cursor.rowcount > 0

    def get_by_id(
        self, session_id: str, include_deleted: bool = False
    ) -> Optional[ClassSessionModel]:
        query = "SELECT * FROM ClassSessions WHERE session_id = ?"
        if not include_deleted:
            query += " AND pending_delete = 0"
        row = self._query_one(query, (session_id,))
        return ClassSessionModel.from_row(row) if row else None

    def get_all_active(self, current_time: Optional[int] = None) -> List[ClassSessionModel]:
        """
        Returns all sessions that are currently open (now < scheduled_end
        and pending_delete = 0).
        """
        current_time = current_time or int(time.time())
        query = """
        SELECT * FROM ClassSessions 
        WHERE scheduled_end > ? AND pending_delete = 0
        ORDER BY started_at DESC
        """
        rows = self._query_all(query, (current_time,))
        return [ClassSessionModel.from_row(r) for r in rows]

    def get_all(self, include_deleted: bool = False) -> List[ClassSessionModel]:
        query = "SELECT * FROM ClassSessions"
        if not include_deleted:
            query += " WHERE pending_delete = 0"
        query += " ORDER BY started_at DESC"
        rows = self._query_all(query)
        return [ClassSessionModel.from_row(r) for r in rows]

    def get_by_class_id(
        self, class_id: str, include_deleted: bool = False
    ) -> List[ClassSessionModel]:
        query = "SELECT * FROM ClassSessions WHERE class_id = ?"
        if not include_deleted:
            query += " AND pending_delete = 0"
        query += " ORDER BY started_at DESC"
        rows = self._query_all(query, (class_id,))
        return [ClassSessionModel.from_row(r) for r in rows]

    def search_sessions(
        self,
        query_str: Optional[str] = None,
        subject_query: Optional[str] = None,
        room_query: Optional[str] = None,
        day_name: Optional[str] = None,
        active_only: bool = False,
        include_deleted: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Reactive multi-field search for sessions by joining ClassSessions with Classes.
        Enriches each returned session with its dynamic display title and class info.
        """
        clauses = []
        params = []
        now = int(time.time())

        if not include_deleted:
            clauses.append("cs.pending_delete = 0 AND c.pending_delete = 0")

        if active_only:
            clauses.append("cs.scheduled_end > ?")
            params.append(now)

        if query_str and query_str.strip():
            wildcard = f"%{query_str.strip()}%"
            clauses.append("(c.subject_name LIKE ? OR c.class_room LIKE ?)")
            params.extend([wildcard, wildcard])

        if subject_query and subject_query.strip():
            clauses.append("c.subject_name LIKE ?")
            params.append(f"%{subject_query.strip()}%")

        if room_query and room_query.strip():
            clauses.append("c.class_room LIKE ?")
            params.append(f"%{room_query.strip()}%")

        if day_name and day_name.strip():
            day_str = day_name.strip().capitalize()
            if day_str in DAYS_OF_WEEK:
                day_idx = DAYS_OF_WEEK.index(day_str)
                start_h = day_idx * 24.0
                end_h = start_h + 24.0
                clauses.append("c.scheduled_start_hours >= ? AND c.scheduled_start_hours < ?")
                params.extend([start_h, end_h])

        sql = """
        SELECT 
            cs.session_id,
            cs.class_id,
            cs.created_at,
            cs.started_at,
            cs.scheduled_end,
            cs.updated_at,
            c.subject_name,
            c.class_type,
            c.class_room,
            c.scheduled_start_hours,
            c.standard_duration_hours,
            COALESCE(s.color, '#2563eb') AS color
        FROM ClassSessions cs
        JOIN Classes c ON cs.class_id = c.class_id
        LEFT JOIN Subjects s ON c.subject_name = s.subject_name
        """
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY cs.started_at DESC"

        rows = self._query_all(sql, tuple(params))
        results = []
        for r in rows:
            day_str, time_str = hours_since_monday_to_display(r["scheduled_start_hours"])
            display_title = (
                f"{r['subject_name']} {r['class_type'].capitalize()} - "
                f"Room {r['class_room']} ({day_str} {time_str})"
            )
            created_ts = r["created_at"] if ("created_at" in r.keys() and r["created_at"]) else r["started_at"]
            results.append({
                "session_id": r["session_id"],
                "class_id": r["class_id"],
                "display_title": display_title,
                "created_at": created_ts,
                "started_at": r["started_at"],
                "scheduled_end": r["scheduled_end"],
                "is_active": (now < r["scheduled_end"]),
                "subject_name": r["subject_name"],
                "class_type": r["class_type"],
                "class_room": r["class_room"],
                "color": r["color"] if ("color" in r.keys() and r["color"]) else "#2563eb",
                "scheduled_start_hours": r["scheduled_start_hours"],
            })
        return results

    def close_session(self, session_id: str, close_time: Optional[int] = None) -> bool:
        """
        Closes a session early by setting scheduled_end to close_time (or now).
        Immediately makes is_active False.
        """
        close_time = close_time or int(time.time())
        query = """
        UPDATE ClassSessions 
        SET scheduled_end = ?, updated_at = ? 
        WHERE session_id = ?
        """
        cursor = self._execute(query, (close_time, close_time, session_id))
        return cursor.rowcount > 0

    def mark_pending_delete(self, session_id: str, updated_at: Optional[int] = None) -> bool:
        updated_at = updated_at or int(time.time())
        # Cascade tombstone to all attendances in this session
        self._execute(
            "UPDATE Attendances SET pending_delete = 1, updated_at = ? WHERE session_id = ? AND pending_delete = 0",
            (updated_at, session_id),
        )
        query = "UPDATE ClassSessions SET pending_delete = 1, updated_at = ? WHERE session_id = ?"
        cursor = self._execute(query, (updated_at, session_id))
        return cursor.rowcount > 0

    def hard_delete(self, session_id: str) -> bool:
        self._execute("DELETE FROM Attendances WHERE session_id = ?", (session_id,))
        query = "DELETE FROM ClassSessions WHERE session_id = ?"
        cursor = self._execute(query, (session_id,))
        return cursor.rowcount > 0

    def purge_tombstones_before(self, cutoff_timestamp: int) -> int:
        """Permanently purges class sessions marked pending_delete with updated_at <= cutoff_timestamp."""
        query = "DELETE FROM ClassSessions WHERE pending_delete = 1 AND updated_at <= ?"
        cursor = self._execute(query, (cutoff_timestamp,))
        return cursor.rowcount

    def truncate_sessions(self) -> int:
        """Completely purges all rows from the ClassSessions table without cascading."""
        cursor = self._execute_without_fk("DELETE FROM ClassSessions")
        return cursor.rowcount

    def mark_all_pending_delete(self, updated_at: Optional[int] = None) -> int:
        """Marks all active sessions as pending delete for future phone sync."""
        updated_at = updated_at or int(time.time())
        query = "UPDATE ClassSessions SET pending_delete = 1, updated_at = ? WHERE pending_delete = 0"
        cursor = self._execute(query, (updated_at,))
        return cursor.rowcount

    def get_modified_since(self, timestamp: int) -> List[ClassSessionModel]:
        query = "SELECT * FROM ClassSessions WHERE updated_at > ? ORDER BY updated_at ASC"
        rows = self._query_all(query, (timestamp,))
        return [ClassSessionModel.from_row(r) for r in rows]

    def get_pending_deletion_ids(self) -> List[str]:
        query = "SELECT session_id FROM ClassSessions WHERE pending_delete = 1"
        rows = self._query_all(query)
        return [r["session_id"] for r in rows]
