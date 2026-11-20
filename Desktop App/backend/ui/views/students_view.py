"""Students Registry View with separate search fields and attendance history profile dialog."""

import datetime
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.database.models import StudentModel
from backend.services.attendance_service import AttendanceService
from backend.services.session_service import SessionService
from backend.services.student_service import StudentService
from backend.ui.styles import (
    COLOR_ACCENT_BLUE,
    COLOR_ACCENT_GREEN,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)


class RemovableRFIDBadge(QFrame):
    """Interactive RFID badge with a hoverable '✕' delete button."""

    delete_requested = Signal(str)

    def __init__(self, rfid_text: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.rfid_text = rfid_text
        self.setStyleSheet("""
            RemovableRFIDBadge {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 4px;
            }
            RemovableRFIDBadge:hover {
                background-color: #1e3a8a;
                border-color: #3b82f6;
            }
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 4, 2)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl = QLabel(rfid_text)
        self.lbl.setStyleSheet("color: #93c5fd; font-size: 11px; font-weight: 600; border: none; background: transparent;")
        layout.addWidget(self.lbl)

        self.x_btn = QPushButton("✕")
        self.x_btn.setFixedSize(14, 14)
        self.x_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.x_btn.setToolTip(f"Remove card {rfid_text}")
        self.x_btn.setStyleSheet("""
            QPushButton {
                color: #94a3b8;
                background: transparent;
                border: none;
                font-size: 10px;
                font-weight: 700;
                padding: 0;
            }
            QPushButton:hover {
                color: #ef4444;
                background-color: #451a1a;
                border-radius: 2px;
            }
        """)
        self.x_btn.clicked.connect(lambda: self.delete_requested.emit(self.rfid_text))
        self.x_btn.hide()
        layout.addWidget(self.x_btn)

    def enterEvent(self, event):
        self.x_btn.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.x_btn.hide()
        super().leaveEvent(event)


class StudentHistoryDialog(QDialog):
    """Profile dialog showing student details and expandable class attendance accordions."""

    def __init__(
        self,
        student_serial: str,
        student_name: str,
        faculty: str,
        rfid_list: List[str],
        attendance_service: AttendanceService,
        session_service: SessionService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.student_serial = student_serial
        self.attendance_service = attendance_service
        self.session_service = session_service

        self.setWindowTitle(f"Student Profile & Attendance: {student_name}")
        self.setMinimumWidth(740)
        self.setMinimumHeight(600)
        self.resize(760, 620)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: #1e1e1e;
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        # Header Info Card - sleek, compact, constrained height
        info_card = QFrame()
        info_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        info_card.setStyleSheet("""
            QFrame {
                background-color: #252526;
                border: 1px solid #333333;
                border-radius: 8px;
            }
        """)
        info_layout = QVBoxLayout(info_card)
        info_layout.setContentsMargins(14, 12, 14, 12)
        info_layout.setSpacing(5)

        # Query all attendances for this student serial
        all_att = self.attendance_service.attendance_repo._query_all(
            "SELECT * FROM Attendances WHERE student_serial_number = ? AND pending_delete = 0 ORDER BY scan_time DESC",
            (student_serial,),
        )

        # Row 1: Student Name on left, Total Attended count on right
        top_row = QHBoxLayout()
        title_lbl = QLabel(student_name)
        title_lbl.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        top_row.addWidget(title_lbl)
        top_row.addStretch()

        total_lbl = QLabel(f"✓ {len(all_att)} Total Sessions Attended")
        total_lbl.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {COLOR_ACCENT_GREEN}; border: none; background: transparent;")
        top_row.addWidget(total_lbl)
        info_layout.addLayout(top_row)

        # Row 2: Serial Number as text
        serial_lbl = QLabel(f"Serial Number: {student_serial}")
        serial_lbl.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        info_layout.addWidget(serial_lbl)

        # Row 3: Faculty as text
        faculty_lbl = QLabel(f"Faculty: {faculty}")
        faculty_lbl.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        info_layout.addWidget(faculty_lbl)

        # Row 4: Associated RFIDs as list of labels
        rfid_row = QHBoxLayout()
        rfid_row.setSpacing(6)
        rfid_lbl = QLabel("Associated RFIDs:")
        rfid_lbl.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_MUTED}; border: none; background: transparent;")
        rfid_row.addWidget(rfid_lbl)

        if not rfid_list:
            no_card = QLabel("Unassigned")
            no_card.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 11px; font-style: italic; border: none; background: transparent;")
            rfid_row.addWidget(no_card)
        else:
            for card_uid in rfid_list:
                badge = QLabel(card_uid)
                badge.setStyleSheet("""
                    background-color: #172554;
                    color: #93c5fd;
                    font-size: 10px;
                    font-weight: 700;
                    padding: 2px 6px;
                    border-radius: 4px;
                    border: 1px solid #1e40af;
                """)
                rfid_row.addWidget(badge)
        rfid_row.addStretch()
        info_layout.addLayout(rfid_row)

        layout.addWidget(info_card)

        # Group attendances by Class and gather unique options
        classes_map: Dict[str, List[Any]] = {}
        unique_subjects_set = set()
        unique_rooms_set = set()
        unique_years_set = set()

        for att in all_att:
            session = self.session_service.session_repo.get_by_id(att["session_id"])
            if session:
                cid = session.class_id
                if cid not in classes_map:
                    classes_map[cid] = []
                classes_map[cid].append((att, session))
                class_obj = self.session_service.class_repo.get_by_id(cid)
                if class_obj:
                    if class_obj.subject_name:
                        unique_subjects_set.add(class_obj.subject_name.strip())
                    if class_obj.class_room:
                        unique_rooms_set.add(class_obj.class_room.strip())
                dt = datetime.datetime.fromtimestamp(session.started_at)
                unique_years_set.add(dt.year)

        # Dedicated Search Filters Frame
        filter_frame = QFrame()
        filter_frame.setObjectName("historyFilterFrame")
        filter_frame.setStyleSheet(f"""
            QFrame#historyFilterFrame {{
                background-color: #222222;
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
            }}
            QLabel {{
                background: transparent;
                border: none;
                color: {COLOR_TEXT_SECONDARY};
                font-size: 11px;
                font-weight: 600;
                padding: 0px;
            }}
            QComboBox {{
                background-color: #181818;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 3px 8px;
                color: #f1f1f1;
                font-size: 11px;
                min-height: 22px;
            }}
            QComboBox:hover {{
                border-color: #3b82f6;
            }}
        """)
        filter_layout = QVBoxLayout(filter_frame)
        filter_layout.setContentsMargins(10, 8, 10, 8)
        filter_layout.setSpacing(6)

        # Row 1: Subject, Class Type, Room
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        row1.addWidget(QLabel("Subject:"))
        self.subject_combo = QComboBox()
        self.subject_combo.addItem("All Subjects")
        for subj in sorted(unique_subjects_set):
            self.subject_combo.addItem(subj)
        row1.addWidget(self.subject_combo, stretch=1)

        row1.addWidget(QLabel("Type:"))
        self.type_combo = QComboBox()
        self.type_combo.addItems(["All Types", "Course", "Lab", "Seminar"])
        row1.addWidget(self.type_combo)

        row1.addWidget(QLabel("Room:"))
        self.room_combo = QComboBox()
        self.room_combo.addItem("All Rooms")
        for rm in sorted(unique_rooms_set):
            self.room_combo.addItem(rm)
        row1.addWidget(self.room_combo)

        filter_layout.addLayout(row1)

        # Row 2: Date (Day, Month, Year) + Reset Button
        row2 = QHBoxLayout()
        row2.setSpacing(8)
        row2.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        row2.addWidget(QLabel("Day:"))
        self.day_combo = QComboBox()
        self.day_combo.addItem("All Days", None)
        for d in range(1, 32):
            self.day_combo.addItem(f"{d:02d}", d)
        row2.addWidget(self.day_combo)

        row2.addWidget(QLabel("Month:"))
        self.month_combo = QComboBox()
        self.month_combo.addItem("All Months", None)
        months = [
            (1, "01 - Jan"), (2, "02 - Feb"), (3, "03 - Mar"), (4, "04 - Apr"),
            (5, "05 - May"), (6, "06 - Jun"), (7, "07 - Jul"), (8, "08 - Aug"),
            (9, "09 - Sep"), (10, "10 - Oct"), (11, "11 - Nov"), (12, "12 - Dec"),
        ]
        for m_num, m_label in months:
            self.month_combo.addItem(m_label, m_num)
        row2.addWidget(self.month_combo)

        row2.addWidget(QLabel("Year:"))
        self.year_combo = QComboBox()
        self.year_combo.addItem("All Years", None)
        if not unique_years_set:
            unique_years_set.add(datetime.datetime.now().year)
        for yr in sorted(unique_years_set, reverse=True):
            self.year_combo.addItem(str(yr), yr)
        row2.addWidget(self.year_combo)

        row2.addStretch()

        reset_btn = QPushButton("Reset")
        reset_btn.setFixedSize(70, 26)
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                color: #cbd5e1;
                font-size: 11px;
                font-weight: 600;
                padding: 2px 10px;
            }
            QPushButton:hover {
                background-color: #383838;
                color: #ffffff;
            }
        """)
        reset_btn.clicked.connect(self._reset_filters)
        row2.addWidget(reset_btn)

        filter_layout.addLayout(row2)
        layout.addWidget(filter_frame)

        # Scroll Area for Class Accordions
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        scroll.setStyleSheet("background: transparent; border: none;")

        scroll_widget = QWidget()
        scroll_widget.setStyleSheet("background: transparent;")
        acc_layout = QVBoxLayout(scroll_widget)
        acc_layout.setContentsMargins(0, 0, 0, 0)
        acc_layout.setSpacing(10)

        self.empty_lbl = QLabel()
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-style: italic; font-size: 13px; padding: 20px;")
        acc_layout.addWidget(self.empty_lbl)

        self.card_widgets: List[Dict[str, Any]] = []

        if not classes_map:
            self.empty_lbl.setText("No attendance records found for this student.")
            self.empty_lbl.show()
        else:
            self.empty_lbl.hide()
            for cid, att_list in classes_map.items():
                class_obj = self.session_service.class_repo.get_by_id(cid)
                class_name = class_obj.subject_name.strip() if class_obj and class_obj.subject_name else "Unknown Class"
                class_type = class_obj.class_type.strip() if class_obj and class_obj.class_type else ""
                class_room = class_obj.class_room.strip() if class_obj and class_obj.class_room else "-"

                accordion_card = QFrame()
                accordion_card.setStyleSheet(f"""
                    QFrame {{
                        background-color: #222222;
                        border: 1px solid {COLOR_BORDER};
                        border-radius: 8px;
                    }}
                """)
                card_vbox = QVBoxLayout(accordion_card)
                card_vbox.setContentsMargins(8, 6, 8, 6)
                card_vbox.setSpacing(4)

                # Accordion Header Button: Starts Collapsed (▶)
                toggle_btn = QPushButton(f"▶ {class_name} ({class_type.capitalize()})  •  {len(att_list)} Sessions Attended")
                toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                toggle_btn.setStyleSheet(f"""
                    QPushButton {{
                        text-align: left;
                        font-weight: 700;
                        font-size: 12px;
                        color: {COLOR_TEXT_PRIMARY};
                        background: transparent;
                        border: none;
                        padding: 3px 4px;
                    }}
                    QPushButton:hover {{
                        color: #60a5fa;
                    }}
                """)

                # Nested Sessions Table: Starts Hidden (Collapsed)
                nested_table = QTableWidget()
                nested_table.setColumnCount(3)
                nested_table.setHorizontalHeaderLabels(["Session Date", "Room", "Scan Timestamp"])
                nested_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
                nested_table.horizontalHeader().setFixedHeight(26)
                nested_table.horizontalHeader().setStyleSheet("""
                    QHeaderView::section {
                        background-color: #252526;
                        color: #9e9e9e;
                        font-weight: 600;
                        font-size: 11px;
                        padding: 2px 4px;
                        border: none;
                        border-bottom: 1px solid #333333;
                    }
                """)
                nested_table.verticalHeader().setVisible(False)
                nested_table.verticalHeader().setDefaultSectionSize(38)
                nested_table.hide()  # Collapsed initially!

                card_data = {
                    "card": accordion_card,
                    "btn": toggle_btn,
                    "table": nested_table,
                    "class_name": class_name,
                    "class_type": class_type,
                    "class_room": class_room,
                    "att_list": att_list,
                    "matching_count": len(att_list),
                }

                def make_toggle(cd=card_data):
                    def handler():
                        tbl = cd["table"]
                        btn = cd["btn"]
                        nm = f"{cd['class_name']} ({cd['class_type'].capitalize()})"
                        cnt = cd["matching_count"]
                        if not tbl.isHidden():
                            tbl.hide()
                            btn.setText(f"▶ {nm}  •  {cnt} Sessions Attended")
                        else:
                            tbl.show()
                            btn.setText(f"▼ {nm}  •  {cnt} Sessions Attended")
                    return handler

                toggle_btn.clicked.connect(make_toggle())

                card_vbox.addWidget(toggle_btn)
                card_vbox.addWidget(nested_table)
                acc_layout.addWidget(accordion_card)
                self.card_widgets.append(card_data)

        acc_layout.addStretch()
        scroll.setWidget(scroll_widget)
        layout.addWidget(scroll, 1)

        # Close button
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignRight)

        # Connect filter signals
        self.subject_combo.currentIndexChanged.connect(self._apply_filters)
        self.type_combo.currentIndexChanged.connect(self._apply_filters)
        self.room_combo.currentIndexChanged.connect(self._apply_filters)
        self.day_combo.currentIndexChanged.connect(self._apply_filters)
        self.month_combo.currentIndexChanged.connect(self._apply_filters)
        self.year_combo.currentIndexChanged.connect(self._apply_filters)

        # Initial populate of tables
        self._apply_filters()

    def _reset_filters(self) -> None:
        self.subject_combo.setCurrentIndex(0)
        self.type_combo.setCurrentIndex(0)
        self.room_combo.setCurrentIndex(0)
        self.day_combo.setCurrentIndex(0)
        self.month_combo.setCurrentIndex(0)
        self.year_combo.setCurrentIndex(0)

    def _apply_filters(self) -> None:
        if not self.card_widgets:
            return

        sub_q = self.subject_combo.currentText()
        type_q = self.type_combo.currentText().lower()
        room_q = self.room_combo.currentText()
        day_q = self.day_combo.currentData()
        month_q = self.month_combo.currentData()
        year_q = self.year_combo.currentData()

        any_visible = False
        for item in self.card_widgets:
            if sub_q != "All Subjects" and item["class_name"] != sub_q:
                item["card"].hide()
                continue
            if type_q != "all types" and item["class_type"].lower() != type_q:
                item["card"].hide()
                continue
            if room_q != "All Rooms" and item["class_room"] != room_q:
                item["card"].hide()
                continue

            matching_sessions = []
            for att_row, sess_row in item["att_list"]:
                dt = datetime.datetime.fromtimestamp(sess_row.started_at)
                if day_q is not None and dt.day != day_q:
                    continue
                if month_q is not None and dt.month != month_q:
                    continue
                if year_q is not None and dt.year != year_q:
                    continue
                matching_sessions.append((att_row, sess_row))

            if not matching_sessions:
                item["card"].hide()
            else:
                item["card"].show()
                any_visible = True
                item["matching_count"] = len(matching_sessions)

                table = item["table"]
                table.setRowCount(len(matching_sessions))
                table_height = max(70, min(380, 28 + (len(matching_sessions) * 38)))
                table.setFixedHeight(table_height)

                for r, (att_row, sess_row) in enumerate(matching_sessions):
                    d_str = datetime.datetime.fromtimestamp(sess_row.started_at).strftime("%b %d, %Y")
                    time_scan = datetime.datetime.fromtimestamp(att_row["scan_time"]).strftime("%I:%M:%S %p")
                    room_str = item["class_room"] if item["class_room"] else "-"

                    d_item = QTableWidgetItem(d_str)
                    d_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    r_item = QTableWidgetItem(room_str)
                    r_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    t_item = QTableWidgetItem(time_scan)
                    t_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                    table.setItem(r, 0, d_item)
                    table.setItem(r, 1, r_item)
                    table.setItem(r, 2, t_item)

                arrow = "▼" if not table.isHidden() else "▶"
                item["btn"].setText(f"{arrow} {item['class_name']} ({item['class_type'].capitalize()})  •  {len(matching_sessions)} Sessions Attended")

        if not any_visible:
            self.empty_lbl.setText("No attendance records match the selected filter criteria.")
            self.empty_lbl.show()
        else:
            self.empty_lbl.hide()


class EditStudentDialog(QDialog):
    """Dialog to update student name or faculty."""

    def __init__(self, serial_num: str, name: str, faculty: str, student_service: StudentService, parent=None):
        super().__init__(parent)
        self.serial_num = serial_num
        self.student_service = student_service

        self.setWindowTitle(f"Edit Student: {serial_num}")
        self.setFixedWidth(380)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: #1e1e1e;
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        layout.addWidget(QLabel(f"Student Serial: {serial_num}"))

        layout.addWidget(QLabel("Full Name:"))
        self.name_input = QLineEdit(name)
        self.name_input.returnPressed.connect(self._on_save)
        layout.addWidget(self.name_input)

        layout.addWidget(QLabel("Faculty:"))
        self.faculty_input = QLineEdit(faculty)
        self.faculty_input.returnPressed.connect(self._on_save)
        layout.addWidget(self.faculty_input)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setFixedSize(90, 32)
        cancel_btn.setAutoDefault(False)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        save_btn = QPushButton("Save")
        save_btn.setObjectName("primaryButton")
        save_btn.setFixedSize(90, 32)
        save_btn.setDefault(True)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(save_btn)

        layout.addLayout(btn_row)

    def _on_save(self) -> None:
        name = self.name_input.text().strip()
        faculty = self.faculty_input.text().strip()
        if not name or not faculty:
            QMessageBox.warning(self, "Validation", "Name and faculty cannot be empty.")
            return

        # Update all rows with this serial
        now = int(datetime.datetime.now().timestamp())
        self.student_service.student_repo.update_student_details(
            serial=self.serial_num, name=name, faculty=faculty, updated_at=now
        )
        self.accept()


class AddStudentDialog(QDialog):
    """Dialog to register a new student with Full Name, Serial Number, Faculty, and RFID."""

    def __init__(self, student_service: StudentService, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.student_service = student_service

        self.setWindowTitle("Add New Student")
        self.setFixedWidth(400)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: #1e1e1e;
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
            }}
            QLabel {{
                color: #cbd5e1;
                font-size: 11px;
                font-weight: 600;
            }}
            QLineEdit {{
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #ffffff;
                padding: 6px 10px;
                font-size: 12px;
            }}
            QLineEdit:focus {{
                border-color: #3b82f6;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title_lbl = QLabel("Register New Student")
        title_lbl.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        layout.addWidget(title_lbl)

        layout.addWidget(QLabel("Full Name:"))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("e.g. John Doe")
        self.name_input.returnPressed.connect(self._on_register_clicked)
        layout.addWidget(self.name_input)

        layout.addWidget(QLabel("Student Serial Number:"))
        self.serial_input = QLineEdit()
        self.serial_input.setPlaceholderText("e.g. 12345 or CS-101")
        self.serial_input.returnPressed.connect(self._on_register_clicked)
        layout.addWidget(self.serial_input)

        layout.addWidget(QLabel("Faculty / Department:"))
        self.faculty_input = QLineEdit()
        self.faculty_input.setPlaceholderText("e.g. Automation & Computers")
        self.faculty_input.returnPressed.connect(self._on_register_clicked)
        layout.addWidget(self.faculty_input)

        layout.addWidget(QLabel("RFID Card UID:"))
        self.rfid_input = QLineEdit()
        self.rfid_input.setPlaceholderText("e.g. 83B0A837")
        self.rfid_input.textEdited.connect(self._on_rfid_edited)
        self.rfid_input.returnPressed.connect(self._on_register_clicked)
        layout.addWidget(self.rfid_input)

        layout.addSpacing(6)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setFixedSize(90, 32)
        self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)

        self.register_btn = QPushButton("Register")
        self.register_btn.setObjectName("primaryButton")
        self.register_btn.setFixedSize(90, 32)
        self.register_btn.setDefault(True)
        self.register_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.register_btn.clicked.connect(self._on_register_clicked)
        btn_row.addWidget(self.register_btn)

        layout.addLayout(btn_row)

    def _on_rfid_edited(self, text: str) -> None:
        pos = self.rfid_input.cursorPosition()
        self.rfid_input.setText(text.upper())
        self.rfid_input.setCursorPosition(pos)

    def _on_register_clicked(self) -> None:
        name = self.name_input.text().strip()
        serial = self.serial_input.text().strip()
        faculty = self.faculty_input.text().strip()
        rfid = self.rfid_input.text().strip().upper()

        if not name or not serial or not faculty or not rfid:
            QMessageBox.warning(self, "Validation", "All fields (Full Name, Serial Number, Faculty, and RFID) are required.")
            return

        res = self.student_service.register_student(
            rfid=rfid,
            student_serial_number=serial,
            student_name=name,
            faculty=faculty,
        )

        if res.get("status") == "ERROR":
            QMessageBox.warning(self, "Registration Error", res.get("message", "Failed to register student."))
            return

        if res.get("status") == "ALREADY_REGISTERED":
            QMessageBox.information(self, "Already Registered", res.get("message", "This RFID card is already assigned to this student."))

        self.accept()


class StudentsView(QWidget):
    """
    Students Registry View:
    - Dedicated separate search fields: Serial, Name, Faculty, RFID.
    - Table displaying students with multiple RFID badges.
    - Edit and Remove actions.
    - History button opening the Student History Profile Dialog with expandable accordions.
    """

    student_changed = Signal()

    def __init__(
        self,
        student_service: StudentService,
        attendance_service: AttendanceService,
        session_service: SessionService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.student_service = student_service
        self.attendance_service = attendance_service
        self.session_service = session_service

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Header
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title_lbl = QLabel("Students Registry")
        title_lbl.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        self.count_lbl = QLabel("Total Students: 0")
        self.count_lbl.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY};")
        title_box.addWidget(title_lbl)
        title_box.addWidget(self.count_lbl)
        header_row.addLayout(title_box)
        header_row.addStretch()

        self.remove_inactive_btn = QPushButton("Remove Inactive Students")
        self.remove_inactive_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_inactive_btn.setStyleSheet("""
            QPushButton {
                background-color: #3b1818;
                border: 1px solid #991b1b;
                border-radius: 6px;
                padding: 6px 14px;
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
        self.remove_inactive_btn.clicked.connect(self._on_remove_inactive_clicked)
        header_row.addWidget(self.remove_inactive_btn)

        self.add_student_btn = QPushButton("+ Add Student")
        self.add_student_btn.setObjectName("successButton")
        self.add_student_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_student_btn.setStyleSheet("""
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
        self.add_student_btn.clicked.connect(self._on_add_student_clicked)
        header_row.addWidget(self.add_student_btn)

        layout.addLayout(header_row)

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
        f_layout = QHBoxLayout(filter_frame)
        f_layout.setContentsMargins(8, 4, 8, 4)
        f_layout.setSpacing(10)

        # Serial filter
        self.serial_input = QLineEdit()
        self.serial_input.setPlaceholderText("Serial No...")
        self.serial_input.setFixedWidth(120)
        self.serial_input.textChanged.connect(self._apply_filters)
        f_layout.addWidget(QLabel("Serial:"))
        f_layout.addWidget(self.serial_input)

        # Name filter
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Student name...")
        self.name_input.textChanged.connect(self._apply_filters)
        f_layout.addWidget(QLabel("Name:"))
        f_layout.addWidget(self.name_input)

        # Faculty filter
        self.faculty_input = QLineEdit()
        self.faculty_input.setPlaceholderText("Faculty...")
        self.faculty_input.setFixedWidth(140)
        self.faculty_input.textChanged.connect(self._apply_filters)
        f_layout.addWidget(QLabel("Faculty:"))
        f_layout.addWidget(self.faculty_input)

        # RFID filter
        self.rfid_input = QLineEdit()
        self.rfid_input.setPlaceholderText("RFID...")
        self.rfid_input.setFixedWidth(130)
        self.rfid_input.textChanged.connect(self._apply_filters)
        f_layout.addWidget(QLabel("RFID:"))
        f_layout.addWidget(self.rfid_input)

        # Reset button
        reset_btn = QPushButton("Reset")
        reset_btn.clicked.connect(self._reset_filters)
        f_layout.addWidget(reset_btn)

        layout.addWidget(filter_frame)

        # Students Data Table
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Serial No.", "Full Name", "Faculty", "Associated RFIDs", "Actions"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(4, 250)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)

        self.refresh()

    def refresh(self) -> None:
        self._apply_filters()

    def _reset_filters(self) -> None:
        self.serial_input.clear()
        self.name_input.clear()
        self.faculty_input.clear()
        self.rfid_input.clear()
        self.refresh()

    def _apply_filters(self) -> None:
        serial_f = self.serial_input.text().strip()
        name_f = self.name_input.text().strip()
        faculty_f = self.faculty_input.text().strip()
        rfid_f = self.rfid_input.text().strip()

        # Query grouped students from repo
        grouped = self.student_service.student_repo.search_students(
            name_query=name_f,
            serial_query=serial_f,
            faculty_query=faculty_f,
            rfid_query=rfid_f,
            include_deleted=False,
        )

        self.count_lbl.setText(f"Total Students: {len(grouped)}")
        self.table.setRowCount(len(grouped))

        for row, s in enumerate(grouped):
            serial_num = s["student_serial_number"]
            name = s["student_name"]
            faculty = s["faculty"]
            rfid_list = s.get("rfid_list", [])

            self.table.setItem(row, 0, QTableWidgetItem(serial_num))
            self.table.setItem(row, 1, QTableWidgetItem(name))
            self.table.setItem(row, 2, QTableWidgetItem(faculty))

            # RFID Badges Widget
            rfid_widget = QWidget()
            rfid_layout = QHBoxLayout(rfid_widget)
            rfid_layout.setContentsMargins(4, 0, 4, 0)
            rfid_layout.setSpacing(6)
            rfid_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

            if not rfid_list:
                no_rfid = QLabel("Unassigned (No RFID)")
                no_rfid.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-style: italic;")
                rfid_layout.addWidget(no_rfid)
            else:
                for uid in rfid_list:
                    badge = RemovableRFIDBadge(uid)
                    badge.delete_requested.connect(
                        lambda card=uid, s_num=serial_num, s_name=name: self._confirm_remove_rfid(card, s_num, s_name)
                    )
                    rfid_layout.addWidget(badge)
            rfid_layout.addStretch()
            self.table.setCellWidget(row, 3, rfid_widget)

            # Actions Widget
            actions_widget = QWidget()
            act_layout = QHBoxLayout(actions_widget)
            act_layout.setContentsMargins(6, 0, 6, 0)
            act_layout.setSpacing(8)
            act_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            # History Button
            hist_btn = QPushButton("History")
            hist_btn.setFixedSize(62, 24)
            hist_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            hist_btn.setStyleSheet("""
                QPushButton {
                    background-color: #1e293b;
                    border: 1px solid #475569;
                    border-radius: 6px;
                    color: #cbd5e1;
                    font-size: 11px;
                    font-weight: 600;
                    padding: 2px 6px;
                }
                QPushButton:hover {
                    background-color: #334155;
                    border-color: #94a3b8;
                    color: #ffffff;
                }
            """)
            hist_btn.clicked.connect(
                lambda ch=False, s_num=serial_num, s_name=name, s_fac=faculty, cards=rfid_list: self._open_history_dialog(
                    s_num, s_name, s_fac, cards
                )
            )
            act_layout.addWidget(hist_btn)

            # Edit Button
            edit_btn = QPushButton("Edit")
            edit_btn.setFixedSize(46, 24)
            edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            edit_btn.setStyleSheet("""
                QPushButton {
                    background-color: #172554;
                    border: 1px solid #1e40af;
                    border-radius: 6px;
                    color: #93c5fd;
                    font-size: 11px;
                    font-weight: 600;
                    padding: 2px 6px;
                }
                QPushButton:hover {
                    background-color: #1d4ed8;
                    border-color: #3b82f6;
                    color: #ffffff;
                }
            """)
            edit_btn.clicked.connect(
                lambda ch=False, s_num=serial_num, s_name=name, s_fac=faculty: self._open_edit_dialog(s_num, s_name, s_fac)
            )
            act_layout.addWidget(edit_btn)

            # Remove Button
            rem_btn = QPushButton("Remove")
            rem_btn.setFixedSize(64, 24)
            rem_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            rem_btn.setStyleSheet("""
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
            rem_btn.clicked.connect(lambda ch=False, s_num=serial_num, s_name=name: self._remove_student(s_num, s_name))
            act_layout.addWidget(rem_btn)

            self.table.setCellWidget(row, 4, actions_widget)

    def _open_history_dialog(self, serial_num: str, name: str, faculty: str, rfid_list: List[str]) -> None:
        dialog = StudentHistoryDialog(
            student_serial=serial_num,
            student_name=name,
            faculty=faculty,
            rfid_list=rfid_list,
            attendance_service=self.attendance_service,
            session_service=self.session_service,
            parent=self,
        )
        dialog.exec()

    def _open_edit_dialog(self, serial_num: str, name: str, faculty: str) -> None:
        dialog = EditStudentDialog(serial_num, name, faculty, self.student_service, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.student_changed.emit()

    def _on_add_student_clicked(self) -> None:
        dialog = AddStudentDialog(self.student_service, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.student_changed.emit()

    def _confirm_remove_rfid(self, rfid: str, serial_num: str, student_name: str) -> None:
        confirm = QMessageBox.question(
            self,
            "Remove RFID Card",
            f"Are you sure you want to remove RFID card '{rfid}' from '{student_name}' ({serial_num})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.student_service.delete_card(rfid)
            self.refresh()
            self.student_changed.emit()

    def _remove_student(self, serial_num: str, name: str) -> None:
        confirm = QMessageBox.question(
            self,
            "Confirm Remove Student",
            f"Are you sure you want to remove '{name}' ({serial_num}) and soft-delete all registered RFID cards and attendance records?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.student_service.delete_student(serial_num)
            self.attendance_service.delete_student_attendances(serial_num)
            self.refresh()
            self.student_changed.emit()

    def _on_remove_inactive_clicked(self) -> None:
        """Finds and removes students with 0 total attendances across all sessions."""
        inactive_students = self.student_service.get_inactive_students()
        if not inactive_students:
            QMessageBox.information(
                self,
                "No Inactive Students",
                "No inactive students found. All registered students have at least one attendance record.",
            )
            return

        names_sample = ", ".join(s.student_name for s in inactive_students[:5])
        if len(inactive_students) > 5:
            names_sample += f" ... and {len(inactive_students) - 5} more"

        confirm = QMessageBox.warning(
            self,
            "Remove Inactive Students",
            f"Found {len(inactive_students)} student(s) with 0 attendances recorded:\n\n"
            f"{names_sample}\n\n"
            "Are you sure you want to remove them and unassign their RFID cards?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            pruned_count = self.student_service.prune_inactive_students()
            self.refresh()
            self.student_changed.emit()
            QMessageBox.information(
                self,
                "Inactive Students Removed",
                f"Successfully removed {pruned_count} inactive student(s) and unassigned their RFIDs.",
            )
