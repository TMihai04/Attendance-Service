"""Bridge between backend EventBus and PySide6 Qt GUI signals for thread-safety."""

from PySide6.QtCore import QObject, Signal

from backend.core.events import (
    DeviceConnectionEvent,
    EspDiscoveryUpdatedEvent,
    EventBus,
    ScanReceivedEvent,
    SessionEndedEvent,
    SessionReopenedEvent,
    SessionSelectedEvent,
    SessionStartedEvent,
    SessionUnselectedEvent,
    StudentRegisteredEvent,
    SyncCompletedEvent,
    ScansDroppedEvent,
)


class QtEventBridge(QObject):
    """
    Subscribes to the backend EventBus and re-emits events as Qt Signals.
    Guarantees thread-safe GUI updates when background serial threads fire events.
    """

    scan_received = Signal(object)
    session_started = Signal(object)
    session_ended = Signal(object)
    session_selected = Signal(object)
    session_unselected = Signal(object)
    session_reopened = Signal(object)
    device_connection_changed = Signal(object)
    student_registered = Signal(object)
    sync_completed = Signal(object)
    esp_discovery_updated = Signal(object)
    scans_dropped = Signal(object)

    def __init__(self, event_bus: EventBus):
        super().__init__()
        self.event_bus = event_bus

        # Wire event bus subscriptions to emit signals
        self.event_bus.subscribe(ScanReceivedEvent, self.scan_received.emit)
        self.event_bus.subscribe(SessionStartedEvent, self.session_started.emit)
        self.event_bus.subscribe(SessionEndedEvent, self.session_ended.emit)
        self.event_bus.subscribe(SessionSelectedEvent, self.session_selected.emit)
        self.event_bus.subscribe(SessionUnselectedEvent, self.session_unselected.emit)
        self.event_bus.subscribe(SessionReopenedEvent, self.session_reopened.emit)
        self.event_bus.subscribe(DeviceConnectionEvent, self.device_connection_changed.emit)
        self.event_bus.subscribe(StudentRegisteredEvent, self.student_registered.emit)
        self.event_bus.subscribe(SyncCompletedEvent, self.sync_completed.emit)
        self.event_bus.subscribe(EspDiscoveryUpdatedEvent, self.esp_discovery_updated.emit)
        self.event_bus.subscribe(ScansDroppedEvent, self.scans_dropped.emit)
