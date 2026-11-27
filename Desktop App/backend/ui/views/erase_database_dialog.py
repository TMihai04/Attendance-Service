"""Modal confirmation dialog for erasing a specific database table with a 5-second countdown lock."""

from typing import Optional
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from backend.ui.styles import (
    COLOR_BG_DARK,
    COLOR_BORDER,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
    COLOR_TEXT_MUTED,
)


class EraseDatabaseDialog(QDialog):
    """
    Destructive action confirmation dialog with:
    - Irreversibility warning.
    - Checkbox to toggle Complete Wipe vs. Pending Delete (soft delete for phone sync).
    - Cancel button.
    - Confirm button locked behind a 5-second countdown timer showing remaining seconds.
    """

    def __init__(
        self,
        table_name: str,
        display_title: str,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.table_name = table_name
        self.display_title = display_title
        self.seconds_left = 5

        self.setWindowTitle(f"Erase {display_title} Database")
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
        layout.setSpacing(18)

        # Danger warning frame
        warning_box = QFrame()
        warning_box.setStyleSheet("""
            QFrame {
                background-color: #271a1a;
                border: 1px solid #7f1d1d;
                border-radius: 8px;
                padding: 12px;
            }
        """)
        w_layout = QVBoxLayout(warning_box)
        w_layout.setContentsMargins(12, 12, 12, 12)
        w_layout.setSpacing(8)

        title_lbl = QLabel(f"Erase {display_title} Database")
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #f87171; background: transparent; border: none;")
        w_layout.addWidget(title_lbl)

        msg_lbl = QLabel(
            f"Are you sure you want to erase the <b>{display_title}</b> database? "
            "Once erased, this action cannot be undone."
        )
        msg_lbl.setWordWrap(True)
        msg_lbl.setStyleSheet("font-size: 12px; color: #e2e8f0; line-height: 1.4; background: transparent; border: none;")
        w_layout.addWidget(msg_lbl)

        layout.addWidget(warning_box)

        # Wipe mode selection
        mode_box = QVBoxLayout()
        mode_box.setSpacing(6)

        self.wipe_checkbox = QCheckBox("Full reset (complete wipe of the database)")
        self.wipe_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.wipe_checkbox.setStyleSheet(f"""
            QCheckBox {{
                font-size: 12px;
                font-weight: 600;
                color: {COLOR_TEXT_PRIMARY};
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1px solid #4a5568;
                background-color: #1e293b;
            }}
            QCheckBox::indicator:checked {{
                background-color: #dc2626;
                border-color: #ef4444;
            }}
        """)
        mode_box.addWidget(self.wipe_checkbox)

        self.mode_desc_lbl = QLabel()
        self.mode_desc_lbl.setWordWrap(True)
        self.mode_desc_lbl.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY}; padding-left: 24px;")
        mode_box.addWidget(self.mode_desc_lbl)
        layout.addLayout(mode_box)

        self.wipe_checkbox.toggled.connect(self._update_mode_description)
        self._update_mode_description(self.wipe_checkbox.isChecked())

        layout.addSpacing(6)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        btn_layout.addStretch()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 7px 18px;
                color: #cccccc;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #383838;
                color: #ffffff;
            }
        """)
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)

        self.confirm_btn = QPushButton(f"Confirm Erase ({self.seconds_left}s)")
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.setEnabled(False)
        self._apply_confirm_disabled_style()
        self.confirm_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self.confirm_btn)

        layout.addLayout(btn_layout)

        # 5-second countdown timer
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._on_timer_tick)
        self.timer.start()

    def _update_mode_description(self, is_complete_wipe: bool) -> None:
        if is_complete_wipe:
            self.mode_desc_lbl.setText(
                "Complete Wipe: All records will be permanently deleted immediately from the database."
            )
        else:
            self.mode_desc_lbl.setText(
                "Pending Delete: All records will be marked as 'pending_delete' and permanently purged on the next sync with the phone."
            )

    def _apply_confirm_disabled_style(self) -> None:
        self.confirm_btn.setStyleSheet("""
            QPushButton {
                background-color: #2b1818;
                border: 1px solid #4a2424;
                border-radius: 6px;
                padding: 7px 18px;
                color: #7a4646;
                font-size: 12px;
                font-weight: 600;
            }
        """)

    def _apply_confirm_enabled_style(self) -> None:
        self.confirm_btn.setStyleSheet("""
            QPushButton {
                background-color: #7f1d1d;
                border: 1px solid #b91c1c;
                border-radius: 6px;
                padding: 7px 18px;
                color: #fef2f2;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #991b1b;
                border-color: #dc2626;
                color: #ffffff;
            }
        """)

    def _on_timer_tick(self) -> None:
        self.seconds_left -= 1
        if self.seconds_left > 0:
            self.confirm_btn.setText(f"Confirm Erase ({self.seconds_left}s)")
        else:
            self.timer.stop()
            self.confirm_btn.setText("Confirm Erase")
            self.confirm_btn.setEnabled(True)
            self._apply_confirm_enabled_style()

    def is_complete_wipe(self) -> bool:
        """Returns True if user checked complete wipe, False if pending delete."""
        return self.wipe_checkbox.isChecked()
