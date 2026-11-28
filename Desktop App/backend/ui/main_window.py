"""Main Application Window hosting the Sidebar and QStackedWidget for all 5 views."""

import logging
import os
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from backend.app import AttendanceApp
from backend.core.config import get_app_icon_path
from backend.core.events import (
    DeviceConnectionEvent,
    EspDiscoveryUpdatedEvent,
    ScanReceivedEvent,
    ScansDroppedEvent,
    SessionEndedEvent,
    SessionSelectedEvent,
    SessionStartedEvent,
    SessionUnselectedEvent,
    StudentRegisteredEvent,
    SyncCompletedEvent,
)
from backend.ui.event_bridge import QtEventBridge
from backend.ui.sidebar import SidebarWidget
from backend.ui.styles import DARK_THEME_QSS
from backend.ui.views import (
    ActiveSessionsDialog,
    AdvancedView,
    AttendanceView,
    DroppedScansDialog,
    MainView,
    SessionsView,
    StudentsView,
    TargetDevicesDialog,
    TimetableView,
)

logger = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    """
    Primary desktop GUI window:
    - Hosts the permanent Sidebar on the left.
    - Hosts a QStackedWidget switching between the 6 views (Main, Classes, Sessions, Students, Attendance, Advanced).
    - Hosts a persistent top banner when viewing read-only archive databases.
    - Bridges backend EventBus signals directly to reactive UI updates.
    """

    def __init__(self, app: AttendanceApp, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.app = app

        self.setWindowTitle("RFID Attendance Manager")
        if self.windowIcon().isNull():
            icon_path = get_app_icon_path()
            if icon_path:
                icon = QIcon(str(icon_path))
                if not icon.isNull():
                    self.setWindowIcon(icon)
                    qt_app = QApplication.instance()
                    if qt_app and qt_app.windowIcon().isNull():
                        qt_app.setWindowIcon(icon)
        self.resize(1280, 800)
        self.setMinimumSize(1080, 700)
        self.setStyleSheet(DARK_THEME_QSS)

        # Central Layout
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        central_layout = QHBoxLayout(central_widget)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        # 1. Left Sidebar
        self.sidebar = SidebarWidget(self)
        central_layout.addWidget(self.sidebar)

        # 2. Right Content Area (Persistent Archive Banner + Stacked Views)
        right_content_widget = QWidget(self)
        right_layout = QVBoxLayout(right_content_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # Archive Mode Banner
        self.archive_banner = QFrame()
        self.archive_banner.setStyleSheet("""
            QFrame {
                background-color: #78350f;
                border-bottom: 2px solid #f59e0b;
                padding: 6px 16px;
            }
        """)
        banner_layout = QHBoxLayout(self.archive_banner)
        banner_layout.setContentsMargins(16, 6, 16, 6)
        banner_layout.setSpacing(12)

        self.archive_banner_label = QLabel("👁️ ARCHIVE VISUALIZER (READ-ONLY): Viewing database — Edits and hardware scanning are disabled.")
        self.archive_banner_label.setStyleSheet("color: #fef3c7; font-size: 12px; font-weight: 700; background: transparent; border: none;")
        banner_layout.addWidget(self.archive_banner_label)
        banner_layout.addStretch()

        self.return_active_btn = QPushButton("Return to Active DB")
        self.return_active_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.return_active_btn.setStyleSheet("""
            QPushButton {
                background-color: #1e1e1e;
                border: 1px solid #f59e0b;
                border-radius: 5px;
                padding: 4px 12px;
                color: #fbbf24;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #292524;
                color: #ffffff;
            }
        """)
        self.return_active_btn.clicked.connect(self._exit_archive_mode)
        banner_layout.addWidget(self.return_active_btn)

        self.archive_banner.hide()
        right_layout.addWidget(self.archive_banner)

        # Stacked Views Widget
        self.stacked_widget = QStackedWidget(self)
        right_layout.addWidget(self.stacked_widget)
        central_layout.addWidget(right_content_widget)

        # Instantiate 6 views
        self.main_view = MainView(
            session_service=self.app.session_service,
            attendance_service=self.app.attendance_service,
            timetable_service=self.app.timetable_service,
            parent=self,
        )
        self.timetable_view = TimetableView(
            timetable_service=self.app.timetable_service,
            parent=self,
        )
        self.sessions_view = SessionsView(
            session_service=self.app.session_service,
            attendance_service=self.app.attendance_service,
            student_service=self.app.student_service,
            app=self.app,
            parent=self,
        )
        self.students_view = StudentsView(
            student_service=self.app.student_service,
            attendance_service=self.app.attendance_service,
            session_service=self.app.session_service,
            parent=self,
        )
        self.attendance_view = AttendanceView(
            attendance_service=self.app.attendance_service,
            session_service=self.app.session_service,
            student_service=self.app.student_service,
            parent=self,
        )
        self.advanced_view = AdvancedView(
            app=self.app,
            parent=self,
        )

        self.stacked_widget.addWidget(self.main_view)        # Index 0
        self.stacked_widget.addWidget(self.timetable_view)   # Index 1
        self.stacked_widget.addWidget(self.sessions_view)    # Index 2
        self.stacked_widget.addWidget(self.students_view)    # Index 3
        self.stacked_widget.addWidget(self.attendance_view)  # Index 4
        self.stacked_widget.addWidget(self.advanced_view)    # Index 5

        # Wire Sidebar navigation
        self.sidebar.tab_changed.connect(self._on_nav_tab_changed)
        self.sidebar.target_session_selected.connect(self.handle_session_select_request)
        self.sidebar.open_active_sessions_requested.connect(self._on_open_active_sessions_dialog)
        self.sidebar.stop_current_session_requested.connect(self._on_sidebar_stop_current_session)
        self.sidebar.disconnect_device_requested.connect(self._on_disconnect_device_requested)
        if hasattr(self.sidebar, "connect_device_requested"):
            self.sidebar.connect_device_requested.connect(self._on_connect_device_requested)

        # Wire view signals
        self.main_view.session_selected_requested.connect(self.handle_session_select_request)
        self.main_view.unbind_session_requested.connect(self._on_unbind_session_requested)
        self.sessions_view.session_selected_requested.connect(self.handle_session_select_request)
        self.sessions_view.unbind_session_requested.connect(self._on_unbind_session_from_all_requested)
        self.timetable_view.class_changed.connect(self._on_classes_changed)
        self.sessions_view.session_changed.connect(self._on_sessions_changed)
        self.students_view.student_changed.connect(self._on_students_changed)
        self.attendance_view.attendance_changed.connect(self._on_attendances_changed)
        self.advanced_view.database_modified.connect(self._refresh_all_views)
        self.advanced_view.archive_view_requested.connect(self._enter_archive_mode)

        # 3. Thread-Safe EventBus Bridge
        self.event_bridge = QtEventBridge(self.app.event_bus)
        self.event_bridge.scan_received.connect(self._on_scan_received)
        self.event_bridge.session_started.connect(self._on_session_started)
        self.event_bridge.session_ended.connect(self._on_session_ended)
        self.event_bridge.session_selected.connect(self._on_session_selected_event)
        self.event_bridge.session_unselected.connect(self._on_session_unselected_event)
        self.event_bridge.device_connection_changed.connect(self._on_device_connection_changed)
        self.event_bridge.student_registered.connect(self._on_student_registered)
        self.event_bridge.sync_completed.connect(self._on_sync_completed)
        self.event_bridge.esp_discovery_updated.connect(self._on_esp_discovery_updated)
        self.event_bridge.scans_dropped.connect(self._on_scans_dropped)

        # Initial sidebar sync
        self._sync_sidebar_state()

    def _enter_archive_mode(self, file_path: str) -> None:
        """Switches to read-only visualization of an archive database."""
        self.app.enter_read_only_mode(file_path)
        base_name = os.path.basename(file_path)
        self.archive_banner_label.setText(
            f"👁️ ARCHIVE VISUALIZER (READ-ONLY): Viewing '{base_name}' — Edits and hardware scanning are disabled."
        )
        self.archive_banner.show()
        self._refresh_all_views()

    def _exit_archive_mode(self) -> None:
        """Restores live active database and hides visualizer banner."""
        self.app.exit_read_only_mode()
        self.archive_banner.hide()
        self._refresh_all_views()

    def _refresh_all_views(self) -> None:
        """Refreshes all views following database reload, backup/reset, or import."""
        self.main_view.refresh()
        self.timetable_view.refresh()
        self.sessions_view.refresh()
        self.students_view.refresh()
        self.attendance_view.refresh()
        self._sync_sidebar_state()

    def _on_nav_tab_changed(self, index: int) -> None:
        if index != 2:
            self.sessions_view._hide_drawer()
        self.stacked_widget.setCurrentIndex(index)
        current_widget = self.stacked_widget.currentWidget()
        if hasattr(current_widget, "refresh"):
            current_widget.refresh()

    def handle_session_select_request(self, session_id: str) -> None:
        """
        Coordinates session target selection.
        Always opens TargetDevicesDialog allowing user to select which ESPs receive this session.
        """
        if not session_id:
            return

        connected_esps = (
            self.app.get_connected_esps()
            if hasattr(self.app, "get_connected_esps")
            else (self.app.serial_manager.get_connected_esps() if self.app.serial_manager else [])
        )

        display_name = self.app.session_service.get_session_display_name(session_id)

        if connected_esps:
            dialog = TargetDevicesDialog(
                session_id=session_id,
                session_title=display_name,
                connected_esps=connected_esps,
                parent=self,
            )
            if dialog.exec() == QDialog.DialogCode.Accepted:
                selected_ports = dialog.get_selected_ports()
                # Unbind any ESP previously running this session that was deselected
                for esp in connected_esps:
                    port = esp.get("port")
                    if port and esp.get("assigned_session_id") == session_id and port not in selected_ports:
                        self.app.unbind_session_from_device(port)
                if selected_ports:
                    self.app.provision_session_to_devices(session_id, selected_ports)
                self._refresh_all_views()
                self._sync_sidebar_state()
        else:
            self._refresh_all_views()
            self._sync_sidebar_state()

    def _on_unbind_session_from_all_requested(self, session_id: str) -> None:
        try:
            if hasattr(self.app, "unbind_session_from_all_devices"):
                self.app.unbind_session_from_all_devices(session_id)
            self._refresh_all_views()
            self._sync_sidebar_state()
        except Exception as e:
            logger.warning(f"Error handling unbind all for session {session_id}: {e}")

    def _on_sidebar_target_selected(self, session_id: str) -> None:
        self.handle_session_select_request(session_id)

    def _on_open_active_sessions_dialog(self) -> None:
        dialog = ActiveSessionsDialog(
            session_service=self.app.session_service,
            attendance_repo=self.app.attendance_repo,
            parent=self,
        )
        dialog.session_selected.connect(self.handle_session_select_request)
        dialog.session_stopped.connect(self._on_dialog_session_stopped)
        dialog.exec()

    def _on_unbind_session_requested(self, port: str) -> None:
        try:
            if hasattr(self.app, "unbind_session_from_device"):
                self.app.unbind_session_from_device(port)
            self._refresh_all_views()
            self._sync_sidebar_state()
        except Exception as e:
            logger.warning(f"Error handling unbind session request for {port}: {e}")

    def _on_dialog_session_stopped(self, session_id: str) -> None:
        try:
            self.app.session_service.end_session(session_id)
            self.main_view.refresh()
            self.sessions_view.refresh()
            self._sync_sidebar_state()
        except Exception as e:
            logger.warning(f"Error stopping session from dialog: {e}")

    def _on_sidebar_stop_current_session(self) -> None:
        sel_id = self.app.session_service.selected_session_id
        if sel_id:
            try:
                self.app.session_service.end_session(sel_id)
                self.main_view.refresh()
                self.sessions_view.refresh()
                self._sync_sidebar_state()
            except Exception as e:
                logger.warning(f"Error stopping current session from sidebar: {e}")

    def _on_disconnect_device_requested(self, port: str) -> None:
        logger.info(f"User requested disconnection of device: {port}")
        clean_p = port.replace("BLE:", "").strip()
        if hasattr(self.sidebar, "_connecting_devices"):
            self.sidebar._connecting_devices.discard(port)
            self.sidebar._connecting_devices.discard(clean_p)
        if hasattr(self.sidebar, "_connecting_esps"):
            self.sidebar._connecting_esps.discard(port)
            self.sidebar._connecting_esps.discard(clean_p)
        if hasattr(self.sidebar, "_connecting_phones"):
            self.sidebar._connecting_phones.discard(port)
            self.sidebar._connecting_phones.discard(clean_p)
        self.app.disconnect_device(port)
        self.main_view.refresh()
        self.sessions_view.refresh()
        self._sync_sidebar_state()

    def _on_connect_device_requested(self, address_or_port: str) -> None:
        logger.info(f"User requested connection to discovered device: {address_or_port}")
        if hasattr(self.app, "connect_device"):
            self.app.connect_device(address_or_port)
        elif hasattr(self.app, "connect_to_esp"):
            self.app.connect_to_esp(address_or_port)

    def _on_esp_discovery_updated(self, event: EspDiscoveryUpdatedEvent) -> None:
        disc_devs = getattr(event, "discovered_devices", None) or getattr(event, "discovered_esps", None) or []
        if hasattr(self.sidebar, "update_ready_devices"):
            self.sidebar.update_ready_devices(disc_devs)
        self.sidebar.update_discovered_esps(event.discovered_esps)
        if hasattr(event, "discovered_phones") and hasattr(self.sidebar, "update_discovered_phones"):
            self.sidebar.update_discovered_phones(event.discovered_phones)

    def _on_session_selected_from_view(self, session_id: str) -> None:
        self._sync_sidebar_state()
        self.sessions_view.refresh()

    def _on_classes_changed(self) -> None:
        self.main_view.refresh()
        self.sessions_view.refresh()

    def _on_sessions_changed(self) -> None:
        self.main_view.refresh()
        self._sync_sidebar_state()

    def _on_students_changed(self) -> None:
        self.main_view.refresh()
        self.attendance_view.refresh()
        self.sessions_view.refresh()

    def _on_attendances_changed(self) -> None:
        self.main_view.refresh()
        self.sessions_view.refresh()
        self.attendance_view.refresh()

    def _sync_sidebar_state(self) -> None:
        active = self.app.session_service.get_active_sessions()
        sel_id = self.app.session_service.selected_session_id
        sel_name = self.app.session_service.get_session_display_name(sel_id) if sel_id else None
        self.sidebar.update_active_sessions(active, sel_id, sel_name)
        has_serial = bool(self.app.serial_manager and getattr(self.app.serial_manager, "workers", None))
        has_ble = bool(getattr(self.app, "ble_manager", None) and getattr(self.app.ble_manager, "devices", None))
        if has_serial or has_ble:
            esps = self.app.get_connected_esps()
            self.sidebar.update_esp_devices(esps)
            phones = self.app.get_connected_phones()
            self.sidebar.update_phone_devices(phones)
            if hasattr(self.app, "get_discovered_devices") and hasattr(self.sidebar, "update_ready_devices"):
                self.sidebar.update_ready_devices(self.app.get_discovered_devices())
            elif hasattr(self.app, "get_discovered_phones") and hasattr(self.sidebar, "update_discovered_phones"):
                self.sidebar.update_discovered_phones(self.app.get_discovered_phones())

    # -------------------------------------------------------------------------
    # Reactive Event Bus Signal Handlers
    # -------------------------------------------------------------------------

    def _on_scan_received(self, event: ScanReceivedEvent) -> None:
        # 1. Update attendance table with live prepending
        self.attendance_view.on_live_scan(event)

        # 2. Update session drawer if open and session cards attendee count
        if not event.is_duplicate and not event.is_late_rejected:
            self.sessions_view.drawer.on_live_scan(
                session_id=event.session_id,
                student_name=event.student_name,
                serial_num=event.student_serial,
                scan_ts=event.scan_time,
            )
            self.sessions_view.on_live_scan(event.session_id)

        # 3. Update active session card scan counts on main dashboard
        self.main_view.refresh()

    def _on_session_started(self, event: SessionStartedEvent) -> None:
        self.main_view.refresh()
        self.sessions_view.refresh()
        self._sync_sidebar_state()

    def _on_session_ended(self, event: SessionEndedEvent) -> None:
        self.main_view.handle_session_ended(event.session_id)
        self.sessions_view.refresh()
        self._sync_sidebar_state()

    def _on_session_selected_event(self, event: SessionSelectedEvent) -> None:
        self.main_view.refresh()
        self.sessions_view.refresh()
        self._sync_sidebar_state()

    def _on_session_unselected_event(self, event: SessionUnselectedEvent) -> None:
        self.main_view.refresh()
        self.sessions_view.refresh()
        self._sync_sidebar_state()

    def _on_device_connection_changed(self, event: DeviceConnectionEvent) -> None:
        self.sidebar.update_device_status(
            device_name=event.device_name,
            is_connected=event.is_connected,
            port=event.port,
            device_id=getattr(event, "device_id", None),
            display_name=getattr(event, "display_name", None),
        )
        self.main_view.refresh()
        self.sessions_view.refresh()
        self._sync_sidebar_state()

    def _on_student_registered(self, event: StudentRegisteredEvent) -> None:
        self.students_view.refresh()

    def _on_sync_completed(self, event: SyncCompletedEvent) -> None:
        self.main_view.refresh()
        self.timetable_view.refresh()
        self.sessions_view.refresh()
        self.students_view.refresh()
        self.attendance_view.refresh()
        self._sync_sidebar_state()

    def _on_scans_dropped(self, event: ScansDroppedEvent) -> None:
        """Displays a warning dialog when scans or sync attendances are dropped."""
        dialog = DroppedScansDialog(
            source=event.source,
            dropped_items=event.dropped_items,
            device_label=event.device_label,
            parent=self,
        )
        dialog.exec()

    def closeEvent(self, event) -> None:
        """Ensures instant window close and clean shutdown of backend services."""
        self.hide()
        event.accept()
        logger.info("MainWindow closing. Terminating backend services...")
        self.app.stop()
        super().closeEvent(event)
