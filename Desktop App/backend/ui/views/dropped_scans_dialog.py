"""Modal dialog displaying scans/items dropped during buffer flush or sync push."""

import datetime
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.ui.styles import (
    COLOR_ACCENT_RED,
    COLOR_BG_CARD,
    COLOR_BG_DARK,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)


def _format_epoch(ts: Optional[int]) -> str:
    """Formats an epoch timestamp into a human-readable local datetime string."""
    if not ts or ts <= 0:
        return "N/A"
    try:
        dt = datetime.datetime.fromtimestamp(ts)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


class DroppedScansDialog(QDialog):
    """
    Modal dialog displayed when offline buffered scans (from ESP32) or sync attendances
    (from Phone) are rejected and dropped due to invalid timestamps, missing sessions,
    or validation errors.
    """

    def __init__(
        self,
        source: str,
        dropped_items: List[Dict[str, Any]],
        device_label: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.source = source
        self.dropped_items = dropped_items
        self.device_label = device_label

        self.setWindowTitle("Dropped Scans / Items Warning")
        self.setModal(True)
        self.setMinimumWidth(680)
        self.setMinimumHeight(420)
        self.resize(720, 460)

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

        # Header Row: Warning Icon + Title
        header_row = QHBoxLayout()
        header_row.setSpacing(10)

        title_lbl = QLabel(f"⚠️ Dropped Scans / Sync Items Detected")
        title_lbl.setStyleSheet(f"""
            font-size: 16px;
            font-weight: 700;
            color: #f87171;
        """)
        header_row.addWidget(title_lbl)
        header_row.addStretch()

        close_top_btn = QPushButton("✕")
        close_top_btn.setFixedSize(26, 26)
        close_top_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_top_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {COLOR_TEXT_MUTED};
                border: none;
                font-size: 14px;
                font-weight: bold;
                border-radius: 4px;
            }}
            QPushButton:hover {{
                color: {COLOR_TEXT_PRIMARY};
                background-color: #2e2e2e;
            }}
        """)
        close_top_btn.clicked.connect(self.accept)
        header_row.addWidget(close_top_btn)
        layout.addLayout(header_row)

        # Subtitle with source badge
        source_display = f"{self.source}"
        if self.device_label:
            source_display += f" ({self.device_label})"

        sub_text = (
            f"The following {len(dropped_items)} scan(s) from <b>{source_display}</b> "
            f"could not be recorded and were dropped by the server:"
        )
        subtitle_lbl = QLabel(sub_text)
        subtitle_lbl.setWordWrap(True)
        subtitle_lbl.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY};")
        layout.addWidget(subtitle_lbl)

        # Table of dropped items
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Student / Card", "Session ID", "Recorded Time", "Rejection Reason"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setRowCount(len(self.dropped_items))

        for row, item in enumerate(self.dropped_items):
            ident = str(item.get("identifier") or item.get("student_serial") or item.get("rfid") or "Unknown")
            sess = str(item.get("session_id") or "None")
            if len(sess) > 16:
                sess_display = sess[:8] + "..." + sess[-4:]
            else:
                sess_display = sess
            scan_ts = item.get("scan_time")
            time_display = _format_epoch(scan_ts)
            reason = str(item.get("reason") or "Dropped by server")

            item_ident = QTableWidgetItem(ident)
            item_sess = QTableWidgetItem(sess_display)
            item_sess.setToolTip(sess)
            item_time = QTableWidgetItem(time_display)
            item_reason = QTableWidgetItem(reason)

            item_ident.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            item_sess.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            item_time.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            item_reason.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

            # Style reason with reddish text if invalid timestamp
            if "timestamp" in reason.lower():
                item_reason.setForeground(Qt.GlobalColor.red)

            self.table.setItem(row, 0, item_ident)
            self.table.setItem(row, 1, item_sess)
            self.table.setItem(row, 2, item_time)
            self.table.setItem(row, 3, item_reason)

        layout.addWidget(self.table)

        # Footer Row: summary count and dismiss button
        footer_row = QHBoxLayout()
        summary_lbl = QLabel(f"Total: {len(self.dropped_items)} dropped scan(s)")
        summary_lbl.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_MUTED};")
        footer_row.addWidget(summary_lbl)
        footer_row.addStretch()

        dismiss_btn = QPushButton("Dismiss")
        dismiss_btn.setFixedSize(100, 32)
        dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        dismiss_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #282828;
                color: {COLOR_TEXT_PRIMARY};
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                font-weight: 600;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: #383838;
                border-color: #444444;
            }}
        """)
        dismiss_btn.clicked.connect(self.accept)
        footer_row.addWidget(dismiss_btn)

        layout.addLayout(footer_row)
