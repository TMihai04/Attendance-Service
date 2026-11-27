"""Service managing classes, timetable, schedule collision detection, and auto-suggestions."""

import uuid
from typing import Any, Dict, List, Optional, Tuple

from backend.core.events import (
    ClassCreatedEvent,
    ClassDeletedEvent,
    ClassUpdatedEvent,
    DatabaseResetEvent,
    SubjectUpdatedEvent,
    SubjectDeletedEvent,
    EventBus,
)
from backend.core.time_utils import (
    current_hours_since_monday,
    get_current_epoch,
    hours_since_monday_to_display,
)
from backend.database.models import ClassModel, SubjectModel
from backend.database.repositories import ClassRepository, SubjectRepository


class TimetableService:
    """
    Business logic for class schedules and timetables:
    - CRUD for classes with room & parity collision detection.
    - Reactive multi-field class search.
    - Timetable auto-suggestion matching current time with default parity='all'.
    """

    def __init__(
        self,
        class_repo: ClassRepository,
        subject_repo: Optional[SubjectRepository] = None,
        event_bus: Optional[EventBus] = None,
    ):
        self.class_repo = class_repo
        self.subject_repo = subject_repo
        self.event_bus = event_bus

    def check_room_collision(
        self,
        class_room: str,
        scheduled_start_hours: float,
        standard_duration_hours: float,
        week_parity: str = "all",
        exclude_class_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Checks if a proposed class schedule collides with an existing class in the same room.
        A collision occurs IF AND ONLY IF:
          1. Time intervals overlap: max(start_A, start_B) < min(end_A, end_B)
          AND
          2. Week parities conflict:
             parity_A == 'all' OR parity_B == 'all' OR parity_A == parity_B
             (Note: 'odd' and 'even' in the same room at the same time do NOT collide!)

        Returns:
            Dict with collision details if a conflict exists, or None if valid.
        """
        start_a = float(scheduled_start_hours)
        end_a = start_a + float(standard_duration_hours)
        parity_a = week_parity.strip().lower()

        existing_classes = self.class_repo.get_classes_in_room(
            class_room=class_room,
            include_deleted=False,
            exclude_class_id=exclude_class_id,
        )

        for other in existing_classes:
            start_b = other.scheduled_start_hours
            end_b = start_b + other.standard_duration_hours
            parity_b = other.week_parity.strip().lower()

            # 1. Check time interval overlap
            if max(start_a, start_b) < min(end_a, end_b):
                # 2. Check week parity conflict
                parity_conflict = (
                    parity_a == "all"
                    or parity_b == "all"
                    or parity_a == parity_b
                )
                if parity_conflict:
                    day_str, time_str = hours_since_monday_to_display(other.scheduled_start_hours)
                    _, end_time_str = hours_since_monday_to_display(end_b)
                    return {
                        "colliding_class_id": other.class_id,
                        "subject_name": other.subject_name,
                        "class_type": other.class_type,
                        "class_room": other.class_room,
                        "scheduled_start_hours": other.scheduled_start_hours,
                        "standard_duration_hours": other.standard_duration_hours,
                        "week_parity": other.week_parity,
                        "message": (
                            f"Room collision: Room '{class_room.strip()}' is already booked on {day_str} "
                            f"{time_str}-{end_time_str} for '{other.subject_name}' ({other.class_type}) "
                            f"on {other.week_parity} weeks."
                        ),
                    }
        return None

    def create_class(
        self,
        subject_name: str,
        class_type: str,
        class_room: str,
        scheduled_start_hours: float,
        standard_duration_hours: float = 2.0,
        week_parity: str = "all",
        color: str = "#2563eb",
    ) -> ClassModel:
        """
        Creates a new recurring class in the timetable.
        Enforces room schedule collision validation taking week parity into account.
        """
        type_clean = class_type.strip().lower()
        if type_clean not in ("course", "lab", "seminar"):
            raise ValueError(f"Invalid class_type '{class_type}'. Must be 'course', 'lab', or 'seminar'.")

        parity_clean = week_parity.strip().lower()
        if parity_clean not in ("all", "odd", "even"):
            raise ValueError(f"Invalid week_parity '{week_parity}'. Must be 'all', 'odd', or 'even'.")

        # Room collision check
        collision = self.check_room_collision(
            class_room=class_room,
            scheduled_start_hours=scheduled_start_hours,
            standard_duration_hours=standard_duration_hours,
            week_parity=parity_clean,
        )
        if collision:
            raise ValueError(collision["message"])

        now = get_current_epoch()
        sub_clean = subject_name.strip()
        color_clean = color.strip() if color else "#2563eb"

        # Ensure parent Subject exists
        if self.subject_repo:
            existing_sub = self.subject_repo.get_by_name(sub_clean, include_deleted=True)
            if not existing_sub:
                self.subject_repo.create_subject(
                    SubjectModel(
                        subject_name=sub_clean,
                        color=color_clean,
                        created_at=now,
                        updated_at=now,
                        pending_delete=False,
                    )
                )
            else:
                sub_clean = existing_sub.subject_name
                if existing_sub.pending_delete:
                    existing_sub.pending_delete = False
                    existing_sub.color = color_clean
                    existing_sub.updated_at = now
                    self.subject_repo.update(existing_sub)
                color_clean = existing_sub.color

        item = ClassModel(
            class_id=str(uuid.uuid4()),
            subject_name=sub_clean,
            class_type=type_clean,
            class_room=class_room.strip(),
            scheduled_start_hours=float(scheduled_start_hours),
            standard_duration_hours=float(standard_duration_hours),
            week_parity=parity_clean,
            color=color_clean,
            created_at=now,
            updated_at=now,
            pending_delete=False,
        )
        created = self.class_repo.create(item)
        if self.event_bus:
            self.event_bus.publish(
                ClassCreatedEvent(
                    class_id=created.class_id,
                    subject_name=created.subject_name,
                    class_type=created.class_type,
                    class_room=created.class_room,
                    scheduled_start_hours=created.scheduled_start_hours,
                    standard_duration_hours=created.standard_duration_hours,
                    week_parity=created.week_parity,
                    color=created.color,
                )
            )
        return created

    def update_class(self, class_model: ClassModel) -> bool:
        """
        Updates an existing class, checking for room collisions against other classes.
        """
        collision = self.check_room_collision(
            class_room=class_model.class_room,
            scheduled_start_hours=class_model.scheduled_start_hours,
            standard_duration_hours=class_model.standard_duration_hours,
            week_parity=class_model.week_parity,
            exclude_class_id=class_model.class_id,
        )
        if collision:
            raise ValueError(collision["message"])

        class_model.updated_at = get_current_epoch()
        if class_model.color:
            self.update_subject_color(class_model.subject_name, class_model.color)

        success = self.class_repo.update(class_model)
        if success and self.event_bus:
            self.event_bus.publish(
                ClassUpdatedEvent(
                    class_id=class_model.class_id,
                    subject_name=class_model.subject_name,
                    class_type=class_model.class_type,
                    class_room=class_model.class_room,
                    scheduled_start_hours=class_model.scheduled_start_hours,
                    standard_duration_hours=class_model.standard_duration_hours,
                    week_parity=class_model.week_parity,
                    color=class_model.color,
                )
            )
        return success

    def delete_class(self, class_id: str) -> bool:
        """Marks a class as pending delete (tombstone)."""
        existing = self.class_repo.get_by_id(class_id, include_deleted=True)
        if not existing or existing.pending_delete:
            return False
        now = get_current_epoch()
        success = self.class_repo.mark_pending_delete(class_id, updated_at=now)
        if success and self.event_bus:
            self.event_bus.publish(ClassDeletedEvent(class_id=class_id))
        return success

    def erase_classes(self, complete_wipe: bool = False, _emit_reset_event: bool = True) -> int:
        """Erases the Classes table either via complete wipe or pending delete."""
        if complete_wipe:
            affected_sids = self.class_repo.get_all_session_ids()
            count = self.class_repo.truncate_classes()
            self.class_repo.mark_database_reset()
            if _emit_reset_event and self.event_bus:
                self.event_bus.publish(
                    DatabaseResetEvent(
                        scope="classes",
                        complete_wipe=True,
                        affected_session_ids=affected_sids,
                    )
                )
            return count
        now = get_current_epoch()
        active_classes = self.class_repo.get_all(include_deleted=False)
        count = self.class_repo.mark_all_pending_delete(updated_at=now)
        if count > 0 and self.event_bus:
            for cls_item in active_classes:
                self.event_bus.publish(ClassDeletedEvent(class_id=cls_item.class_id))
        return count

    def create_subject(self, subject_name: str, color: str = "#2563eb", allow_existing: bool = False) -> SubjectModel:
        """Registers a new academic subject with a theme color."""
        if not self.subject_repo:
            raise RuntimeError("SubjectRepository is not available.")
        sub_clean = subject_name.strip()
        if not sub_clean:
            raise ValueError("Subject name cannot be empty.")
        color_clean = color.strip() if color else "#2563eb"
        now = get_current_epoch()

        existing = self.subject_repo.get_by_name(sub_clean, include_deleted=True)
        if not existing:
            sub = SubjectModel(
                subject_name=sub_clean,
                color=color_clean,
                created_at=now,
                updated_at=now,
            )
            created = self.subject_repo.create_subject(sub)
        elif existing.pending_delete:
            existing.pending_delete = False
            existing.color = color_clean
            existing.updated_at = now
            self.subject_repo.update(existing)
            created = existing
        else:
            if not allow_existing:
                raise ValueError(f"A subject named '{sub_clean}' already exists.")
            existing.color = color_clean
            existing.updated_at = now
            self.subject_repo.update(existing)
            created = existing

        if self.event_bus:
            self.event_bus.publish(SubjectUpdatedEvent(subject_name=sub_clean, color=color_clean))
        return created

    def delete_subject(self, subject_name: str, complete_wipe: bool = False) -> bool:
        """Deletes a subject and cascades deletion to classes."""
        if not self.subject_repo:
            return False
        clean_name = subject_name.strip()
        # Find active classes and sessions associated with this subject before deletion
        affected_classes = self.class_repo.get_by_subject(clean_name, include_deleted=False) if self.class_repo else []
        affected_sids = self.class_repo.get_session_ids_by_subject(clean_name) if (complete_wipe and self.class_repo) else []

        # Explicit cascade deletion of all classes associated with this subject
        if self.class_repo:
            self.class_repo.delete_by_subject(clean_name, complete_wipe=complete_wipe)

        if complete_wipe:
            ok = self.subject_repo.hard_delete(clean_name)
            if ok:
                self.subject_repo.mark_database_reset()
        else:
            ok = self.subject_repo.soft_delete(clean_name)
        if ok and self.event_bus:
            if complete_wipe:
                self.event_bus.publish(
                    DatabaseResetEvent(
                        scope="subjects",
                        complete_wipe=True,
                        affected_session_ids=affected_sids,
                    )
                )
            else:
                for c in affected_classes:
                    self.event_bus.publish(ClassDeletedEvent(class_id=c.class_id))
            self.event_bus.publish(SubjectDeletedEvent(subject_name=clean_name))
        return ok

    def erase_subjects(self, complete_wipe: bool = False) -> int:
        """Erases all subjects from the database and cascades to classes."""
        if not self.subject_repo:
            return 0
        affected_sids = self.class_repo.get_all_session_ids() if (complete_wipe and self.class_repo) else []
        if self.class_repo:
            self.erase_classes(complete_wipe=complete_wipe, _emit_reset_event=False)
        if complete_wipe:
            count = self.subject_repo.hard_erase_all()
            self.subject_repo.mark_database_reset()
        else:
            count = self.subject_repo.soft_erase_all()
        if self.event_bus:
            if complete_wipe:
                self.event_bus.publish(
                    DatabaseResetEvent(
                        scope="subjects",
                        complete_wipe=True,
                        affected_session_ids=affected_sids,
                    )
                )
            self.event_bus.publish(SubjectDeletedEvent(subject_name="*"))
        return count

    def update_subject_color(self, subject_name: str, color: str) -> bool:
        """Updates the theme color for an entire subject, propagates to classes, and publishes events."""
        if not self.subject_repo:
            return False
        clean_name = subject_name.strip()
        color_clean = color.strip() if color else "#2563eb"
        existing = self.subject_repo.get_by_name(clean_name, include_deleted=True)
        if existing and existing.color == color_clean and not existing.pending_delete:
            return True
        now = get_current_epoch()
        ok = self.subject_repo.update_subject_color(clean_name, color_clean, updated_at=now)
        if ok:
            # Propagate color change to all non-deleted classes belonging to this subject
            if self.class_repo:
                self.class_repo.update_timestamp_by_subject(clean_name, updated_at=now)
                affected_classes = self.class_repo.get_by_subject(clean_name, include_deleted=False)
                if self.event_bus:
                    for c in affected_classes:
                        self.event_bus.publish(
                            ClassUpdatedEvent(
                                class_id=c.class_id,
                                subject_name=c.subject_name,
                                class_type=c.class_type,
                                class_room=c.class_room,
                                scheduled_start_hours=c.scheduled_start_hours,
                                standard_duration_hours=c.standard_duration_hours,
                                week_parity=c.week_parity,
                                color=color_clean,
                            )
                        )
            if self.event_bus:
                self.event_bus.publish(SubjectUpdatedEvent(subject_name=clean_name, color=color_clean))
        return ok

    def rename_subject(self, old_name: str, new_name: str, color: Optional[str] = None) -> bool:
        """Renames a subject primary key and optionally updates its color."""
        if not self.subject_repo:
            return False
        ok = self.subject_repo.rename_subject(old_name, new_name, color)
        if ok and self.event_bus:
            self.event_bus.publish(SubjectUpdatedEvent(subject_name=new_name.strip(), color=color or "#2563eb"))
        return ok

    def get_all_rooms(self) -> List[str]:
        """Returns sorted list of distinct classroom names."""
        return self.class_repo.get_all_rooms()

    def create_room(self, room_name: str) -> Tuple[bool, str]:
        """Validates and creates a new classroom name."""
        clean = room_name.strip()
        if not clean:
            return False, "Room name cannot be empty."
        existing = self.get_all_rooms()
        if any(clean.lower() == r.strip().lower() for r in existing):
            return False, f"Room '{clean}' already exists."
        ok = self.class_repo.create_room(clean)
        return ok, ""

    def delete_room(self, room_name: str, complete_wipe: bool = False) -> bool:
        """Deletes a classroom and cascades deletion/tombstone to its classes, sessions, and attendances."""
        clean = room_name.strip()
        if not clean:
            return False
        # Find active classes and sessions in this room before deletion
        affected_classes = self.class_repo.get_classes_in_room(clean, include_deleted=False) if self.class_repo else []
        affected_sids = self.class_repo.get_session_ids_by_room(clean) if (complete_wipe and self.class_repo) else []

        # Cascade deletion/tombstone of all classes, sessions, and attendances in this room
        if self.class_repo:
            self.class_repo.delete_by_room(clean, complete_wipe=complete_wipe)
            self.class_repo.delete_room(clean)

        if self.event_bus:
            if complete_wipe:
                self.event_bus.publish(
                    DatabaseResetEvent(
                        scope="classes",
                        complete_wipe=True,
                        affected_session_ids=affected_sids,
                    )
                )
            else:
                for c in affected_classes:
                    self.event_bus.publish(ClassDeletedEvent(class_id=c.class_id))
        return True

    def get_all_subjects(self) -> List[SubjectModel]:
        """Returns all registered academic subjects."""
        return self.subject_repo.get_all() if self.subject_repo else []

    def get_class_by_id(self, class_id: str) -> Optional[ClassModel]:
        """Retrieves a class by its UUID."""
        return self.class_repo.get_by_id(class_id)

    def search_classes(
        self,
        query_str: Optional[str] = None,
        subject_query: Optional[str] = None,
        room_query: Optional[str] = None,
        class_type: Optional[str] = None,
        day_name: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Multi-field reactive search for classes."""
        classes = self.class_repo.search_classes(
            query_str=query_str,
            subject_query=subject_query,
            room_query=room_query,
            class_type=class_type,
            day_name=day_name,
        )
        results = []
        for c in classes:
            day_str, time_str = hours_since_monday_to_display(c.scheduled_start_hours)
            d = c.to_dict()
            d["day_name"] = day_str
            d["start_time_str"] = time_str
            results.append(d)
        return results

    def suggest_upcoming_classes(
        self, tolerance_hours: float = 2.0, current_hours: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        """
        Calculates hours since Monday 00:00 and auto-suggests classes matching
        the current time within tolerance_hours (default parity='all').
        """
        curr_h = (
            current_hours
            if current_hours is not None
            else current_hours_since_monday()
        )
        matched = self.class_repo.find_matching_schedule(
            current_hours=curr_h, parity="all", tolerance=tolerance_hours
        )
        results = []
        for c in matched:
            day_str, time_str = hours_since_monday_to_display(c.scheduled_start_hours)
            d = c.to_dict()
            d["day_name"] = day_str
            d["start_time_str"] = time_str
            results.append(d)
        return results
