"""Attendance Registry View: Reactive search, newest-first ordering, live prepending, and CSV export."""

import csv
import datetime
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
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
    COLOR_BORDER,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)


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

        # Bottom Action Bar anchored in the bottom right corner
        self.bottom_bar = QHBoxLayout()
        self.bottom_bar.setContentsMargins(0, 4, 0, 0)
        self.bottom_bar.addStretch()

        self.export_btn = QPushButton("Export CSV")
        self.export_btn.setObjectName("primaryButton")
        self.export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_btn.clicked.connect(self._on_export_csv)
        self.bottom_bar.addWidget(self.export_btn)

        layout.addLayout(self.bottom_bar)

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
