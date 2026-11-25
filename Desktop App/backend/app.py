"""Master application container and orchestrator."""

import logging
import signal
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from backend.core.config import DEFAULT_DB_PATH, ENABLE_SERIAL
from backend.core.events import (
    AttendanceDeletedEvent,
    ClassCreatedEvent,
    ClassDeletedEvent,
    ClassUpdatedEvent,
    EventBus,
    RfidDeletedEvent,
    ScanReceivedEvent,
    SessionEndedEvent,
    SessionSelectedEvent,
    StudentDeletedEvent,
    StudentRegisteredEvent,
    StudentUpdatedEvent,
    SubjectDeletedEvent,
    SubjectUpdatedEvent,
)
from backend.database.connection import DatabaseConnection
from backend.database.repositories import (
    AttendanceRepository,
    ClassRepository,
    SessionRepository,
    StudentRepository,
    SubjectRepository,
    SyncedDeviceRepository,
)
from backend.database.schema import init_database
from backend.services import (
    AttendanceService,
    SessionService,
    StudentService,
    SyncService,
    TimetableService,
)
from backend.transports import ActionDispatcher, BLEManager, SerialManager

logger = logging.getLogger(__name__)


class AttendanceApp:
    """
    Top-level application container wiring the database, repositories,
    services, event bus, action dispatcher, and serial hardware managers.
    """

    def __init__(
        self,
        db_path: Optional[str] = None,
        enable_serial: Optional[bool] = None,
        enable_ble: bool = True,
        baudrate: int = 115200,
        scan_interval: float = 2.0,
    ):
        self.db_path = db_path or DEFAULT_DB_PATH
        self.enable_serial = ENABLE_SERIAL if enable_serial is None else enable_serial
        self.enable_ble = enable_ble
        self.baudrate = baudrate
        self.scan_interval = scan_interval
        self.is_running = False
        self._provisioned_session_ports: Dict[str, List[str]] = {}

        # 1. Database & Repositories Layer
        self.db_conn = DatabaseConnection(self.db_path)
        self.subject_repo = SubjectRepository(self.db_conn)
        self.class_repo = ClassRepository(self.db_conn)
        self.student_repo = StudentRepository(self.db_conn)
        self.session_repo = SessionRepository(self.db_conn)
        self.attendance_repo = AttendanceRepository(self.db_conn)
        self.device_repo = SyncedDeviceRepository(self.db_conn)

        # 2. Event Bus
        self.event_bus = EventBus()

        # 3. Service Layer
        self.session_service = SessionService(
            self.session_repo, self.class_repo, self.student_repo, self.event_bus
        )
        self.attendance_service = AttendanceService(
            self.attendance_repo, self.session_service, self.student_repo, self.event_bus
        )
        self.student_service = StudentService(self.student_repo, self.event_bus)
        self.timetable_service = TimetableService(
            self.class_repo, self.subject_repo, self.event_bus
        )
        self.sync_service = SyncService(
            session_service=self.session_service,
            attendance_service=self.attendance_service,
            student_repo=self.student_repo,
            class_repo=self.class_repo,
            session_repo=self.session_repo,
            attendance_repo=self.attendance_repo,
            event_bus=self.event_bus,
            subject_repo=self.subject_repo,
            device_repo=self.device_repo,
        )

        # 4. Transport & Dispatcher Layer
        self.dispatcher = ActionDispatcher(
            session_service=self.session_service,
            attendance_service=self.attendance_service,
            student_service=self.student_service,
            timetable_service=self.timetable_service,
            sync_service=self.sync_service,
        )

        if self.enable_serial:
            self.serial_manager: Optional[SerialManager] = SerialManager(
                dispatcher=self.dispatcher,
                event_bus=self.event_bus,
                baudrate=self.baudrate,
                scan_interval=self.scan_interval,
            )
        else:
            self.serial_manager = None

        if self.enable_ble:
            self.ble_manager: Optional[BLEManager] = BLEManager(
                dispatcher=self.dispatcher,
                event_bus=self.event_bus,
            )
        else:
            self.ble_manager = None

        # 5. Wire Event Bus Listeners
        self.event_bus.subscribe(SessionSelectedEvent, self._on_session_selected)
        self.event_bus.subscribe(SessionEndedEvent, self._on_session_ended)
        self.event_bus.subscribe(ScanReceivedEvent, self._on_scan_received)
        self.event_bus.subscribe(StudentRegisteredEvent, self._on_student_registered)
        self.event_bus.subscribe(StudentUpdatedEvent, self._on_student_updated)
        self.event_bus.subscribe(StudentDeletedEvent, self._on_student_deleted)
        self.event_bus.subscribe(RfidDeletedEvent, self._on_rfid_deleted)
        self.event_bus.subscribe(AttendanceDeletedEvent, self._on_attendance_deleted)
        self.event_bus.subscribe(ClassCreatedEvent, self._on_class_created)
        self.event_bus.subscribe(ClassUpdatedEvent, self._on_class_updated)
        self.event_bus.subscribe(ClassDeletedEvent, self._on_class_deleted)
        self.event_bus.subscribe(SubjectUpdatedEvent, self._on_subject_updated)
        self.event_bus.subscribe(SubjectDeletedEvent, self._on_subject_deleted)

    def start(self) -> None:
        """Boots the SQLite database schema and starts background workers."""
        logger.info(f"Starting AttendanceApp using database: {self.db_path}")
        with self.db_conn.get_connection() as conn:
            init_database(conn)

        # Synchronize consistency for soft-deleted students and attendances
        self.student_repo.sync_pending_deletes_consistency()
        self.attendance_repo._execute("""
            UPDATE Attendances
            SET pending_delete = 1
            WHERE student_serial_number IN (
                SELECT student_serial_number FROM Students WHERE pending_delete = 1
            ) AND pending_delete = 0
        """)

        if self.serial_manager:
            self.serial_manager.start()

        if self.ble_manager:
            self.ble_manager.start()

        self.is_running = True
        logger.info("AttendanceApp started successfully.")

    def stop(self) -> None:
        """Cleanly stops serial and BLE managers and flushes connections."""
        if not self.is_running:
            return
        logger.info("Stopping AttendanceApp...")
        self.is_running = False

        if self.serial_manager:
            self.serial_manager.stop()

        if self.ble_manager:
            self.ble_manager.stop()

        logger.info("AttendanceApp stopped cleanly.")

    def enter_read_only_mode(self, archive_db_path: str) -> None:
        """Switches the database connection to an archive database in read-only mode."""
        self._active_db_backup_path = self.db_conn.db_path
        self.db_conn.db_path = archive_db_path
        self.db_conn.read_only = True
        logger.info(f"Entered Read-Only Archive Visualizer mode: {archive_db_path}")

    def exit_read_only_mode(self) -> None:
        """Restores the database connection to the active live database."""
        if hasattr(self, "_active_db_backup_path") and self._active_db_backup_path:
            self.db_conn.db_path = self._active_db_backup_path
        else:
            self.db_conn.db_path = self.db_path or DEFAULT_DB_PATH
        self.db_conn.read_only = False
        logger.info("Exited Read-Only Archive Visualizer mode. Restored active database.")

    def switch_database(self, new_db_path: str) -> None:
        """Switches the master database path to a newly imported database."""
        self.db_path = new_db_path
        self.db_conn.db_path = new_db_path
        self.db_conn.read_only = False
        with self.db_conn.get_connection() as conn:
            init_database(conn)
        self.student_repo.sync_pending_deletes_consistency()
        logger.info(f"Switched active database to: {new_db_path}")

    @property
    def is_read_only(self) -> bool:
        """Returns True if database connection is currently in read-only visualizer mode."""
        return getattr(self.db_conn, "read_only", False)

    def get_connected_esps(self) -> List[Dict[str, Any]]:
        """Returns metadata for all currently authenticated ESP32 devices across Serial and BLE."""
        esps = []
        if self.serial_manager:
            esps.extend(self.serial_manager.get_connected_esps())
        if self.ble_manager:
            esps.extend(self.ble_manager.get_connected_esps())
        return esps

    def get_connected_phones(self) -> List[Dict[str, Any]]:
        """Returns metadata for all currently authenticated Phone devices across Serial and BLE."""
        phones = []
        if self.serial_manager:
            phones.extend(self.serial_manager.get_connected_phones())
        if self.ble_manager:
            phones.extend(self.ble_manager.get_connected_phones())
        return phones

    def disconnect_device(self, port: str) -> bool:
        """Explicitly disconnects a connected device (Serial or BLE) by port or device_id."""
        disconnected = False
        if self.ble_manager:
            if self.ble_manager.disconnect_device(port):
                disconnected = True
        if self.serial_manager:
            if self.serial_manager.disconnect_port(port):
                disconnected = True
        return disconnected

    def connect_device(self, address_or_port: str) -> bool:
        """Connects to any discovered BLE device."""
        if self.ble_manager:
            return self.ble_manager.connect_device(address_or_port)
        return False

    def connect_to_esp(self, address_or_port: str) -> bool:
        """Connects to a specific discovered BLE device (backward-compatible alias)."""
        return self.connect_device(address_or_port)

    def connect_to_phone(self, address_or_port: str) -> bool:
        """Connects to a specific discovered BLE device (backward-compatible alias)."""
        return self.connect_device(address_or_port)

    def get_discovered_devices(self) -> List[Dict[str, Any]]:
        """Returns metadata for all nearby discovered devices ready to connect."""
        if self.ble_manager:
            return self.ble_manager.get_discovered_devices()
        return []

    def get_discovered_esps(self) -> List[Dict[str, Any]]:
        """Returns metadata for all nearby discovered devices (backward-compatible alias)."""
        if self.ble_manager:
            return self.ble_manager.get_discovered_esps()
        return []

    def get_discovered_phones(self) -> List[Dict[str, Any]]:
        """Returns metadata for all nearby discovered devices (backward-compatible alias)."""
        if self.ble_manager:
            return self.ble_manager.get_discovered_phones()
        return []

    def unbind_session_from_device(self, port: str) -> bool:
        """
        Sends END_SESSION to a specific ESP port/context and resets its tracked session to None (Idle).
        """
        if not self.serial_manager and not self.ble_manager:
            return False

        # Find target session currently assigned to this worker
        target_sid = None
        if self.serial_manager:
            workers = getattr(self.serial_manager, "workers", {})
            reg_lock = getattr(self.serial_manager, "_registry_lock", None)
            if reg_lock is not None and isinstance(workers, dict):
                with reg_lock:
                    for p, worker in workers.items():
                        if p == port or getattr(worker, "device_id", None) == port:
                            target_sid = getattr(worker, "assigned_session_id", None)
                            break

        if not target_sid and self.ble_manager:
            reg_lock = getattr(self.ble_manager, "_registry_lock", None)
            devices = getattr(self.ble_manager, "devices", {})
            if reg_lock is not None and isinstance(devices, dict):
                with reg_lock:
                    for ctx in devices.values():
                        if port in (getattr(ctx, "port_label", None), getattr(ctx, "device_id", None), getattr(ctx, "address", None)):
                            target_sid = getattr(ctx, "assigned_session_id", None)
                            break

        payload = {
            "action": "END_SESSION",
            "session_id": target_sid or "",
        }

        sent = False
        if self.serial_manager:
            if self.serial_manager.send_to_port(port, payload):
                sent = True
            self.serial_manager.assign_session_to_port(port, None, None, None)

        if self.ble_manager:
            if self.ble_manager.send_to_port(port, payload):
                sent = True
            self.ble_manager.assign_session_to_port(port, None, None, None)

        logger.info(f"[Orchestrator] Unbound session '{target_sid}' from device {port} (sent: {sent})")
        return True

    def unbind_session_from_all_devices(self, session_id: str) -> List[str]:
        """Unbinds all connected ESP devices currently assigned to the given session_id."""
        unbound_ports = []
        for esp in self.get_connected_esps():
            if esp.get("assigned_session_id") == session_id:
                port = esp.get("port")
                if port and self.unbind_session_from_device(port):
                    unbound_ports.append(port)
        return unbound_ports

    def set_current_room(self, room: str) -> None:
        """Sets the active room identifier for laptop announcements."""
        if self.ble_manager:
            self.ble_manager.set_current_room(room)

    def provision_session_to_devices(self, session_id: str, target_ports: List[str]) -> bool:
        """
        Pushes START_SESSION to specific target ESP ports and updates their tracked session.
        Records session_id in _provisioned_session_ports to prevent duplicate broadcasts.
        """
        if not self.serial_manager and not self.ble_manager:
            return False

        session = self.session_repo.get_by_id(session_id)
        if not session or not session.is_active:
            return False

        display_title = self.session_service.get_session_display_name(session_id)
        roster = self.student_repo.get_compact_roster()

        payload = {
            "action": "START_SESSION",
            "session_id": session_id,
            "display_title": display_title,
            "scheduled_end": session.scheduled_end,
            "roster": roster,
        }

        self._provisioned_session_ports[session_id] = list(target_ports)
        any_sent = False
        for port in target_ports:
            sent = False
            if self.serial_manager:
                if self.serial_manager.send_to_port(port, payload):
                    sent = True
                self.serial_manager.assign_session_to_port(
                    port=port,
                    session_id=session_id,
                    title=display_title,
                    scheduled_end=session.scheduled_end,
                )
            if self.ble_manager:
                if self.ble_manager.send_to_port(port, payload):
                    sent = True
                self.ble_manager.assign_session_to_port(
                    port=port,
                    session_id=session_id,
                    title=display_title,
                    scheduled_end=session.scheduled_end,
                )
            if sent:
                any_sent = True
            logger.info(f"[Orchestrator] Provisioned session {session_id} to port {port} (sent: {sent})")

        return any_sent

    # -------------------------------------------------------------------------
    # Internal Event Bus Listeners (Outbound Device Notifications)
    # -------------------------------------------------------------------------

    def _on_session_selected(self, event: SessionSelectedEvent) -> None:
        """
        When a session is started or selected, checks if it was provisioned to specific targets.
        Sessions are never automatically broadcasted to idle ESPs; they must be explicitly bound.
        """
        if not self.serial_manager and not self.ble_manager:
            return

        # If already provisioned to specific target ports, consume and return
        if event.session_id in self._provisioned_session_ports:
            self._provisioned_session_ports.pop(event.session_id)
            return

    def _on_session_ended(self, event: SessionEndedEvent) -> None:
        """Pushes an END_SESSION command to ESP32 workers running this session."""
        if not self.serial_manager and not self.ble_manager:
            return

        payload = {
            "action": "END_SESSION",
            "session_id": event.session_id,
        }
        sent_count = 0
        if self.serial_manager:
            if hasattr(self.serial_manager, "send_to_session_workers"):
                sent_count = self.serial_manager.send_to_session_workers(event.session_id, payload, device_type="ESP32")
            if not (isinstance(sent_count, int) and sent_count > 0):
                self.serial_manager.send_to_device("ESP32", payload)

            reg_lock = getattr(self.serial_manager, "_registry_lock", None)
            workers = getattr(self.serial_manager, "workers", {})
            if reg_lock is not None and isinstance(workers, dict):
                with reg_lock:
                    for worker in workers.values():
                        if getattr(worker, "is_authenticated", False) and getattr(worker, "assigned_session_id", None) == event.session_id:
                            worker.assigned_session_id = None
                            worker.assigned_session_title = None
                            worker.assigned_session_end = None

        if self.ble_manager:
            self.ble_manager.send_to_session_workers(event.session_id, payload, device_type="ESP32")
            reg_lock = getattr(self.ble_manager, "_registry_lock", None)
            devices = getattr(self.ble_manager, "devices", {})
            if reg_lock is not None and isinstance(devices, dict):
                with reg_lock:
                    for ctx in devices.values():
                        if getattr(ctx, "is_authenticated", False) and getattr(ctx, "assigned_session_id", None) == event.session_id:
                            ctx.assigned_session_id = None
                            ctx.assigned_session_title = None
                            ctx.assigned_session_end = None

        logger.info(f"[Orchestrator] Pushed END_SESSION to ESP32 for session {event.session_id}")

    def _on_scan_received(self, event: ScanReceivedEvent) -> None:
        """
        Attendance scan recorded. ESP32 does not hold live attendances, so no push is needed.
        """
        pass

    def _on_student_registered(self, event: StudentRegisteredEvent) -> None:
        """
        Pushes new student registration to Phone (full details) and to ESP32 (strictly serial and rfids).
        """
        if not self.serial_manager and not self.ble_manager:
            return

        rfids = self.student_repo.get_rfids_for_student(event.student_serial)
        payload_phone = {
            "action": "STUDENT_UPDATED",
            "rfid": event.rfid,
            "rfids": rfids,
            "student_serial": event.student_serial,
            "student_name": event.student_name,
            "faculty": event.faculty,
        }
        if self.serial_manager:
            self.serial_manager.send_to_device("PHONE", payload_phone)
        if self.ble_manager:
            self.ble_manager.send_to_device("PHONE", payload_phone)

        # For ESP32: strictly student_serial and its rfids (no PII)
        payload_esp = {
            "action": "STUDENT_UPDATED",
            "student_serial": event.student_serial,
            "rfids": rfids,
        }
        if self.serial_manager:
            self.serial_manager.send_to_device("ESP32", payload_esp)
        if self.ble_manager:
            self.ble_manager.send_to_device("ESP32", payload_esp)

    def _on_student_updated(self, event: StudentUpdatedEvent) -> None:
        """
        Pushes student profile/card updates to connected Phones (with AUTO_SYNC enabled)
        and to connected ESP32 scanners (strictly serial and rfids).
        """
        if not self.serial_manager and not self.ble_manager:
            return

        payload_phone: Dict[str, Any] = {
            "action": "STUDENT_UPDATED",
            "student_serial": event.student_serial,
            "student_name": event.student_name,
            "faculty": event.faculty,
            "rfids": event.rfids,
        }
        if event.rfids:
            payload_phone["rfid"] = event.rfids[0]

        if self.serial_manager:
            self.serial_manager.send_to_device("PHONE", payload_phone)
        if self.ble_manager:
            self.ble_manager.send_to_device("PHONE", payload_phone)

        payload_esp = {
            "action": "STUDENT_UPDATED",
            "student_serial": event.student_serial,
            "rfids": event.rfids,
        }
        if self.serial_manager:
            self.serial_manager.send_to_device("ESP32", payload_esp)
        if self.ble_manager:
            self.ble_manager.send_to_device("ESP32", payload_esp)

    def _on_student_deleted(self, event: StudentDeletedEvent) -> None:
        """
        Pushes student deletion to Phone (to update mirror) and to ESP32 (to prune RAM roster).
        """
        if not self.serial_manager and not self.ble_manager:
            return

        payload = {
            "action": "STUDENT_DELETED",
            "student_serial": event.student_serial,
        }
        if self.serial_manager:
            self.serial_manager.send_to_device("PHONE", payload)
            self.serial_manager.send_to_device("ESP32", payload)
        if self.ble_manager:
            self.ble_manager.send_to_device("PHONE", payload)
            self.ble_manager.send_to_device("ESP32", payload)

        logger.info(f"[Orchestrator] Pushed STUDENT_DELETED for student {event.student_serial}")

    def _on_rfid_deleted(self, event: RfidDeletedEvent) -> None:
        """
        Pushes individual RFID card deletion to Phone, and updated student cards to ESP32.
        """
        if not self.serial_manager and not self.ble_manager:
            return

        payload_phone = {
            "action": "RFID_DELETED",
            "rfid": event.rfid,
            "student_serial": event.student_serial,
        }
        if self.serial_manager:
            self.serial_manager.send_to_device("PHONE", payload_phone)
        if self.ble_manager:
            self.ble_manager.send_to_device("PHONE", payload_phone)

        # For ESP32: update the remaining cards for this student
        remaining_rfids = self.student_repo.get_rfids_for_student(event.student_serial)
        payload_esp = {
            "action": "STUDENT_UPDATED",
            "student_serial": event.student_serial,
            "rfids": remaining_rfids,
        }
        if self.serial_manager:
            self.serial_manager.send_to_device("ESP32", payload_esp)
        if self.ble_manager:
            self.ble_manager.send_to_device("ESP32", payload_esp)

        logger.info(f"[Orchestrator] Pushed RFID deletion updates for card {event.rfid}")

    def _on_attendance_deleted(self, event: AttendanceDeletedEvent) -> None:
        """
        Attendance deleted. ESP32 does not hold live attendances, so no push is needed.
        """
        pass

        logger.info(
            f"[Orchestrator] Propagated ATTENDANCE_REMOVED to ESP32 for student {event.student_serial} in session {event.session_id}"
        )

    def _on_class_created(self, event: ClassCreatedEvent) -> None:
        """Pushes a CLASS_UPDATED broadcast to Phone when a class is created."""
        if not self.serial_manager and not self.ble_manager:
            return
        payload = {
            "action": "CLASS_UPDATED",
            "class_id": event.class_id,
            "subject_name": event.subject_name,
            "class_type": event.class_type,
            "class_room": event.class_room,
            "scheduled_start_hours": event.scheduled_start_hours,
            "standard_duration_hours": event.standard_duration_hours,
            "week_parity": event.week_parity,
            "color": event.color,
        }
        if self.serial_manager:
            self.serial_manager.send_to_device("PHONE", payload)
        if self.ble_manager:
            self.ble_manager.send_to_device("PHONE", payload)
        logger.info(f"[Orchestrator] Pushed CLASS_UPDATED to Phone for class '{event.subject_name}' ({event.class_id})")

    def _on_class_updated(self, event: ClassUpdatedEvent) -> None:
        """Pushes a CLASS_UPDATED broadcast to Phone when a class is updated."""
        if not self.serial_manager and not self.ble_manager:
            return
        payload = {
            "action": "CLASS_UPDATED",
            "class_id": event.class_id,
            "subject_name": event.subject_name,
            "class_type": event.class_type,
            "class_room": event.class_room,
            "scheduled_start_hours": event.scheduled_start_hours,
            "standard_duration_hours": event.standard_duration_hours,
            "week_parity": event.week_parity,
            "color": event.color,
        }
        if self.serial_manager:
            self.serial_manager.send_to_device("PHONE", payload)
        if self.ble_manager:
            self.ble_manager.send_to_device("PHONE", payload)
        logger.info(f"[Orchestrator] Pushed CLASS_UPDATED to Phone for class '{event.subject_name}' ({event.class_id})")

    def _on_class_deleted(self, event: ClassDeletedEvent) -> None:
        """Pushes a CLASS_DELETED broadcast to Phone when a class is deleted."""
        if self.session_service:
            active_s = self.session_repo.get_by_class_id(event.class_id, include_deleted=True)
            for s in active_s:
                if s.is_active or s.session_id == self.session_service.selected_session_id:
                    self.session_service.delete_session(s.session_id)

        if not self.serial_manager and not self.ble_manager:
            return
        payload = {
            "action": "CLASS_DELETED",
            "class_id": event.class_id,
        }
        if self.serial_manager:
            self.serial_manager.send_to_device("PHONE", payload)
        if self.ble_manager:
            self.ble_manager.send_to_device("PHONE", payload)
        logger.info(f"[Orchestrator] Pushed CLASS_DELETED to Phone for class {event.class_id}")

    def _on_subject_updated(self, event: SubjectUpdatedEvent) -> None:
        """Internal handler when a subject is updated. (Phone does not use Subjects table; updates propagate via CLASS_UPDATED)."""
        logger.debug(f"[Orchestrator] Subject '{event.subject_name}' updated (color: {event.color})")

    def _on_subject_deleted(self, event: SubjectDeletedEvent) -> None:
        """Internal handler when a subject is deleted. (Phone does not use Subjects table; deletions propagate via CLASS_DELETED)."""
        logger.debug(f"[Orchestrator] Subject '{event.subject_name}' deleted")

    def erase_all_tables(self, complete_wipe: bool = False) -> None:
        """Erases all application tables (Subjects, Classes, Students, RFIDs, Sessions, Attendances)."""
        if complete_wipe:
            from backend.database.schema import reset_database
            with self.db_conn.get_connection() as conn:
                reset_database(conn)
            self.session_service.selected_session_id = None
        else:
            self.attendance_service.erase_attendances(complete_wipe=False)
            self.session_service.erase_sessions(complete_wipe=False)
            self.student_service.erase_rfids(complete_wipe=False)
            self.student_service.erase_students(complete_wipe=False)
            self.timetable_service.erase_classes(complete_wipe=False)
            self.timetable_service.erase_subjects(complete_wipe=False)
            self.session_service.selected_session_id = None

    def import_database(self, file_path: str) -> None:
        """
        Safely imports an external SQLite database file into the active database
        and rotates the DB generation state so synced devices perform a full resync.
        """
        from backend.database.schema import mark_database_reset
        src_conn = sqlite3.connect(file_path)
        target_conn = self.db_conn.get_connection()
        try:
            src_conn.backup(target_conn)
            init_database(target_conn)
            mark_database_reset(target_conn)
        finally:
            src_conn.close()
            target_conn.close()

        self.session_service.selected_session_id = None
        self.student_repo.sync_pending_deletes_consistency()
        self.attendance_repo._execute("""
            UPDATE Attendances
            SET pending_delete = 1
            WHERE student_serial_number IN (
                SELECT student_serial_number FROM Students WHERE pending_delete = 1
            ) AND pending_delete = 0
        """)


def run_app_standalone():
    """Runs the backend application container from the command line."""
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] [%(threadName)s] %(message)s",
    )
    is_serial_cli = "--serial" in sys.argv
    is_no_serial_cli = "--no-serial" in sys.argv
    if is_no_serial_cli:
        enable_serial = False
    elif is_serial_cli:
        enable_serial = True
    else:
        enable_serial = ENABLE_SERIAL

    if enable_serial:
        logging.info("[Hardware] USB/Serial port scanner is ENABLED.")
    else:
        logging.info("[Hardware] USB/Serial connections are IGNORED (BLE-only mode). Pass --serial or set ENABLE_SERIAL=true to enable.")

    app = AttendanceApp(enable_serial=enable_serial)
    app.start()

    def signal_handler(sig, frame):
        print("\nShutdown signal received. Exiting...")
        app.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    print("Attendance Backend is running. Press Ctrl+C to terminate.")

    try:
        while app.is_running:
            time.sleep(1.0)
    except KeyboardInterrupt:
        app.stop()


if __name__ == "__main__":
    run_app_standalone()
