"""Modal dialog to select which connected ESP32 devices will receive a session."""

import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from backend.ui.styles import (
    COLOR_ACCENT_GREEN,
    COLOR_BG_DARK,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)


class TargetDevicesDialog(QDialog):
    """
    Modal dialog displayed when selecting an active session and >= 2 ESP32
    devices are connected, allowing the user to select which device(s)
    will receive and run the selected session.
    """

    def __init__(
        self,
        session_id: str,
        session_title: str,
        connected_esps: List[Dict[str, Any]],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.session_id = session_id
        self.session_title = session_title
        self.connected_esps = connected_esps
        self.checkboxes: Dict[str, QCheckBox] = {}

        self.setWindowTitle("Select Target ESP Devices")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setMinimumHeight(340)
        self.resize(500, 380)

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {COLOR_BG_DARK};
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Header
        header_title = QLabel("Select Target ESP Devices")
        header_title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        layout.addWidget(header_title)

        subtitle = QLabel(f"Apply session <b>{session_title}</b> to which connected ESP32 scanners?")
        subtitle.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY};")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # Scroll Area for device list
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: 1px solid #2e2e2e; border-radius: 6px; background-color: #181818; }")
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(10, 10, 10, 10)
        c_layout.setSpacing(8)

        now = int(time.time())
        if not self.connected_esps:
            empty_lbl = QLabel("No ESP devices are currently connected.\nConnect an ESP reader from the sidebar first.")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; font-style: italic; padding: 30px 0;")
            c_layout.addWidget(empty_lbl)

        for esp in self.connected_esps:
            port = esp.get("port", "Unknown")
            assigned_id = esp.get("assigned_session_id")
            assigned_title = esp.get("assigned_session_title")
            assigned_end = esp.get("assigned_session_end")

            # Determine current status description
            if assigned_end and now > assigned_end:
                status_desc = "Idle (Previous session expired)"
            elif assigned_title:
                if assigned_id == self.session_id:
                    status_desc = f"Currently running: {assigned_title}"
                else:
                    status_desc = f"Running other: {assigned_title}"
            else:
                status_desc = "Idle"

            card = QFrame()
            card.setStyleSheet("""
                QFrame {
                    background-color: #222222;
                    border: 1px solid #2e2e2e;
                    border-radius: 6px;
                }
            """)
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(10, 8, 10, 8)
            card_layout.setSpacing(10)

            cb = QCheckBox(f"ESP32 ({port})")
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            cb.setStyleSheet("""
                QCheckBox {
                    font-size: 12px;
                    font-weight: 600;
                    color: #ffffff;
                    spacing: 8px;
                }
                QCheckBox::indicator {
                    width: 16px;
                    height: 16px;
                    border-radius: 4px;
                    border: 2px solid #6b7280;
                    background-color: transparent;
                }
                QCheckBox::indicator:hover {
                    border-color: #3b82f6;
                }
                QCheckBox::indicator:checked {
                    border: 2px solid #10b981;
                    background-color: #10b981;
                }
            """)
            # Pre-check devices currently running this session, or all devices by default
            has_assigned_to_this = any(e.get("assigned_session_id") == self.session_id for e in self.connected_esps)
            if has_assigned_to_this:
                cb.setChecked(assigned_id == self.session_id)
            else:
                cb.setChecked(True)
            self.checkboxes[port] = cb
            card_layout.addWidget(cb)

            card_layout.addStretch()

            desc_label = QLabel(status_desc)
            desc_label.setStyleSheet("font-size: 11px; color: #888888; font-style: italic;")
            card_layout.addWidget(desc_label)

            badge = QLabel("ONLINE")
            badge.setStyleSheet(f"""
                background-color: #064e3b;
                color: {COLOR_ACCENT_GREEN};
                font-size: 9px;
                font-weight: 700;
                padding: 2px 6px;
                border-radius: 3px;
                border: 1px solid #059669;
            """)
            card_layout.addWidget(badge)

            c_layout.addWidget(card)

        c_layout.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll)

        # Quick selection buttons: Select All / Deselect All
        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)

        sel_all_btn = QPushButton("Select All")
        sel_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        sel_all_btn.setStyleSheet("""
            QPushButton {
                background-color: #2a2a2a;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 3px 8px;
                font-size: 11px;
                color: #d1d5db;
            }
            QPushButton:hover {
                background-color: #383838;
                color: #ffffff;
            }
        """)
        sel_all_btn.clicked.connect(self._select_all)
        quick_row.addWidget(sel_all_btn)

        desel_all_btn = QPushButton("Deselect All")
        desel_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        desel_all_btn.setStyleSheet(sel_all_btn.styleSheet())
        desel_all_btn.clicked.connect(self._deselect_all)
        quick_row.addWidget(desel_all_btn)

        quick_row.addStretch()
        layout.addLayout(quick_row)

        # Bottom Buttons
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

        self.apply_btn = QPushButton("Apply to Selected")
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.setStyleSheet("""
            QPushButton {
                background-color: #2563eb;
                border: none;
                border-radius: 6px;
                padding: 6px 16px;
                font-size: 12px;
                font-weight: 600;
                color: #ffffff;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
            }
            QPushButton:disabled {
                background-color: #1e3a5f;
                color: #64748b;
            }
        """)
        self.apply_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.apply_btn)

        layout.addLayout(btn_row)

        for cb in self.checkboxes.values():
            cb.toggled.connect(self._update_apply_button_state)
        self._update_apply_button_state()

    def _select_all(self) -> None:
        for cb in self.checkboxes.values():
            cb.setChecked(True)

    def _deselect_all(self) -> None:
        for cb in self.checkboxes.values():
            cb.setChecked(False)

    def _update_apply_button_state(self) -> None:
        has_any = any(cb.isChecked() for cb in self.checkboxes.values())
        self.apply_btn.setEnabled(has_any)

    def get_selected_ports(self) -> List[str]:
        """Returns list of ports selected by the user."""
        return [port for port, cb in self.checkboxes.items() if cb.isChecked()]
