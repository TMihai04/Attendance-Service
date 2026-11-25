"""Service executing the 2-phase synchronization handshake with the mobile app."""

import logging
from typing import Any, Dict, List, Optional

from backend.core.events import (
    EventBus,
    ScansDroppedEvent,
    StudentUpdatedEvent,
    SyncCompletedEvent,
)
from backend.core.time_utils import get_current_epoch
from backend.database.models import ClassModel, ClassSessionModel, RFIDModel, StudentModel
from backend.database.repositories import (
    AttendanceRepository,
    ClassRepository,
    SessionRepository,
    StudentRepository,
    SubjectRepository,
    SyncedDeviceRepository,
)
from backend.services.attendance_service import AttendanceService
from backend.services.session_service import SessionService

logger = logging.getLogger(__name__)


class SyncService:
    """
    2-Phase Synchronization Engine for Mobile App:
    1. Phase 1 (PUSH & PULL):
       - Ingests offline sessions and attendances created independently on the Phone.
       - Enforces First-Write-Wins on RFIDs: duplicate RFID registrations are rejected.
       - Attaches new RFIDs to existing student serials if student already exists.
       - Applies Last-Write-Wins to student name/faculty edits (serial number immutable).
       - Returns server delta changes (Subjects, Classes, Students, RFIDs - NO raw sessions/attendances).
       - Sends student attendance metrics (Option A: counts per class type per subject).
    2. Phase 2 (DELETE ACK):
       - Phone purges synced closed sessions from its local SQLite database.
       - Server permanently purges confirmed tombstones.
    """

    def __init__(
        self,
        session_service: SessionService,
        attendance_service: AttendanceService,
        student_repo: StudentRepository,
        class_repo: ClassRepository,
        session_repo: SessionRepository,
        attendance_repo: AttendanceRepository,
        event_bus: EventBus,
        subject_repo: Optional[SubjectRepository] = None,
        device_repo: Optional[SyncedDeviceRepository] = None,
    ):
        self.session_service = session_service
        self.attendance_service = attendance_service
        self.student_repo = student_repo
        self.class_repo = class_repo
        self.session_repo = session_repo
        self.attendance_repo = attendance_repo
        self.event_bus = event_bus
        self.subject_repo = subject_repo
        self.device_repo = device_repo

    def process_sync_push(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Processes Step 1 of the synchronization handshake."""
        now = get_current_epoch()
        last_sync = payload.get("last_sync_timestamp", 0)
        device_id = payload.get("device_id")
        device_name = payload.get("device_name")

        # 0. Check Multi-Device Tracking, DB Generation/Reset State, & 30-day eviction for full_resync_required upfront
        active_cutoff = now - (30 * 86400)
        full_resync_required = False
        phone_db_id = payload.get("server_db_id")

        current_db_id = self.device_repo.get_db_instance_id() if self.device_repo else None
        db_reset_at = self.device_repo.get_db_reset_at() if self.device_repo else 0

        if not self.device_repo and hasattr(self.student_repo, "_query_one"):
            try:
                r_id = self.student_repo._query_one("SELECT value FROM DatabaseMetadata WHERE key = 'db_instance_id';")
                if r_id:
                    current_db_id = str(r_id["value"])
                r_rst = self.student_repo._query_one("SELECT value FROM DatabaseMetadata WHERE key = 'db_reset_at';")
                if r_rst and r_rst["value"] is not None:
                    db_reset_at = int(r_rst["value"])
            except Exception:
                pass

        dev = self.device_repo.get_device(device_id) if (self.device_repo and device_id) else None

        if dev and dev.get("last_sync_timestamp", 0) > 0 and dev["last_sync_timestamp"] < active_cutoff:
            full_resync_required = True
        elif last_sync > 0 and last_sync < active_cutoff:
            full_resync_required = True
        elif phone_db_id and current_db_id and phone_db_id != current_db_id:
            full_resync_required = True
        elif db_reset_at > 0 and last_sync > 0 and last_sync <= db_reset_at:
            if not dev or (current_db_id and dev.get("db_instance_id") != current_db_id):
                full_resync_required = True

        if self.device_repo and device_id:
            self.device_repo.upsert_device_sync(
                device_id=device_id,
                device_name=device_name,
                last_sync_timestamp=now,
                db_instance_id=current_db_id,
            )

        # When a full resync is required, query with effective timestamp 0 to dump the complete active master DB
        effective_sync_ts = 0 if full_resync_required else last_sync

        def _strip_pending_delete(d: Dict[str, Any]) -> Dict[str, Any]:
            res = dict(d)
            res.pop("pending_delete", None)
            return res

        # Snapshot server delta updates & active tombstones BEFORE applying phone's inbound modifications
        # (Prevents echoing inbound students, classes, or RFIDs back in server_updates, omits subjects,
        # completely strips pending_delete field, and strictly excludes soft-deleted items from updates)
        updated_classes = [
            _strip_pending_delete(c.to_dict())
            for c in self.class_repo.get_modified_since(effective_sync_ts)
            if not c.pending_delete
        ]
        updated_students = [
            _strip_pending_delete(s.to_dict())
            for s in self.student_repo.get_modified_since(effective_sync_ts)
            if not s.pending_delete
        ]
        updated_rfids = [
            _strip_pending_delete(r.to_dict())
            for r in self.student_repo.get_modified_rfids_since(effective_sync_ts)
            if not r.pending_delete
        ]

        if full_resync_required:
            tombstones_to_delete = {
                "classes": [],
                "students": [],
                "rfids": [],
            }
        else:
            tombstones_to_delete = {
                "classes": self.class_repo.get_pending_deletion_ids(),
                "students": self.student_repo.get_pending_deletion_serials(),
                "rfids": self.student_repo.get_pending_deletion_rfids(),
            }

        # 1. Ingest Offline Sessions Uploaded by Phone
        sessions_in = payload.get("sessions", [])
        sessions_accepted = 0
        for s in sessions_in:
            sid = s.get("session_id")
            cid = s.get("class_id")
            if not sid or not cid:
                continue

            # Verify class exists
            class_obj = self.class_repo.get_by_id(cid, include_deleted=True)
            if not class_obj:
                continue

            started_at = s.get("started_at", now)
            scheduled_end = s.get("scheduled_end", started_at + int(class_obj.standard_duration_hours * 3600))
            created_at = s.get("created_at", started_at)
            updated_at = s.get("updated_at", scheduled_end)

            existing_sess = self.session_repo.get_by_id(sid, include_deleted=True)
            if not existing_sess:
                new_sess = ClassSessionModel(
                    session_id=sid,
                    class_id=cid,
                    created_at=created_at,
                    started_at=started_at,
                    scheduled_end=scheduled_end,
                    updated_at=updated_at,
                    pending_delete=False,
                )
                self.session_repo.create(new_sess)
                sessions_accepted += 1
            else:
                if updated_at > existing_sess.updated_at:
                    self.session_repo.update(
                        ClassSessionModel(
                            session_id=sid,
                            class_id=cid,
                            created_at=existing_sess.created_at,
                            started_at=started_at,
                            scheduled_end=scheduled_end,
                            updated_at=updated_at,
                            pending_delete=False,
                        )
                    )
                    sessions_accepted += 1

        # 2. Ingest Students (Unified Upsert for Registrations & Profile Edits)
        rejected_registrations = []
        if "students" in payload:
            target_students = payload.get("students", [])
        else:
            # Backward-compatibility fallback for legacy payloads
            modified = payload.get("modified_entries", {})
            legacy_news = payload.get("new_students", []) or modified.get("new_students", [])
            legacy_edits = modified.get("students", [])
            target_students = legacy_news + legacy_edits

        for st in target_students:
            serial = (st.get("student_serial_number") or st.get("student_serial") or "").strip()
            name = (st.get("student_name") or "").strip()
            faculty = (st.get("faculty") or "").strip()
            st_updated = st.get("updated_at", now)
            st_created = st.get("created_at", st_updated)

            # Normalize RFIDs: supports both 'rfids: List[str]' and fallback 'rfid: str'
            raw_rfids = st.get("rfids")
            if isinstance(raw_rfids, list):
                card_list = [str(r).strip() for r in raw_rfids if str(r).strip()]
            else:
                single_rfid = (st.get("rfid") or st.get("RFID") or "").strip()
                card_list = [single_rfid] if single_rfid else []

            if not serial:
                continue

            existing_st = self.student_repo.get_student_by_serial(serial, include_deleted=True)

            # Tombstone Protection: deleted students stay deleted
            if existing_st and existing_st.pending_delete:
                continue

            student_modified = False

            # Upsert Student Profile
            if existing_st:
                # Existing student: update profile if newer (LWW)
                if st_updated > existing_st.updated_at:
                    self.student_repo.update_student_profile(
                        serial=serial,
                        name=name or existing_st.student_name,
                        faculty=faculty or existing_st.faculty,
                        updated_at=st_updated,
                    )
                    student_modified = True
            else:
                # Brand new student: insert record
                if name:
                    new_st_obj = StudentModel(
                        student_serial_number=serial,
                        student_name=name,
                        faculty=faculty or "General",
                        created_at=st_created,
                        updated_at=st_updated,
                        pending_delete=False,
                    )
                    self.student_repo.create_student(new_st_obj)
                    student_modified = True

            # Process and attach each card in the received list
            for rfid in card_list:
                existing_card_owner = self.student_repo.get_by_rfid(rfid, include_deleted=False)
                if existing_card_owner:
                    if existing_card_owner.student_serial_number != serial:
                        # FWW: Card belongs to another student (record RFID string in rejected_registrations)
                        if rfid not in rejected_registrations:
                            rejected_registrations.append(rfid)
                        continue
                    else:
                        # Already bound to this student
                        continue

                card_rec = self.student_repo.get_rfid_record(rfid, include_deleted=True)
                if not card_rec:
                    # Fresh new card for this student
                    self.student_repo.create_rfid(
                        RFIDModel(
                            rfid=rfid,
                            student_serial_number=serial,
                            created_at=st_created,
                            updated_at=st_updated,
                            pending_delete=False,
                        )
                    )
                    student_modified = True
                elif card_rec.pending_delete:
                    # Tombstone Wins: offline sync must not resurrect soft-deleted card
                    pass

            if student_modified and self.event_bus:
                latest_st = self.student_repo.get_student_by_serial(serial)
                if latest_st:
                    latest_rfids = self.student_repo.get_rfids_for_student(serial)
                    self.event_bus.publish(
                        StudentUpdatedEvent(
                            student_serial=serial,
                            student_name=latest_st.student_name,
                            faculty=latest_st.faculty,
                            rfids=latest_rfids,
                            source_device_id=device_id,
                        )
                    )

        # 4. Ingest Uploaded Attendances & Filter Late Scans
        attendances_in = payload.get("attendances", [])
        accepted_count = 0
        dropped_attendances = []
        dropped_items_details: List[Dict[str, Any]] = []

        for scan in attendances_in:
            att_id = scan.get("attendance_id") or scan.get("id")
            sid = scan.get("session_id")
            scan_ts = scan.get("scan_time")
            rfid = scan.get("scanned_rfid") or scan.get("rfid") or ""
            serial = scan.get("student_serial_number") or scan.get("student_serial")

            # Fallback to serial / RFID string identifier only if phone omitted attendance_id
            drop_id = str(att_id) if att_id is not None else (str(serial) if serial else str(rfid))

            session = self.session_repo.get_by_id(sid, include_deleted=True)
            if not session:
                dropped_attendances.append(drop_id)
                dropped_items_details.append({
                    "identifier": str(serial or rfid or drop_id),
                    "scan_time": scan_ts,
                    "reason": "Target session does not exist on this server",
                    "session_id": sid,
                    "attendance_id": drop_id,
                })
            elif scan_ts < session.started_at:
                # Early Scan / Invalid Timestamp Dropper
                dropped_attendances.append(drop_id)
                dropped_items_details.append({
                    "identifier": str(serial or rfid or drop_id),
                    "scan_time": scan_ts,
                    "reason": f"Invalid timestamp ({scan_ts}): earlier than session start ({session.started_at})",
                    "session_id": sid,
                    "attendance_id": drop_id,
                })
            elif scan_ts > session.scheduled_end:
                # Late Scan Dropper
                dropped_attendances.append(drop_id)
                dropped_items_details.append({
                    "identifier": str(serial or rfid or drop_id),
                    "scan_time": scan_ts,
                    "reason": f"Late scan ({scan_ts}): later than session end ({session.scheduled_end})",
                    "session_id": sid,
                    "attendance_id": drop_id,
                })
            else:
                result = self.attendance_service.record_scan(
                    session_id=sid,
                    rfid=rfid,
                    student_serial=serial,
                    scan_time=scan_ts,
                    source="PHONE",
                )
                if result.get("status") == "OK":
                    accepted_count += 1
                else:
                    dropped_attendances.append(drop_id)
                    drop_reason = result.get("reason") or result.get("message") or "Scan check-in rejected"
                    dropped_items_details.append({
                        "identifier": str(serial or rfid or drop_id),
                        "scan_time": scan_ts,
                        "reason": drop_reason,
                        "session_id": sid,
                        "attendance_id": drop_id,
                    })

        # Add any rejected card registrations to the dropped items list for UI display
        for rej_rfid in rejected_registrations:
            dropped_items_details.append({
                "identifier": f"RFID: {rej_rfid}",
                "scan_time": None,
                "reason": "Card registration rejected: card already registered to another student",
                "session_id": None,
                "attendance_id": None,
            })

        # 5. Calculate Student Attendance Metrics (Option A)
        attendance_metrics = self.attendance_repo.get_all_student_attendance_metrics()

        logger.debug(
            "[SyncService] Phase 1 PUSH completed: %d sessions accepted, %d attendances accepted, %d dropped, %d rejected regs",
            sessions_accepted,
            accepted_count,
            len(dropped_attendances),
            len(rejected_registrations),
        )

        # Publish SyncCompletedEvent so desktop UI views refresh live on SYNC_PUSH
        if self.event_bus:
            self.event_bus.publish(
                SyncCompletedEvent(
                    attendances_added=accepted_count,
                    dropped_count=len(dropped_attendances),
                    records_purged=0,
                    timestamp=now,
                )
            )
            if dropped_items_details:
                dev_label = payload.get("device_name") or payload.get("device_id") or "Phone"
                self.event_bus.publish(
                    ScansDroppedEvent(
                        source="PHONE",
                        dropped_items=dropped_items_details,
                        timestamp=now,
                        device_label=str(dev_label),
                    )
                )

        reply: Dict[str, Any] = {
            "status": "SUCCESS",
            "server_timestamp": now,
            "sessions_accepted": sessions_accepted,
            "attendances_accepted": accepted_count,
            "dropped_attendances": dropped_attendances,
            "rejected_registrations": rejected_registrations,
            "server_updates": {
                "classes": updated_classes,
                "students": updated_students,
                "rfids": updated_rfids,
            },
            "tombstones_to_delete": tombstones_to_delete,
            "attendance_metrics": attendance_metrics,
            "full_resync_required": full_resync_required,
        }
        if current_db_id:
            reply["server_db_id"] = current_db_id
        return reply

    def process_delete_ack(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Processes Step 2 of the synchronization handshake:
        Purges tombstones that have been safely acknowledged across all active devices.
        Uses 30-day active window eviction to avoid blocking on abandoned devices.
        """
        confirmed = payload.get("deleted_confirmed", {})
        device_id = payload.get("device_id")
        now = get_current_epoch()

        if self.device_repo and device_id:
            self.device_repo.upsert_device_sync(device_id=device_id, last_sync_timestamp=now)

        purged_count = 0

        # Multi-device tombstone garbage collection:
        # Determine the earliest sync timestamp among devices active within the last 30 days.
        min_sync = None
        if self.device_repo:
            min_sync = self.device_repo.get_active_min_sync_timestamp(active_window_seconds=30 * 86400)

        if min_sync is not None:
            # Purge tombstones that are older than or equal to min_sync (safe across all active devices)
            if self.subject_repo:
                purged_count += self.subject_repo.purge_tombstones_before(min_sync)
            purged_count += self.class_repo.purge_tombstones_before(min_sync)
            purged_count += self.student_repo.purge_tombstones_before(min_sync)
        else:
            # Fallback to immediate purge of confirmed items if device tracking is not active
            # Confirmed tombstones only cover reference entities: students, rfids, classes
            if isinstance(confirmed, dict):
                for serial in confirmed.get("students", []):
                    if self.student_repo.hard_delete_student(serial):
                        purged_count += 1
                for rfid in confirmed.get("rfids", []):
                    if self.student_repo.hard_delete(rfid):
                        purged_count += 1
                for cid in confirmed.get("classes", []):
                    if self.class_repo.hard_delete(cid):
                        purged_count += 1
                for sname in confirmed.get("subjects", []):
                    if self.subject_repo and self.subject_repo.hard_delete(sname):
                        purged_count += 1
            elif isinstance(confirmed, list):
                for item_id in confirmed:
                    if self.student_repo.hard_delete_student(item_id):
                        purged_count += 1
                    elif self.student_repo.hard_delete(item_id):
                        purged_count += 1
                    elif self.class_repo.hard_delete(item_id):
                        purged_count += 1
                    elif self.subject_repo and self.subject_repo.hard_delete(item_id):
                        purged_count += 1

        logger.debug("[SyncService] Phase 2 DELETE_ACK completed: %d tombstones purged (min_sync=%s)", purged_count, min_sync)
        logger.debug("[SyncService] Phase 2 DELETE_ACK completed: %d tombstones purged", purged_count)
        self.event_bus.publish(
            SyncCompletedEvent(
                attendances_added=0,
                dropped_count=0,
                records_purged=purged_count,
                timestamp=now,
            )
        )

        return {
            "status": "SUCCESS",
            "message": f"Successfully purged {purged_count} confirmed tombstone(s).",
            "purged_count": purged_count,
        }
