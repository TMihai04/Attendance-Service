"""Service managing ClassSessions lifecycle, multi-active sessions, and selected target state."""

import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from backend.core.events import (
    ClassDeletedEvent,
    DatabaseResetEvent,
    EventBus,
    SessionEndedEvent,
    SessionReopenedEvent,
    SessionSelectedEvent,
    SessionStartedEvent,
    SessionUnselectedEvent,
)
from backend.core.time_utils import get_current_epoch, hours_since_monday_to_display
from backend.database.models import ClassSessionModel
from backend.database.repositories import (
    ClassRepository,
    SessionRepository,
    StudentRepository,
)

logger = logging.getLogger(__name__)


class SessionService:
    """
    Business logic for class sessions:
    - Multiple sessions can be active concurrently (now < scheduled_end).
    - Tracks a single selected_session_id for desk scanner (ESP32) attendances.
    - Resolves offline mobile session selections via Last-Write-Wins (LWW).
    - Publishes broadcast events to EventBus whenever session state changes.
    """

    def __init__(
        self,
        session_repo: SessionRepository,
        class_repo: ClassRepository,
        student_repo: StudentRepository,
        event_bus: EventBus,
    ):
        self.session_repo = session_repo
        self.class_repo = class_repo
        self.student_repo = student_repo
        self.event_bus = event_bus

        self.selected_session_id: Optional[str] = None
        self.selected_session_updated_at: int = 0

        self.event_bus.subscribe(ClassDeletedEvent, self._on_class_deleted)

    def _on_class_deleted(self, event: ClassDeletedEvent) -> None:
        """Automatically closes and cleans up active sessions when their parent class is deleted."""
        sessions = self.session_repo.get_by_class_id(event.class_id, include_deleted=True)
        for s in sessions:
            if s.is_active or s.session_id == self.selected_session_id:
                self.delete_session(s.session_id)

    def start_session(
        self, class_id: str, duration_hours: Optional[float] = None
    ) -> ClassSessionModel:
        """
        Creates and opens a new session. Automatically sets it as the selected target.
        """
        class_obj = self.class_repo.get_by_id(class_id)
        if not class_obj:
            raise ValueError(f"Class with ID '{class_id}' does not exist.")

        duration = (
            duration_hours
            if duration_hours is not None
            else class_obj.standard_duration_hours
        )
        now = get_current_epoch()
        scheduled_end = now + int(duration * 3600)

        session = ClassSessionModel(
            session_id=str(uuid.uuid4()),
            class_id=class_id,
            created_at=now,
            started_at=now,
            scheduled_end=scheduled_end,
            updated_at=now,
            pending_delete=False,
        )
        self.session_repo.create(session)

        display_title = self.get_session_display_name(session.session_id)
        logger.debug(
            "[SessionService] Session started: id='%s', class='%s', duration=%.2fh, scheduled_end=%d",
            session.session_id,
            class_id,
            duration,
            scheduled_end,
        )
        self.event_bus.publish(
            SessionStartedEvent(
                session_id=session.session_id,
                class_id=class_id,
                started_at=now,
                scheduled_end=scheduled_end,
                display_title=display_title,
            )
        )

        return session

    def select_session(
        self, session_id: str, timestamp: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Designates a session as the active target for ESP32 scans.
        Publishes SessionSelectedEvent to push new class roster to ESP32 and notify Phone.
        """
        session = self.session_repo.get_by_id(session_id)
        if not session or not session.is_active:
            raise ValueError(
                f"Cannot select session '{session_id}': session is expired, closed, or does not exist."
            )

        ts = timestamp or get_current_epoch()

        # Deduplicate: if session is already selected, return existing state without re-emitting events
        if self.selected_session_id == session_id:
            if timestamp is not None and timestamp > self.selected_session_updated_at:
                self.selected_session_updated_at = timestamp
            display_title = self.get_session_display_name(session_id)
            return {
                "status": "SUCCESS",
                "session_id": session_id,
                "selected_at": self.selected_session_updated_at,
                "display_title": display_title,
            }

        self.selected_session_id = session_id
        self.selected_session_updated_at = ts

        compact_roster = self.student_repo.get_compact_roster()
        display_title = self.get_session_display_name(session_id)
        logger.debug("[SessionService] Session selected: id='%s' ('%s')", session_id, display_title)

        self.event_bus.publish(
            SessionSelectedEvent(
                session_id=session_id,
                class_id=session.class_id,
                scheduled_end=session.scheduled_end,
                display_title=display_title,
                compact_roster=compact_roster,
            )
        )

        return {
            "status": "SUCCESS",
            "session_id": session_id,
            "selected_at": ts,
            "display_title": display_title,
        }

    def unselect_session(self, timestamp: Optional[int] = None) -> Dict[str, Any]:
        """Clears the current selected target session (selected_session_id = None)."""
        ts = timestamp or get_current_epoch()

        # Deduplicate: if already unselected, return existing state without re-emitting events
        if self.selected_session_id is None:
            if timestamp is not None and timestamp > self.selected_session_updated_at:
                self.selected_session_updated_at = timestamp
            return {
                "status": "SUCCESS",
                "selected_session_id": None,
                "selected_at": self.selected_session_updated_at or ts,
            }

        self.selected_session_id = None
        self.selected_session_updated_at = ts

        logger.debug("[SessionService] Session unselected (target cleared)")
        self.event_bus.publish(SessionUnselectedEvent(unselected_at=ts))
        return {"status": "SUCCESS", "selected_session_id": None, "selected_at": ts}

    def _fallback_select_next_active(
        self, exclude_session_id: Optional[str] = None, timestamp: Optional[int] = None
    ) -> Optional[str]:
        """
        Fallback rule: automatically selects the active session with the soonest scheduled end time.
        If no other active sessions exist, clears selection.
        """
        now = timestamp or get_current_epoch()
        active_models = self.session_repo.get_all_active()
        remaining = [s for s in active_models if s.session_id != exclude_session_id and s.is_active]
        if remaining:
            remaining.sort(key=lambda s: s.scheduled_end)
            soonest = remaining[0]
            self.select_session(soonest.session_id, timestamp=now)
            return soonest.session_id
        else:
            self.unselect_session(timestamp=now)
            return None

    def end_session(self, session_id: str) -> bool:
        """
        Closes a session early by setting scheduled_end = now().
        If closed session was the selected one, automatically selects the next active session
        with the soonest scheduled end time (or unselects if none remain).
        """
        session = self.session_repo.get_by_id(session_id)
        if not session or not session.is_active:
            # Deduplicate: session is already closed/expired or does not exist
            return False

        now = get_current_epoch()
        was_selected = (self.selected_session_id == session_id)
        success = self.session_repo.close_session(session_id, close_time=now)
        if success:
            logger.debug("[SessionService] Session ended: id='%s'", session_id)
            if was_selected:
                self._fallback_select_next_active(exclude_session_id=session_id, timestamp=now)

            self.event_bus.publish(SessionEndedEvent(session_id=session_id, ended_at=now))
        return success

    def delete_session(self, session_id: str) -> bool:
        """
        Marks a session as pending delete (tombstone).
        If the deleted session was the currently selected one, automatically selects the next
        active session with the soonest scheduled end time (or unselects if none remain).
        """
        session = self.session_repo.get_by_id(session_id, include_deleted=True)
        if not session:
            return False

        now = get_current_epoch()
        was_selected = (self.selected_session_id == session_id)
        success = self.session_repo.mark_pending_delete(session_id, updated_at=now)
        if was_selected:
            self._fallback_select_next_active(exclude_session_id=session_id, timestamp=now)
        if session.is_active:
            self.session_repo.close_session(session_id, close_time=now)
        self.event_bus.publish(SessionEndedEvent(session_id=session_id, ended_at=now))
        return success

    def get_active_sessions(self) -> List[Dict[str, Any]]:
        """Returns all sessions where now < scheduled_end with live class colors."""
        active_models = self.session_repo.get_all_active()
        results = []
        for s in active_models:
            display_title = self.get_session_display_name(s.session_id)
            class_obj = self.class_repo.get_by_id(s.class_id)
            class_color = class_obj.color if class_obj and class_obj.color else "#2563eb"
            set_hours = max(1, int(round((s.scheduled_end - s.started_at) / 3600)))
            results.append({
                "session_id": s.session_id,
                "class_id": s.class_id,
                "created_at": s.created_at,
                "started_at": s.started_at,
                "scheduled_end": s.scheduled_end,
                "set_hours": set_hours,
                "display_title": display_title,
                "subject_name": class_obj.subject_name if class_obj else "Unknown Class",
                "class_type": class_obj.class_type if class_obj else "session",
                "class_room": class_obj.class_room if class_obj else "TBD",
                "color": class_color,
                "is_selected": (s.session_id == self.selected_session_id),
            })
        return results

    def get_selected_session(self) -> Optional[Dict[str, Any]]:
        """
        Returns details of the currently selected target session.
        If the selected session has expired, triggers fallback selection to the next active
        session with the soonest scheduled end time.
        """
        if not self.selected_session_id:
            return None

        session = self.session_repo.get_by_id(self.selected_session_id)
        if not session or not session.is_active:
            expired_id = self.selected_session_id
            self._fallback_select_next_active(exclude_session_id=expired_id)
            if not self.selected_session_id:
                return None
            session = self.session_repo.get_by_id(self.selected_session_id)
            if not session or not session.is_active:
                return None

        return {
            "session_id": session.session_id,
            "class_id": session.class_id,
            "started_at": session.started_at,
            "scheduled_end": session.scheduled_end,
            "display_title": self.get_session_display_name(session.session_id),
            "selected_at": self.selected_session_updated_at,
        }


    def get_session_display_name(self, session_id: str) -> str:
        """Dynamically builds display title: 'Subject - Room (X hours set duration)'."""
        session = self.session_repo.get_by_id(session_id)
        if not session:
            return "Unknown Session"

        class_obj = self.class_repo.get_by_id(session.class_id)
        if not class_obj:
            return "Unknown Class"

        set_hours = max(1, int(round((session.scheduled_end - session.started_at) / 3600)))
        dur_label = f"{set_hours} hour" if set_hours == 1 else f"{set_hours} hours"
        return f"{class_obj.subject_name} - Room {class_obj.class_room} ({dur_label} set duration)"

    def resolve_selected_session_sync(
        self, phone_session_id: Optional[str], phone_selected_at: Optional[int]
    ) -> Dict[str, Any]:
        """
        Reconnection sync resolver for selected session (LWW with Safety Guard):
        1. If phone proposed an expired session -> Reject it; keep laptop's current selection (or None).
        2. If phone proposed an active session:
           - If phone_selected_at > laptop_updated_at -> Phone wins; laptop switches selection.
           - Else -> Laptop wins; laptop retains selection (active or None).
        """
        # Ensure laptop's current selection is still active
        if self.selected_session_id:
            laptop_sess = self.session_repo.get_by_id(self.selected_session_id)
            if not laptop_sess or not laptop_sess.is_active:
                self.selected_session_id = None

        phone_selected_at = phone_selected_at or 0

        if phone_session_id:
            phone_sess = self.session_repo.get_by_id(phone_session_id)
            if not phone_sess or not phone_sess.is_active:
                # Safety Guard: Phone proposed an expired or non-existent session
                # Reject phone proposal; keep laptop's current selection
                pass
            else:
                # Phone proposed an active session -> Apply LWW
                if phone_selected_at > self.selected_session_updated_at:
                    self.select_session(phone_session_id, timestamp=phone_selected_at)
        else:
            # Phone proposed an unselection (None) -> Apply LWW
            if phone_selected_at > self.selected_session_updated_at:
                self.unselect_session(timestamp=phone_selected_at)

        # Return the winning selection state for SYNC_REPLY
        selected_obj = self.get_selected_session()
        return {
            "selected_session_id": self.selected_session_id,
            "selected_at": self.selected_session_updated_at,
            "display_title": selected_obj["display_title"] if selected_obj else None,
        }

    def erase_sessions(self, complete_wipe: bool = False) -> int:
        """Erases the ClassSessions table either via complete wipe or pending delete."""
        now = get_current_epoch()
        active_ids = [s.session_id for s in self.session_repo.get_all_active(current_time=now)]
        all_existing = self.session_repo.get_all(include_deleted=bool(complete_wipe))
        affected_ids = [s.session_id for s in all_existing]
        if self.selected_session_id and self.selected_session_id in affected_ids and self.selected_session_id not in active_ids:
            active_ids.append(self.selected_session_id)

        self.selected_session_id = None
        self.selected_session_updated_at = now
        if complete_wipe:
            count = self.session_repo.truncate_sessions()
            self.session_repo.mark_database_reset()
        else:
            count = self.session_repo.mark_all_pending_delete(updated_at=now)

        if self.event_bus:
            for sid in active_ids:
                self.event_bus.publish(SessionEndedEvent(session_id=sid, ended_at=now))
            self.event_bus.publish(
                DatabaseResetEvent(
                    scope="sessions",
                    complete_wipe=bool(complete_wipe),
                    affected_session_ids=affected_ids,
                )
            )
        return count
