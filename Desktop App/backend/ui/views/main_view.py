"""Main Dashboard View: Selected Session Banner, Active Sessions Carousel, and Recommendations."""

import datetime
import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from backend.services.attendance_service import AttendanceService
from backend.services.session_service import SessionService
from backend.services.timetable_service import TimetableService
from backend.ui.styles import (
    COLOR_ACCENT_BLUE,
    COLOR_ACCENT_GREEN,
    COLOR_ACCENT_ORANGE,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)
from backend.ui.views.sessions_view import DurationSpinBox, NewSessionDialog


class ActiveSessionCard(QFrame):
    """Visual card representing a single active session in the horizontal carousel."""

    clicked = Signal(str)
    stop_session_requested = Signal(str)

    def __init__(
        self,
        session_data: Dict[str, Any],
        is_selected: bool,
        scan_count: int = 0,
        parent: Optional[QWidget] = None,
        width: Optional[int] = 270,
    ):
        super().__init__(parent)
        self.setObjectName("activeSessionCard")
        self.session_data = session_data
        self.session_id = session_data["session_id"]
        self.is_selected = is_selected
        self.color = session_data.get("color") or "#2563eb"
        self.scan_count = scan_count
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if width is not None:
            self.setFixedWidth(width)
        else:
            self.setMinimumWidth(260)
        self.setFixedHeight(125)

        self._apply_style()

        main_h_layout = QHBoxLayout(self)
        main_h_layout.setContentsMargins(10, 10, 10, 10)
        main_h_layout.setSpacing(10)

        # Internal Accent Stripe Bar (Inside the outer highlight)
        self.accent_bar = QFrame()
        self.accent_bar.setFixedWidth(5)
        self.accent_bar.setStyleSheet(f"""
            background-color: {self.color};
            border-radius: 2px;
            border: none;
        """)
        main_h_layout.addWidget(self.accent_bar)

        content_layout = QVBoxLayout()
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(4)

        # Top row: Only neutral class type badge (no ACTIVE, ENDED, or SELECTED text badges)
        top_row = QHBoxLayout()
        top_row.setSpacing(6)

        badge_style = """
            background-color: #2d2d2d;
            color: #ffffff;
            font-size: 10px;
            font-weight: 700;
            padding: 2px 6px;
            border-radius: 4px;
            border: 1px solid #3c3c3c;
        """

        class_type_str = session_data.get("class_type") or "Session"
        if not session_data.get("class_type"):
            title_full = session_data.get("display_title", "")
            if "Course" in title_full:
                class_type_str = "Course"
            elif "Lab" in title_full:
                class_type_str = "Lab"
            elif "Seminar" in title_full:
                class_type_str = "Seminar"

        type_badge = QLabel(class_type_str.upper())
        type_badge.setStyleSheet(badge_style)
        top_row.addWidget(type_badge)
        top_row.addStretch()
        content_layout.addLayout(top_row)

        # Clean subject name without trailing type string
        raw_name = session_data.get("subject_name")
        if not raw_name:
            raw_title = session_data.get("display_title", "Session")
            raw_name = raw_title.split("-")[0].replace("Course", "").replace("Lab", "").replace("Seminar", "").strip()

        subject_label = QLabel(raw_name)
        subject_label.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        subject_label.setWordWrap(True)
        content_layout.addWidget(subject_label)

        # Room, set duration, and dynamic time remaining
        self.info_lbl = QLabel()
        self.info_lbl.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        content_layout.addWidget(self.info_lbl)
        self.update_countdown(int(time.time()))

        content_layout.addStretch()

        # Bottom row: Start time, scan count, and 'Stop session' button
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(6)

        start_ts = session_data.get("started_at", int(time.time()))
        start_str = datetime.datetime.fromtimestamp(start_ts).strftime("%I:%M %p")
        time_lbl = QLabel(f"Started {start_str}")
        time_lbl.setStyleSheet(f"font-size: 10px; color: {COLOR_TEXT_MUTED}; border: none; background: transparent;")

        scan_lbl = QLabel(f"👥 {self.scan_count}")
        scan_lbl.setStyleSheet(f"font-size: 10px; font-weight: 600; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")

        stop_btn = QPushButton("Stop session")
        stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        stop_btn.setStyleSheet("""
            QPushButton {
                background-color: #241416;
                border: 1px solid #7f1d1d;
                border-radius: 6px;
                padding: 3px 8px;
                color: #f87171;
                font-size: 10px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #450a0a;
                border-color: #dc2626;
                color: #ffffff;
            }
        """)
        stop_btn.clicked.connect(lambda ch=False, sid=self.session_id: self.stop_session_requested.emit(sid))

        self.stop_btn = stop_btn
        bottom_row.addWidget(time_lbl)
        bottom_row.addStretch()
        bottom_row.addWidget(scan_lbl)
        bottom_row.addWidget(self.stop_btn)
        content_layout.addLayout(bottom_row)


        main_h_layout.addLayout(content_layout)

    def update_countdown(self, now: int) -> None:
        """Calculates and updates remaining hours and minutes dynamically, including set duration."""
        room_str = self.session_data.get("class_room", "")
        start_ts = self.session_data.get("started_at", now)
        scheduled_end = self.session_data.get("scheduled_end", 0)

        set_hours = self.session_data.get("set_hours")
        if not set_hours:
            set_hours = max(1, int(round((scheduled_end - start_ts) / 3600)))

        rem = max(0, scheduled_end - now)
        hours = rem // 3600
        mins = (rem % 3600) // 60
        if hours > 0:
            rem_str = f"{hours}h {mins:02d}m remaining"
        else:
            rem_str = f"{mins}m remaining"

        room_prefix = f"Room {room_str}  •  " if room_str else ""
        self.info_lbl.setText(f"{room_prefix}Set: {set_hours}h  •  ⏳ {rem_str}")

    def _apply_style(self) -> None:
        if self.is_selected:
            # Green outer highlight is the sole indicator of selection
            self.setStyleSheet("""
                QFrame#activeSessionCard {
                    background-color: #222222;
                    border: 1.5px solid #10b981;
                    border-radius: 8px;
                }
            """)
        else:
            self.setStyleSheet("""
                QFrame#activeSessionCard {
                    background-color: #222222;
                    border: 1px solid #2e2e2e;
                    border-radius: 8px;
                }
                QFrame#activeSessionCard:hover {
                    border-color: #3b82f6;
                    background-color: #282828;
                }
            """)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.session_id)
        super().mousePressEvent(event)


class MainView(QWidget):
    """
    Main Dashboard View:
    - Selected Session Banner (outer green highlight only, child labels unbordered).
    - Active Sessions Carousel with '+ New Session' button in header.
    - Active cards show clean subject names, neutral type badges, Room, set duration, and dynamic hours & minutes remaining.
    - 'Stop session' button on every active session card in the carousel.
    - Recommended Classes with neutral badges and '+ New Session' button.
    """

    session_selected_requested = Signal(str)

    def __init__(
        self,
        session_service: SessionService,
        attendance_service: AttendanceService,
        timetable_service: TimetableService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.session_service = session_service
        self.attendance_service = attendance_service
        self.timetable_service = timetable_service
        self.active_cards: List[ActiveSessionCard] = []

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 20, 24, 20)
        main_layout.setSpacing(18)

        # ---------------------------------------------------------------------
        # 1. Top Currently Selected Session Banner (ID selector protects child labels)
        # ---------------------------------------------------------------------
        self.banner_frame = QFrame()
        self.banner_frame.setObjectName("selectedSessionBanner")
        self.banner_frame.setStyleSheet("""
            QFrame#selectedSessionBanner {
                background-color: #222222;
                border: 1px solid #2e2e2e;
                border-radius: 8px;
            }
        """)
        banner_layout = QVBoxLayout(self.banner_frame)
        banner_layout.setContentsMargins(14, 10, 14, 10)
        banner_layout.setSpacing(4)

        top_banner_row = QHBoxLayout()

        self.banner_title_label = QLabel("Currently Selected Session: None")
        self.banner_title_label.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")

        self.banner_countdown_label = QLabel("00h 00m")
        self.banner_countdown_label.setStyleSheet("""
            background-color: #2d2d2d;
            color: #93c5fd;
            font-size: 11px;
            font-weight: 700;
            padding: 3px 8px;
            border-radius: 4px;
            border: none;
        """)

        top_banner_row.addWidget(self.banner_title_label)
        top_banner_row.addStretch()
        top_banner_row.addWidget(self.banner_countdown_label)
        banner_layout.addLayout(top_banner_row)

        self.banner_subtitle_label = QLabel(datetime.date.today().strftime("%A, %B %d, %Y"))
        self.banner_subtitle_label.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        banner_layout.addWidget(self.banner_subtitle_label)

        main_layout.addWidget(self.banner_frame)

        # ---------------------------------------------------------------------
        # 2. Active Sessions Carousel with '+ New Session' Button in Header
        # ---------------------------------------------------------------------
        active_header_layout = QHBoxLayout()
        active_title = QLabel("Active Sessions")
        active_title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        active_sub = QLabel("(Click a session to select it as the currently active one)")
        active_sub.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_MUTED}; margin-left: 8px;")
        active_header_layout.addWidget(active_title)
        active_header_layout.addWidget(active_sub)
        active_header_layout.addStretch()

        self.new_session_btn = QPushButton("+ New Session")
        self.new_session_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_session_btn.setStyleSheet("""
            QPushButton {
                background-color: #064e3b;
                border: 1px solid #059669;
                border-radius: 6px;
                padding: 6px 14px;
                color: #6ee7b7;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #047857;
                border-color: #10b981;
                color: #ffffff;
            }
        """)
        self.new_session_btn.clicked.connect(self._open_new_session_dialog)
        active_header_layout.addWidget(self.new_session_btn)

        main_layout.addLayout(active_header_layout)

        self.active_scroll = QScrollArea()
        self.active_scroll.setFixedHeight(155)
        self.active_scroll.setWidgetResizable(True)
        self.active_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.active_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.active_scroll.setStyleSheet("""
            QScrollArea {
                background-color: #181818;
                border: 1px solid #2e2e2e;
                border-radius: 8px;
            }
        """)

        self.active_container = QWidget()
        self.active_container.setStyleSheet("background: transparent;")
        self.active_cards_layout = QHBoxLayout(self.active_container)
        self.active_cards_layout.setContentsMargins(12, 12, 12, 12)
        self.active_cards_layout.setSpacing(12)
        self.active_cards_layout.addStretch()
        self.active_scroll.setWidget(self.active_container)

        main_layout.addWidget(self.active_scroll)

        # ---------------------------------------------------------------------
        # 3. Recommended Classes to Start a Session
        # ---------------------------------------------------------------------
        rec_header_layout = QHBoxLayout()
        rec_title = QLabel("Recommended Classes to Start a Session")
        rec_title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        rec_header_layout.addWidget(rec_title)
        rec_header_layout.addStretch()

        self.rec_search_box = QLineEdit()
        self.rec_search_box.setPlaceholderText("Search sessions")
        self.rec_search_box.setFixedWidth(200)
        self.rec_search_box.textChanged.connect(self._filter_recommendations)
        rec_header_layout.addWidget(self.rec_search_box)
        main_layout.addLayout(rec_header_layout)

        self.rec_scroll = QScrollArea()
        self.rec_scroll.setWidgetResizable(True)
        self.rec_scroll.setStyleSheet("""
            QScrollArea {
                background-color: #181818;
                border: 1px solid #2e2e2e;
                border-radius: 8px;
            }
        """)

        self.rec_container = QWidget()
        self.rec_container.setStyleSheet("background: transparent;")
        self.rec_layout = QVBoxLayout(self.rec_container)
        self.rec_layout.setContentsMargins(14, 14, 14, 14)
        self.rec_layout.setSpacing(10)
        self.rec_layout.addStretch()
        self.rec_scroll.setWidget(self.rec_container)

        main_layout.addWidget(self.rec_scroll)

        # Real-time countdown timer (ticks every second to update banner & active cards)
        self.countdown_timer = QTimer(self)
        self.countdown_timer.setInterval(1000)
        self.countdown_timer.timeout.connect(self._update_countdown)
        self.countdown_timer.start()

        self.refresh()

    def refresh(self) -> None:
        """Full re-query and rebuild of banner, active carousel, and suggestions."""
        self._refresh_banner()
        self._refresh_active_sessions()
        self._refresh_recommendations()

    def _open_new_session_dialog(self) -> None:
        """Opens dialog to start a new attendance session directly from the Main Dashboard."""
        classes = self.session_service.class_repo.get_all(include_deleted=False)
        if not classes:
            QMessageBox.information(
                self,
                "No Classes Available",
                "Please add at least one class in the Classes Timetable tab before starting a session.",
            )
            return

        dialog = NewSessionDialog(self.session_service, self)
        if dialog.exec() == QMessageBox.DialogCode.Accepted:
            self.refresh()
            if self.session_service.selected_session_id:
                self.session_selected_requested.emit(self.session_service.selected_session_id)

    def _refresh_banner(self) -> None:
        sel_id = self.session_service.selected_session_id
        if sel_id:
            title = self.session_service.get_session_display_name(sel_id)
            self.banner_title_label.setText(f"Currently Selected Session: {title}")
            # Target ID specifically so child labels never inherit border
            self.banner_frame.setStyleSheet("""
                QFrame#selectedSessionBanner {
                    background-color: #222222;
                    border: 1.5px solid #10b981;
                    border-radius: 8px;
                }
            """)
        else:
            self.banner_title_label.setText("Currently Selected Session: None")
            self.banner_countdown_label.setText("00h 00m")
            self.banner_frame.setStyleSheet("""
                QFrame#selectedSessionBanner {
                    background-color: #222222;
                    border: 1px solid #2e2e2e;
                    border-radius: 8px;
                }
            """)
        self._update_countdown()

    def _update_countdown(self) -> None:
        now = int(time.time())

        # Update countdown on top banner
        sel_id = self.session_service.selected_session_id
        if not sel_id:
            self.banner_countdown_label.setText("00h 00m")
        else:
            session = self.session_service.session_repo.get_by_id(sel_id)
            if not session or not session.is_active:
                self.banner_countdown_label.setText("Ended")
            else:
                rem = max(0, session.scheduled_end - now)
                hours = rem // 3600
                mins = (rem % 3600) // 60
                self.banner_countdown_label.setText(f"{hours:02d}h {mins:02d}m remaining")

        # Update remaining time on all active cards in carousel & detect expiration
        has_expired = False
        for card in self.active_cards:
            if card.session_data.get("scheduled_end", 0) <= now:
                has_expired = True
            else:
                card.update_countdown(now)

        if has_expired:
            self.refresh()

    def _refresh_active_sessions(self) -> None:
        self.active_cards = []
        while self.active_cards_layout.count() > 1:
            item = self.active_cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        active_list = self.session_service.get_active_sessions()
        sel_id = self.session_service.selected_session_id

        if not active_list:
            lbl = QLabel("No active sessions currently running.")
            lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; font-style: italic;")
            self.active_cards_layout.insertWidget(0, lbl)
            return

        for idx, s in enumerate(active_list):
            sid = s["session_id"]
            attendances = self.attendance_service.attendance_repo.get_by_session(sid)
            is_sel = (sid == sel_id)
            card = ActiveSessionCard(s, is_selected=is_sel, scan_count=len(attendances))
            card.clicked.connect(self._on_card_clicked)
            card.stop_session_requested.connect(self._on_stop_session)
            self.active_cards.append(card)
            self.active_cards_layout.insertWidget(idx, card)

    def _on_card_clicked(self, session_id: str) -> None:
        self.session_selected_requested.emit(session_id)
        if self.parent() is None:
            self.session_service.select_session(session_id)
            self.refresh()

    def _on_stop_session(self, session_id: str) -> None:
        self.session_service.end_session(session_id)
        if self.session_service.selected_session_id:
            self.session_selected_requested.emit(self.session_service.selected_session_id)
        else:
            self.session_selected_requested.emit("")
        QTimer.singleShot(0, self.refresh)


    def handle_session_ended(self, ended_session_id: str) -> None:
        """
        Called when a session has ended. Refreshes the dashboard and updates selection banner.
        """
        if self.session_service.selected_session_id:
            self.session_selected_requested.emit(self.session_service.selected_session_id)
        else:
            self.session_selected_requested.emit("")
        self.refresh()



    def _refresh_recommendations(self) -> None:
        while self.rec_layout.count() > 1:
            item = self.rec_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        suggestions = self.timetable_service.suggest_upcoming_classes(tolerance_hours=2.0)
        if not suggestions:
            lbl = QLabel("No scheduled classes upcoming for the current time.")
            lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; font-style: italic;")
            self.rec_layout.insertWidget(0, lbl)
            return

        filter_txt = self.rec_search_box.text().strip().lower()

        badge_style = """
            background-color: #2d2d2d;
            color: #ffffff;
            font-size: 10px;
            font-weight: 700;
            padding: 2px 6px;
            border-radius: 4px;
            border: 1px solid #3c3c3c;
        """

        for idx, c in enumerate(suggestions):
            name = c.get("subject_name", "")
            if filter_txt and filter_txt not in name.lower():
                continue

            class_color = c.get("color") or "#2563eb"

            row_frame = QFrame()
            row_frame.setStyleSheet(f"""
                QFrame {{
                    background-color: #222222;
                    border: 1px solid #2e2e2e;
                    border-left: 5px solid {class_color};
                    border-radius: 6px;
                }}
                QFrame:hover {{
                    border-color: #3b82f6;
                    border-left: 5px solid {class_color};
                    background-color: #282828;
                }}
            """)
            r_layout = QHBoxLayout(row_frame)
            r_layout.setContentsMargins(12, 6, 12, 6)
            r_layout.setSpacing(10)

            # Details displayed horizontally: pure subject name + neutral type badge
            name_lbl = QLabel(name)
            name_lbl.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")

            type_badge = QLabel(c.get("class_type", "course").upper())
            type_badge.setStyleSheet(badge_style)

            bullet_lbl = QLabel("•")
            bullet_lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; border: none; background: transparent;")

            details_lbl = QLabel(f"{c.get('day_name', '')} {c.get('start_time_str', '')} • Room {c.get('class_room', '')} • {c.get('week_parity', '').capitalize()} Weeks")
            details_lbl.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")

            r_layout.addWidget(name_lbl)
            r_layout.addWidget(type_badge)
            r_layout.addWidget(bullet_lbl)
            r_layout.addWidget(details_lbl)
            r_layout.addStretch()

            # Duration Spinbox (1h to 100h, typed or scrolled, with standard duration default)
            dur_lbl = QLabel("Duration:")
            dur_lbl.setStyleSheet("border: none; background: transparent; padding: 0px; color: #94a3b8; font-size: 11px;")
            r_layout.addWidget(dur_lbl)

            dur_spin = DurationSpinBox()
            dur_spin.setValue(int(round(c.get("standard_duration_hours", 2.0))))
            r_layout.addWidget(dur_spin)

            # Action Button renamed to '+ New Session' in distinct styled box
            start_btn = QPushButton("+ New Session")
            start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            start_btn.setStyleSheet("""
                QPushButton {
                    background-color: #064e3b;
                    border: 1px solid #059669;
                    border-radius: 6px;
                    padding: 5px 14px;
                    color: #6ee7b7;
                    font-size: 11px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #047857;
                    border-color: #10b981;
                    color: #ffffff;
                }
                QPushButton:pressed {
                    background-color: #065f46;
                }
            """)
            class_id = c["class_id"]
            start_btn.clicked.connect(
                lambda ch=False, cid=class_id, spin=dur_spin: self._on_start_recommended_session(cid, spin.value())
            )
            r_layout.addWidget(start_btn)

            self.rec_layout.insertWidget(idx, row_frame)

    def _filter_recommendations(self) -> None:
        self._refresh_recommendations()

    def _on_start_recommended_session(self, class_id: str, duration_hours: float = 2.0) -> None:
        session = self.session_service.start_session(class_id=class_id, duration_hours=float(duration_hours))
        self.session_selected_requested.emit(self.session_service.selected_session_id or session.session_id)
        self.refresh()
