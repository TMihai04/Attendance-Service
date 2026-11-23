"""Sessions Manager View with separate search inputs, single-click toggle attendance drawer, and New Session creation."""

import csv
import datetime
import os
import re
import time
from typing import Any, Dict, List, Optional, Set

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QIntValidator, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.database.models import ClassModel, ClassSessionModel
from backend.core.time_utils import hours_since_monday_to_display
from backend.services.attendance_service import AttendanceService
from backend.services.session_service import SessionService
from backend.services.student_service import StudentService
from backend.ui.styles import (
    COLOR_ACCENT_BLUE,
    COLOR_ACCENT_GREEN,
    COLOR_ACCENT_ORANGE,
    COLOR_ACCENT_RED,
    COLOR_BG_DARK,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)


class DurationSpinBox(QSpinBox):
    """Custom spinbox supporting 1-100 hours with direct keyboard typing, pure numeric editing, and 'hour'/'hours' display."""

    def __init__(self, parent: Optional[QWidget] = None):
        self._is_editing = False
        super().__init__(parent)
        self.setRange(1, 100)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("""
            QSpinBox {
                background-color: #252526;
                color: #f1f1f1;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11px;
                font-weight: 600;
                min-width: 90px;
            }
            QSpinBox:focus {
                border-color: #3b82f6;
            }
            QSpinBox::up-button, QSpinBox::down-button {
                background-color: #2a2a2a;
                border: 1px solid #3c3c3c;
                width: 16px;
            }
            QSpinBox::up-button:hover, QSpinBox::down-button:hover {
                background-color: #3b82f6;
            }
        """)
        le = self.lineEdit()
        le.setValidator(QIntValidator(1, 100, self))
        le.installEventFilter(self)

    def textFromValue(self, val: int) -> str:
        if getattr(self, "_is_editing", False):
            return str(val)
        return f"{val} hour" if val == 1 else f"{val} hours"

    def valueFromText(self, text: str) -> int:
        m = re.search(r"\d+", text)
        if m:
            val = int(m.group())
            return max(1, min(100, val))
        return self.value()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._enter_edit_mode()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._exit_edit_mode()

    def _enter_edit_mode(self):
        self._is_editing = True
        self.lineEdit().setText(str(self.value()))
        self.lineEdit().selectAll()

    def _exit_edit_mode(self):
        self._is_editing = False
        val = self.valueFromText(self.lineEdit().text())
        self.setValue(val)
        self.lineEdit().setText(self.textFromValue(self.value()))
        self.lineEdit().deselect()

    def eventFilter(self, obj, event):
        if obj == self.lineEdit():
            if event.type() in (QEvent.Type.FocusIn, QEvent.Type.MouseButtonPress):
                if not self._is_editing or "hour" in self.lineEdit().text():
                    self._enter_edit_mode()
            elif event.type() == QEvent.Type.FocusOut:
                self._exit_edit_mode()
            elif event.type() == QEvent.Type.KeyPress:
                # Intercept and block non-digit characters
                txt = event.text()
                if txt and not txt.isdigit() and event.key() not in (
                    Qt.Key.Key_Backspace,
                    Qt.Key.Key_Delete,
                    Qt.Key.Key_Return,
                    Qt.Key.Key_Enter,
                    Qt.Key.Key_Tab,
                    Qt.Key.Key_Left,
                    Qt.Key.Key_Right,
                    Qt.Key.Key_Up,
                    Qt.Key.Key_Down,
                ):
                    return True  # Silently drop non-digit characters
                if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    self._exit_edit_mode()
                    self.clearFocus()
                    return True
        return super().eventFilter(obj, event)


class SessionDrawer(QFrame):
    """Flyout drawer displaying present students and CSV export for a clicked session."""

    closed = Signal()
    attendance_changed = Signal()

    def __init__(
        self,
        attendance_service: AttendanceService,
        student_service: StudentService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.attendance_service = attendance_service
        self.student_service = student_service
        self.current_session_id: Optional[str] = None

        self.setFixedWidth(520)
        self.setStyleSheet(f"""
            QFrame {{
                background-color: #222222;
                border-left: 1px solid {COLOR_BORDER};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # Header with title and explicit Close button
        header_row = QHBoxLayout()
        self.title_label = QLabel("Session Attendance")
        self.title_label.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        header_row.addWidget(self.title_label)
        header_row.addStretch()

        close_btn = QPushButton("✕ Close")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                color: #9e9e9e;
                font-size: 11px;
                font-weight: 600;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 4px 10px;
            }
            QPushButton:hover {
                background-color: #383838;
                color: #ffffff;
            }
        """)
        close_btn.clicked.connect(self.closed.emit)
        header_row.addWidget(close_btn)
        layout.addLayout(header_row)

        self.sub_label = QLabel("Click a session to inspect attendances.")
        self.sub_label.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY};")
        self.sub_label.setWordWrap(True)
        layout.addWidget(self.sub_label)

        # Present Counter Badge
        self.counter_badge = QLabel("0 Students Present")
        self.counter_badge.setStyleSheet(f"""
            background-color: #064e3b;
            color: {COLOR_ACCENT_GREEN};
            font-size: 13px;
            font-weight: 700;
            padding: 8px 12px;
            border-radius: 6px;
            border: 1px solid #059669;
        """)
        self.counter_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.counter_badge)

        # Scrollable Present Students Table
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Student", "Serial", "Scan Time", "Action"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 85)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)

        # Check-in Students Button
        self.checkin_btn = QPushButton("+ Check-in Students")
        self.checkin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.checkin_btn.setStyleSheet("""
            QPushButton {
                background-color: #1e3a5f;
                border: 1px solid #2563eb;
                border-radius: 6px;
                padding: 6px 14px;
                color: #93c5fd;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
                border-color: #3b82f6;
                color: #ffffff;
            }
        """)
        self.checkin_btn.clicked.connect(self._on_checkin_students)
        layout.addWidget(self.checkin_btn)

        # Export CSV Button
        self.export_btn = QPushButton("Export Session Attendance (CSV)")
        self.export_btn.setObjectName("primaryButton")
        self.export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_btn.clicked.connect(self._on_export_csv)
        layout.addWidget(self.export_btn)

    def load_session(self, session_id: str, display_name: str) -> None:
        """Populates the drawer with present students for the given session."""
        self.current_session_id = session_id
        self.title_label.setText(display_name.split("-")[0].strip())
        self.sub_label.setText(display_name)

        attendances = self.attendance_service.attendance_repo.get_by_session(session_id)
        self.counter_badge.setText(f"{len(attendances)} Students Present")

        self.table.setRowCount(len(attendances))
        for row, att in enumerate(attendances):
            student = self.student_service.student_repo.get_student_by_serial(att.student_serial_number)
            student_name = student.student_name if student else "Unknown"

            name_item = QTableWidgetItem(student_name)
            serial_item = QTableWidgetItem(att.student_serial_number)
            scan_time_str = datetime.datetime.fromtimestamp(att.scan_time).strftime("%I:%M:%S %p")
            time_item = QTableWidgetItem(scan_time_str)

            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, serial_item)
            self.table.setItem(row, 2, time_item)

            # Action: Remove button
            action_widget = QWidget()
            act_layout = QHBoxLayout(action_widget)
            act_layout.setContentsMargins(0, 0, 0, 0)
            act_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            del_btn = QPushButton("Remove")
            del_btn.setFixedSize(60, 22)
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.setStyleSheet("""
                QPushButton {
                    background-color: #241416;
                    border: 1px solid #7f1d1d;
                    border-radius: 4px;
                    color: #f87171;
                    font-size: 11px;
                    font-weight: 600;
                    padding: 0;
                }
                QPushButton:hover {
                    background-color: #450a0a;
                    border-color: #dc2626;
                    color: #ffffff;
                }
            """)
            del_btn.clicked.connect(lambda ch=False, a_id=att.attendance_id: self._remove_attendance(a_id))
            act_layout.addWidget(del_btn)
            self.table.setCellWidget(row, 3, action_widget)

    def _remove_attendance(self, attendance_id: str) -> None:
        confirm = QMessageBox.question(
            self,
            "Confirm Remove",
            "Are you sure you want to delete this attendance record?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.attendance_service.delete_attendance(attendance_id)
            if self.current_session_id:
                self.load_session(self.current_session_id, self.sub_label.text())
            self.attendance_changed.emit()

    def on_live_scan(self, session_id: str, student_name: str, serial_num: str, scan_ts: int) -> None:
        """Appends a new student live if the drawer is showing this session."""
        if self.current_session_id != session_id:
            return
        self.load_session(self.current_session_id, self.sub_label.text())

    def get_default_export_filename(self) -> str:
        """Constructs the default filename for session export: <subject>_<type>_<room>_<date>_<start_hour>.csv."""
        if not self.current_session_id:
            return "session_attendance.csv"

        try:
            sess = self.attendance_service.session_service.session_repo.get_by_id(
                self.current_session_id, include_deleted=True
            )
            if sess:
                cls = self.attendance_service.session_service.class_repo.get_by_id(
                    sess.class_id, include_deleted=True
                )
                subject = cls.subject_name if cls and cls.subject_name else "Session"
                class_type = cls.class_type if cls and cls.class_type else "class"
                room = cls.class_room if cls and cls.class_room else "room"

                dt = datetime.datetime.fromtimestamp(sess.started_at)
                date_str = dt.strftime("%Y-%m-%d")

                if cls:
                    sched_h = int(cls.scheduled_start_hours % 24)
                    sched_m = int(round((cls.scheduled_start_hours % 24 - sched_h) * 60))
                    hour_str = f"{sched_h:02d}-{sched_m:02d}"
                else:
                    hour_str = dt.strftime("%H-%M")

                def _clean(val: str) -> str:
                    return re.sub(r'[\\/*?:"<>|]', "", str(val)).strip().replace(" ", "_")

                s_subj = _clean(subject)
                s_type = _clean(class_type)
                s_room = _clean(room)
                s_date = _clean(date_str)
                s_hour = _clean(hour_str)

                return f"{s_subj}_{s_type}_{s_room}_{s_date}_{s_hour}.csv"
        except Exception:
            pass

        return f"attendance_{self.current_session_id[:8]}.csv"

    def _on_export_csv(self) -> None:
        if not self.current_session_id or self.table.rowCount() == 0:
            QMessageBox.information(self, "Export", "No attendance records to export.")
            return

        default_filename = self.get_default_export_filename()

        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save Session Attendance CSV",
            default_filename,
            "CSV Files (*.csv)",
        )
        if not filename:
            return

        try:
            with open(filename, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Student Name", "Serial Number", "Scan Time"])
                for r in range(self.table.rowCount()):
                    name = self.table.item(r, 0).text()
                    serial = self.table.item(r, 1).text()
                    scan_time = self.table.item(r, 2).text()
                    writer.writerow([name, serial, scan_time])
            QMessageBox.information(self, "Success", f"Exported {self.table.rowCount()} rows to CSV.")
        except Exception as err:
            QMessageBox.critical(self, "Export Error", f"Could not write CSV: {err}")

    def _on_checkin_students(self) -> None:
        if not self.current_session_id:
            return
        dialog = CheckInStudentsDialog(
            session_id=self.current_session_id,
            session_service=self.attendance_service.session_service,
            attendance_service=self.attendance_service,
            student_service=self.student_service,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_session(self.current_session_id, self.sub_label.text())
            self.attendance_changed.emit()


class NewSessionDialog(QDialog):
    """Dialog to manually start a new attendance session for any registered class."""

    def __init__(
        self,
        session_service: SessionService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.session_service = session_service

        self.setWindowTitle("Start New Session")
        self.setFixedWidth(520)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: #1e1e1e;
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        header_lbl = QLabel("Start New Attendance Session")
        header_lbl.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        layout.addWidget(header_lbl)

        sub_desc = QLabel("Select a class to automatically load its standard duration, or type in a custom duration (1-100 hours).")
        sub_desc.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY};")
        sub_desc.setWordWrap(True)
        layout.addWidget(sub_desc)

        # Class selector
        layout.addWidget(QLabel("Select Class:"))
        self.class_combo = QComboBox()
        self.classes = self.session_service.class_repo.get_all(include_deleted=False)

        for c in self.classes:
            color_hex = c.color or "#2563eb"
            pixmap = QPixmap(14, 14)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QBrush(QColor(color_hex)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(0, 0, 14, 14, 3, 3)
            painter.end()

            icon = QIcon(pixmap)
            day_name, time_str = hours_since_monday_to_display(c.scheduled_start_hours)
            parity_suffix = f" • {c.week_parity.capitalize()} weeks" if c.week_parity != "all" else ""
            display_text = f"{c.subject_name} - {day_name} {time_str} • {c.class_room}{parity_suffix}"
            self.class_combo.addItem(icon, display_text, c)

        layout.addWidget(self.class_combo)

        # Duration selector: 1 to 100 hours via keyboard-typeable DurationSpinBox
        layout.addWidget(QLabel("Session Duration:"))
        self.duration_spinbox = DurationSpinBox()
        layout.addWidget(self.duration_spinbox)

        # Auto-update duration when class changes
        self.class_combo.currentIndexChanged.connect(self._on_class_changed)
        if self.classes:
            self._on_class_changed(self.class_combo.currentIndex())

        layout.addSpacing(10)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setFixedSize(115, 32)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4c4c4c;
                color: #ffffff;
            }
            QPushButton:pressed {
                background-color: #222222;
            }
        """)
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        start_btn = QPushButton("Start Session")
        start_btn.setObjectName("successButton")
        start_btn.setFixedSize(115, 32)
        start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        start_btn.setStyleSheet("""
            QPushButton#successButton {
                background-color: #064e3b;
                border: 1px solid #059669;
                border-radius: 6px;
                color: #6ee7b7;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton#successButton:hover {
                background-color: #047857;
                color: #ffffff;
            }
            QPushButton#successButton:pressed {
                background-color: #022c22;
            }
        """)
        start_btn.clicked.connect(self._on_start)
        btn_layout.addWidget(start_btn)

        layout.addLayout(btn_layout)

    def _on_class_changed(self, index: int) -> None:
        if 0 <= index < len(self.classes):
            c = self.classes[index]
            std_dur = max(1, min(100, int(round(c.standard_duration_hours))))
            self.duration_spinbox.setValue(std_dur)

    def _on_start(self) -> None:
        idx = self.class_combo.currentIndex()
        if idx < 0 or idx >= len(self.classes):
            QMessageBox.warning(self, "Validation", "Please select a class.")
            return

        chosen_class = self.classes[idx]
        dur = float(self.duration_spinbox.value())
        self.session_service.start_session(chosen_class.class_id, duration_hours=dur)
        self.accept()

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        super().mousePressEvent(event)


class CheckInStudentsDialog(QDialog):
    """
    Dialog allowing manual multi-student check-in for a session.
    Features:
    - Lists all registered students not already checked in for this session.
    - Real-time search filters for Student Name, Serial Number, and Faculty.
    - Persistent checkbox selection across search queries.
    - 'Select All (Filtered)' and 'Deselect All' quick selection buttons.
    - 'Cancel' and 'Apply' buttons.
    """

    def __init__(
        self,
        session_id: str,
        session_service: SessionService,
        attendance_service: AttendanceService,
        student_service: StudentService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.session_id = session_id
        self.session_service = session_service
        self.attendance_service = attendance_service
        self.student_service = student_service

        self.setWindowTitle("Check-in Students")
        self.resize(620, 560)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
        """)

        # Data gathering
        all_students = self.student_service.student_repo.get_all(include_deleted=False)
        attendances = self.attendance_service.attendance_repo.get_by_session(session_id)
        attended_serials = {att.student_serial_number for att in attendances if not att.pending_delete}
        self.candidate_students = [s for s in all_students if s.student_serial_number not in attended_serials]
        self.candidate_students.sort(key=lambda s: s.student_name.lower())

        self.selected_serials: Set[str] = set()
        self._current_filtered_students: List[Any] = []
        self._is_populating = False

        # Main Layout
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(10)

        # Header Row: Title & Subtitle on left, Compact Counter Pill on right
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(12)

        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(2)

        display_name = self.session_service.get_session_display_name(session_id)
        header_lbl = QLabel("Check-in Students")
        header_lbl.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        title_box.addWidget(header_lbl)

        sub_desc = QLabel(f"Target Session: {display_name}")
        sub_desc.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        sub_desc.setWordWrap(True)
        title_box.addWidget(sub_desc)

        header_row.addLayout(title_box)
        header_row.addStretch()

        # Selection Counter Badge (Compact pill badge)
        self.counter_badge = QLabel()
        self.counter_badge.setFixedHeight(26)
        self.counter_badge.setStyleSheet("""
            background-color: #1e3a5f;
            color: #93c5fd;
            font-size: 11px;
            font-weight: 600;
            padding: 2px 10px;
            border-radius: 5px;
            border: 1px solid #2563eb;
        """)
        self.counter_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_row.addWidget(self.counter_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addLayout(header_row)

        # Search Filters Row (Name, Serial, Faculty) - Shorter height, inline labels, slim inputs, Reset button
        search_frame = QFrame()
        search_frame.setObjectName("searchFrame")
        search_frame.setFixedHeight(38)
        search_frame.setStyleSheet(f"""
            QFrame#searchFrame {{
                background-color: #222222;
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
            }}
            QLabel {{
                background: transparent;
                border: none;
                color: {COLOR_TEXT_SECONDARY};
                font-size: 11px;
                font-weight: 600;
                padding: 0px;
            }}
            QLineEdit {{
                background-color: #181818;
                color: #f1f1f1;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 2px 6px;
                font-size: 11px;
                height: 22px;
            }}
            QLineEdit:focus {{
                border-color: #3b82f6;
            }}
        """)
        search_layout = QHBoxLayout(search_frame)
        search_layout.setContentsMargins(8, 4, 8, 4)
        search_layout.setSpacing(6)

        search_layout.addWidget(QLabel("Name:"))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Filter name...")
        self.name_input.textChanged.connect(self._apply_filters)
        search_layout.addWidget(self.name_input)

        search_layout.addWidget(QLabel("Serial:"))
        self.serial_input = QLineEdit()
        self.serial_input.setPlaceholderText("Filter serial...")
        self.serial_input.setFixedWidth(110)
        self.serial_input.textChanged.connect(self._apply_filters)
        search_layout.addWidget(self.serial_input)

        search_layout.addWidget(QLabel("Faculty:"))
        self.faculty_input = QLineEdit()
        self.faculty_input.setPlaceholderText("Filter faculty...")
        self.faculty_input.setFixedWidth(110)
        self.faculty_input.textChanged.connect(self._apply_filters)
        search_layout.addWidget(self.faculty_input)

        self.reset_btn = QPushButton("Reset")
        self.reset_btn.setFixedHeight(24)
        self.reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_btn.setToolTip("Clear search filters")
        self.reset_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                color: #9e9e9e;
                font-size: 11px;
                font-weight: 600;
                padding: 2px 10px;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4c4c4c;
                color: #ffffff;
            }
        """)
        self.reset_btn.clicked.connect(self._clear_search_filters)
        search_layout.addWidget(self.reset_btn)

        layout.addWidget(search_frame)

        # Quick Actions Row: Select All (Filtered), Deselect All
        quick_row = QHBoxLayout()
        quick_row.setContentsMargins(0, 0, 0, 0)
        quick_row.setSpacing(8)

        select_all_btn = QPushButton("Select All (Filtered)")
        select_all_btn.setFixedHeight(26)
        select_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        select_all_btn.setStyleSheet("""
            QPushButton {
                background-color: #2a2a2a;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
                padding: 3px 10px;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #3b82f6;
                color: #ffffff;
            }
        """)
        select_all_btn.clicked.connect(self._on_select_all_filtered)
        quick_row.addWidget(select_all_btn)

        deselect_all_btn = QPushButton("Deselect All")
        deselect_all_btn.setFixedHeight(26)
        deselect_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        deselect_all_btn.setStyleSheet("""
            QPushButton {
                background-color: #2a2a2a;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                color: #9e9e9e;
                font-size: 11px;
                font-weight: 600;
                padding: 3px 10px;
            }
            QPushButton:hover {
                background-color: #383838;
                color: #ffffff;
            }
        """)
        deselect_all_btn.clicked.connect(self._on_deselect_all)
        quick_row.addWidget(deselect_all_btn)

        quick_row.addStretch()
        layout.addLayout(quick_row)

        # Dedicated List Container Frame (Distinct background matching other lists)
        self.list_frame = QFrame()
        self.list_frame.setObjectName("listContainer")
        self.list_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.list_frame.setStyleSheet(f"""
            QFrame#listContainer {{
                background-color: #141414;
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
            }}
        """)
        list_layout = QVBoxLayout(self.list_frame)
        list_layout.setContentsMargins(1, 1, 1, 1)
        list_layout.setSpacing(0)

        # Students Table
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["", "Student Name", "Serial Number", "Faculty"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 36)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: #141414;
                border: none;
                border-radius: 7px;
                gridline-color: #242424;
                color: #f1f1f1;
            }}
            QHeaderView::section {{
                background-color: #222222;
                color: #9e9e9e;
                font-weight: 600;
                font-size: 11px;
                text-transform: uppercase;
                border: none;
                border-bottom: 2px solid #333333;
                padding: 6px 8px;
            }}
            QTableWidget::item {{
                padding: 4px 8px;
                border-bottom: 1px solid #1f1f1f;
            }}
            QTableWidget::item:hover {{
                background-color: #222222;
            }}
            QTableWidget::item:selected {{
                background-color: #263850;
            }}
        """)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellClicked.connect(self._on_cell_clicked)
        list_layout.addWidget(self.table)

        # Empty State Label inside the List Container
        self.empty_lbl = QLabel()
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.empty_lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 13px; font-style: italic; padding: 20px; background: transparent; border: none;")
        self.empty_lbl.hide()
        list_layout.addWidget(self.empty_lbl)

        layout.addWidget(self.list_frame)

        # Bottom Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(0, 4, 0, 0)
        btn_layout.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setFixedSize(115, 32)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4c4c4c;
                color: #ffffff;
            }
        """)
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setFixedSize(115, 32)
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.setStyleSheet("""
            QPushButton {
                background-color: #064e3b;
                border: 1px solid #059669;
                border-radius: 6px;
                color: #6ee7b7;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #047857;
                border-color: #10b981;
                color: #ffffff;
            }
            QPushButton:disabled {
                background-color: #1f2937;
                border-color: #374151;
                color: #6b7280;
            }
        """)
        self.apply_btn.clicked.connect(self._on_apply)
        btn_layout.addWidget(self.apply_btn)

        layout.addLayout(btn_layout)

        # Initial populate
        self._apply_filters()

    def _clear_search_filters(self) -> None:
        self.name_input.clear()
        self.serial_input.clear()
        self.faculty_input.clear()
        self._apply_filters()

    def _apply_filters(self) -> None:
        name_q = self.name_input.text().strip().lower()
        serial_q = self.serial_input.text().strip().lower()
        faculty_q = self.faculty_input.text().strip().lower()

        filtered = []
        for s in self.candidate_students:
            if name_q and name_q not in s.student_name.lower():
                continue
            if serial_q and serial_q not in s.student_serial_number.lower():
                continue
            if faculty_q and faculty_q not in s.faculty.lower():
                continue
            filtered.append(s)

        self._current_filtered_students = filtered
        self._populate_table()
        self._update_counter_label()

    def _populate_table(self) -> None:
        self._is_populating = True
        self.table.setRowCount(len(self._current_filtered_students))

        if len(self.candidate_students) == 0:
            self.table.hide()
            self.empty_lbl.setText("All registered students are already checked in for this session.")
            self.empty_lbl.show()
        elif len(self._current_filtered_students) == 0:
            self.table.hide()
            self.empty_lbl.setText("No students match the current search filters.")
            self.empty_lbl.show()
        else:
            self.empty_lbl.hide()
            self.table.show()
            for r, s in enumerate(self._current_filtered_students):
                chk_item = QTableWidgetItem()
                chk_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                is_checked = s.student_serial_number in self.selected_serials
                chk_item.setCheckState(Qt.CheckState.Checked if is_checked else Qt.CheckState.Unchecked)
                chk_item.setData(Qt.ItemDataRole.UserRole, s.student_serial_number)

                name_item = QTableWidgetItem(s.student_name)
                name_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

                serial_item = QTableWidgetItem(s.student_serial_number)
                serial_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

                fac_item = QTableWidgetItem(s.faculty)
                fac_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

                self.table.setItem(r, 0, chk_item)
                self.table.setItem(r, 1, name_item)
                self.table.setItem(r, 2, serial_item)
                self.table.setItem(r, 3, fac_item)

        self._is_populating = False

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._is_populating or item.column() != 0:
            return
        serial = item.data(Qt.ItemDataRole.UserRole)
        if not serial:
            return
        if item.checkState() == Qt.CheckState.Checked:
            self.selected_serials.add(serial)
        else:
            self.selected_serials.discard(serial)
        self._update_counter_label()

    def _on_cell_clicked(self, row: int, col: int) -> None:
        if col != 0:
            chk_item = self.table.item(row, 0)
            if chk_item:
                new_state = (
                    Qt.CheckState.Unchecked
                    if chk_item.checkState() == Qt.CheckState.Checked
                    else Qt.CheckState.Checked
                )
                chk_item.setCheckState(new_state)

    def _on_select_all_filtered(self) -> None:
        for s in self._current_filtered_students:
            self.selected_serials.add(s.student_serial_number)
        self._populate_table()
        self._update_counter_label()

    def _on_deselect_all(self) -> None:
        self.selected_serials.clear()
        self._populate_table()
        self._update_counter_label()

    def _update_counter_label(self) -> None:
        sel_count = len(self.selected_serials)
        total = len(self.candidate_students)
        self.counter_badge.setText(f"{sel_count} of {total} eligible students selected")
        self.apply_btn.setEnabled(sel_count > 0)

    def _on_apply(self) -> None:
        if not self.selected_serials:
            return
        self.attendance_service.manual_check_in(self.session_id, list(self.selected_serials))
        self.accept()


class SessionCard(QFrame):
    """
    Visual row card representing an active or completed session.
    Features:
    - Inner 5px accent bar (accent stripe inside outer box) colored with class color.
    - Outer green outline for currently selected active session (no inner SELECTED badge).
    - Outer blue outline for session currently being inspected in drawer.
    - Clean subject title without trailing 'Course' text.
    - Neutral class type badge (COURSE, LAB, SEMINAR). No ACTIVE or ENDED badges.
    - Room, set duration, and dynamic hours & minutes remaining for active sessions.
    - 'Select' button on active sessions (hidden when already selected).
    - Separate boxed action buttons (End Session, Start/Reopen, Delete).
    - Single-click triggers inspection drawer or toggles it off.
    """

    clicked = Signal(str, str)  # session_id, display_name

    def __init__(
        self,
        session: ClassSessionModel,
        class_obj: ClassModel,
        is_active: bool,
        is_selected: bool = False,
        is_inspected: bool = False,
        attendee_count: int = 0,
        bound_esps: Optional[List[Dict[str, Any]]] = None,
        on_select_callback = None,
        on_unbind_callback = None,
        on_end_callback = None,
        on_delete_callback = None,
        on_checkin_callback = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.session = session
        self.class_obj = class_obj
        self.is_active = is_active
        self.is_selected = is_selected
        self.is_inspected = is_inspected
        self.bound_esps = bound_esps or []
        self.class_color = class_obj.color or "#2563eb"
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._apply_style()

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(10, 8, 12, 8)
        main_layout.setSpacing(12)

        # 1. Accent Stripe: 5px bar inside the outer card layout
        self.accent_bar = QFrame()
        self.accent_bar.setFixedWidth(5)
        self.accent_bar.setStyleSheet(f"""
            background-color: {self.class_color};
            border-radius: 2px;
            border: none;
        """)
        main_layout.addWidget(self.accent_bar)

        # 2. Info Box (Title, Type badge, Room & Time Remaining)
        info_layout = QVBoxLayout()
        info_layout.setSpacing(3)

        top_info = QHBoxLayout()
        top_info.setSpacing(8)

        # Pure subject name without trailing type string
        name_lbl = QLabel(class_obj.subject_name)
        name_lbl.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        top_info.addWidget(name_lbl)

        # Only neutral class type badge (no ACTIVE, ENDED, or SELECTED text badges)
        badge_style = """
            background-color: #2d2d2d;
            color: #ffffff;
            font-size: 10px;
            font-weight: 700;
            padding: 2px 6px;
            border-radius: 4px;
            border: 1px solid #3c3c3c;
        """

        type_badge = QLabel(class_obj.class_type.upper())
        type_badge.setStyleSheet(badge_style)
        top_info.addWidget(type_badge)

        top_info.addStretch()
        info_layout.addLayout(top_info)

        # Subtitle: Room, Set Duration, and Time Remaining for active sessions, or Started - Ended for past sessions
        self.sub_lbl = QLabel()
        self.sub_lbl.setWordWrap(True)
        self.sub_lbl.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        info_layout.addWidget(self.sub_lbl)
        self.update_time_display()

        main_layout.addLayout(info_layout)
        main_layout.addStretch()

        # 3. Attendee count pill
        self.count_badge = QLabel(f"{attendee_count} Checked-in")
        self.count_badge.setStyleSheet(f"""
            background-color: #252526;
            color: {COLOR_ACCENT_BLUE};
            font-size: 11px;
            font-weight: 600;
            padding: 4px 8px;
            border-radius: 4px;
            border: 1px solid #3c3c3c;
        """)
        main_layout.addWidget(self.count_badge)

        # 4. Action Buttons in distinct styled boxes
        sid = session.session_id

        # Check-in Students button (present on ALL sessions: active and completed)
        self.checkin_btn = QPushButton("Check-in Students")
        self.checkin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.checkin_btn.setStyleSheet("""
            QPushButton {
                background-color: #1e3a5f;
                border: 1px solid #2563eb;
                border-radius: 6px;
                padding: 5px 12px;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
                border-color: #3b82f6;
                color: #ffffff;
            }
        """)
        if on_checkin_callback:
            self.checkin_btn.clicked.connect(lambda ch=False, s_id=sid: on_checkin_callback(s_id))

        if is_active:
            if self.bound_esps:
                bound_names = [e.get("port", "").replace("BLE:", "") or "ESP" for e in self.bound_esps]
                ports_str = ", ".join(bound_names)
                self.bound_badge = QLabel(f"🔗 Bound: {ports_str}")
                self.bound_badge.setToolTip(f"Assigned ESP reader(s): {ports_str}")
                self.bound_badge.setStyleSheet("""
                    background-color: #064e3b;
                    color: #a7f3d0;
                    font-size: 10px;
                    font-weight: 600;
                    padding: 4px 8px;
                    border-radius: 4px;
                    border: 1px solid #059669;
                """)
                main_layout.addWidget(self.bound_badge)

                # Unbind ESP Button
                self.unbind_btn = QPushButton("Unbind ESP")
                self.unbind_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                self.unbind_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #450a0a;
                        border: 1px solid #dc2626;
                        border-radius: 6px;
                        padding: 5px 10px;
                        color: #fca5a5;
                        font-size: 11px;
                        font-weight: 600;
                    }
                    QPushButton:hover {
                        background-color: #7f1d1d;
                        border-color: #ef4444;
                        color: #ffffff;
                    }
                """)
                if on_unbind_callback:
                    self.unbind_btn.clicked.connect(lambda ch=False, s_id=sid: on_unbind_callback(s_id))
                main_layout.addWidget(self.unbind_btn)

                # Manage ESPs button to adjust target device bindings
                self.bind_btn = QPushButton("Manage ESPs")
                self.bind_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                self.bind_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #1e3a5f;
                        border: 1px solid #2563eb;
                        border-radius: 6px;
                        padding: 5px 10px;
                        color: #93c5fd;
                        font-size: 11px;
                        font-weight: 600;
                    }
                    QPushButton:hover {
                        background-color: #1d4ed8;
                        border-color: #3b82f6;
                        color: #ffffff;
                    }
                """)
                if on_select_callback:
                    self.bind_btn.clicked.connect(lambda ch=False, s_id=sid: on_select_callback(s_id))
                main_layout.addWidget(self.bind_btn)
            else:
                # Bind ESP Button: Opens dialog to assign connected ESP(s)
                self.bind_btn = QPushButton("Bind ESP")
                self.bind_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                self.bind_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #064e3b;
                        border: 1px solid #059669;
                        border-radius: 6px;
                        padding: 5px 12px;
                        color: #6ee7b7;
                        font-size: 11px;
                        font-weight: 600;
                    }
                    QPushButton:hover {
                        background-color: #047857;
                        color: #ffffff;
                    }
                """)
                if on_select_callback:
                    self.bind_btn.clicked.connect(lambda ch=False, s_id=sid: on_select_callback(s_id))
                main_layout.addWidget(self.bind_btn)

            main_layout.addWidget(self.checkin_btn)

            end_btn = QPushButton("End Session")
            end_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            end_btn.setStyleSheet("""
                QPushButton {
                    background-color: #241416;
                    border: 1px solid #7f1d1d;
                    border-radius: 6px;
                    padding: 5px 12px;
                    color: #f87171;
                    font-size: 11px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #450a0a;
                    border-color: #dc2626;
                    color: #ffffff;
                }
            """)
            end_btn.clicked.connect(lambda ch=False, s_id=sid: on_end_callback(s_id))
            main_layout.addWidget(end_btn)
        else:
            main_layout.addWidget(self.checkin_btn)

        del_btn = QPushButton("Delete")
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.setStyleSheet("""
            QPushButton {
                background-color: #241416;
                border: 1px solid #7f1d1d;
                border-radius: 6px;
                padding: 5px 10px;
                color: #f87171;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #450a0a;
                border-color: #dc2626;
                color: #ffffff;
            }
        """)
        del_btn.clicked.connect(lambda ch=False, s_id=sid: on_delete_callback(s_id))
        main_layout.addWidget(del_btn)

    def update_time_display(self) -> None:
        """Dynamically calculates and sets the remaining hours and minutes for active sessions, or 2-line history for past sessions."""
        if self.is_active:
            set_hours = max(1, int(round((self.session.scheduled_end - self.session.started_at) / 3600)))
            dur_text = f"{set_hours} hour" if set_hours == 1 else f"{set_hours} hours"
            now = int(time.time())
            rem = max(0, self.session.scheduled_end - now)
            hours = rem // 3600
            mins = (rem % 3600) // 60
            if hours > 0:
                rem_str = f"{hours}h {mins:02d}m remaining"
            else:
                rem_str = f"{mins}m remaining"
            line1 = f"Room {self.class_obj.class_room}  •  Set Duration: {dur_text}"
            line2 = f"⏳ {rem_str}"
            self.sub_lbl.setText(f"{line1}\n{line2}")
        else:
            created_ts = self.session.created_at or self.session.started_at
            created_str = datetime.datetime.fromtimestamp(created_ts).strftime("%b %d, %Y, %I:%M %p")
            started_str = datetime.datetime.fromtimestamp(self.session.started_at).strftime("%b %d, %Y, %I:%M %p")
            ended_str = datetime.datetime.fromtimestamp(self.session.scheduled_end).strftime("%b %d, %Y, %I:%M %p")
            line1 = f"Room {self.class_obj.class_room}"
            line2 = f"Created: {created_str}"
            line3 = f"Last Started: {started_str}  •  Last Ended: {ended_str}"
            self.sub_lbl.setText(f"{line1}\n{line2}\n{line3}")

    def _apply_style(self) -> None:
        if self.is_inspected:
            # Inspection highlight when drawer is open on this session
            self.setStyleSheet("""
                QFrame {
                    background-color: #222222;
                    border: 1.5px solid #3b82f6;
                    border-radius: 8px;
                }
            """)
        else:
            self.setStyleSheet("""
                QFrame {
                    background-color: #222222;
                    border: 1px solid #2e2e2e;
                    border-radius: 8px;
                }
                QFrame:hover {
                    border-color: #3b82f6;
                    background-color: #282828;
                }
            """)

    def set_attendee_count(self, count: int) -> None:
        """Dynamically updates the checked-in counter badge."""
        self.count_badge.setText(f"{count} Checked-in")

    def update_highlights(self, is_selected: bool = False, is_inspected: bool = False) -> None:
        if self.is_inspected != is_inspected:
            self.is_inspected = is_inspected
            self._apply_style()

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        if event.button() == Qt.MouseButton.LeftButton:
            disp_name = f"{self.class_obj.subject_name} - Room {self.class_obj.class_room}"
            self.clicked.emit(self.session.session_id, disp_name)
        super().mousePressEvent(event)


class SessionsView(QWidget):
    """
    Sessions Manager Tab:
    - New Session dialog button in header.
    - Dedicated search fields (Subject Name, Classroom, Class Type).
    - Active Sessions (top, selected session at index 0 with green outline, then scheduled_end ASC).
    - Completed Sessions (bottom, ordered started_at DESC).
    - Single-click toggle right-side Session Attendance Drawer with inspection highlight.
    - Periodic countdown refresh for remaining hours and minutes on all active sessions.
    """

    session_changed = Signal()
    session_selected_requested = Signal(str)
    unbind_session_requested = Signal(str)

    def __init__(
        self,
        session_service: SessionService,
        attendance_service: AttendanceService,
        student_service: StudentService,
        app: Optional[Any] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.session_service = session_service
        self.attendance_service = attendance_service
        self.student_service = student_service
        self.app = app

        self._inspected_session_id: Optional[str] = None
        self.rendered_cards: List[SessionCard] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Splitter between content area and drawer
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setStyleSheet("QSplitter::handle { background-color: #2e2e2e; width: 2px; }")

        # Left / Center Content
        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(24, 20, 24, 20)
        content_layout.setSpacing(14)

        # Header Row: Title & Subtitle on left, + New Session button on right
        self.header_layout = QHBoxLayout()
        header_text_box = QVBoxLayout()
        header_lbl = QLabel("Sessions Manager")
        header_lbl.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        sub_lbl = QLabel("Manage, search, and inspect attendance sessions recorded in the database.")
        sub_lbl.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY};")
        header_text_box.addWidget(header_lbl)
        header_text_box.addWidget(sub_lbl)
        self.header_layout.addLayout(header_text_box)

        self.header_layout.addStretch()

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
            QPushButton:pressed {
                background-color: #065f46;
                color: #d1fae5;
            }
        """)
        self.new_session_btn.clicked.connect(self._open_new_session_dialog)
        self.header_layout.addWidget(self.new_session_btn)

        content_layout.addLayout(self.header_layout)

        # Dedicated Search Filters Row
        filter_frame = QFrame()
        filter_frame.setStyleSheet(f"""
            QFrame {{
                background-color: #222222;
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 6px;
            }}
        """)
        filter_layout = QHBoxLayout(filter_frame)
        filter_layout.setContentsMargins(8, 4, 8, 4)
        filter_layout.setSpacing(10)

        # Class Name filter
        self.subject_input = QLineEdit()
        self.subject_input.setPlaceholderText("Class name (e.g. CS 101)...")
        self.subject_input.textChanged.connect(self._apply_filters)
        filter_layout.addWidget(QLabel("Class:"))
        filter_layout.addWidget(self.subject_input)

        # Classroom filter
        self.room_input = QLineEdit()
        self.room_input.setPlaceholderText("Room (e.g. B420)...")
        self.room_input.setFixedWidth(130)
        self.room_input.textChanged.connect(self._apply_filters)
        filter_layout.addWidget(QLabel("Room:"))
        filter_layout.addWidget(self.room_input)

        # Class Type dropdown
        self.type_combo = QComboBox()
        self.type_combo.addItems(["All Types", "Course", "Lab", "Seminar"])
        self.type_combo.currentIndexChanged.connect(self._apply_filters)
        filter_layout.addWidget(QLabel("Type:"))
        filter_layout.addWidget(self.type_combo)

        # Reset button
        reset_btn = QPushButton("Reset")
        reset_btn.clicked.connect(self._reset_filters)
        filter_layout.addWidget(reset_btn)

        content_layout.addWidget(filter_frame)

        # Scroll Area for Session Sections
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")

        scroll_content = QWidget()
        scroll_content.setStyleSheet("background: transparent;")
        self.sections_layout = QVBoxLayout(scroll_content)
        self.sections_layout.setContentsMargins(0, 0, 0, 0)
        self.sections_layout.setSpacing(16)

        # Active Section Header
        active_title = QLabel("Active Sessions")
        active_title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        self.sections_layout.addWidget(active_title)

        # Active Sessions List Container (matching Main tab container styling)
        self.active_list_frame = QFrame()
        self.active_list_frame.setObjectName("activeSessionsListFrame")
        self.active_list_frame.setStyleSheet("""
            QFrame#activeSessionsListFrame {
                background-color: #181818;
                border: 1px solid #2e2e2e;
                border-radius: 8px;
            }
        """)
        self.active_container = QVBoxLayout(self.active_list_frame)
        self.active_container.setContentsMargins(12, 12, 12, 12)
        self.active_container.setSpacing(10)
        self.sections_layout.addWidget(self.active_list_frame)

        # Inactive Section Header
        inactive_title = QLabel("Completed & Past Sessions")
        inactive_title.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        self.sections_layout.addWidget(inactive_title)

        # Inactive Sessions List Container (matching Main tab container styling)
        self.inactive_list_frame = QFrame()
        self.inactive_list_frame.setObjectName("inactiveSessionsListFrame")
        self.inactive_list_frame.setStyleSheet("""
            QFrame#inactiveSessionsListFrame {
                background-color: #181818;
                border: 1px solid #2e2e2e;
                border-radius: 8px;
            }
        """)
        self.inactive_container = QVBoxLayout(self.inactive_list_frame)
        self.inactive_container.setContentsMargins(12, 12, 12, 12)
        self.inactive_container.setSpacing(10)
        self.sections_layout.addWidget(self.inactive_list_frame)

        self.sections_layout.addStretch()
        scroll.setWidget(scroll_content)
        content_layout.addWidget(scroll)

        self.splitter.addWidget(content_widget)

        # Right-side Drawer
        self.drawer = SessionDrawer(self.attendance_service, self.student_service)
        self.drawer.closed.connect(self._hide_drawer)
        self.drawer.attendance_changed.connect(self._on_drawer_attendance_changed)
        self.drawer.hide()  # initially hidden
        self.splitter.addWidget(self.drawer)

        layout.addWidget(self.splitter)

        # Periodic timer for refreshing countdown strings every 5 seconds
        self.time_timer = QTimer(self)
        self.time_timer.setInterval(5000)
        self.time_timer.timeout.connect(self._update_time_displays)
        self.time_timer.start()

        self.refresh()

    def hideEvent(self, event) -> None:
        """Closes the drawer when navigating away from the sessions tab."""
        super().hideEvent(event)
        self._hide_drawer()

    def _on_drawer_attendance_changed(self) -> None:
        self.refresh()
        self.session_changed.emit()

    def refresh(self) -> None:
        """Reloads active and past sessions ordered as specified."""
        self._apply_filters()
        if self.drawer.isVisible() and self._inspected_session_id:
            sess = self.session_service.session_repo.get_by_id(self._inspected_session_id)
            if sess and not sess.pending_delete:
                display_name = self.session_service.get_session_display_name(self._inspected_session_id)
                self.drawer.load_session(self._inspected_session_id, display_name)
            else:
                self._hide_drawer()

    def _open_new_session_dialog(self) -> None:
        classes = self.session_service.class_repo.get_all(include_deleted=False)
        if not classes:
            QMessageBox.information(
                self,
                "No Classes Available",
                "Please add at least one class in the Classes Timetable tab before starting a session.",
            )
            return

        dialog = NewSessionDialog(self.session_service, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.session_changed.emit()

    def _reset_filters(self) -> None:
        self.subject_input.clear()
        self.room_input.clear()
        self.type_combo.setCurrentIndex(0)
        self.refresh()

    def _update_time_displays(self) -> None:
        now = int(time.time())
        has_expired = False
        for card in self.rendered_cards:
            if card.is_active:
                if card.session.scheduled_end <= now:
                    has_expired = True
                else:
                    card.update_time_display()
        if has_expired:
            self.refresh()
            self.session_changed.emit()

    def _apply_filters(self) -> None:
        # Clear containers and card tracking
        self.rendered_cards.clear()

        while self.active_container.count():
            item = self.active_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        while self.inactive_container.count():
            item = self.inactive_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        subject_filter = self.subject_input.text().strip().lower()
        room_filter = self.room_input.text().strip().lower()
        type_filter = self.type_combo.currentText().lower()

        all_sessions = self.session_service.session_repo.get_all(include_deleted=False)
        active_list: List[ClassSessionModel] = []
        inactive_list: List[ClassSessionModel] = []

        now = int(time.time())
        for s in all_sessions:
            if s.scheduled_end > now:
                active_list.append(s)
            else:
                inactive_list.append(s)

        # Ordering:
        # Active: scheduled_end ASC
        active_list.sort(key=lambda x: x.scheduled_end)

        # Inactive: started_at DESC (newest past sessions first)
        inactive_list.sort(key=lambda x: x.started_at, reverse=True)

        # Render Active Sessions
        has_active = False
        for s in active_list:
            card = self._build_card(s, is_active=True, subject_filter=subject_filter, room_filter=room_filter, type_filter=type_filter)
            if card:
                self.active_container.addWidget(card)
                self.rendered_cards.append(card)
                has_active = True

        if not has_active:
            lbl = QLabel("No active sessions matching criteria.")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; font-style: italic; background: transparent; border: none; padding: 10px;")
            self.active_container.addWidget(lbl)

        # Render Inactive Sessions
        has_inactive = False
        for s in inactive_list:
            card = self._build_card(s, is_active=False, subject_filter=subject_filter, room_filter=room_filter, type_filter=type_filter)
            if card:
                self.inactive_container.addWidget(card)
                self.rendered_cards.append(card)
                has_inactive = True

        if not has_inactive:
            lbl = QLabel("No completed sessions matching criteria.")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; font-style: italic; background: transparent; border: none; padding: 10px;")
            self.inactive_container.addWidget(lbl)

    def _build_card(
        self,
        session: ClassSessionModel,
        is_active: bool,
        subject_filter: str,
        room_filter: str,
        type_filter: str,
    ) -> Optional[SessionCard]:
        class_obj = self.session_service.class_repo.get_by_id(session.class_id)
        if not class_obj:
            return None

        # Filter check
        if subject_filter and subject_filter not in class_obj.subject_name.lower():
            return None
        if room_filter and room_filter not in class_obj.class_room.lower():
            return None
        if type_filter != "all types" and class_obj.class_type != type_filter:
            return None

        attendances = self.attendance_service.attendance_repo.get_by_session(session.session_id)
        is_inspected = (session.session_id == self._inspected_session_id)

        # Find connected ESPs currently assigned to this session
        bound_esps = []
        if self.app and hasattr(self.app, "get_connected_esps"):
            for esp in self.app.get_connected_esps():
                if esp.get("assigned_session_id") == session.session_id:
                    bound_esps.append(esp)

        card = SessionCard(
            session=session,
            class_obj=class_obj,
            is_active=is_active,
            is_selected=False,
            is_inspected=is_inspected,
            attendee_count=len(attendances),
            bound_esps=bound_esps,
            on_select_callback=self._on_select_session,
            on_unbind_callback=self._on_unbind_session,
            on_end_callback=self._on_end_session,
            on_delete_callback=self._on_delete_session,
            on_checkin_callback=self._on_checkin_students,
            parent=self,
        )
        card.clicked.connect(self._on_card_clicked)
        return card

    def _on_checkin_students(self, session_id: str) -> None:
        dialog = CheckInStudentsDialog(
            session_id=session_id,
            session_service=self.session_service,
            attendance_service=self.attendance_service,
            student_service=self.student_service,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.session_changed.emit()

    def _on_card_clicked(self, session_id: str, display_name: str) -> None:
        """Single-click opens right-side drawer. Clicking same session again toggles it closed."""
        if self.drawer.isVisible() and self._inspected_session_id == session_id:
            self._hide_drawer()
        else:
            self._inspected_session_id = session_id
            self.drawer.load_session(session_id, display_name)
            self.drawer.show()
            self._update_all_card_styles()

    def _hide_drawer(self) -> None:
        """Hides the drawer and clears the inspection highlight."""
        self._inspected_session_id = None
        self.drawer.hide()
        self._update_all_card_styles()

    def _update_all_card_styles(self) -> None:
        """Updates highlight states on all rendered cards."""
        for card in self.rendered_cards:
            is_insp = (card.session.session_id == self._inspected_session_id)
            card.update_highlights(is_selected=False, is_inspected=is_insp)

    def _on_unbind_session(self, session_id: str) -> None:
        self.unbind_session_requested.emit(session_id)
        if self.parent() is None and self.app and hasattr(self.app, "unbind_session_from_all_devices"):
            self.app.unbind_session_from_all_devices(session_id)
            self.refresh()
            self.session_changed.emit()

    def _on_select_session(self, session_id: str) -> None:
        self.session_selected_requested.emit(session_id)
        if self.parent() is None:
            self.session_service.select_session(session_id)
            self.refresh()
            self.session_changed.emit()

    def _on_end_session(self, session_id: str) -> None:
        self.session_service.end_session(session_id)
        self.refresh()
        self.session_changed.emit()

    def on_live_scan(self, session_id: str) -> None:
        """Dynamically updates the checked-in counter badge on session cards upon receiving a scan."""
        recs = self.attendance_service.attendance_repo.get_by_session(session_id)
        count = len(recs)
        for card in self.rendered_cards:
            if card.session.session_id == session_id:
                card.set_attendee_count(count)
                break

    def _on_delete_session(self, session_id: str) -> None:
        confirm = QMessageBox.question(
            self,
            "Confirm Delete",
            "Are you sure you want to delete this session record?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            if self._inspected_session_id == session_id:
                self._hide_drawer()
            self.session_service.delete_session(session_id)
            self.refresh()
            self.session_changed.emit()
