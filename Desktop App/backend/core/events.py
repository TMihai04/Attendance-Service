"""Event Bus and event dataclasses for decentralized pub/sub messaging."""

from collections import defaultdict
from dataclasses import dataclass, field
import threading
from typing import Any, Callable, Dict, List, Optional


class EventBus:
    """
    Thread-safe, in-memory Publish/Subscribe Event Bus.
    Enables decoupled communication between backend services, hardware transports, and UI.
    """

    def __init__(self):
        self._subscribers: Dict[type, List[Callable[[Any], None]]] = defaultdict(list)
        self._lock = threading.Lock()

    def subscribe(self, event_type: type, handler: Callable[[Any], None]) -> None:
        """Subscribes a callback handler to an event type."""
        with self._lock:
            if handler not in self._subscribers[event_type]:
                self._subscribers[event_type].append(handler)

    def unsubscribe(self, event_type: type, handler: Callable[[Any], None]) -> None:
        """Unsubscribes a callback handler from an event type."""
        with self._lock:
            if handler in self._subscribers[event_type]:
                self._subscribers[event_type].remove(handler)

    def publish(self, event: Any) -> None:
        """Publishes an event to all subscribed handlers."""
        with self._lock:
            handlers = list(self._subscribers.get(type(event), []))
        for handler in handlers:
            try:
                handler(event)
            except Exception as e:
                # Log error or print without breaking other handlers
                print(f"[EventBus] Error executing handler {handler.__name__}: {e}")


# ============================================================================
# Event Dataclasses
# ============================================================================

@dataclass
class ScanReceivedEvent:
    """Emitted whenever an attendance scan is processed."""
    session_id: str
    student_serial: str
    rfid: str
    student_name: str
    faculty: str
    scan_time: int
    is_duplicate: bool
    is_late_rejected: bool
    source: str = "ESP32"  # "ESP32", "PHONE", "MANUAL"
    attendance_id: Optional[str] = None


@dataclass
class AttendanceDeletedEvent:
    """Emitted when an attendance record is removed / soft-deleted."""
    attendance_id: str
    session_id: str
    student_serial: str


@dataclass
class SubjectUpdatedEvent:
    """Emitted when a subject's details (such as color) are updated."""
    subject_name: str
    color: str


@dataclass
class SubjectDeletedEvent:
    """Emitted when a subject is deleted from the database."""
    subject_name: str


@dataclass
class ClassCreatedEvent:
    """Emitted when a new class is added to the timetable."""
    class_id: str
    subject_name: str
    class_type: str
    class_room: str
    scheduled_start_hours: float
    standard_duration_hours: float
    week_parity: str
    color: str


@dataclass
class ClassUpdatedEvent:
    """Emitted when an existing class is updated in the timetable."""
    class_id: str
    subject_name: str
    class_type: str
    class_room: str
    scheduled_start_hours: float
    standard_duration_hours: float
    week_parity: str
    color: str


@dataclass
class ClassDeletedEvent:
    """Emitted when a class is deleted from the timetable."""
    class_id: str


@dataclass
class SessionStartedEvent:
    """Emitted when a new session is created and activated."""
    session_id: str
    class_id: str
    started_at: int
    scheduled_end: int
    display_title: str


@dataclass
class SessionEndedEvent:
    """Emitted when a session is closed."""
    session_id: str
    ended_at: int


@dataclass
class SessionSelectedEvent:
    """
    Emitted whenever selected_session_id changes.
    Broadcasts the newly chosen session to Phone and pushes roster to ESP32.
    """
    session_id: str
    class_id: str
    scheduled_end: int
    display_title: str
    compact_roster: List[Dict[str, str]] = field(default_factory=list)


@dataclass
class SessionUnselectedEvent:
    """Emitted when the target session is cleared (selected_session_id = None)."""
    unselected_at: int


@dataclass
class SessionReopenedEvent:
    """Emitted when an expired session is reopened with a new scheduled_end."""
    session_id: str
    new_scheduled_end: int


@dataclass
class StudentRegisteredEvent:
    """Emitted when a new student card is registered."""
    rfid: str
    student_serial: str
    student_name: str
    faculty: str


@dataclass
class StudentUpdatedEvent:
    """Emitted when a student's profile or card associations are updated."""
    student_serial: str
    student_name: str
    faculty: str
    rfids: List[str] = field(default_factory=list)
    source_device_id: Optional[str] = None


@dataclass
class StudentDeletedEvent:
    """Emitted when a student profile is deleted."""
    student_serial: str


@dataclass
class RfidDeletedEvent:
    """Emitted when an RFID card tag is deleted / unassigned."""
    rfid: str
    student_serial: Optional[str] = None


@dataclass
class SyncCompletedEvent:
    """Emitted after a successful 2-phase sync handshake with the mobile app."""
    attendances_added: int
    dropped_count: int
    records_purged: int
    timestamp: int


@dataclass
class DeviceConnectionEvent:
    """Emitted when a physical or mock device connects or disconnects."""
    device_name: str  # "ESP32", "PHONE"
    port: str  # "COM4", "COM5", "MOCK_PORT"
    is_connected: bool
    timestamp: int
    device_id: Optional[str] = None
    display_name: Optional[str] = None


@dataclass
class EspDiscoveryUpdatedEvent:
    """Emitted when nearby BLE devices (ready to connect) change discovery state."""
    discovered_devices: List[Dict[str, Any]] = field(default_factory=list)
    timestamp: int = 0
    discovered_esps: List[Dict[str, Any]] = field(default_factory=list)
    discovered_phones: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ScansDroppedEvent:
    """Emitted when offline buffered scans or sync attendances/items are dropped."""
    source: str  # "ESP32" or "PHONE"
    dropped_items: List[Dict[str, Any]]
    timestamp: int
    session_id: Optional[str] = None
    device_label: Optional[str] = None


@dataclass
class DatabaseResetEvent:
    """Emitted when a table or entire database undergoes a hard wipe, full reset, or import."""
    scope: str  # "all", "classes", "subjects", "sessions", "students", "rfids", "attendances", "import", "archive_reset"
    complete_wipe: bool = True
    affected_session_ids: List[str] = field(default_factory=list)
