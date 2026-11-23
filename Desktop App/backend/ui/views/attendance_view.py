"""Attendance Registry View: Reactive search, newest-first ordering, live prepending, and CSV export."""

import csv
import datetime
from typing import Any, Dict, List, Optional, Set

from PySide6.QtCore import Qt, QTimer, Signal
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
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.core.events import ScanReceivedEvent
from backend.services.attendance_service import AttendanceService
from backend.services.session_service import SessionService
from backend.services.student_service import StudentService
from backend.ui.styles import (
    COLOR_BG_DARK,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)


class AddAttendanceDialog(QDialog):
    """
    Dialog allowing manual multi-student attendance marking for a selected session.
    Features:
    - Session selection dropdown (active & past sessions).
    - Lists all registered students not already checked in for the chosen session.
    - Dynamic update of eligible students when session selection changes.
    - Real-time search filters for Student Name, Serial Number, and Faculty.
    - Persistent checkbox selection across search queries.
    - 'Select All (Filtered)' and 'Deselect All' quick selection buttons.
    - 'Cancel' and 'Apply' buttons.
    """

    def __init__(
        self,
        session_service: SessionService,
        attendance_service: AttendanceService,
        student_service: StudentService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.session_service = session_service
        self.attendance_service = attendance_service
        self.student_service = student_service

        self.setWindowTitle("Add Attendance")
        self.resize(650, 580)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
        """)

        self.selected_serials: Set[str] = set()
        self.candidate_students: List[Any] = []
        self._current_filtered_students: List[Any] = []
        self._is_populating = False

        # Main Layout
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(10)

        # Header Row: Title & Subtitle on left, Counter Pill on right
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(12)

        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(2)

        header_lbl = QLabel("Add Attendance")
        header_lbl.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        title_box.addWidget(header_lbl)

        sub_desc = QLabel("Select a session and choose students to mark as present.")
        sub_desc.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        title_box.addWidget(sub_desc)

        header_row.addLayout(title_box)
        header_row.addStretch()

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

        # Session Selection Row
        session_frame = QFrame()
        session_frame.setObjectName("sessionSelectFrame")
        session_frame.setStyleSheet(f"""
            QFrame#sessionSelectFrame {{
                background-color: #222222;
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                padding: 4px;
            }}
            QLabel {{
                background: transparent;
                border: none;
                color: {COLOR_TEXT_PRIMARY};
                font-size: 12px;
                font-weight: 600;
            }}
            QComboBox {{
                background-color: #181818;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 4px 8px;
                color: #f1f1f1;
                font-size: 12px;
                min-height: 24px;
            }}
            QComboBox:hover {{
                border-color: #3b82f6;
            }}
        """)
        s_layout = QHBoxLayout(session_frame)
        s_layout.setContentsMargins(8, 4, 8, 4)
        s_layout.setSpacing(10)

        s_lbl = QLabel("Session:")
        s_layout.addWidget(s_lbl)

        self.session_combo = QComboBox()
        self.session_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.session_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._populate_sessions()
        self.session_combo.currentIndexChanged.connect(self._on_session_changed)
        s_layout.addWidget(self.session_combo)

        layout.addWidget(session_frame)

        # Search Filters Row (Name, Serial, Faculty)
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

        reset_btn = QPushButton("Reset")
        reset_btn.setFixedSize(50, 22)
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                color: #cbd5e1;
                font-size: 11px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #383838;
                color: #ffffff;
            }
        """)
        reset_btn.clicked.connect(self._clear_search_filters)
        search_layout.addWidget(reset_btn)

        layout.addWidget(search_frame)

        # Quick Actions Row: Select All (Filtered), Deselect All
        quick_row = QHBoxLayout()
        quick_row.setContentsMargins(0, 0, 0, 0)
        quick_row.setSpacing(8)

        select_all_btn = QPushButton("Select All (Filtered)")
        select_all_btn.setFixedHeight(24)
        select_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        select_all_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 4px;
                padding: 2px 10px;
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
        select_all_btn.clicked.connect(self._on_select_all_filtered)
        quick_row.addWidget(select_all_btn)

        deselect_all_btn = QPushButton("Deselect All")
        deselect_all_btn.setFixedHeight(24)
        deselect_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        deselect_all_btn.setStyleSheet("""
            QPushButton {
                background-color: #262626;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 2px 10px;
                color: #94a3b8;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #333333;
                color: #ffffff;
            }
        """)
        deselect_all_btn.clicked.connect(self._on_deselect_all)
        quick_row.addWidget(deselect_all_btn)

        quick_row.addStretch()
        layout.addLayout(quick_row)

        # Dedicated List Container Frame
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

        # Empty State Label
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

        # Initial candidate load
        self._on_session_changed()

    def _populate_sessions(self) -> None:
        self.session_combo.clear()
        sessions = self.session_service.session_repo.get_all(include_deleted=False)
        sessions.sort(key=lambda s: (not s.is_active, -s.started_at))
        for s in sessions:
            status_tag = "[Active]" if s.is_active else "[Ended]"
            display_name = self.session_service.get_session_display_name(s.session_id)
            time_str = datetime.datetime.fromtimestamp(s.started_at).strftime("%b %d, %I:%M %p")
            label = f"{status_tag} {display_name} - {time_str}"
            self.session_combo.addItem(label, s.session_id)

    def _on_session_changed(self) -> None:
        session_id = self.session_combo.currentData()
        self.selected_serials.clear()
        if not session_id:
            self.candidate_students = []
            self._apply_filters()
            return

        all_students = self.student_service.student_repo.get_all(include_deleted=False)
        attendances = self.attendance_service.attendance_repo.get_by_session(session_id)
        attended_serials = {att.student_serial_number for att in attendances if not att.pending_delete}
        self.candidate_students = [s for s in all_students if s.student_serial_number not in attended_serials]
        self.candidate_students.sort(key=lambda s: s.student_name.lower())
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

        if not self.candidate_students:
            if self.session_combo.count() == 0:
                self.empty_lbl.setText("No sessions available.")
            else:
                self.empty_lbl.setText("All registered students are already marked present for this session.")
            self.empty_lbl.show()
            self.table.hide()
        elif not self._current_filtered_students:
            self.empty_lbl.setText("No eligible students match your filter criteria.")
            self.empty_lbl.show()
            self.table.hide()
        else:
            self.empty_lbl.hide()
            self.table.show()

            for row, s in enumerate(self._current_filtered_students):
                chk_item = QTableWidgetItem()
                chk_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                is_checked = s.student_serial_number in self.selected_serials
                chk_item.setCheckState(Qt.CheckState.Checked if is_checked else Qt.CheckState.Unchecked)
                chk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                name_item = QTableWidgetItem(s.student_name)
                name_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

                serial_item = QTableWidgetItem(s.student_serial_number)
                serial_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

                faculty_item = QTableWidgetItem(s.faculty)
                faculty_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

                self.table.setItem(row, 0, chk_item)
                self.table.setItem(row, 1, name_item)
                self.table.setItem(row, 2, serial_item)
                self.table.setItem(row, 3, faculty_item)

        self._is_populating = False

    def _on_cell_clicked(self, row: int, col: int) -> None:
        chk_item = self.table.item(row, 0)
        if not chk_item:
            return
        new_state = Qt.CheckState.Unchecked if chk_item.checkState() == Qt.CheckState.Checked else Qt.CheckState.Checked
        chk_item.setCheckState(new_state)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._is_populating or item.column() != 0:
            return
        row = item.row()
        if 0 <= row < len(self._current_filtered_students):
            s = self._current_filtered_students[row]
            if item.checkState() == Qt.CheckState.Checked:
                self.selected_serials.add(s.student_serial_number)
            else:
                self.selected_serials.discard(s.student_serial_number)
            self._update_counter_label()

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
        session_id = self.session_combo.currentData()
        if not session_id or not self.selected_serials:
            return
        self.attendance_service.manual_check_in(session_id, list(self.selected_serials))
        self.accept()


class AttendanceView(QWidget):
    """
    Attendance Registry View:
    - Top counter: Showing X Recorded Attendances.
    - Dedicated search fields (Name, Serial, Faculty, Session).
    - Strictly ordered by scan_time DESC.
    - Table columns: Serial No., Student Name, Faculty, Session Name, Scan Time, Actions.
    - Live prepending on incoming scans.
    - CSV export.
    """

    attendance_changed = Signal()

    def __init__(
        self,
        attendance_service: AttendanceService,
        session_service: SessionService,
        student_service: StudentService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.attendance_service = attendance_service
        self.session_service = session_service
        self.student_service = student_service

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Header
        self.header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title_lbl = QLabel("Attendance Registry")
        title_lbl.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        self.count_badge = QLabel("Showing 0 Recorded Attendances")
        self.count_badge.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY};")
        title_box.addWidget(title_lbl)
        title_box.addWidget(self.count_badge)
        self.header_row.addLayout(title_box)

        self.header_row.addStretch()

        # Add Attendance Button (Green)
        self.add_attendance_btn = QPushButton("+ Add Attendance")
        self.add_attendance_btn.setObjectName("successButton")
        self.add_attendance_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_attendance_btn.setStyleSheet("""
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
        self.add_attendance_btn.clicked.connect(self._open_add_attendance_dialog)
        self.header_row.addWidget(self.add_attendance_btn)

        # Export CSV Button (moved to top-right header)
        self.export_btn = QPushButton("Export CSV")
        self.export_btn.setObjectName("primaryButton")
        self.export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 6px;
                padding: 6px 14px;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
                border-color: #3b82f6;
                color: #ffffff;
            }
            QPushButton:pressed {
                background-color: #1e3a8a;
            }
        """)
        self.export_btn.clicked.connect(self._on_export_csv)
        self.header_row.addWidget(self.export_btn)

        layout.addLayout(self.header_row)

        # Dedicated Search Filters Row (Name, Serial, Faculty, Session - RFID removed)
        filter_frame = QFrame()
        filter_frame.setStyleSheet(f"""
            QFrame {{
                background-color: #222222;
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                padding: 6px;
            }}
        """)
        f_layout = QHBoxLayout(filter_frame)
        f_layout.setContentsMargins(8, 4, 8, 4)
        f_layout.setSpacing(10)

        # Name input
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Student name...")
        self.name_input.textChanged.connect(self._apply_filters)
        f_layout.addWidget(QLabel("Name:"))
        f_layout.addWidget(self.name_input)

        # Serial input
        self.serial_input = QLineEdit()
        self.serial_input.setPlaceholderText("Serial...")
        self.serial_input.setFixedWidth(120)
        self.serial_input.textChanged.connect(self._apply_filters)
        f_layout.addWidget(QLabel("Serial:"))
        f_layout.addWidget(self.serial_input)

        # Faculty input
        self.faculty_input = QLineEdit()
        self.faculty_input.setPlaceholderText("Faculty...")
        self.faculty_input.setFixedWidth(130)
        self.faculty_input.textChanged.connect(self._apply_filters)
        f_layout.addWidget(QLabel("Faculty:"))
        f_layout.addWidget(self.faculty_input)

        # Session input
        self.session_input = QLineEdit()
        self.session_input.setPlaceholderText("Session...")
        self.session_input.setFixedWidth(150)
        self.session_input.textChanged.connect(self._apply_filters)
        f_layout.addWidget(QLabel("Session:"))
        f_layout.addWidget(self.session_input)

        # Reset button
        reset_btn = QPushButton("Reset")
        reset_btn.clicked.connect(self._reset_filters)
        f_layout.addWidget(reset_btn)

        layout.addWidget(filter_frame)

        # Table: 6 columns (RFID Tag removed)
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels([
            "Serial No.", "Student Name", "Faculty", "Session Name", "Scan Time", "Actions"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(5, 115)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)

        self.refresh()

    def refresh(self) -> None:
        self._apply_filters()

    def _reset_filters(self) -> None:
        self.name_input.clear()
        self.serial_input.clear()
        self.faculty_input.clear()
        self.session_input.clear()
        self.refresh()

    def _apply_filters(self) -> None:
        name_f = self.name_input.text().strip()
        serial_f = self.serial_input.text().strip()
        fac_f = self.faculty_input.text().strip()
        sess_f = self.session_input.text().strip()

        # Multi-field reactive search from service
        records = self.attendance_service.search_attendances(
            student_query=name_f,
            serial_query=serial_f,
            faculty_query=fac_f,
            subject_query=sess_f,
            include_deleted=False,
        )

        # Strictly ordered by scan_time DESC
        records.sort(key=lambda x: x.get("scan_time", 0), reverse=True)

        self.count_badge.setText(f"Showing {len(records)} Recorded Attendances")
        self.table.setRowCount(len(records))

        for row, att in enumerate(records):
            self._render_row(row, att)

    def _render_row(self, row: int, att: Dict[str, Any]) -> None:
        serial_item = QTableWidgetItem(att.get("student_serial_number", ""))
        name_item = QTableWidgetItem(att.get("student_name", "Unknown"))
        faculty_item = QTableWidgetItem(att.get("faculty", ""))

        sess_name = f"{att.get('subject_name', 'Session')} ({att.get('class_type', '').capitalize()})"
        sess_item = QTableWidgetItem(sess_name)

        scan_ts = att.get("scan_time", 0)
        time_str = datetime.datetime.fromtimestamp(scan_ts).strftime("%b %d, %Y - %I:%M:%S %p")
        time_item = QTableWidgetItem(time_str)

        self.table.setItem(row, 0, serial_item)
        self.table.setItem(row, 1, name_item)
        self.table.setItem(row, 2, faculty_item)
        self.table.setItem(row, 3, sess_item)
        self.table.setItem(row, 4, time_item)

        # Action: Remove button
        att_id = att.get("attendance_id")
        action_widget = QWidget()
        act_layout = QHBoxLayout(action_widget)
        act_layout.setContentsMargins(4, 0, 4, 0)
        act_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        del_btn = QPushButton("Remove")
        del_btn.setFixedSize(68, 24)
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.setStyleSheet("""
            QPushButton {
                background-color: #241416;
                border: 1px solid #7f1d1d;
                border-radius: 6px;
                color: #f87171;
                font-size: 11px;
                font-weight: 600;
                padding: 2px 6px;
            }
            QPushButton:hover {
                background-color: #450a0a;
                border-color: #dc2626;
                color: #ffffff;
            }
        """)
        del_btn.clicked.connect(lambda ch=False, a_id=att_id: self._remove_attendance(a_id))
        act_layout.addWidget(del_btn)
        self.table.setCellWidget(row, 5, action_widget)

    def on_live_scan(self, event: ScanReceivedEvent) -> None:
        """Prepends new real-time scan directly to row 0 with highlight."""
        if event.is_duplicate or event.is_late_rejected:
            return

        session = self.session_service.session_repo.get_by_id(event.session_id)
        class_obj = self.session_service.class_repo.get_by_id(session.class_id) if session else None

        att_data = {
            "attendance_id": event.attendance_id or "",
            "student_serial_number": event.student_serial,
            "student_name": event.student_name,
            "faculty": event.faculty,
            "subject_name": class_obj.subject_name if class_obj else "Session",
            "class_type": class_obj.class_type if class_obj else "",
            "scan_time": event.scan_time,
        }

        self.table.insertRow(0)
        self._render_row(0, att_data)

        # Brief green flash animation
        for c in range(5):
            item = self.table.item(0, c)
            if item:
                item.setBackground(Qt.GlobalColor.darkGreen)

        QTimer.singleShot(1500, lambda: self._clear_row_highlight(0))

        count_txt = self.count_badge.text()
        try:
            curr_c = int(count_txt.split()[1]) + 1
            self.count_badge.setText(f"Showing {curr_c} Recorded Attendances")
        except Exception:
            pass

    def _clear_row_highlight(self, row: int) -> None:
        if row < self.table.rowCount():
            for c in range(5):
                item = self.table.item(row, c)
                if item:
                    item.setBackground(Qt.BrushStyle.NoBrush)

    def _remove_attendance(self, attendance_id: str) -> None:
        confirm = QMessageBox.question(
            self,
            "Confirm Remove",
            "Are you sure you want to delete this attendance record?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.attendance_service.delete_attendance(attendance_id)
            self.refresh()
            self.attendance_changed.emit()

    def _on_export_csv(self) -> None:
        if self.table.rowCount() == 0:
            QMessageBox.information(self, "Export", "No records to export.")
            return

        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Export Attendances to CSV",
            "all_attendances.csv",
            "CSV Files (*.csv)",
        )
        if not filename:
            return

        try:
            with open(filename, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Serial Number", "Student Name", "Faculty", "Session Name", "Scan Time"])
                for r in range(self.table.rowCount()):
                    row_data = [self.table.item(r, col).text() if self.table.item(r, col) else "" for col in range(5)]
                    writer.writerow(row_data)
            QMessageBox.information(self, "Export Success", f"Successfully exported {self.table.rowCount()} rows to CSV.")
        except Exception as err:
            QMessageBox.critical(self, "Export Error", f"Could not write CSV: {err}")

    def _open_add_attendance_dialog(self) -> None:
        sessions = self.session_service.session_repo.get_all(include_deleted=False)
        if not sessions:
            QMessageBox.information(
                self,
                "No Sessions Available",
                "Please start or schedule an attendance session before manually adding attendances.",
            )
            return

        dlg = AddAttendanceDialog(
            session_service=self.session_service,
            attendance_service=self.attendance_service,
            student_service=self.student_service,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.attendance_changed.emit()
