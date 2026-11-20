"""Modal dialog allowing the user to select an active session to assign when connecting an ESP32."""

import datetime
import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from backend.core.events import EventBus, SessionEndedEvent
from backend.services.session_service import SessionService
from backend.ui.styles import (
    COLOR_ACCENT_GREEN,
    COLOR_BG_DARK,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)


class ClickableOptionCard(QFrame):
    """Option row container that activates its radio button when clicked anywhere on the card."""

    def __init__(self, radio_button: QRadioButton, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.radio_button = radio_button
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.register_child_events(self.radio_button)
        self.radio_button.toggled.connect(self._sync_selected_state)
        self._sync_selected_state()

    def register_child_events(self, widget: QWidget) -> None:
        """Registers a child widget so clicking it activates this option."""
        widget.installEventFilter(self)
        widget.setCursor(Qt.CursorShape.PointingHandCursor)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            if hasattr(event, "button") and event.button() == Qt.MouseButton.LeftButton:
                if not self.radio_button.isChecked():
                    self.radio_button.setChecked(True)
                if watched == self.radio_button:
                    return False
                return True
        return super().eventFilter(watched, event)

    def _sync_selected_state(self, *args) -> None:
        if self.radio_button.isChecked():
            self.setStyleSheet("""
                QFrame {
                    background-color: #202b23;
                    border: 1.5px solid #10b981;
                    border-radius: 6px;
                }
                QFrame:hover {
                    background-color: #24352a;
                    border-color: #34d399;
                }
            """)
        else:
            self.setStyleSheet("""
                QFrame {
                    background-color: #222222;
                    border: 1px solid #2e2e2e;
                    border-radius: 6px;
                }
                QFrame:hover {
                    background-color: #282828;
                    border-color: #3b82f6;
                }
            """)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.radio_button.setChecked(True)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.radio_button.setChecked(True)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class ConnectEspSessionDialog(QDialog):
    """
    Dialog opened when clicking to connect an ESP32 while active sessions exist.
    Allows user to select which active session to assign to the ESP on connection,
    or choose 'None (Connect as Idle)'.
    Reactively prunes expired or stopped sessions in real time.
    """

    def __init__(
        self,
        address_or_port: str,
        device_name: str,
        session_service: SessionService,
        event_bus: Optional[EventBus] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.address_or_port = address_or_port
        self.device_name = device_name
        self.session_service = session_service
        self.event_bus = event_bus

        self.setWindowTitle("Connect ESP32 - Assign Session")
        self.setModal(True)
        self.setMinimumWidth(480)
        self.setMinimumHeight(380)
        self.resize(520, 420)

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
        """)

        self.button_group = QButtonGroup(self)
        self.button_group.setExclusive(True)

        self.session_cards: Dict[str, QFrame] = {}
        self.countdown_labels: Dict[str, QLabel] = {}
        self.session_data_map: Dict[str, Dict[str, Any]] = {}

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(14)

        # Header
        header_vbox = QVBoxLayout()
        header_vbox.setSpacing(2)
        header_vbox.setContentsMargins(0, 0, 0, 0)

        header_title = QLabel(f"Connect to {self.device_name}")
        header_title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; margin: 0px; padding: 0px;")
        header_vbox.addWidget(header_title)

        addr_str = f"Device Address / Port: {self.address_or_port}"
        addr_lbl = QLabel(addr_str)
        addr_lbl.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_MUTED}; margin: 0px; padding: 0px;")
        header_vbox.addWidget(addr_lbl)
        main_layout.addLayout(header_vbox)

        subtitle = QLabel("Select an active session to assign to this reader upon connection:")
        subtitle.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY};")
        main_layout.addWidget(subtitle)

        # Scroll Area for Options
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: 1px solid #2e2e2e; border-radius: 6px; background-color: #181818; }")
        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.c_layout = QVBoxLayout(self.container)
        self.c_layout.setContentsMargins(10, 10, 10, 10)
        self.c_layout.setSpacing(8)

        self.radio_style = f"""
            QRadioButton {{
                font-size: 12px;
                font-weight: 600;
                color: {COLOR_TEXT_PRIMARY};
                spacing: 8px;
            }}
            QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 8px;
                border: 2px solid #6b7280;
                background-color: transparent;
            }}
            QRadioButton::indicator:hover {{
                border-color: #3b82f6;
            }}
            QRadioButton::indicator:checked {{
                border: 2px solid #10b981;
                background-color: #10b981;
            }}
        """

        # 1. 'None (Connect as Idle)' Card (Default)
        self.none_radio = QRadioButton("None (Connect as Idle)")
        self.none_radio.setChecked(True)
        self.none_radio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.none_radio.setStyleSheet(self.radio_style)
        self.button_group.addButton(self.none_radio, 0)

        self.none_card = ClickableOptionCard(self.none_radio)
        none_layout = QHBoxLayout(self.none_card)
        none_layout.setContentsMargins(12, 10, 12, 10)
        none_layout.setSpacing(10)
        none_layout.addWidget(self.none_radio)
        none_layout.addStretch()

        idle_badge = QLabel("IDLE")
        idle_badge.setStyleSheet("""
            background-color: #262626;
            color: #9ca3af;
            font-size: 9px;
            font-weight: 700;
            padding: 2px 6px;
            border-radius: 3px;
            border: 1px solid #3c3c3c;
        """)
        self.none_card.register_child_events(idle_badge)
        none_layout.addWidget(idle_badge)
        self.c_layout.addWidget(self.none_card)

        # 2. Populate Active Sessions
        active_sessions = self.session_service.get_active_sessions() if self.session_service else []
        now = int(time.time())

        for idx, s in enumerate(active_sessions, start=1):
            sid = s.get("session_id", "")
            end_ts = s.get("scheduled_end", 0)
            if end_ts <= now:
                continue

            self.session_data_map[sid] = s

            title_text = s.get("display_title") or f"Session {sid[:8]}"
            radio = QRadioButton(title_text)
            radio.setProperty("session_id", sid)
            radio.setCursor(Qt.CursorShape.PointingHandCursor)
            radio.setStyleSheet(self.radio_style)
            self.button_group.addButton(radio, idx)

            card = ClickableOptionCard(radio)
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(12, 10, 12, 10)
            card_layout.setSpacing(10)
            card_layout.addWidget(radio)
            card_layout.addStretch()

            # Countdown badge
            rem = max(0, end_ts - now)
            hours = rem // 3600
            mins = (rem % 3600) // 60
            cnt_text = f"⏱ {hours:02d}h {mins:02d}m remaining"
            cnt_lbl = QLabel(cnt_text)
            cnt_lbl.setStyleSheet("""
                background-color: #1e3a5f;
                color: #93c5fd;
                font-size: 10px;
                font-weight: 600;
                padding: 2px 6px;
                border-radius: 3px;
                border: 1px solid #2563eb;
            """)
            card.register_child_events(cnt_lbl)
            card_layout.addWidget(cnt_lbl)

            self.session_cards[sid] = card
            self.countdown_labels[sid] = cnt_lbl
            self.c_layout.addWidget(card)

        self.c_layout.addStretch()
        scroll.setWidget(self.container)
        main_layout.addWidget(scroll)

        # Bottom Action Buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2a2a2a;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: 600;
                color: #cccccc;
            }
            QPushButton:hover {
                background-color: #383838;
                color: #ffffff;
            }
        """)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        connect_btn = QPushButton("Connect")
        connect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        connect_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #064e3b;
                border: 1px solid #059669;
                border-radius: 6px;
                padding: 6px 18px;
                font-size: 12px;
                font-weight: 600;
                color: {COLOR_ACCENT_GREEN};
            }}
            QPushButton:hover {{
                background-color: #047857;
                color: #ffffff;
            }}
        """)
        connect_btn.clicked.connect(self.accept)
        btn_row.addWidget(connect_btn)

        main_layout.addLayout(btn_row)

        # 1-second Countdown & Expiration Timer
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start()

        # Subscribe to SessionEndedEvent if event bus is available
        if self.event_bus:
            self.event_bus.subscribe(SessionEndedEvent, self._on_session_ended_event)

    def _on_tick(self) -> None:
        """Periodic tick updating countdowns and pruning expired sessions."""
        now = int(time.time())
        expired_ids = []

        for sid, s in self.session_data_map.items():
            end_ts = s.get("scheduled_end", 0)
            if now >= end_ts:
                expired_ids.append(sid)
            else:
                rem = max(0, end_ts - now)
                hours = rem // 3600
                mins = (rem % 3600) // 60
                cnt_lbl = self.countdown_labels.get(sid)
                if cnt_lbl:
                    cnt_lbl.setText(f"⏱ {hours:02d}h {mins:02d}m remaining")

        for sid in expired_ids:
            self._remove_session_card(sid)

    def _on_session_ended_event(self, event: SessionEndedEvent) -> None:
        """Invoked when a session is closed/ended elsewhere; safely removes it via Qt timer."""
        sid = getattr(event, "session_id", None)
        if sid and sid in self.session_data_map:
            QTimer.singleShot(0, lambda s=sid: self._remove_session_card(s))

    def _remove_session_card(self, session_id: str) -> None:
        """Removes a session card from the dialog and resets selection to None if it was checked."""
        card = self.session_cards.pop(session_id, None)
        self.countdown_labels.pop(session_id, None)
        self.session_data_map.pop(session_id, None)

        if card:
            # Check if this card's radio button was checked
            for btn in self.button_group.buttons():
                if btn.property("session_id") == session_id:
                    if btn.isChecked():
                        self.none_radio.setChecked(True)
                    self.button_group.removeButton(btn)
                    break
            card.hide()
            self.c_layout.removeWidget(card)
            card.deleteLater()

    def get_selected_session_id(self) -> Optional[str]:
        """
        Returns the session_id of the selected active session, or None
        if 'None (Connect as Idle)' was chosen.
        """
        checked_btn = self.button_group.checkedButton()
        if not checked_btn or checked_btn == self.none_radio:
            return None
        return checked_btn.property("session_id")

    def closeEvent(self, event) -> None:
        self._cleanup()
        super().closeEvent(event)

    def reject(self) -> None:
        self._cleanup()
        super().reject()

    def accept(self) -> None:
        self._cleanup()
        super().accept()

    def _cleanup(self) -> None:
        if hasattr(self, "timer") and self.timer.isActive():
            self.timer.stop()
        if self.event_bus:
            try:
                self.event_bus.unsubscribe(SessionEndedEvent, self._on_session_ended_event)
            except Exception:
                pass
