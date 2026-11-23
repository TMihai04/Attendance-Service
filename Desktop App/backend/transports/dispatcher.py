import hmac
import json
import logging
from typing import Any, Callable, Dict, Optional, Union

from backend.core.config import DEVICE_AUTH_TOKEN
from backend.core.events import ScansDroppedEvent
from backend.core.time_utils import get_current_epoch
from backend.services.attendance_service import AttendanceService
from backend.services.session_service import SessionService
from backend.services.student_service import StudentService
from backend.services.sync_service import SyncService
from backend.services.timetable_service import TimetableService

logger = logging.getLogger(__name__)


class ActionDispatcher:
    """
    Decouples incoming JSON commands from transport mechanics.
    Routes commands from ESP32, Phone, and UI to respective backend services.
    """

    def __init__(
        self,
        session_service: SessionService,
        attendance_service: AttendanceService,
        student_service: StudentService,
        timetable_service: Optional[TimetableService] = None,
        sync_service: Optional[SyncService] = None,
    ):
        self.session_service = session_service
        self.attendance_service = attendance_service
        self.student_service = student_service
        self.timetable_service = timetable_service
        self.sync_service = sync_service
        self.session_resolver: Optional[Callable[[Dict[str, Any]], Any]] = None

        self._handlers: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
            "CONN_REQ": self._handle_conn_req,
            "START_SESSION": self._handle_start_session,
            "SELECT_SESSION": self._handle_select_session,
            "GET_SELECTED_SESSION": self._handle_get_selected_session,
            "GET_ACTIVE_SESSIONS": self._handle_get_active_sessions,
            "CLOSE_SESSION": self._handle_close_session,
            "END_SESSION": self._handle_close_session,
            "REOPEN_SESSION": self._handle_reopen_session,
            "SCAN": self._handle_scan,
            "BUFFER_FLUSH": self._handle_buffer_flush,
            "REGISTER_STUDENT": self._handle_register_student,
            "SYNC_PUSH": self._handle_sync_push,
            "DELETE_ACK": self._handle_delete_ack,
            "SEARCH_CLASSES": self._handle_search_classes,
            "SUGGEST_CLASSES": self._handle_suggest_classes,
            "AUTO_SYNC_ON": self._handle_auto_sync_on,
            "AUTO_SYNC_OFF": self._handle_auto_sync_off,
            "DISCONNECT": self._handle_disconnect,
        }

    def dispatch(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Dispatches a parsed dictionary payload to the matching handler.
        Guarantees that all exceptions are caught and returned as structured errors.
        Guarantees that all responses include an 'action' field.
        """
        if not isinstance(payload, dict):
            logger.debug("[Dispatcher] Invalid non-dict payload received: %s", type(payload).__name__)
            return {"action": "ERROR", "status": "ERROR", "message": "Payload must be a dictionary/JSON object."}

        action = payload.get("action")
        if not action:
            logger.debug("[Dispatcher] Payload missing 'action' field")
            return {"action": "ERROR", "status": "ERROR", "message": "Missing required 'action' field."}

        action_upper = str(action).strip().upper()
        handler = self._handlers.get(action_upper)
        if not handler:
            logger.debug("[Dispatcher] Unsupported action: '%s'", action)
            return {"action": "ERROR", "status": "ERROR", "message": f"Unsupported or unknown action: '{action}'."}

        device_info = payload.get("device_type") or payload.get("source") or "CLIENT"
        logger.debug("[Dispatcher] INBOUND '%s' from %s", action_upper, device_info)

        try:
            response = handler(payload)
            if isinstance(response, dict) and "action" not in response:
                response["action"] = action_upper
            logger.debug("[Dispatcher] OUTBOUND '%s' -> status=%s", action_upper, response.get("status"))
            return response
        except Exception as e:
            logger.exception("[Dispatcher] Internal error executing action '%s': %s", action_upper, e)
            return {
                "action": action_upper,
                "status": "ERROR",
                "message": f"Internal error executing action '{action_upper}': {str(e)}",
            }

    def dispatch_raw(self, raw_line: str) -> str:
        """
        Processes a raw wire line (string), dispatches it, and returns the response JSON string.
        Appends a trailing newline to conform with serial protocol conventions.
        """
        line_clean = raw_line.strip()
        if not line_clean:
            return json.dumps({"action": "ERROR", "status": "ERROR", "message": "Empty message."}) + "\n"

        try:
            payload = json.loads(line_clean)
        except json.JSONDecodeError as err:
            logger.debug("[Dispatcher] Malformed wire JSON: %s", err)
            return (
                json.dumps({"action": "ERROR", "status": "ERROR", "message": f"Malformed JSON: {str(err)}"})
                + "\n"
            )

        response = self.dispatch(payload)
        return json.dumps(response) + "\n"

    # -------------------------------------------------------------------------
    # Internal Action Handlers
    # -------------------------------------------------------------------------

    def _handle_conn_req(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Handles initial device authentication handshake.
        Validates token using constant-time comparison against DEVICE_AUTH_TOKEN.
        If unauthorized, returns opaque UNAUTHORIZED status with zero information leakage.
        If authenticated, echoes token back and provisions initial active session state.
        """
        token = payload.get("token")
        device_type = str(payload.get("device_type", "")).strip().upper()

        if (
            not isinstance(token, str)
            or not hmac.compare_digest(token, DEVICE_AUTH_TOKEN)
            or device_type not in ("ESP32", "PHONE")
        ):
            return {
                "action": "CONN_ACK",
                "status": "ERROR",
                "message": "UNAUTHORIZED",
            }

        response: Dict[str, Any] = {
            "action": "CONN_ACK",
            "status": "AUTHENTICATED",
            "token": token,
            "device_type": device_type,
        }

        if device_type == "ESP32":
            resolved_sid = None
            has_resolved = False
            if hasattr(self, "session_resolver") and callable(self.session_resolver):
                try:
                    res_tuple = self.session_resolver(payload)
                    if isinstance(res_tuple, tuple):
                        has_resolved, resolved_sid = res_tuple
                    else:
                        has_resolved, resolved_sid = True, res_tuple
                except Exception as res_err:
                    logger.warning(f"[Dispatcher] Error resolving ESP session: {res_err}")

            if not has_resolved:
                resolved_sid = self.session_service.selected_session_id

            if resolved_sid:
                session = self.session_service.session_repo.get_by_id(resolved_sid)
                if session and session.is_active:
                    response["active_session"] = {
                        "session_id": session.session_id,
                        "display_title": self.session_service.get_session_display_name(resolved_sid),
                        "scheduled_end": session.scheduled_end,
                        "roster": self.student_service.student_repo.get_compact_roster(),
                    }
                else:
                    response["active_session"] = None
            else:
                response["active_session"] = None

        return response

    def _handle_auto_sync_on(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Enables live event streaming to the mobile client."""
        return {
            "action": "AUTO_SYNC_ACK",
            "auto_sync": True,
            "status": "SUCCESS",
        }

    def _handle_auto_sync_off(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Disables live event streaming to the mobile client while maintaining link."""
        return {
            "action": "AUTO_SYNC_ACK",
            "auto_sync": False,
            "status": "SUCCESS",
        }

    def _handle_disconnect(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handles graceful client-initiated disconnect request."""
        return {
            "action": "DISCONNECT_ACK",
            "status": "SUCCESS",
        }

    def _handle_start_session(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        class_id = payload.get("class_id")
        if not class_id:
            return {"action": "START_SESSION", "status": "ERROR", "message": "Missing 'class_id' in START_SESSION request."}

        duration = float(payload.get("duration_hours", 2.0))
        try:
            session = self.session_service.start_session(class_id=class_id, duration_hours=duration)
            display_title = self.session_service.get_session_display_name(session.session_id)
            return {
                "action": "START_SESSION",
                "status": "SUCCESS",
                "session_id": session.session_id,
                "class_id": session.class_id,
                "started_at": session.started_at,
                "scheduled_end": session.scheduled_end,
                "display_title": display_title,
            }
        except ValueError as val_err:
            return {"action": "START_SESSION", "status": "ERROR", "message": str(val_err)}

    def _handle_select_session(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        session_id = payload.get("session_id")
        timestamp = payload.get("timestamp")
        try:
            if session_id:
                res = dict(self.session_service.select_session(session_id=session_id, timestamp=timestamp))
            else:
                res = dict(self.session_service.unselect_session(timestamp=timestamp))
            res["action"] = "SELECT_SESSION"
            return res
        except ValueError as val_err:
            return {"action": "SELECT_SESSION", "status": "ERROR", "message": str(val_err)}

    def _handle_get_selected_session(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        curr_id = self.session_service.selected_session_id
        display_title = (
            self.session_service.get_session_display_name(curr_id) if curr_id else None
        )
        return {
            "action": "GET_SELECTED_SESSION",
            "status": "SUCCESS",
            "selected_session_id": curr_id,
            "selected_at": self.session_service.selected_session_updated_at,
            "display_title": display_title,
        }

    def _handle_get_active_sessions(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        active_list = self.session_service.get_active_sessions()
        return {"action": "GET_ACTIVE_SESSIONS", "status": "SUCCESS", "active_sessions": active_list}

    def _handle_close_session(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        act = payload.get("action", "CLOSE_SESSION")
        session_id = payload.get("session_id")
        if not session_id:
            return {"action": act, "status": "ERROR", "message": f"Missing 'session_id' in {act} request."}

        success = self.session_service.end_session(session_id=session_id)
        if success:
            return {"action": act, "status": "SUCCESS", "session_id": session_id}
        return {"action": act, "status": "ERROR", "message": f"Session '{session_id}' not found or already closed."}

    def _handle_reopen_session(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return {"action": "REOPEN_SESSION", "status": "ERROR", "message": "Reopening sessions is permanently disabled."}

    def _handle_scan(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        rfid = (payload.get("rfid") or payload.get("scanned_rfid") or "").strip()
        student_serial = (payload.get("student_serial") or payload.get("student_serial_number") or "").strip()
        if not rfid and not student_serial:
            return {
                "action": "SCAN_ACK",
                "status": "ERROR",
                "message": "Missing 'student_serial' or 'rfid' in SCAN request.",
            }

        session_id = payload.get("session_id")
        # Live scans arriving at the server are instantaneous events:
        # overwrite timestamp to the authoritative current system epoch.
        scan_time = get_current_epoch()
        source = payload.get("source", "ESP32" if rfid else "PHONE")

        res = self.attendance_service.record_scan(
            session_id=session_id,
            rfid=rfid,
            student_serial=student_serial or None,
            scan_time=scan_time,
            source=source,
        )
        ack = dict(res)
        raw_status = ack.get("status")
        if raw_status in ("OK", "RECORDED", "SUCCESS"):
            ack["status"] = "SUCCESS"
            ack["action"] = "SCAN_ACK"
        else:
            ack["status"] = "ERROR"
            if not ack.get("reason"):
                ack["reason"] = raw_status
            if not ack.get("action"):
                ack["action"] = "SCAN_ACK"
        return ack

    def _handle_buffer_flush(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Processes a batched offline scan buffer flush from the ESP32.
        Payload format:
        {
            "action": "BUFFER_FLUSH",
            "session_id": "...",
            "source": "ESP32",
            "scans": [
                ["<student_serial>", <scan_time>],
                ...
            ]
        }
        """
        scans = payload.get("scans")
        if not isinstance(scans, list):
            return {
                "action": "BUFFER_FLUSH_ACK",
                "status": "ERROR",
                "reason": "MALFORMED_PAYLOAD",
                "message": "Field 'scans' must be a list of scans.",
            }

        target_session_id = payload.get("session_id") or self.session_service.selected_session_id
        if not target_session_id:
            return {
                "action": "BUFFER_FLUSH_ACK",
                "status": "ERROR",
                "reason": "NO_ACTIVE_SESSION",
                "message": "No session ID specified in BUFFER_FLUSH and no active session selected.",
            }

        source = payload.get("source", "ESP32")
        accepted_count = 0
        duplicate_count = 0
        rejected_count = 0
        has_invalid_timestamp = False
        dropped_details = []

        for item in scans:
            student_serial = None
            rfid = None
            scan_time = None

            if isinstance(item, (list, tuple)):
                if len(item) > 0 and item[0] is not None:
                    student_serial = str(item[0]).strip()
                if len(item) > 1:
                    scan_time = item[1]
            elif isinstance(item, dict):
                student_serial = (item.get("student_serial") or item.get("student_serial_number") or "").strip()
                rfid = (item.get("rfid") or item.get("scanned_rfid") or "").strip()
                scan_time = item.get("scan_time")

            if not student_serial and not rfid:
                rejected_count += 1
                dropped_details.append({
                    "identifier": "Unknown",
                    "scan_time": scan_time,
                    "reason": "Missing student serial and RFID",
                    "session_id": target_session_id,
                })
                continue

            res = self.attendance_service.record_scan(
                session_id=target_session_id,
                rfid=rfid or "",
                student_serial=student_serial or None,
                scan_time=scan_time,
                source=source,
            )

            status = res.get("status")
            if status in ("OK", "RECORDED", "SUCCESS"):
                accepted_count += 1
            elif status == "DUPLICATE":
                duplicate_count += 1
            else:
                rejected_count += 1
                reason = res.get("reason") or res.get("message") or "Unknown error"
                if reason == "Invalid timestamp" or res.get("reason") == "Invalid timestamp":
                    has_invalid_timestamp = True
                dropped_details.append({
                    "identifier": student_serial or rfid or "Unknown",
                    "scan_time": scan_time,
                    "reason": reason,
                    "session_id": target_session_id,
                })

        if dropped_details and getattr(self.attendance_service, "event_bus", None):
            device_label = payload.get("port") or payload.get("address") or "ESP32"
            self.attendance_service.event_bus.publish(
                ScansDroppedEvent(
                    source="ESP32",
                    dropped_items=dropped_details,
                    timestamp=get_current_epoch(),
                    session_id=target_session_id,
                    device_label=str(device_label),
                )
            )

        ack = {
            "action": "BUFFER_FLUSH_ACK",
            "status": "ERROR" if has_invalid_timestamp else "SUCCESS",
            "session_id": target_session_id,
            "processed_count": len(scans),
            "accepted_count": accepted_count,
            "duplicate_count": duplicate_count,
            "rejected_count": rejected_count,
        }
        if has_invalid_timestamp:
            ack["reason"] = "INVALID_TIMESTAMP"
            ack["message"] = "At least one scan was sent with a timestamp earlier than the session start timestamp."

        return ack

    def _handle_register_student(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        rfid = payload.get("rfid")
        student_serial = payload.get("student_serial_number") or payload.get("student_serial")
        student_name = payload.get("student_name")
        faculty = payload.get("faculty")

        if not rfid or not student_serial or not student_name or not faculty:
            return {
                "action": "REGISTER_STUDENT",
                "status": "ERROR",
                "message": "Missing required fields (rfid, student_serial_number, student_name, faculty).",
            }

        res = dict(self.student_service.register_student(
            rfid=rfid,
            student_serial_number=student_serial,
            student_name=student_name,
            faculty=faculty,
        ))
        res["action"] = "REGISTER_STUDENT"
        return res

    def _handle_sync_push(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.sync_service:
            return {"action": "SYNC_REPLY", "status": "ERROR", "message": "SyncService is not configured on dispatcher."}
        reply = self.sync_service.process_sync_push(payload)
        out = dict(reply)
        out["action"] = "SYNC_REPLY"
        return out

    def _handle_delete_ack(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.sync_service:
            return {"action": "DELETE_ACK", "status": "ERROR", "message": "SyncService is not configured on dispatcher."}
        res = dict(self.sync_service.process_delete_ack(payload))
        res["action"] = "DELETE_ACK"
        return res

    def _handle_search_classes(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.timetable_service:
            return {"action": "SEARCH_CLASSES", "status": "ERROR", "message": "TimetableService is not configured on dispatcher."}
        classes = self.timetable_service.search_classes(
            query_str=payload.get("query_str"),
            subject_query=payload.get("subject_query"),
            room_query=payload.get("room_query"),
            class_type=payload.get("class_type"),
            day_name=payload.get("day_name"),
        )
        return {"action": "SEARCH_CLASSES", "status": "SUCCESS", "classes": classes}

    def _handle_suggest_classes(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.timetable_service:
            return {"action": "SUGGEST_CLASSES", "status": "ERROR", "message": "TimetableService is not configured on dispatcher."}
        tol = float(payload.get("tolerance_hours", 1.0))
        curr_h = payload.get("current_hours")
        if curr_h is not None:
            curr_h = float(curr_h)
        suggestions = self.timetable_service.suggest_upcoming_classes(
            tolerance_hours=tol, current_hours=curr_h
        )
        return {"action": "SUGGEST_CLASSES", "status": "SUCCESS", "suggestions": suggestions}
