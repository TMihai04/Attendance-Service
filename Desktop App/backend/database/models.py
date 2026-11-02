"""Typed dataclass entities representing SQLite table rows."""

import time
from dataclasses import dataclass, asdict
from typing import Any, Dict, Optional
import sqlite3


@dataclass
class SubjectModel:
    subject_name: str
    color: str = "#2563eb"
    created_at: int = 0
    updated_at: int = 0
    pending_delete: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "SubjectModel":
        created = (
            int(row["created_at"])
            if ("created_at" in row.keys() and row["created_at"] is not None)
            else int(row["updated_at"])
        )
        color_val = "#2563eb"
        try:
            if "subject_color" in row.keys() and row["subject_color"]:
                color_val = row["subject_color"]
            elif "color" in row.keys() and row["color"]:
                color_val = row["color"]
        except Exception:
            pass
        return cls(
            subject_name=row["subject_name"],
            color=color_val,
            created_at=created,
            updated_at=int(row["updated_at"]),
            pending_delete=bool(row["pending_delete"]),
        )


@dataclass
class ClassModel:
    class_id: str
    subject_name: str
    class_type: str  # 'course', 'lab', 'seminar'
    class_room: str
    scheduled_start_hours: float
    standard_duration_hours: float
    week_parity: str = "all"  # 'all', 'odd', 'even'
    color: str = "#2563eb"
    created_at: int = 0
    updated_at: int = 0
    pending_delete: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "ClassModel":
        color_val = "#2563eb"
        try:
            if "subject_color" in row.keys() and row["subject_color"]:
                color_val = row["subject_color"]
            elif "color" in row.keys() and row["color"]:
                color_val = row["color"]
        except Exception:
            pass

        created = (
            int(row["created_at"])
            if ("created_at" in row.keys() and row["created_at"] is not None)
            else int(row["updated_at"])
        )

        return cls(
            class_id=row["class_id"],
            subject_name=row["subject_name"],
            class_type=row["class_type"],
            class_room=row["class_room"],
            scheduled_start_hours=float(row["scheduled_start_hours"]),
            standard_duration_hours=float(row["standard_duration_hours"]),
            week_parity=row["week_parity"],
            color=color_val,
            created_at=created,
            updated_at=int(row["updated_at"]),
            pending_delete=bool(row["pending_delete"]),
        )


@dataclass
class StudentModel:
    student_serial_number: str
    student_name: str
    faculty: str
    created_at: int = 0
    updated_at: int = 0
    pending_delete: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "StudentModel":
        created = (
            int(row["created_at"])
            if ("created_at" in row.keys() and row["created_at"] is not None)
            else int(row["updated_at"])
        )
        return cls(
            student_serial_number=row["student_serial_number"],
            student_name=row["student_name"],
            faculty=row["faculty"],
            created_at=created,
            updated_at=int(row["updated_at"]),
            pending_delete=bool(row["pending_delete"]),
        )


@dataclass
class RFIDModel:
    rfid: str
    student_serial_number: str
    created_at: int = 0
    updated_at: int = 0
    pending_delete: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "RFIDModel":
        created = (
            int(row["created_at"])
            if ("created_at" in row.keys() and row["created_at"] is not None)
            else int(row["updated_at"])
        )
        return cls(
            rfid=row["RFID"],
            student_serial_number=row["student_serial_number"],
            created_at=created,
            updated_at=int(row["updated_at"]),
            pending_delete=bool(row["pending_delete"]),
        )


@dataclass
class ClassSessionModel:
    session_id: str
    class_id: str
    started_at: int
    scheduled_end: int
    created_at: int = 0
    updated_at: int = 0
    pending_delete: bool = False

    def __post_init__(self):
        if not self.created_at:
            self.created_at = self.started_at

    @property
    def is_active(self) -> bool:
        """A session is active if current time is before scheduled_end and not deleted."""
        return (time.time() < self.scheduled_end) and (not self.pending_delete)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["is_active"] = self.is_active
        return d

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "ClassSessionModel":
        created = (
            row["created_at"]
            if ("created_at" in row.keys() and row["created_at"] is not None)
            else int(row["started_at"])
        )
        return cls(
            session_id=row["session_id"],
            class_id=row["class_id"],
            started_at=int(row["started_at"]),
            scheduled_end=int(row["scheduled_end"]),
            created_at=int(created),
            updated_at=int(row["updated_at"]),
            pending_delete=bool(row["pending_delete"]),
        )


@dataclass
class AttendanceModel:
    attendance_id: str
    session_id: str
    student_serial_number: str
    scan_time: int
    created_at: int = 0
    updated_at: int = 0
    pending_delete: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "AttendanceModel":
        created = (
            int(row["created_at"])
            if ("created_at" in row.keys() and row["created_at"] is not None)
            else int(row["scan_time"])
        )
        return cls(
            attendance_id=row["attendance_id"],
            session_id=row["session_id"],
            student_serial_number=row["student_serial_number"],
            scan_time=int(row["scan_time"]),
            created_at=created,
            updated_at=int(row["updated_at"]),
            pending_delete=bool(row["pending_delete"]),
        )

