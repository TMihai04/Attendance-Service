"""Repositories for data access operations."""

from backend.database.repositories.subject_repo import SubjectRepository
from backend.database.repositories.class_repo import ClassRepository
from backend.database.repositories.student_repo import StudentRepository
from backend.database.repositories.session_repo import SessionRepository
from backend.database.repositories.attendance_repo import AttendanceRepository
from backend.database.repositories.device_repo import SyncedDeviceRepository

__all__ = [
    "SubjectRepository",
    "ClassRepository",
    "StudentRepository",
    "SessionRepository",
    "AttendanceRepository",
    "SyncedDeviceRepository",
]
