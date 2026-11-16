"""Repository managing database persistence and queries for academic Subjects."""

from typing import List, Optional
from backend.core.time_utils import get_current_epoch
from backend.database.models import SubjectModel
from backend.database.repositories.base_repo import BaseRepository


class SubjectRepository(BaseRepository):
    """Data Access Object for Subjects table."""

    def create_subject(self, subject: SubjectModel) -> SubjectModel:
        """Inserts a new Subject entity into the database."""
        now = get_current_epoch()
        created = subject.created_at if subject.created_at > 0 else now
        updated = subject.updated_at if subject.updated_at > 0 else now
        clean_name = subject.subject_name.strip()

        existing = self.get_by_name(clean_name, include_deleted=True)
        if existing:
            existing.color = subject.color
            existing.updated_at = updated
            existing.pending_delete = subject.pending_delete
            self.update(existing)
            return existing

        query = """
        INSERT INTO Subjects (
            subject_name, color, created_at, updated_at, pending_delete
        ) VALUES (?, ?, ?, ?, ?);
        """
        self._execute(
            query,
            (
                clean_name,
                subject.color,
                created,
                updated,
                int(subject.pending_delete),
            ),
        )
        subject.subject_name = clean_name
        subject.created_at = created
        subject.updated_at = updated
        return subject

    def get_by_name(self, subject_name: str, include_deleted: bool = False) -> Optional[SubjectModel]:
        """Retrieves a single Subject by its subject_name primary key (case-insensitive & stripped)."""
        clean_name = subject_name.strip()
        query = "SELECT * FROM Subjects WHERE subject_name = ? COLLATE NOCASE"
        if not include_deleted:
            query += " AND pending_delete = 0"

        row = self._query_one(query, (clean_name,))
        return SubjectModel.from_row(row) if row else None

    def get_all(self, include_deleted: bool = False) -> List[SubjectModel]:
        """Retrieves all registered subjects ordered alphabetically."""
        query = "SELECT * FROM Subjects"
        if not include_deleted:
            query += " WHERE pending_delete = 0"
        query += " ORDER BY subject_name COLLATE NOCASE ASC"

        rows = self._query_all(query)
        return [SubjectModel.from_row(r) for r in rows]

    def update_subject_color(self, subject_name: str, color: str, updated_at: Optional[int] = None) -> bool:
        """Updates the theme color for an existing subject."""
        now = updated_at or get_current_epoch()
        query = """
        UPDATE Subjects
        SET color = ?, updated_at = ?
        WHERE subject_name = ? COLLATE NOCASE;
        """
        cursor = self._execute(query, (color, now, subject_name.strip()))
        return cursor.rowcount > 0

    def rename_subject(self, old_name: str, new_name: str, color: Optional[str] = None) -> bool:
        """Renames a subject primary key and optionally updates its color."""
        old_clean = old_name.strip()
        new_clean = new_name.strip()
        if not old_clean or not new_clean:
            raise ValueError("Subject name cannot be empty.")
        now = get_current_epoch()

        if old_clean.lower() != new_clean.lower():
            existing = self.get_by_name(new_clean, include_deleted=True)
            if existing:
                raise ValueError(f"A subject named '{new_clean}' already exists.")

        if color:
            query = "UPDATE Subjects SET subject_name = ?, color = ?, updated_at = ? WHERE subject_name = ? COLLATE NOCASE"
            cursor = self._execute(query, (new_clean, color.strip(), now, old_clean))
        else:
            query = "UPDATE Subjects SET subject_name = ?, updated_at = ? WHERE subject_name = ? COLLATE NOCASE"
            cursor = self._execute(query, (new_clean, now, old_clean))
        return cursor.rowcount > 0

    def update(self, subject: SubjectModel) -> bool:
        """Updates subject details."""
        now = subject.updated_at if subject.updated_at > 0 else get_current_epoch()
        query = """
        UPDATE Subjects
        SET color = ?, updated_at = ?, pending_delete = ?
        WHERE subject_name = ? COLLATE NOCASE;
        """
        cursor = self._execute(
            query,
            (
                subject.color,
                now,
                int(subject.pending_delete),
                subject.subject_name.strip(),
            ),
        )
        return cursor.rowcount > 0

    def soft_delete(self, subject_name: str, updated_at: Optional[int] = None) -> bool:
        """Marks a subject as pending_delete."""
        now = updated_at or get_current_epoch()
        query = "UPDATE Subjects SET pending_delete = 1, updated_at = ? WHERE subject_name = ? COLLATE NOCASE"
        cursor = self._execute(query, (now, subject_name.strip()))
        return cursor.rowcount > 0

    def hard_delete(self, subject_name: str) -> bool:
        """Permanently purges a subject from the database."""
        query = "DELETE FROM Subjects WHERE subject_name = ? COLLATE NOCASE"
        cursor = self._execute(query, (subject_name.strip(),))
        return cursor.rowcount > 0

    def purge_tombstones_before(self, cutoff_timestamp: int) -> int:
        """Permanently purges subjects marked pending_delete with updated_at <= cutoff_timestamp."""
        query = "DELETE FROM Subjects WHERE pending_delete = 1 AND updated_at <= ?"
        cursor = self._execute(query, (cutoff_timestamp,))
        return cursor.rowcount

    def get_modified_since(self, timestamp: int) -> List[SubjectModel]:
        """Returns subjects updated strictly after the given timestamp."""
        query = "SELECT * FROM Subjects WHERE updated_at > ? ORDER BY updated_at ASC"
        rows = self._query_all(query, (timestamp,))
        return [SubjectModel.from_row(r) for r in rows]

    def get_pending_deletion_names(self) -> List[str]:
        """Returns a list of subject names marked for deletion."""
        query = "SELECT subject_name FROM Subjects WHERE pending_delete = 1"
        rows = self._query_all(query)
        return [r["subject_name"] for r in rows]

    def soft_erase_all(self, updated_at: Optional[int] = None) -> int:
        """Marks all subjects as pending_delete."""
        now = updated_at or get_current_epoch()
        cursor = self._execute("UPDATE Subjects SET pending_delete = 1, updated_at = ?", (now,))
        return cursor.rowcount

    def hard_erase_all(self) -> int:
        """Permanently deletes all rows in the Subjects table."""
        cursor = self._execute_without_fk("DELETE FROM Subjects")
        return cursor.rowcount
