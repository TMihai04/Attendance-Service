"""Service executing the 2-phase synchronization handshake with the mobile app."""

import logging
from typing import Any, Dict, List, Optional, Tuple
import uuid

from backend.core.events import (
    EventBus,
    ScansDroppedEvent,
    StudentUpdatedEvent,
    SyncCompletedEvent,
)
from backend.core.time_utils import get_current_epoch
from backend.database.models import (
    AttendanceModel,
    ClassModel,
    ClassSessionModel,
    RFIDModel,
    StudentModel,
)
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

    def _get_current_db_metadata(self) -> Tuple[Optional[str], int]:
        """Returns (db_instance_id, db_reset_at) from DeviceRepository or DatabaseMetadata."""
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
        return current_db_id, db_reset_at

    def _collect_server_snapshot(
        self, since_ts: int, full_resync: bool
    ) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, List[str]]]:
        """Collects active reference entities modified since since_ts and active tombstones."""
        def _strip_pending_delete(d: Dict[str, Any]) -> Dict[str, Any]:
            res = dict(d)
            res.pop("pending_delete", None)
            return res

        server_updates = {
            "classes": [
                _strip_pending_delete(c.to_dict())
                for c in self.class_repo.get_modified_since(since_ts)
                if not c.pending_delete
            ],
            "students": [
                _strip_pending_delete(s.to_dict())
                for s in self.student_repo.get_modified_since(since_ts)
                if not s.pending_delete
            ],
            "rfids": [
                _strip_pending_delete(r.to_dict())
                for r in self.student_repo.get_modified_rfids_since(since_ts)
                if not r.pending_delete
            ],
        }
        if full_resync:
            tombstones = {"classes": [], "students": [], "rfids": []}
        else:
            tombstones = {
                "classes": self.class_repo.get_pending_deletion_ids(),
                "students": self.student_repo.get_pending_deletion_serials(),
                "rfids": self.student_repo.get_pending_deletion_rfids(),
            }
        return server_updates, tombstones

    def _build_sync_reply(
        self,
        *,
        server_timestamp: int,
        sessions_accepted: int,
        attendances_accepted: int,
        dropped_attendances: List[str],
        rejected_registrations: List[str],
        server_updates: Dict[str, List[Dict[str, Any]]],
        tombstones_to_delete: Dict[str, List[str]],
        attendance_metrics: Dict[str, Any],
        full_resync_required: bool,
        current_db_id: Optional[str],
        include_action: bool = False,
    ) -> Dict[str, Any]:
        """Constructs a standardized SYNC_REPLY payload."""
        reply: Dict[str, Any] = {
            "status": "SUCCESS",
            "server_timestamp": server_timestamp,
            "sessions_accepted": sessions_accepted,
            "attendances_accepted": attendances_accepted,
            "dropped_attendances": dropped_attendances,
            "rejected_registrations": rejected_registrations,
            "server_updates": server_updates,
            "tombstones_to_delete": tombstones_to_delete,
            "attendance_metrics": attendance_metrics,
            "full_resync_required": full_resync_required,
        }
        if include_action:
            reply["action"] = "SYNC_REPLY"
        if current_db_id:
            reply["server_db_id"] = current_db_id
        return reply

    def build_full_resync_reply(self) -> Dict[str, Any]:
        """Builds an unsolicited SYNC_REPLY forcing full_resync_required=True with the active master snapshot."""
        now = get_current_epoch()
        current_db_id, _ = self._get_current_db_metadata()
        server_updates, tombstones = self._collect_server_snapshot(since_ts=0, full_resync=True)
        attendance_metrics = self.attendance_repo.get_all_student_attendance_metrics()
        return self._build_sync_reply(
            server_timestamp=now,
            sessions_accepted=0,
            attendances_accepted=0,
            dropped_attendances=[],
            rejected_registrations=[],
            server_updates=server_updates,
            tombstones_to_delete=tombstones,
            attendance_metrics=attendance_metrics,
            full_resync_required=True,
            current_db_id=current_db_id,
            include_action=True,
        )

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

        current_db_id, db_reset_at = self._get_current_db_metadata()

        dev = self.device_repo.get_device(device_id) if (self.device_repo and device_id) else None
        # Option B: Require phone's server_db_id to match the current Desktop db_instance_id
        db_mismatch = bool(current_db_id and phone_db_id != current_db_id)

        if db_mismatch:
            full_resync_required = True
        elif dev and dev.get("last_sync_timestamp", 0) > 0 and dev["last_sync_timestamp"] < active_cutoff:
            full_resync_required = True
        elif last_sync > 0 and last_sync < active_cutoff:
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

        # Snapshot server delta updates & active tombstones BEFORE applying phone's inbound modifications
        # (Prevents echoing inbound students, classes, or RFIDs back in server_updates, omits subjects,
        # completely strips pending_delete field, and strictly excludes soft-deleted items from updates)
        server_updates, tombstones_to_delete = self._collect_server_snapshot(
            since_ts=effective_sync_ts,
            full_resync=full_resync_required,
        )

        if db_mismatch:
            # Option B: reject all inbound SYNC_PUSH items when server_db_id is missing or mismatched
            sessions_accepted = 0
            accepted_count = 0
            dropped_attendances, rejected_registrations, dropped_items_details = (
                self._collect_db_mismatch_rejections(payload, now)
            )
            logger.warning(
                "[SyncService] server_db_id mismatch (phone=%r, desktop=%r): rejected %d sessions, %d students, %d attendances; forcing full_resync_required=True",
                phone_db_id,
                current_db_id,
                len(payload.get("sessions", [])),
                len(self._extract_inbound_students(payload)),
                len(payload.get("attendances", [])),
            )
        else:
            (
                sessions_accepted,
                accepted_count,
                dropped_attendances,
                rejected_registrations,
                dropped_items_details,
            ) = self._ingest_sync_push_payload(payload, device_id=device_id, now=now)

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

        return self._build_sync_reply(
            server_timestamp=now,
            sessions_accepted=sessions_accepted,
            attendances_accepted=accepted_count,
            dropped_attendances=dropped_attendances,
            rejected_registrations=rejected_registrations,
            server_updates=server_updates,
            tombstones_to_delete=tombstones_to_delete,
            attendance_metrics=attendance_metrics,
            full_resync_required=full_resync_required,
            current_db_id=current_db_id,
        )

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
            current_db_id, _ = self._get_current_db_metadata()
            self.device_repo.upsert_device_sync(
                device_id=device_id,
                last_sync_timestamp=now,
                db_instance_id=current_db_id,
            )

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

    @staticmethod
    def _extract_inbound_students(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extracts normalized inbound student entries from unified or legacy SYNC_PUSH payloads."""
        if "students" in payload:
            return payload.get("students", []) or []
        modified = payload.get("modified_entries", {}) or {}
        legacy_news = payload.get("new_students", []) or modified.get("new_students", []) or []
        legacy_edits = modified.get("students", []) or []
        return list(legacy_news) + list(legacy_edits)

    @staticmethod
    def _extract_student_rfids(student_entry: Dict[str, Any]) -> List[str]:
        """Normalizes RFID tags from either 'rfids' list or single 'rfid'/'RFID' fallback."""
        raw_rfids = student_entry.get("rfids")
        if isinstance(raw_rfids, list):
            return [str(r).strip() for r in raw_rfids if str(r).strip()]
        single_rfid = (student_entry.get("rfid") or student_entry.get("RFID") or "").strip()
        return [single_rfid] if single_rfid else []

    @staticmethod
    def _build_attendance_drop_id(scan: Dict[str, Any]) -> str:
        """Builds a consistent string identifier for a rejected attendance scan."""
        att_id = scan.get("attendance_id") or scan.get("id")
        if att_id is not None:
            return str(att_id)
        serial = scan.get("student_serial_number") or scan.get("student_serial")
        if serial:
            return str(serial)
        return str(scan.get("scanned_rfid") or scan.get("rfid") or "")

    def _collect_db_mismatch_rejections(
        self, payload: Dict[str, Any], now: int
    ) -> Tuple[List[str], List[str], List[Dict[str, Any]]]:
        """Collects all rejected IDs and UI warning details when server_db_id mismatches."""
        reason = "Rejected: database mismatch (stale or missing server_db_id — full resync required)"
        dropped_attendances: List[str] = []
        rejected_registrations: List[str] = []
        dropped_items_details: List[Dict[str, Any]] = []

        for scan in payload.get("attendances", []) or []:
            sid = scan.get("session_id")
            scan_ts = scan.get("scan_time")
            rfid = scan.get("scanned_rfid") or scan.get("rfid") or ""
            serial = scan.get("student_serial_number") or scan.get("student_serial")
            drop_id = self._build_attendance_drop_id(scan)
            dropped_attendances.append(drop_id)
            dropped_items_details.append({
                "identifier": str(serial or rfid or drop_id or "Unknown"),
                "scan_time": scan_ts,
                "reason": reason,
                "session_id": sid,
                "attendance_id": drop_id,
            })

        for st in self._extract_inbound_students(payload):
            serial = (st.get("student_serial_number") or st.get("student_serial") or "").strip()
            name = (st.get("student_name") or "").strip()
            scan_ts = st.get("updated_at") or st.get("registered_at") or now
            card_list = self._extract_student_rfids(st)
            if card_list:
                for rfid in card_list:
                    if rfid not in rejected_registrations:
                        rejected_registrations.append(rfid)
                    dropped_items_details.append({
                        "identifier": f"{serial} / RFID: {rfid}" if serial else f"RFID: {rfid}",
                        "rfid": rfid,
                        "student_serial": serial or None,
                        "scan_time": scan_ts,
                        "reason": reason,
                        "session_id": None,
                        "attendance_id": None,
                    })
            elif serial or name:
                dropped_items_details.append({
                    "identifier": serial or name,
                    "student_serial": serial or None,
                    "scan_time": scan_ts,
                    "reason": reason,
                    "session_id": None,
                    "attendance_id": None,
                })

        for sess in payload.get("sessions", []) or []:
            sid = sess.get("session_id")
            cid = sess.get("class_id")
            if sid or cid:
                dropped_items_details.append({
                    "identifier": f"Session: {cid or sid}",
                    "scan_time": sess.get("started_at") or now,
                    "reason": reason,
                    "session_id": sid,
                    "attendance_id": None,
                })

        return dropped_attendances, rejected_registrations, dropped_items_details

    def _ingest_sync_push_payload(
        self, payload: Dict[str, Any], device_id: Optional[str], now: int
    ) -> Tuple[int, int, List[str], List[str], List[Dict[str, Any]]]:
        """Applies validated SYNC_PUSH sessions, students, and attendances to the DB."""
        sessions_accepted = 0
        for s in payload.get("sessions", []) or []:
            sid = s.get("session_id")
            cid = s.get("class_id")
            if not sid or not cid:
                continue

            _, changed = self._upsert_session_record(
                session_id=sid,
                class_id=cid,
                started_at=s.get("started_at"),
                scheduled_end=s.get("scheduled_end"),
                created_at=s.get("created_at"),
                updated_at=s.get("updated_at"),
                now=now,
            )
            if changed:
                sessions_accepted += 1

        rejected_registrations: List[str] = []
        for st in self._extract_inbound_students(payload):
            serial = (st.get("student_serial_number") or st.get("student_serial") or "").strip()
            name = (st.get("student_name") or "").strip()
            faculty = (st.get("faculty") or "").strip()
            st_updated = st.get("updated_at", now)
            st_created = st.get("created_at", st_updated)
            card_list = self._extract_student_rfids(st)

            if not serial:
                continue

            existing_st = self.student_repo.get_student_by_serial(serial, include_deleted=True)

            # Tombstone Protection: deleted students stay deleted
            if existing_st and existing_st.pending_delete:
                continue

            student_modified = False

            if existing_st:
                if st_updated > existing_st.updated_at:
                    self.student_repo.update_student_profile(
                        serial=serial,
                        name=name or existing_st.student_name,
                        faculty=faculty or existing_st.faculty,
                        updated_at=st_updated,
                    )
                    student_modified = True
            elif name:
                self.student_repo.create_student(
                    StudentModel(
                        student_serial_number=serial,
                        student_name=name,
                        faculty=faculty or "General",
                        created_at=st_created,
                        updated_at=st_updated,
                        pending_delete=False,
                    )
                )
                student_modified = True

            for rfid in card_list:
                existing_card_owner = self.student_repo.get_by_rfid(rfid, include_deleted=False)
                if existing_card_owner:
                    if existing_card_owner.student_serial_number != serial:
                        if rfid not in rejected_registrations:
                            rejected_registrations.append(rfid)
                    continue

                card_rec = self.student_repo.get_rfid_record(rfid, include_deleted=True)
                if not card_rec:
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

        accepted_count = 0
        dropped_attendances: List[str] = []
        dropped_items_details: List[Dict[str, Any]] = []

        for scan in payload.get("attendances", []) or []:
            sid = scan.get("session_id")
            scan_ts = scan.get("scan_time")
            rfid = scan.get("scanned_rfid") or scan.get("rfid") or ""
            serial = scan.get("student_serial_number") or scan.get("student_serial")
            drop_id = self._build_attendance_drop_id(scan)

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
                dropped_attendances.append(drop_id)
                dropped_items_details.append({
                    "identifier": str(serial or rfid or drop_id),
                    "scan_time": scan_ts,
                    "reason": f"Invalid timestamp ({scan_ts}): earlier than session start ({session.started_at})",
                    "session_id": sid,
                    "attendance_id": drop_id,
                })
            elif scan_ts > session.scheduled_end:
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

        for rej_rfid in rejected_registrations:
            dropped_items_details.append({
                "identifier": f"RFID: {rej_rfid}",
                "scan_time": None,
                "reason": "Card registration rejected: card already registered to another student",
                "session_id": None,
                "attendance_id": None,
            })

        return (
            sessions_accepted,
            accepted_count,
            dropped_attendances,
            rejected_registrations,
            dropped_items_details,
        )

    def _upsert_session_record(
        self,
        session_id: str,
        class_id: str,
        started_at: Optional[int] = None,
        scheduled_end: Optional[int] = None,
        created_at: Optional[int] = None,
        updated_at: Optional[int] = None,
        now: Optional[int] = None,
    ) -> Tuple[Optional[ClassModel], bool]:
        """Creates or updates a ClassSession row from Phone metadata; returns (class_obj, changed)."""
        class_obj = self.class_repo.get_by_id(class_id, include_deleted=True)
        if not class_obj:
            return None, False

        curr = now if now is not None else get_current_epoch()
        s_at = int(started_at) if started_at is not None else curr
        s_end = (
            int(scheduled_end)
            if scheduled_end is not None
            else (s_at + int(class_obj.standard_duration_hours * 3600))
        )
        c_at = int(created_at) if created_at is not None else s_at
        u_at = int(updated_at) if updated_at is not None else s_end

        existing_sess = self.session_repo.get_by_id(session_id, include_deleted=True)
        if not existing_sess:
            self.session_repo.create(
                ClassSessionModel(
                    session_id=session_id,
                    class_id=class_id,
                    created_at=c_at,
                    started_at=s_at,
                    scheduled_end=s_end,
                    updated_at=u_at,
                    pending_delete=False,
                )
            )
            return class_obj, True

        if u_at > existing_sess.updated_at:
            self.session_repo.update(
                ClassSessionModel(
                    session_id=session_id,
                    class_id=class_id,
                    created_at=existing_sess.created_at,
                    started_at=s_at,
                    scheduled_end=s_end,
                    updated_at=u_at,
                    pending_delete=False,
                )
            )
            return class_obj, True

        return class_obj, False

    def _normalize_session_push_attendances(
        self, attendances_in: List[Any], now: int
    ) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
        """Validates and normalizes attendance items for SESSION_PUSH before any DB writes."""
        normalized: List[Dict[str, Any]] = []
        for idx, scan in enumerate(attendances_in):
            if not isinstance(scan, dict):
                return None, f"Attendance item at index {idx} must be an object."

            serial = str(scan.get("student_serial_number") or scan.get("student_serial") or "").strip()
            if not serial:
                rfid = str(scan.get("scanned_rfid") or scan.get("rfid") or "").strip()
                if rfid:
                    st = self.student_repo.get_by_rfid(rfid)
                    if st:
                        serial = st.student_serial_number
            if not serial:
                return None, f"Attendance item at index {idx} is missing 'student_serial'."

            try:
                raw_ts = scan.get("scan_time")
                scan_ts = int(raw_ts) if raw_ts is not None else now
                c_at = int(scan["created_at"]) if scan.get("created_at") is not None else scan_ts
                u_at = int(scan["updated_at"]) if scan.get("updated_at") is not None else now
            except (TypeError, ValueError):
                return None, f"Invalid timestamp in attendance item at index {idx}."

            normalized.append({
                "attendance_id": str(scan.get("attendance_id") or scan.get("id") or uuid.uuid4()),
                "serial": serial,
                "scan_time": scan_ts,
                "created_at": c_at,
                "updated_at": u_at,
            })
        return normalized, None

    def process_session_push(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Ingests a session and its attendances pushed directly by the Phone,
        trusting Phone data and returning attendance metrics scoped to that subject.
        """
        now = get_current_epoch()
        session_id = str(payload.get("session_id") or "").strip()
        class_id = str(payload.get("class_id") or "").strip()
        attendances_in = payload.get("attendances")

        if not session_id:
            return {"status": "ERROR", "message": "Missing required 'session_id' in SESSION_PUSH."}
        if not class_id:
            return {"status": "ERROR", "message": "Missing required 'class_id' in SESSION_PUSH."}
        if not isinstance(attendances_in, list):
            return {"status": "ERROR", "message": "Field 'attendances' must be a list."}

        class_obj = self.class_repo.get_by_id(class_id, include_deleted=True)
        if not class_obj:
            return {"status": "ERROR", "message": f"Class '{class_id}' not found on server."}

        normalized, err_msg = self._normalize_session_push_attendances(attendances_in, now)
        if err_msg or normalized is None:
            return {"status": "ERROR", "message": err_msg or "Invalid attendances payload."}

        try:
            scan_times = [item["scan_time"] for item in normalized]
            started_at = (
                int(payload["started_at"])
                if payload.get("started_at") is not None
                else (min(scan_times) if scan_times else now)
            )
            scheduled_end = (
                int(payload["scheduled_end"])
                if payload.get("scheduled_end") is not None
                else max([now] + scan_times)
            )
            created_at = int(payload["created_at"]) if payload.get("created_at") is not None else started_at
            updated_at = int(payload["updated_at"]) if payload.get("updated_at") is not None else scheduled_end
        except (TypeError, ValueError):
            return {"status": "ERROR", "message": "Invalid session timestamp in SESSION_PUSH."}

        self._upsert_session_record(
            session_id=session_id,
            class_id=class_id,
            started_at=started_at,
            scheduled_end=scheduled_end,
            created_at=created_at,
            updated_at=updated_at,
            now=now,
        )

        accepted_count = 0
        duplicate_count = 0
        for item in normalized:
            att_model = AttendanceModel(
                attendance_id=item["attendance_id"],
                session_id=session_id,
                student_serial_number=item["serial"],
                scan_time=item["scan_time"],
                created_at=item["created_at"],
                updated_at=item["updated_at"],
                pending_delete=False,
            )
            success, reason = self.attendance_repo.record_attendance(att_model)
            if success:
                accepted_count += 1
            elif reason == "DUPLICATE":
                duplicate_count += 1
            else:
                return {
                    "status": "ERROR",
                    "message": f"Failed to record attendance for '{item['serial']}': {reason}",
                }

        if self.event_bus:
            self.event_bus.publish(
                SyncCompletedEvent(
                    attendances_added=accepted_count,
                    dropped_count=0,
                    records_purged=0,
                    timestamp=now,
                )
            )

        subject_metrics = self.attendance_repo.get_all_student_attendance_metrics(
            subject_name=class_obj.subject_name
        )

        logger.debug(
            "[SyncService] SESSION_PUSH completed for '%s' (%s): %d added, %d duplicate(s)",
            session_id,
            class_obj.subject_name,
            accepted_count,
            duplicate_count,
        )

        return {
            "status": "SUCCESS",
            "message": (
                f"Ingested session '{session_id}' ({class_obj.subject_name}): "
                f"{accepted_count} attendance(s) added, {duplicate_count} duplicate(s)."
            ),
            "attendance_metrics": subject_metrics,
        }
