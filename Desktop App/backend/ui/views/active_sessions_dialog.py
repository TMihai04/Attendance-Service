"""Modal dialog displaying active sessions ordered by end timestamp ASC."""

import time
from typing import Any, Dict, List, Optional
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QWidget,
    QFrame,
)
from backend.ui.styles import (
    COLOR_BG_DARK,
    COLOR_BG_CARD,
    COLOR_BORDER,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
    COLOR_TEXT_MUTED,
)
from backend.ui.views.main_view import ActiveSessionCard


class ActiveSessionsDialog(QDialog):
    """
    Modal dialog displaying all active sessions ordered by scheduled_end ASC.
    Allows user to select a session as the target session (closes dialog)
    or stop any running session.
    """

    session_selected = Signal(str)
    session_stopped = Signal(str)

    def __init__(
        self,
        session_service,
        attendance_repo,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.session_service = session_service
        self.attendance_repo = attendance_repo

        self.setWindowTitle("Active Sessions")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.setMinimumHeight(420)
        self.resize(460, 500)

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(12)

        # Header Row
        header_row = QHBoxLayout()
        header_title = QLabel("Active Sessions")
        header_title.setStyleSheet(f"""
            font-size: 16px;
            font-weight: 700;
            color: {COLOR_TEXT_PRIMARY};
        """)
        header_row.addWidget(header_title)
        header_row.addStretch()

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(28, 28)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: none;
                color: {COLOR_TEXT_MUTED};
                font-size: 14px;
                font-weight: 700;
                border-radius: 14px;
            }}
            QPushButton:hover {{
                background-color: #2e2e2e;
                color: {COLOR_TEXT_PRIMARY};
            }}
        """)
        close_btn.clicked.connect(self.reject)
        header_row.addWidget(close_btn)
        main_layout.addLayout(header_row)

        subtitle = QLabel("Ordered by soonest end time. Click a card to assign it to connected ESPs.")
        subtitle.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY}; margin-bottom: 4px;")
        main_layout.addWidget(subtitle)

        # Scroll Area for Session Cards
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet(f"""
            QScrollArea {{
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                background-color: {COLOR_BG_CARD};
            }}
        """)

        self.cards_container = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(12, 12, 12, 12)
        self.cards_layout.setSpacing(10)
        self.scroll_area.setWidget(self.cards_container)
        main_layout.addWidget(self.scroll_area)

        # Bottom Close Button
        bottom_row = QHBoxLayout()
        bottom_row.addStretch()
        bottom_close = QPushButton("Close")
        bottom_close.setCursor(Qt.CursorShape.PointingHandCursor)
        bottom_close.setStyleSheet(f"""
            QPushButton {{
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 6px 16px;
                color: {COLOR_TEXT_PRIMARY};
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: #383838;
                border-color: #4c4c4c;
            }}
        """)
        bottom_close.clicked.connect(self.reject)
        bottom_row.addWidget(bottom_close)
        main_layout.addLayout(bottom_row)

        # Countdown Timer (1-second tick)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start()

        self.cards: List[ActiveSessionCard] = []
        self.refresh()

    def refresh(self) -> None:
        """Reloads active sessions sorted by scheduled_end ASC and rebuilds cards."""
        # Clear existing cards
        while self.cards_layout.count() > 0:
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.cards.clear()

        # Fetch active sessions and order by scheduled_end ASC
        active_sessions = self.session_service.get_active_sessions()
        active_sessions.sort(key=lambda s: s.get("scheduled_end", 0))

        if not active_sessions:
            empty_lbl = QLabel("No active sessions currently running.")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px; font-style: italic; padding: 40px 0;")
            self.cards_layout.addWidget(empty_lbl)
            return

        now = int(time.time())

        for s in active_sessions:
            sid = s["session_id"]
            attendances = self.attendance_repo.get_by_session(sid)
            scan_cnt = len(attendances)

            # In multi-ESP mode, sessions are independent between devices without desktop-level selection highlight
            card = ActiveSessionCard(
                session_data=s,
                is_selected=False,
                scan_count=scan_cnt,
                width=None,
            )
            card.clicked.connect(self._on_card_clicked)
            card.stop_session_requested.connect(self._on_stop_requested)
            self.cards_layout.addWidget(card)
            self.cards.append(card)

        self.cards_layout.addStretch()

    def _on_tick(self) -> None:
        now = int(time.time())
        for c in self.cards:
            c.update_countdown(now)

    def _on_card_clicked(self, session_id: str) -> None:
        self.session_selected.emit(session_id)
        self.accept()

    def _on_stop_requested(self, session_id: str) -> None:
        self.session_stopped.emit(session_id)
        # Re-query remaining active sessions
        active = self.session_service.get_active_sessions()
        if not active:
            self.accept()
        else:
            self.refresh()
