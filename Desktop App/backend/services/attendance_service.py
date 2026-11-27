"""Service managing attendance scan ingestion, validation, deduplication, and queries."""

import logging
import uuid
from typing import Any, Dict, List, Optional, Tuple

from backend.core.events import AttendanceDeletedEvent, DatabaseResetEvent, EventBus, ScanReceivedEvent
from backend.core.time_utils import get_current_epoch
from backend.database.models import AttendanceModel
from backend.database.repositories import AttendanceRepository, StudentRepository
from backend.services.session_service import SessionService

logger = logging.getLogger(__name__)


class AttendanceService:
    """
    Business logic for attendance:
    - Real-time scan ingestion with fallback to SessionService.selected_session_id.
    - Identity deduplication by student_serial_number.
    - Expiry validation against session.scheduled_end.
    - Reactive cross-table search across Student, Class, Room, and Attendance.
    """

    def __init__(
        self,
        attendance_repo: AttendanceRepository,
        session_service: SessionService,
        student_repo: StudentRepository,
        event_bus: EventBus,
    ):
        self.attendance_repo = attendance_repo
        self.session_service = session_service
        self.student_repo = student_repo
        self.event_bus = event_bus

    def record_scan(
        self,
        session_id: Optional[str] = None,
        rfid: str = "",
        student_serial: Optional[str] = None,
        scan_time: Optional[int] = None,
        source: str = "ESP32",
    ) -> Dict[str, Any]:
        """
        Processes an attendance scan:
        1. Target Session: Uses provided session_id or falls back to session_service.selected_session_id.
        2. Rejects if no session is active/selected.
        3. Rejects if scan_time > session.scheduled_end.
        4. Validates card exists in Students.
        5. Enforces deduplication by student_serial_number.
        6. Publishes ScanReceivedEvent.
        """
        rfid_clean = (rfid or "").strip()
        serial_clean = (student_serial or "").strip()
        scan_ts = scan_time if (scan_time is not None and scan_time > 0) else get_current_epoch()

        # 1. Resolve Target Session
        target_session_id = session_id or self.session_service.selected_session_id
        if not target_session_id:
            logger.debug("[AttendanceService] Scan rejected: NO_ACTIVE_SESSION (rfid='%s', serial='%s')", rfid_clean, serial_clean)
            return {
                "status": "NO_ACTIVE_SESSION",
                "message": "No session is currently selected. Please start or select a session first.",
            }

        session = self.session_service.session_repo.get_by_id(target_session_id)
        if not session:
            logger.debug("[AttendanceService] Scan rejected: Session '%s' not found", target_session_id)
            return {"status": "ERROR", "message": f"Target session '{target_session_id}' not found."}

        # 2. Timestamp Validation against Session Window [session.started_at, session.scheduled_end]
        if scan_ts < session.started_at:
            logger.debug(
                "[AttendanceService] Scan dropped - Invalid timestamp: card='%s', serial='%s', session='%s' started at %s (scan_time=%s)",
                rfid_clean,
                serial_clean,
                target_session_id,
                session.started_at,
                scan_ts,
            )
            return {
                "action": "ERROR",
                "status": "ERROR",
                "reason": "Invalid timestamp",
                "message": f"Scan timestamp ({scan_ts}) is earlier than session start timestamp ({session.started_at}).",
                "session_id": target_session_id,
                "scan_time": scan_ts,
            }

        if scan_ts > session.scheduled_end:
            logger.debug(
                "[AttendanceService] Scan LATE_REJECTED: card='%s', serial='%s', session='%s' ended at %s (scan_time=%s)",
                rfid_clean,
                serial_clean,
                target_session_id,
                session.scheduled_end,
                scan_ts,
            )
            self.event_bus.publish(
                ScanReceivedEvent(
                    session_id=target_session_id,
                    student_serial=serial_clean,
                    rfid=rfid_clean,
                    student_name="Unknown",
                    faculty="",
                    scan_time=scan_ts,
                    is_duplicate=False,
                    is_late_rejected=True,
                    source=source,
                )
            )
            return {
                "status": "LATE_REJECTED",
                "message": f"Session ended at {session.scheduled_end}. Scan was rejected.",
                "session_id": target_session_id,
                "scan_time": scan_ts,
            }

        # 3. Student Validation (check by serial first, or fallback to RFID card)
        student = None
        if serial_clean:
            student = self.student_repo.get_student_by_serial(serial_clean)
        if not student and rfid_clean:
            student = self.student_repo.get_by_rfid(rfid_clean)

        if not student:
            ident = serial_clean or rfid_clean
            logger.debug("[AttendanceService] Scan UNREGISTERED: ident='%s' has no student mapping", ident)
            return {
                "status": "UNREGISTERED",
                "message": f"Card or student '{ident}' is not registered to any student.",
                "rfid": rfid_clean,
                "student_serial": serial_clean,
            }

        resolved_serial = student.student_serial_number
        if not rfid_clean:
            rfid_cards = self.student_repo.get_by_serial(resolved_serial)
            if rfid_cards:
                rfid_clean = getattr(rfid_cards[0], "rfid", None) or getattr(rfid_cards[0], "RFID", "")

        # 4. Insert Attendance Record
        attendance_model = AttendanceModel(
            attendance_id=str(uuid.uuid4()),
            session_id=target_session_id,
            student_serial_number=resolved_serial,
            scan_time=scan_ts,
            updated_at=get_current_epoch(),
            pending_delete=False,
        )
        success, reason = self.attendance_repo.record_attendance(attendance_model)

        if not success:
            if reason == "DUPLICATE":
                logger.debug(
                    "[AttendanceService] Scan DUPLICATE: student='%s' (%s) already checked into session='%s'",
                    student.student_name,
                    resolved_serial,
                    target_session_id,
                )
                self.event_bus.publish(
                    ScanReceivedEvent(
                        session_id=target_session_id,
                        student_serial=resolved_serial,
                        rfid=rfid_clean,
                        student_name=student.student_name,
                        faculty=student.faculty,
                        scan_time=scan_ts,
                        is_duplicate=True,
                        is_late_rejected=False,
                        source=source,
                    )
                )
                return {
                    "status": "DUPLICATE",
                    "student_name": student.student_name,
                    "student_serial": resolved_serial,
                    "message": "Student has already been checked in for this session.",
                }
            logger.debug("[AttendanceService] Scan record failed: reason=%s", reason)
            return {"status": "ERROR", "message": reason}

        # 5. Success
        logger.debug(
            "[AttendanceService] Scan RECORDED: student='%s' (%s), session='%s', source=%s",
            student.student_name,
            resolved_serial,
            target_session_id,
            source,
        )
        self.event_bus.publish(
            ScanReceivedEvent(
                session_id=target_session_id,
                student_serial=resolved_serial,
                rfid=rfid_clean,
                student_name=student.student_name,
                faculty=student.faculty,
                scan_time=scan_ts,
                is_duplicate=False,
                is_late_rejected=False,
                source=source,
                attendance_id=attendance_model.attendance_id,
            )
        )
        return {
            "status": "OK",
            "student_name": student.student_name,
            "student_serial": resolved_serial,
            "scan_time": scan_ts,
            "session_id": target_session_id,
            "attendance_id": attendance_model.attendance_id,
        }

    def manual_check_in(
        self,
        session_id: str,
        student_serials: List[str],
    ) -> Tuple[int, List[str]]:
        """
        Manually checks in one or more students into a session.
        Works for both active and completed/past sessions.
        The scan_time is always set to the current time (now).
        Returns:
            Tuple of (count_added, list_of_added_serials).
        """
        session = self.session_service.session_repo.get_by_id(session_id)
        if not session:
            return 0, []

        now = get_current_epoch()
        scan_ts = now
        added_serials: List[str] = []

        for serial in student_serials:
            student = self.student_repo.get_student_by_serial(serial)
            if not student:
                continue

            rfid_cards = self.student_repo.get_by_serial(serial)
            rfid_clean = (
                getattr(rfid_cards[0], "rfid", None)
                or getattr(rfid_cards[0], "RFID", None)
                or f"SERIAL-{serial}"
            ) if rfid_cards else f"SERIAL-{serial}"

            att_model = AttendanceModel(
                attendance_id=str(uuid.uuid4()),
                session_id=session_id,
                student_serial_number=serial,
                scan_time=scan_ts,
                updated_at=now,
                pending_delete=False,
            )
            success, reason = self.attendance_repo.record_attendance(att_model)
            if success:
                self.event_bus.publish(
                    ScanReceivedEvent(
                        session_id=session_id,
                        student_serial=serial,
                        rfid=rfid_clean,
                        student_name=student.student_name,
                        faculty=student.faculty,
                        scan_time=scan_ts,
                        is_duplicate=False,
                        is_late_rejected=False,
                        source="MANUAL",
                        attendance_id=att_model.attendance_id,
                    )
                )
                added_serials.append(serial)

        logger.debug(
            "[AttendanceService] Manual check-in: %d/%d students added to session='%s'",
            len(added_serials),
            len(student_serials),
            session_id,
        )
        return len(added_serials), added_serials

    def delete_attendance(self, attendance_id: str) -> bool:
        """Marks a single attendance record as pending delete and publishes AttendanceDeletedEvent."""
        att = self.attendance_repo.get_by_id(attendance_id, include_deleted=True)
        if not att or att.pending_delete:
            return False
        now = get_current_epoch()
        success = self.attendance_repo.mark_pending_delete(attendance_id, updated_at=now)
        if success:
            logger.debug(
                "[AttendanceService] Attendance deleted: id='%s', session='%s', student='%s'",
                attendance_id,
                att.session_id,
                att.student_serial_number,
            )
            self.event_bus.publish(
                AttendanceDeletedEvent(
                    attendance_id=attendance_id,
                    session_id=att.session_id,
                    student_serial=att.student_serial_number,
                )
            )
        return success

    def delete_student_attendances(self, serial: str) -> int:
        """Marks all attendances for a student as pending delete."""
        now = get_current_epoch()
        raw_atts = self.attendance_repo.get_student_all_attendances(serial)
        count = self.attendance_repo.mark_pending_delete_by_student(serial, updated_at=now)
        logger.debug("[AttendanceService] Deleted %d attendances for student_serial='%s'", count, serial)
        for att in raw_atts:
            self.event_bus.publish(
                AttendanceDeletedEvent(
                    attendance_id=att["attendance_id"],
                    session_id=att["session_id"],
                    student_serial=att["student_serial_number"],
                )
            )
        return count

    def erase_attendances(self, complete_wipe: bool = False) -> int:
        """Erases the Attendances table either via complete wipe or pending delete."""
        if complete_wipe:
            count = self.attendance_repo.truncate_attendances()
            self.attendance_repo.mark_database_reset()
            logger.debug("[AttendanceService] Erased attendances via complete wipe: %d records cleared", count)
            if self.event_bus:
                self.event_bus.publish(DatabaseResetEvent(scope="attendances", complete_wipe=True))
            return count
        now = get_current_epoch()
        count = self.attendance_repo.mark_all_pending_delete(updated_at=now)
        logger.debug("[AttendanceService] Erased attendances via mark_pending_delete: %d records marked", count)
        return count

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
        """Master multi-field cross-entity reactive search."""
        return self.attendance_repo.search_attendances(
            student_query=student_query,
            serial_query=serial_query,
            name_query=name_query,
            faculty_query=faculty_query,
            faculty=faculty,
            rfid_query=rfid_query,
            subject_query=subject_query,
            room_query=room_query,
            class_type=class_type,
            from_timestamp=from_timestamp,
            to_timestamp=to_timestamp,
            include_deleted=include_deleted,
            limit=limit,
        )

    def get_student_class_history(
        self, class_id: str, student_serial: str
    ) -> Dict[str, Any]:
        """Returns single student's attendance history for a specific class."""
        return self.attendance_repo.get_student_class_history(
            class_id=class_id, student_serial=student_serial
        )

    def get_student_attendance_metrics(
        self, subject_name: Optional[str] = None
    ) -> Dict[str, Dict[str, Dict[str, int]]]:
        """Calculates attendance counts per subject and class type (optionally filtered by subject)."""
        return self.attendance_repo.get_all_student_attendance_metrics(subject_name=subject_name)

    def get_student_all_attendances(self, student_serial: str) -> List[Dict[str, Any]]:
        """Returns student's global university attendance history."""
        return self.attendance_repo.get_student_all_attendances(student_serial=student_serial)

    def get_class_attendance_summary(self, class_id: str) -> List[Dict[str, Any]]:
        """Aggregates class cohort attendance percentages."""
        return self.attendance_repo.get_class_attendance_summary(class_id)

    def get_session_roster(self, session_id: str) -> List[Dict[str, Any]]:
        """Returns list of students present in a specific session."""
        return self.attendance_repo.get_session_roster_with_student_info(session_id)
