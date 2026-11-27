"""Service managing student registrations, multi-RFID consistency, and profiles."""

import time
from typing import Any, Dict, List, Optional

from backend.core.events import (
    DatabaseResetEvent,
    EventBus,
    RfidDeletedEvent,
    StudentDeletedEvent,
    StudentRegisteredEvent,
    StudentUpdatedEvent,
)
from backend.core.time_utils import get_current_epoch
from backend.database.models import RFIDModel, StudentModel
from backend.database.repositories import StudentRepository


class StudentService:
    """
    Business logic for students:
    - Multi-card registration per student.
    - Consistency enforcement across multiple cards.
    - Case-insensitive reactive search.
    - Compact roster generation for ESP32 provisioning.
    """

    def __init__(self, student_repo: StudentRepository, event_bus: EventBus):
        self.student_repo = student_repo
        self.event_bus = event_bus

    def register_student(
        self,
        rfid: str,
        student_serial_number: str,
        student_name: str,
        faculty: str,
    ) -> Dict[str, Any]:
        """
        Registers a new student card:
        - Rejects if RFID is already bound to another student.
        - Synchronizes name and faculty if adding an additional card for an existing student.
        """
        rfid_clean = rfid.strip()
        serial_clean = student_serial_number.strip()
        name_clean = student_name.strip()
        faculty_clean = faculty.strip()

        if not rfid_clean or not serial_clean or not name_clean:
            return {"status": "ERROR", "message": "RFID, serial number, and student name are required."}

        # Check if RFID already exists and is active in the database
        existing_card = self.student_repo.get_by_rfid(rfid_clean, include_deleted=False)
        if existing_card:
            if existing_card.student_serial_number == serial_clean:
                return {
                    "status": "ERROR",
                    "message": "This RFID card is already assigned to this student.",
                    "student": existing_card.to_dict(),
                }
            return {
                "status": "ERROR",
                "message": (
                    f"RFID is already assigned to another student: "
                    f"{existing_card.student_name} ({existing_card.student_serial_number})."
                ),
            }

        now = get_current_epoch()

        # Check if student already has a record in Students table (including soft-deleted)
        existing_student = self.student_repo.get_student_by_serial(serial_clean, include_deleted=True)
        if existing_student:
            if existing_student.pending_delete:
                # Reactivate soft-deleted student profile
                self.student_repo.restore_student(
                    serial=serial_clean,
                    name=name_clean,
                    faculty=faculty_clean,
                    updated_at=now,
                )
            else:
                name_clean = existing_student.student_name
                faculty_clean = existing_student.faculty
        else:
            student_model = StudentModel(
                student_serial_number=serial_clean,
                student_name=name_clean,
                faculty=faculty_clean,
                updated_at=now,
                pending_delete=False,
            )
            self.student_repo.create_student(student_model)

        # Check if RFID card record exists in RFIDs table (including soft-deleted)
        existing_rfid_rec = self.student_repo.get_rfid_record(rfid_clean, include_deleted=True)
        if existing_rfid_rec:
            # Reactivate soft-deleted RFID card and bind to this student
            self.student_repo.restore_rfid(
                rfid=rfid_clean,
                serial=serial_clean,
                updated_at=now,
            )
        else:
            # Register fresh RFID card record in RFIDs table
            rfid_model = RFIDModel(
                rfid=rfid_clean,
                student_serial_number=serial_clean,
                updated_at=now,
                pending_delete=False,
            )
            self.student_repo.create_rfid(rfid_model)

        student_res = self.student_repo.get_student_by_serial(serial_clean)

        self.event_bus.publish(
            StudentRegisteredEvent(
                rfid=rfid_clean,
                student_serial=serial_clean,
                student_name=name_clean,
                faculty=faculty_clean,
            )
        )

        return {
            "status": "SUCCESS",
            "message": "Student card registered successfully.",
            "student": student_res.to_dict() if student_res else {},
            "rfid": rfid_clean,
        }

    def update_student_profile(
        self, serial: str, name: str, faculty: str
    ) -> Dict[str, Any]:
        """
        Updates name and faculty for the student profile in Students table.
        """
        now = get_current_epoch()
        serial_clean = serial.strip()
        name_clean = name.strip()
        faculty_clean = faculty.strip()
        count = self.student_repo.update_student_profile(
            serial=serial_clean,
            name=name_clean,
            faculty=faculty_clean,
            updated_at=now,
        )
        if count > 0 and self.event_bus:
            rfids = self.student_repo.get_rfids_for_student(serial_clean)
            self.event_bus.publish(
                StudentUpdatedEvent(
                    student_serial=serial_clean,
                    student_name=name_clean,
                    faculty=faculty_clean,
                    rfids=rfids,
                )
            )
        return {
            "status": "SUCCESS",
            "message": f"Updated profile for student {serial_clean}.",
            "cards_updated": count,
        }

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
        """Reactive search matching student name, serial, faculty, or RFID."""
        return self.student_repo.search_students(
            query=query,
            serial_query=serial_query,
            name_query=name_query,
            faculty_query=faculty_query,
            faculty=faculty,
            rfid_query=rfid_query,
            include_deleted=include_deleted,
        )

    def get_compact_roster(self) -> List[Dict[str, str]]:
        """Returns compact list of active cards for ESP32 RAM provisioning."""
        return self.student_repo.get_compact_roster()

    def get_student_cards(self, serial: str) -> List[Dict[str, Any]]:
        """Returns all cards registered to a student serial."""
        cards = self.student_repo.get_by_serial(serial)
        return [c.to_dict() for c in cards]

    def delete_card(self, rfid: str) -> bool:
        """Marks an RFID card as pending delete (tombstone)."""
        card = self.student_repo.get_rfid_record(rfid, include_deleted=True)
        if not card or card.pending_delete:
            return False
        now = get_current_epoch()
        success = self.student_repo.mark_pending_delete(rfid, updated_at=now)
        if success and self.event_bus:
            self.event_bus.publish(
                RfidDeletedEvent(rfid=rfid, student_serial=card.student_serial_number)
            )
        return success

    def delete_student(self, serial: str) -> bool:
        """Marks a student and all their associated RFID cards as pending delete."""
        st = self.student_repo.get_student_by_serial(serial, include_deleted=True)
        if not st or st.pending_delete:
            return False
        now = get_current_epoch()
        success = self.student_repo.mark_student_pending_delete_by_serial(serial, updated_at=now) > 0
        if success and self.event_bus:
            self.event_bus.publish(StudentDeletedEvent(student_serial=serial))
        return success

    def get_inactive_students(self) -> List[StudentModel]:
        """Returns all active students with zero recorded attendances."""
        return self.student_repo.get_inactive_students()

    def prune_inactive_students(self) -> List[str]:
        """Soft-deletes all inactive students (0 attendances) and their RFID cards."""
        now = get_current_epoch()
        pruned = self.student_repo.prune_inactive_students(updated_at=now)
        if pruned and self.event_bus:
            for serial in pruned:
                self.event_bus.publish(StudentDeletedEvent(student_serial=serial))
        return pruned

    def erase_students(self, complete_wipe: bool = False) -> int:
        """Erases the Students table either via complete wipe or pending delete."""
        if complete_wipe:
            count = self.student_repo.truncate_students()
            self.student_repo.mark_database_reset()
            if self.event_bus:
                self.event_bus.publish(DatabaseResetEvent(scope="students", complete_wipe=True))
            return count
        now = get_current_epoch()
        active_students = self.student_repo.get_all(include_deleted=False)
        active_serials = {s.student_serial_number for s in active_students}
        active_rfids = [
            r
            for r in self.student_repo.get_all_rfids(include_deleted=False)
            if r.student_serial_number in active_serials
        ]
        count = self.student_repo.mark_all_students_pending_delete(updated_at=now)
        if active_rfids:
            self.student_repo.mark_rfids_pending_delete_for_deleted_students(updated_at=now)
        if (count > 0 or active_rfids) and self.event_bus:
            for rfid_item in active_rfids:
                self.event_bus.publish(
                    RfidDeletedEvent(
                        rfid=rfid_item.rfid,
                        student_serial=rfid_item.student_serial_number,
                    )
                )
            for student in active_students:
                self.event_bus.publish(
                    StudentDeletedEvent(student_serial=student.student_serial_number)
                )
        return count

    def erase_rfids(self, complete_wipe: bool = False) -> int:
        """Erases the RFIDs table either via complete wipe or pending delete."""
        if complete_wipe:
            count = self.student_repo.truncate_rfids()
            self.student_repo.mark_database_reset()
            if self.event_bus:
                self.event_bus.publish(DatabaseResetEvent(scope="rfids", complete_wipe=True))
            return count
        now = get_current_epoch()
        active_rfids = self.student_repo.get_all_rfids(include_deleted=False)
        count = self.student_repo.mark_all_rfids_pending_delete(updated_at=now)
        if count > 0 and self.event_bus:
            for rfid_item in active_rfids:
                self.event_bus.publish(
                    RfidDeletedEvent(
                        rfid=rfid_item.rfid,
                        student_serial=rfid_item.student_serial_number,
                    )
                )
        return count
