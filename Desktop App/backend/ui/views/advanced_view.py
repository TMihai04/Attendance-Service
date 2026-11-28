"""Advanced System Management View: Database backup/reset, import validator, archive visualizer, and table cleanup."""

import logging
import os
import sqlite3
from typing import Optional, Tuple

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from backend.app import AttendanceApp
from backend.database.schema import mark_database_reset, reset_database
from backend.ui.styles import (
    COLOR_ACCENT_BLUE,
    COLOR_ACCENT_GREEN,
    COLOR_ACCENT_RED,
    COLOR_BG_CARD,
    COLOR_BG_DARK,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)
from backend.ui.views.erase_database_dialog import EraseDatabaseDialog

logger = logging.getLogger(__name__)

# Expected table schemas for import validation
EXPECTED_TABLE_COLUMNS = {
    "Subjects": {"subject_name", "color"},
    "Classes": {
        "class_id",
        "subject_name",
        "class_type",
        "class_room",
        "scheduled_start_hours",
        "standard_duration_hours",
        "week_parity",
    },
    "Students": {"student_serial_number", "student_name", "faculty"},
    "RFIDs": {"rfid", "student_serial_number"},
    "ClassSessions": {"session_id", "class_id", "started_at", "scheduled_end"},
    "Attendances": {"attendance_id", "session_id", "student_serial_number"},
}


class ArchiveResetConfirmDialog(QDialog):
    """5-second countdown confirmation dialog before emptying active database."""

    def __init__(self, preserve_registry: bool, full_reset: bool = False, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.preserve_registry = preserve_registry
        self.full_reset = full_reset
        self.seconds_left = 5

        self.setWindowTitle("Confirm Database Reset")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        warn_box = QFrame()
        warn_box.setStyleSheet("""
            QFrame {
                background-color: #271a1a;
                border: 1px solid #7f1d1d;
                border-radius: 8px;
                padding: 12px;
            }
        """)
        w_layout = QVBoxLayout(warn_box)
        w_layout.setContentsMargins(12, 12, 12, 12)
        w_layout.setSpacing(8)

        title_lbl = QLabel("⚠️ Reset Database After Export")
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #f87171; background: transparent; border: none;")
        w_layout.addWidget(title_lbl)

        reg_info = (
            "<b>Students and RFIDs will be preserved.</b> Classes, Subjects, Sessions, and Attendances will be cleared."
            if preserve_registry
            else "<b>ALL tables including Students and RFIDs will be cleared!</b>"
        )
        mode_info = (
            "<b>Full Reset (Hard Wipe):</b> Records are permanently deleted immediately and connected auto-sync phones perform a full resync."
            if full_reset
            else "<b>Soft Reset (Pending Delete):</b> Records are marked pending_delete and deletion events are broadcast to connected auto-sync phones."
        )
        msg_lbl = QLabel(
            f"You have requested to empty the active database after backup.<br><br>"
            f"{reg_info}<br><br>"
            f"{mode_info}<br><br>"
            "This action cannot be undone once confirmed."
        )
        msg_lbl.setWordWrap(True)
        msg_lbl.setStyleSheet("font-size: 12px; color: #e2e8f0; line-height: 1.4; background: transparent; border: none;")
        w_layout.addWidget(msg_lbl)
        layout.addWidget(warn_box)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #262626;
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                padding: 8px 18px;
                color: {COLOR_TEXT_PRIMARY};
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: #333333;
            }}
        """)
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)

        self.confirm_btn = QPushButton(f"Reset Database ({self.seconds_left}s)")
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.setEnabled(False)
        self.confirm_btn.setStyleSheet("""
            QPushButton {
                background-color: #450a0a;
                border: 1px solid #7f1d1d;
                border-radius: 6px;
                padding: 8px 18px;
                color: #fca5a5;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #991b1b;
                border-color: #ef4444;
                color: #ffffff;
            }
            QPushButton:disabled {
                background-color: #271a1a;
                border-color: #450a0a;
                color: #7f1d1d;
            }
        """)
        self.confirm_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.confirm_btn)

        layout.addLayout(btn_row)

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start()

    def _on_tick(self) -> None:
        self.seconds_left -= 1
        if self.seconds_left > 0:
            self.confirm_btn.setText(f"Reset Database ({self.seconds_left}s)")
        else:
            self.timer.stop()
            self.confirm_btn.setText("Reset Database")
            self.confirm_btn.setEnabled(True)


class EditLaptopIdentityDialog(QDialog):
    """Modal dialog with single-line inputs for editing laptop name and classroom."""

    def __init__(self, laptop_name: str, room: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Edit Laptop Identity & Room")
        self.setModal(True)
        self.setMinimumWidth(400)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title_lbl = QLabel("Edit Laptop Identity & Room")
        title_lbl.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        layout.addWidget(title_lbl)

        input_style = f"""
            QLineEdit {{
                background-color: #181818;
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                padding: 7px 10px;
                color: {COLOR_TEXT_PRIMARY};
                font-size: 12px;
            }}
            QLineEdit:focus {{
                border-color: {COLOR_ACCENT_BLUE};
            }}
        """
        lbl_style = f"font-size: 11px; font-weight: 700; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;"

        name_lbl = QLabel("Laptop Name")
        name_lbl.setStyleSheet(lbl_style)
        layout.addWidget(name_lbl)

        self.name_input = QLineEdit(laptop_name)
        self.name_input.setPlaceholderText("Enter laptop display name")
        self.name_input.setStyleSheet(input_style)
        layout.addWidget(self.name_input)

        room_lbl = QLabel("Room")
        room_lbl.setStyleSheet(lbl_style)
        layout.addWidget(room_lbl)

        self.room_input = QLineEdit(room)
        self.room_input.setPlaceholderText("Enter classroom identifier")
        self.room_input.setStyleSheet(input_style)
        layout.addWidget(self.room_input)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #262626;
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                padding: 7px 16px;
                color: {COLOR_TEXT_PRIMARY};
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: #333333;
            }}
        """)
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)

        self.save_btn = QPushButton("Save")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLOR_ACCENT_BLUE};
                border: 1px solid {COLOR_ACCENT_BLUE};
                border-radius: 6px;
                padding: 7px 16px;
                color: #ffffff;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: #1d4ed8;
                border-color: #1d4ed8;
            }}
        """)
        self.save_btn.clicked.connect(self._on_save_clicked)
        btn_row.addWidget(self.save_btn)

        layout.addSpacing(4)
        layout.addLayout(btn_row)

    def _on_save_clicked(self) -> None:
        name = self.name_input.text().strip()
        room = self.room_input.text().strip()
        if not name or not room:
            QMessageBox.warning(self, "Invalid Input", "Both Laptop Name and Room are required.")
            return
        self.name_input.setText(name)
        self.room_input.setText(room)
        self.accept()

    def get_values(self) -> Tuple[str, str]:
        return self.name_input.text().strip(), self.room_input.text().strip()


class AdvancedView(QWidget):
    """
    Advanced administration view:
    1. Database Export & Optional Reset (sqlite3 backup).
    2. Database Import with schema and integrity validation.
    3. Read-Only Archive Visualizer launcher.
    4. Table Cleanup & Reset consolidated card.
    """

    database_modified = Signal()
    archive_view_requested = Signal(str)

    def __init__(self, app: AttendanceApp, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.app = app

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        # Scroll Area for clean rendering across all display resolutions
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"""
            QScrollArea {{
                background-color: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: #181818;
                width: 10px;
                margin: 0px;
            }}
            QScrollBar::handle:vertical {{
                background: #333333;
                min-height: 20px;
                border-radius: 5px;
            }}
        """)

        container = QWidget()
        container.setStyleSheet(f"background-color: {COLOR_BG_DARK};")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(12)

        # Header Title
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_lbl = QLabel("Advanced Management")
        title_lbl.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; background: transparent; border: none;")
        sub_lbl = QLabel("Database backup, integrity-checked schema import, read-only visualizer, and table cleanup.")
        sub_lbl.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; background: transparent; border: none;")
        title_box.addWidget(title_lbl)
        title_box.addWidget(sub_lbl)
        layout.addLayout(title_box)

        # Card 0: Laptop Identity & Room
        layout.addWidget(self._create_identity_card())

        # Card 1: Database Backup & Reset
        layout.addWidget(self._create_export_card())

        # Card 2: Database Import Validator
        layout.addWidget(self._create_import_card())

        # Card 3: Read-Only Archive Visualizer
        layout.addWidget(self._create_visualizer_card())

        # Card 4: Table Cleanup & Reset
        layout.addWidget(self._create_cleanup_card())

        layout.addStretch()
        scroll.setWidget(container)
        outer_layout.addWidget(scroll)

    def _card_frame_style(self) -> str:
        return f"""
            QFrame {{
                background-color: {COLOR_BG_CARD};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
            }}
        """

    def _button_style(self, bg_color: str, hover_color: str, text_color: str = "#ffffff") -> str:
        return f"""
            QPushButton {{
                background-color: {bg_color};
                border: 1px solid {bg_color};
                border-radius: 6px;
                padding: 6px 14px;
                color: {text_color};
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {hover_color};
                border-color: {hover_color};
            }}
            QPushButton:disabled {{
                background-color: #262626;
                border-color: #333333;
                color: #666666;
            }}
        """

    def _checkbox_style(self, enabled: bool = True, indent_px: int = 0) -> str:
        text_color = COLOR_TEXT_PRIMARY if enabled else COLOR_TEXT_MUTED
        padding_str = f"padding-left: {indent_px}px;" if indent_px > 0 else ""
        return f"""
            QCheckBox {{
                background: transparent;
                border: none;
                color: {text_color};
                font-size: 12px;
                spacing: 8px;
                {padding_str}
            }}
            QCheckBox::indicator {{
                width: 15px;
                height: 15px;
                border-radius: 4px;
                border: 1px solid #4a5568;
                background-color: transparent;
            }}
            QCheckBox::indicator:hover {{
                border-color: #3b82f6;
            }}
            QCheckBox::indicator:checked {{
                background-color: #2563eb;
                border-color: #3b82f6;
            }}
            QCheckBox::indicator:disabled {{
                border-color: #334155;
                background-color: transparent;
            }}
        """

    # -------------------------------------------------------------------------
    # Card 0: Laptop Identity & Room
    # -------------------------------------------------------------------------
    def _create_identity_card(self) -> QFrame:
        card = QFrame()
        card.setStyleSheet(self._card_frame_style())
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QLabel("LAPTOP IDENTITY & CLASSROOM")
        header.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {COLOR_TEXT_MUTED}; border: none; background: transparent;")
        layout.addWidget(header)

        desc = QLabel(
            "Configure the laptop display name and classroom identifier broadcast over Bluetooth when connecting to phones and ESP32 readers."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        layout.addWidget(desc)

        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(12)

        info_pill_style = f"""
            background-color: #181818;
            border: 1px solid {COLOR_BORDER};
            border-radius: 6px;
            padding: 6px 12px;
            color: {COLOR_TEXT_PRIMARY};
            font-size: 12px;
            font-weight: 600;
        """

        self.laptop_name_value_lbl = QLabel()
        self.laptop_name_value_lbl.setStyleSheet(info_pill_style)
        row.addWidget(self.laptop_name_value_lbl)

        self.room_value_lbl = QLabel()
        self.room_value_lbl.setStyleSheet(info_pill_style)
        row.addWidget(self.room_value_lbl)

        self.edit_identity_btn = QPushButton("Edit")
        self.edit_identity_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_identity_btn.setStyleSheet(self._button_style(COLOR_ACCENT_BLUE, "#1d4ed8"))
        self.edit_identity_btn.clicked.connect(self._on_edit_identity_clicked)
        row.addWidget(self.edit_identity_btn)
        row.addStretch()

        layout.addLayout(row)
        self._refresh_identity_display()
        return card

    def _get_current_identity(self) -> Tuple[str, str]:
        if hasattr(self.app, "get_laptop_settings"):
            return self.app.get_laptop_settings()
        from backend.core.config import load_laptop_settings
        return load_laptop_settings()

    def _refresh_identity_display(self) -> None:
        name, room = self._get_current_identity()
        self.laptop_name_value_lbl.setText(f"Laptop Name: {name}")
        self.room_value_lbl.setText(f"Room: {room}")

    def _on_edit_identity_clicked(self) -> None:
        cur_name, cur_room = self._get_current_identity()
        dlg = EditLaptopIdentityDialog(cur_name, cur_room, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_name, new_room = dlg.get_values()
            try:
                if hasattr(self.app, "update_laptop_settings"):
                    self.app.update_laptop_settings(new_name, new_room)
                else:
                    from backend.core.config import save_laptop_settings
                    save_laptop_settings(new_name, new_room)
                self._refresh_identity_display()
            except Exception as e:
                QMessageBox.critical(self, "Settings Error", f"Failed to update laptop identity:\n\n{e}")

    # -------------------------------------------------------------------------
    # Card 1: Database Backup & Reset
    # -------------------------------------------------------------------------
    def _create_export_card(self) -> QFrame:
        card = QFrame()
        card.setStyleSheet(self._card_frame_style())
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QLabel("DATABASE BACKUP & ARCHIVE")
        header.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {COLOR_TEXT_MUTED}; border: none; background: transparent;")
        layout.addWidget(header)

        desc = QLabel(
            "Export a complete binary snapshot of the active SQLite database to a <code>.db</code> file "
            "using SQLite's online backup engine. You may optionally empty tables after export."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        layout.addWidget(desc)

        options_box = QVBoxLayout()
        options_box.setSpacing(5)

        self.empty_after_export_cb = QCheckBox("Empty database after export (Archive & Reset)")
        self.empty_after_export_cb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_after_export_cb.setStyleSheet(self._checkbox_style(enabled=True))
        self.empty_after_export_cb.stateChanged.connect(self._on_empty_cb_changed)
        options_box.addWidget(self.empty_after_export_cb)

        self.preserve_registry_cb = QCheckBox("Preserve Students and RFIDs registries (only clear sessions, attendances, and timetable)")
        self.preserve_registry_cb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preserve_registry_cb.setChecked(True)
        self.preserve_registry_cb.setEnabled(False)
        self.preserve_registry_cb.setStyleSheet(self._checkbox_style(enabled=False, indent_px=0))
        options_box.addWidget(self.preserve_registry_cb)

        self.full_reset_after_export_cb = QCheckBox("Full reset (hard wipe immediately instead of soft delete)")
        self.full_reset_after_export_cb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.full_reset_after_export_cb.setChecked(False)
        self.full_reset_after_export_cb.setEnabled(False)
        self.full_reset_after_export_cb.setStyleSheet(self._checkbox_style(enabled=False, indent_px=0))
        options_box.addWidget(self.full_reset_after_export_cb)
        layout.addLayout(options_box)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 2, 0, 0)
        self.export_btn = QPushButton("Save Entire DB to File (.db)")
        self.export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_btn.setStyleSheet(self._button_style(COLOR_ACCENT_BLUE, "#1d4ed8"))
        self.export_btn.clicked.connect(self._on_export_clicked)
        action_row.addWidget(self.export_btn)
        action_row.addStretch()
        layout.addLayout(action_row)

        return card

    def _on_empty_cb_changed(self, state: int) -> None:
        is_checked = (state == Qt.CheckState.Checked.value or state == 2)
        self.preserve_registry_cb.setEnabled(is_checked)
        self.preserve_registry_cb.setStyleSheet(self._checkbox_style(enabled=is_checked, indent_px=0))
        self.full_reset_after_export_cb.setEnabled(is_checked)
        self.full_reset_after_export_cb.setStyleSheet(self._checkbox_style(enabled=is_checked, indent_px=0))

    def _on_export_clicked(self) -> None:
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Database Backup",
            "attendance_backup.db",
            "SQLite Database (*.db);;All Files (*)",
        )
        if not save_path:
            return

        empty_after = self.empty_after_export_cb.isChecked()
        preserve_reg = self.preserve_registry_cb.isChecked()
        full_reset = self.full_reset_after_export_cb.isChecked()

        if empty_after:
            confirm_dlg = ArchiveResetConfirmDialog(preserve_reg, full_reset=full_reset, parent=self)
            if confirm_dlg.exec() != QDialog.DialogCode.Accepted:
                return

        try:
            # 1. Binary backup of SQLite database
            src_conn = self.app.db_conn.get_connection()
            dest_conn = sqlite3.connect(save_path)
            try:
                src_conn.backup(dest_conn)
            finally:
                dest_conn.close()
                src_conn.close()

            logger.info(f"Database backed up successfully to: {save_path}")

            # 2. If empty requested, execute table clearing via service/app layer
            if empty_after:
                if hasattr(self.app, "reset_after_export"):
                    self.app.reset_after_export(
                        preserve_registry=preserve_reg,
                        complete_wipe=full_reset,
                    )
                else:
                    with self.app.db_conn.get_connection() as conn:
                        if preserve_reg:
                            conn.execute("DELETE FROM Attendances;")
                            conn.execute("DELETE FROM ClassSessions;")
                            conn.execute("DELETE FROM Classes;")
                            conn.execute("DELETE FROM Subjects;")
                            mark_database_reset(conn)
                        else:
                            reset_database(conn)

                self.database_modified.emit()
                mode_label = "Full hard reset" if full_reset else "Soft reset (pending_delete)"
                msg = f"Database exported successfully to:\n{save_path}\n\nActive database cleared ({mode_label})."
                if preserve_reg:
                    msg += " (Students & RFIDs registry preserved)."
                QMessageBox.information(self, "Backup & Reset Complete", msg)
            else:
                QMessageBox.information(
                    self,
                    "Backup Complete",
                    f"Entire database successfully exported to:\n{save_path}",
                )

        except Exception as e:
            logger.exception("Failed to backup database")
            QMessageBox.critical(self, "Backup Error", f"An error occurred during database export:\n\n{str(e)}")

    # -------------------------------------------------------------------------
    # Card 2: Database Import Validator
    # -------------------------------------------------------------------------
    def _create_import_card(self) -> QFrame:
        card = QFrame()
        card.setStyleSheet(self._card_frame_style())
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QLabel("DATABASE IMPORT & VALIDATION")
        header.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {COLOR_TEXT_MUTED}; border: none; background: transparent;")
        layout.addWidget(header)

        desc = QLabel(
            "Import an existing SQLite database. The file will be checked against the SQLite binary specification, "
            "PRAGMA integrity check, and schema definitions (Subjects, Classes, Students, RFIDs, Sessions, Attendances)."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        layout.addWidget(desc)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 2, 0, 0)
        self.import_btn = QPushButton("Import Database (.db)")
        self.import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_btn.setStyleSheet(self._button_style("#059669", "#047857"))
        self.import_btn.clicked.connect(self._on_import_clicked)
        action_row.addWidget(self.import_btn)
        action_row.addStretch()
        layout.addLayout(action_row)

        return card

    def _validate_db_file(self, file_path: str) -> Tuple[bool, str]:
        """Validates SQLite header, PRAGMA integrity, and schema compliance."""
        if not os.path.exists(file_path):
            return False, "File does not exist."

        file_size = os.path.getsize(file_path)
        if file_size < 100:
            return False, f"File size ({file_size} bytes) is too small to be a valid SQLite database."

        # Header check: SQLite files start with "SQLite format 3\000"
        with open(file_path, "rb") as f:
            header = f.read(16)
            if header != b"SQLite format 3\x00":
                return False, "Invalid file format: Missing SQLite 3 binary header."

        try:
            conn = sqlite3.connect(f"file:{os.path.abspath(file_path)}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            # Integrity check
            cursor.execute("PRAGMA integrity_check;")
            res = cursor.fetchone()
            if not res or res[0].lower() != "ok":
                conn.close()
                return False, f"Database integrity check failed: {res[0] if res else 'Unknown error'}"

            # Table existence check
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
            existing_tables = {row["name"] for row in cursor.fetchall()}

            for expected_tbl, expected_cols in EXPECTED_TABLE_COLUMNS.items():
                if expected_tbl not in existing_tables:
                    conn.close()
                    return False, f"Missing required table: '{expected_tbl}'."

                # Case-insensitive column check
                cursor.execute(f"PRAGMA table_info({expected_tbl});")
                cols_lower = {row["name"].lower() for row in cursor.fetchall()}
                expected_lower = {c.lower() for c in expected_cols}
                missing_cols = expected_lower - cols_lower
                if missing_cols:
                    conn.close()
                    return False, f"Table '{expected_tbl}' is missing required columns: {', '.join(missing_cols)}."

            conn.close()
            return True, "Validation successful."

        except Exception as e:
            return False, f"Database inspection error: {str(e)}"

    def _on_import_clicked(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Database File to Import",
            "",
            "SQLite Database (*.db);;All Files (*)",
        )
        if not file_path:
            return

        is_valid, message = self._validate_db_file(file_path)
        if not is_valid:
            QMessageBox.critical(
                self,
                "Import Validation Failed",
                f"The selected database file could not be verified:\n\n{message}",
            )
            return

        confirm = QMessageBox.warning(
            self,
            "Confirm Database Import",
            f"The database schema and integrity verified successfully!\n\n"
            f"File: {os.path.basename(file_path)}\n\n"
            "Importing this database will overwrite the current active database. Do you wish to proceed?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        try:
            # If currently in read-only visualization mode, exit it first to restore active database connection
            if getattr(self.app, "is_read_only", False):
                self.app.exit_read_only_mode()

            if hasattr(self.app, "import_database"):
                self.app.import_database(file_path)
            else:
                # Safely copy into active connection
                src_conn = sqlite3.connect(file_path)
                target_conn = self.app.db_conn.get_connection()
                try:
                    src_conn.backup(target_conn)
                    mark_database_reset(target_conn)
                finally:
                    src_conn.close()
                    target_conn.close()
                self.app.student_repo.sync_pending_deletes_consistency()

            self.database_modified.emit()
            QMessageBox.information(
                self,
                "Import Complete",
                f"Database imported successfully from:\n{file_path}\n\nAll views have been refreshed.",
            )
        except Exception as e:
            logger.exception("Failed to import database")
            QMessageBox.critical(self, "Import Error", f"Failed to apply imported database:\n\n{str(e)}")

    # -------------------------------------------------------------------------
    # Card 3: Read-Only Archive Visualizer
    # -------------------------------------------------------------------------
    def _create_visualizer_card(self) -> QFrame:
        card = QFrame()
        card.setStyleSheet(self._card_frame_style())
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QLabel("ARCHIVE VISUALIZER (READ-ONLY)")
        header.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {COLOR_TEXT_MUTED}; border: none; background: transparent;")
        layout.addWidget(header)

        desc = QLabel(
            "Open any archived <code>.db</code> file in read-only visualization mode. "
            "Allows exploring timetable schedules, registered students, and session attendances without "
            "modifying files. Hardware scanning and edits are locked while in visualizer mode."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        layout.addWidget(desc)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 2, 0, 0)
        self.view_btn = QPushButton("Open DB for Visualization")
        self.view_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.view_btn.setStyleSheet(self._button_style("#7c3aed", "#6d28d9"))
        self.view_btn.clicked.connect(self._on_open_visualization_clicked)
        action_row.addWidget(self.view_btn)
        action_row.addStretch()
        layout.addLayout(action_row)

        return card

    def _on_open_visualization_clicked(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Database for Visualization",
            "",
            "SQLite Database (*.db);;All Files (*)",
        )
        if not file_path:
            return

        is_valid, message = self._validate_db_file(file_path)
        if not is_valid:
            QMessageBox.critical(
                self,
                "Validation Error",
                f"Selected file is not a valid compatible database:\n\n{message}",
            )
            return

        self.archive_view_requested.emit(file_path)

    # -------------------------------------------------------------------------
    # Card 4: Table Cleanup & Reset
    # -------------------------------------------------------------------------
    def _create_cleanup_card(self) -> QFrame:
        card = QFrame()
        card.setStyleSheet(self._card_frame_style())
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QLabel("TABLE CLEANUP & ERASE")
        header.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {COLOR_TEXT_MUTED}; border: none; background: transparent;")
        layout.addWidget(header)

        desc = QLabel(
            "Individual table erasure actions consolidated here to prevent accidental data loss in primary tabs. "
            "Each table cleanup is protected by an explicit 5-second countdown confirmation."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY}; border: none; background: transparent;")
        layout.addWidget(desc)

        grid = QGridLayout()
        grid.setSpacing(8)

        danger_btn_style = """
            QPushButton {
                background-color: #271a1a;
                border: 1px solid #7f1d1d;
                border-radius: 6px;
                padding: 6px 12px;
                color: #f87171;
                font-size: 11px;
                font-weight: 600;
                text-align: center;
            }
            QPushButton:hover {
                background-color: #3b1818;
                border-color: #dc2626;
                color: #fca5a5;
            }
        """

        self.erase_classes_btn = QPushButton("Erase Classes Table")
        self.erase_classes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.erase_classes_btn.setStyleSheet(danger_btn_style)
        self.erase_classes_btn.clicked.connect(self._on_erase_classes)
        grid.addWidget(self.erase_classes_btn, 0, 0)

        self.erase_sessions_btn = QPushButton("Erase Sessions Table")
        self.erase_sessions_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.erase_sessions_btn.setStyleSheet(danger_btn_style)
        self.erase_sessions_btn.clicked.connect(self._on_erase_sessions)
        grid.addWidget(self.erase_sessions_btn, 0, 1)

        self.erase_students_btn = QPushButton("Erase Students Table")
        self.erase_students_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.erase_students_btn.setStyleSheet(danger_btn_style)
        self.erase_students_btn.clicked.connect(self._on_erase_students)
        grid.addWidget(self.erase_students_btn, 1, 0)

        self.erase_rfids_btn = QPushButton("Erase RFIDs Table")
        self.erase_rfids_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.erase_rfids_btn.setStyleSheet(danger_btn_style)
        self.erase_rfids_btn.clicked.connect(self._on_erase_rfids)
        grid.addWidget(self.erase_rfids_btn, 1, 1)

        self.erase_attendances_btn = QPushButton("Erase Attendances Table")
        self.erase_attendances_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.erase_attendances_btn.setStyleSheet(danger_btn_style)
        self.erase_attendances_btn.clicked.connect(self._on_erase_attendances)
        grid.addWidget(self.erase_attendances_btn, 2, 0)

        self.erase_subjects_btn = QPushButton("Erase Subjects Table")
        self.erase_subjects_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.erase_subjects_btn.setStyleSheet(danger_btn_style)
        self.erase_subjects_btn.clicked.connect(self._on_erase_subjects)
        grid.addWidget(self.erase_subjects_btn, 2, 1)

        all_danger_btn_style = """
            QPushButton {
                background-color: #3b1111;
                border: 1px solid #991b1b;
                border-radius: 6px;
                padding: 8px 12px;
                color: #fca5a5;
                font-size: 11px;
                font-weight: 700;
                text-align: center;
            }
            QPushButton:hover {
                background-color: #551919;
                border-color: #ef4444;
                color: #ffffff;
            }
        """

        self.erase_all_tables_btn = QPushButton("⚠️ Erase All Database Tables (Soft or Full Reset)")
        self.erase_all_tables_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.erase_all_tables_btn.setStyleSheet(all_danger_btn_style)
        self.erase_all_tables_btn.clicked.connect(self._on_erase_all_tables)
        grid.addWidget(self.erase_all_tables_btn, 3, 0, 1, 2)

        layout.addLayout(grid)
        return card

    def _on_erase_classes(self) -> None:
        dlg = EraseDatabaseDialog("Classes", "Classes", self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.app.timetable_service.erase_classes(complete_wipe=dlg.is_complete_wipe())
            self.database_modified.emit()

    def _on_erase_sessions(self) -> None:
        dlg = EraseDatabaseDialog("ClassSessions", "Sessions", self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.app.session_service.erase_sessions(complete_wipe=dlg.is_complete_wipe())
            self.database_modified.emit()

    def _on_erase_students(self) -> None:
        dlg = EraseDatabaseDialog("Students", "Students", self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.app.student_service.erase_students(complete_wipe=dlg.is_complete_wipe())
            self.database_modified.emit()

    def _on_erase_rfids(self) -> None:
        dlg = EraseDatabaseDialog("RFIDs", "RFIDs", self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.app.student_service.erase_rfids(complete_wipe=dlg.is_complete_wipe())
            self.database_modified.emit()

    def _on_erase_attendances(self) -> None:
        dlg = EraseDatabaseDialog("Attendances", "Attendances", self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.app.attendance_service.erase_attendances(complete_wipe=dlg.is_complete_wipe())
            self.database_modified.emit()

    def _on_erase_subjects(self) -> None:
        dlg = EraseDatabaseDialog("Subjects", "Subjects", self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.app.timetable_service.erase_subjects(complete_wipe=dlg.is_complete_wipe())
            self.database_modified.emit()

    def _on_erase_all_tables(self) -> None:
        dlg = EraseDatabaseDialog("All Tables (Full Database)", "All Database Tables", self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.app.erase_all_tables(complete_wipe=dlg.is_complete_wipe())
            self.database_modified.emit()

    def refresh(self) -> None:
        """Called when tab is displayed."""
        self._refresh_identity_display()
