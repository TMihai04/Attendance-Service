"""Permanent Left Sidebar with navigation tabs, target session dropdown, and device status."""

import re
import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from backend.core.config import APP_NAME
from backend.ui.styles import (
    COLOR_ACCENT_GREEN,
    COLOR_ACCENT_RED,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)


class SidebarWidget(QWidget):
    """
    Permanent left sidebar hosting:
    1. Branding Header (Digital Attendance v1.0)
    2. Vertical Navigation Menu (Main, Classes, Sessions, Students, Attendance)
    3. Target Session Quick-Switcher Card with dropdown
    4. Hardware Connection Status Badges (ESP32 and Phone)
    """

    tab_changed = Signal(int)
    target_session_selected = Signal(str)
    open_active_sessions_requested = Signal()
    stop_current_session_requested = Signal()
    disconnect_device_requested = Signal(str)
    connect_device_requested = Signal(str)
    connect_esp_requested = Signal(str)
    connect_phone_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedWidth(240)
        self.setStyleSheet(f"""
            QWidget {{
                background-color: #181818;
                border-right: 1px solid #2e2e2e;
            }}
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 18, 14, 18)
        main_layout.setSpacing(10)

        # 1. Branding Header
        header_layout = QHBoxLayout()
        header_layout.setSpacing(8)

        self.title_label = QLabel(APP_NAME)
        self.title_label.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")

        badge_label = QLabel("v1.0")
        badge_label.setStyleSheet("""
            background-color: #2d2d2d;
            color: #60a5fa;
            font-size: 10px;
            font-weight: 600;
            padding: 2px 6px;
            border-radius: 4px;
            border: none;
        """)

        header_layout.addWidget(self.title_label)
        header_layout.addWidget(badge_label)
        header_layout.addStretch()
        main_layout.addLayout(header_layout)

        main_layout.addSpacing(15)

        # 2. Navigation Menu Buttons
        self.nav_buttons: List[QPushButton] = []
        tabs_config = [
            "Main",
            "Classes",
            "Sessions",
            "Students",
            "Attendance",
            "Advanced",
        ]

        for idx, title_str in enumerate(tabs_config):
            btn = QPushButton(f"  {title_str}")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(self._nav_button_style(is_active=(idx == 0)))
            btn.clicked.connect(lambda checked=False, i=idx: self._on_tab_clicked(i))
            self.nav_buttons.append(btn)
            main_layout.addWidget(btn)

        main_layout.addStretch()

        # 3. Target Session Quick-Switcher Card
        self.target_card = QFrame()
        self.target_card.setStyleSheet(f"""
            QFrame {{
                background-color: #222222;
                border: 1px solid #2e2e2e;
                border-radius: 8px;
            }}
        """)
        target_layout = QVBoxLayout(self.target_card)
        target_layout.setContentsMargins(8, 6, 8, 6)
        target_layout.setSpacing(6)

        target_title = QLabel("ACTIVE SESSIONS")
        target_title.setStyleSheet(f"font-size: 10px; font-weight: 700; color: {COLOR_TEXT_MUTED}; border: none; background: transparent;")
        target_layout.addWidget(target_title)

        # Active Sessions Button (clickable card opening active sessions dialog)
        self.session_button = QPushButton("No Active Sessions")
        self.session_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.session_button.setStyleSheet(f"""
            QPushButton {{
                background-color: #1e1e1e;
                border: 1px solid #333333;
                border-radius: 5px;
                padding: 6px 8px;
                color: {COLOR_TEXT_PRIMARY};
                font-size: 11px;
                font-weight: 600;
                text-align: left;
            }}
            QPushButton:hover {{
                background-color: #282828;
                border-color: #3b82f6;
            }}
            QPushButton:disabled {{
                background-color: #181818;
                border-color: #282828;
                color: #6e6e6e;
            }}
        """)
        self.session_button.setEnabled(False)
        self.session_button.clicked.connect(self.open_active_sessions_requested.emit)
        target_layout.addWidget(self.session_button)

        # Stop Current Session Button (kept for API compatibility, hidden in multi-ESP mode)
        self.stop_session_button = QPushButton("Stop Current Session")
        self.stop_session_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_session_button.setStyleSheet("""
            QPushButton {
                background-color: #450a0a;
                border: 1px solid #dc2626;
                border-radius: 5px;
                padding: 5px 8px;
                color: #fca5a5;
                font-size: 11px;
                font-weight: 600;
                text-align: center;
            }
            QPushButton:hover {
                background-color: #7f1d1d;
                border: 1px solid #ef4444;
                color: #ffffff;
            }
            QPushButton:disabled {
                background-color: #181419;
                border: 1px solid #241920;
                color: #4c353e;
            }
        """)
        self.stop_session_button.setEnabled(False)
        self.stop_session_button.clicked.connect(self.stop_current_session_requested.emit)
        self.stop_session_button.hide()
        target_layout.addWidget(self.stop_session_button)

        main_layout.addWidget(self.target_card)

        # 4. Hardware Connection Status
        status_box = QFrame()
        status_box.setObjectName("status_box")
        status_box.setStyleSheet(f"""
            QFrame#status_box {{
                background-color: #1e1e1e;
                border: 1px solid #2e2e2e;
                border-radius: 8px;
                padding: 8px;
            }}
        """)
        status_layout = QVBoxLayout(status_box)
        status_layout.setContentsMargins(8, 8, 8, 8)
        status_layout.setSpacing(6)

        # Hidden sink for detaching widgets without memory leaks or top-level window flashing
        self._trash_sink = QWidget(self)
        self._trash_sink.hide()

        # 1. Phone Section Header
        phone_title_lbl = QLabel("Phones")
        phone_title_lbl.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        status_layout.addWidget(phone_title_lbl)

        # Phone Container (vertical list of connected phones or 'No devices connected')
        self._phones_info: List[Dict[str, Any]] = []
        self._discovered_phones_info: List[Dict[str, Any]] = []
        self._connecting_phones: set = set()
        self.phone_container = QWidget()
        self.phone_container.setStyleSheet("background: transparent; border: none;")
        self.phone_layout = QVBoxLayout(self.phone_container)
        self.phone_layout.setContentsMargins(0, 0, 0, 0)
        self.phone_layout.setSpacing(4)
        status_layout.addWidget(self.phone_container)

        # 2. ESP32 Section Header
        status_layout.addSpacing(6)
        esp_title_lbl = QLabel("ESP32s")
        esp_title_lbl.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        status_layout.addWidget(esp_title_lbl)

        # ESP32 Container (supports 1 or multiple connected ESPs with session text boxes)
        self._esps_info: List[Dict[str, Any]] = []
        self._discovered_esps_info: List[Dict[str, Any]] = []
        self._connecting_esps: set = set()
        self.esp_container = QWidget()
        self.esp_container.setStyleSheet("background: transparent; border: none;")
        self.esp_layout = QVBoxLayout(self.esp_container)
        self.esp_layout.setContentsMargins(0, 0, 0, 0)
        self.esp_layout.setSpacing(4)
        status_layout.addWidget(self.esp_container)

        # 3. Ready to connect Section Header
        status_layout.addSpacing(6)
        ready_title_lbl = QLabel("Ready to connect")
        ready_title_lbl.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {COLOR_TEXT_PRIMARY}; border: none; background: transparent;")
        status_layout.addWidget(ready_title_lbl)

        # Ready to connect Container (vertical list of discovered unassigned devices)
        self._ready_devices_info: List[Dict[str, Any]] = []
        self._connecting_devices: set = set()
        self.ready_container = QWidget()
        self.ready_container.setStyleSheet("background: transparent; border: none;")
        self.ready_layout = QVBoxLayout(self.ready_container)
        self.ready_layout.setContentsMargins(0, 0, 0, 0)
        self.ready_layout.setSpacing(4)
        status_layout.addWidget(self.ready_container)

        # Initial render of empty device lists
        self._esp_countdown_labels: Dict[str, Any] = {}
        self.update_phone_devices([])
        self.update_esp_devices([])
        self.update_ready_devices([])

        main_layout.addWidget(status_box)

        # Periodic timer for re-checking session expiration on connected ESPs
        self.expiry_timer = QTimer(self)
        self.expiry_timer.setInterval(1000)
        self.expiry_timer.timeout.connect(self._check_esp_expiry)
        self.expiry_timer.start()

    def _nav_button_style(self, is_active: bool) -> str:
        if is_active:
            return """
                QPushButton {
                    background-color: #2a2a2a;
                    color: #ffffff;
                    font-weight: 600;
                    text-align: left;
                    padding: 10px 14px;
                    border: 1px solid #3b82f6;
                    border-radius: 8px;
                }
            """
        return f"""
            QPushButton {{
                background-color: #222222;
                color: {COLOR_TEXT_SECONDARY};
                font-weight: 500;
                text-align: left;
                padding: 10px 14px;
                border: 1px solid #2e2e2e;
                border-radius: 8px;
            }}
            QPushButton:hover {{
                background-color: #282828;
                border: 1px solid #3c3c3c;
                color: #ffffff;
            }}
        """

    def _badge_style(self, is_online: bool) -> str:
        if is_online:
            return f"""
                background-color: #064e3b;
                color: {COLOR_ACCENT_GREEN};
                font-size: 9px;
                font-weight: 700;
                padding: 2px 6px;
                border-radius: 3px;
                border: 1px solid #059669;
            """
        return f"""
            background-color: #450a0a;
            color: {COLOR_ACCENT_RED};
            font-size: 9px;
            font-weight: 700;
            padding: 2px 6px;
            border-radius: 3px;
            border: 1px solid #dc2626;
        """

    def _on_tab_clicked(self, index: int) -> None:
        for idx, btn in enumerate(self.nav_buttons):
            btn.setChecked(idx == index)
            btn.setStyleSheet(self._nav_button_style(is_active=(idx == index)))
        self.tab_changed.emit(index)

    def set_active_tab(self, index: int) -> None:
        if 0 <= index < len(self.nav_buttons):
            self._on_tab_clicked(index)

    def _create_color_icon(self, color_hex: str) -> QIcon:
        pix = QPixmap(14, 14)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(color_hex if color_hex else "#2563eb"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(0, 0, 14, 14, 3, 3)
        painter.end()
        return QIcon(pix)

    def update_active_sessions(
        self,
        active_sessions: List[Dict[str, Any]],
        selected_session_id: Optional[str] = None,
        selected_session_name: Optional[str] = None,
    ) -> None:
        """Refreshes the active sessions button state."""
        if not active_sessions:
            self.session_button.setText("No Active Sessions")
            self.session_button.setIcon(QIcon())
            self.session_button.setEnabled(False)
            self.session_button.setToolTip("No active sessions currently running.")
            self.stop_session_button.setEnabled(False)
            self.stop_session_button.setToolTip("No active session to stop.")
            return

        # Active sessions exist -> Session button is enabled with neutral styling
        self.session_button.setEnabled(True)
        count = len(active_sessions)
        self.session_button.setText(f"{count} Active Session{'s' if count != 1 else ''}")
        self.session_button.setToolTip(f"{count} active session(s) running. Click to view or assign.")
        self.session_button.setIcon(QIcon())

    def _session_box_style(self, is_idle: bool) -> str:
        if is_idle:
            return """
                QLabel {
                    background-color: #252526;
                    border: 1px solid #333333;
                    border-radius: 4px;
                    padding: 1px 6px;
                    font-size: 10px;
                    color: #888888;
                    font-style: italic;
                }
            """
        return """
            QLabel {
                background-color: #252526;
                border: 1px solid #3b82f6;
                border-radius: 4px;
                padding: 1px 6px;
                font-size: 10px;
                color: #93c5fd;
                font-weight: 500;
            }
        """

    def _check_esp_expiry(self) -> None:
        """Periodic tick checking if any assigned session has passed its scheduled_end or updating countdowns."""
        if self._esps_info:
            now = int(time.time())
            needs_update = False
            for esp in self._esps_info:
                end = esp.get("assigned_session_end")
                if end and now >= end and esp.get("assigned_session_title") != "Idle":
                    needs_update = True
                    break
            if needs_update:
                self.update_esp_devices(self._esps_info)
            else:
                for target_id, (lbl, clean_title, end) in list(self._esp_countdown_labels.items()):
                    rem = max(0, end - now)
                    hours = rem // 3600
                    mins = (rem % 3600) // 60
                    cnt_str = f"({hours:02d}h {mins:02d}m remaining)" if hours > 0 else f"({mins:02d}m remaining)"
                    txt = f"{clean_title} {cnt_str}"
                    lbl.setText(txt)
                    lbl.setToolTip(txt)

    def update_discovered_esps(self, discovered: List[Dict[str, Any]]) -> None:
        """Updates list of passively discovered nearby ESPs and refreshes the container."""
        self._discovered_esps_info = list(discovered)
        # Clear local connecting tracking if backend explicitly reports device is not connecting
        for d in self._discovered_esps_info:
            addr = d.get("address")
            if addr and not d.get("is_connecting", False):
                self._connecting_esps.discard(addr)
        self.update_esp_devices(self._esps_info)

    def update_discovered_phones(self, discovered: List[Dict[str, Any]]) -> None:
        """Updates list of passively discovered nearby Phones and refreshes the container."""
        self._discovered_phones_info = list(discovered)
        for d in self._discovered_phones_info:
            addr = d.get("address")
            if addr and not d.get("is_connecting", False):
                self._connecting_phones.discard(addr)
        self.update_phone_devices(self._phones_info)

    @staticmethod
    def _disambiguate_labels(devices: List[Dict[str, Any]], default_type: str = "Device") -> List[str]:
        """
        Computes display labels for a list of devices.
        Uses 'display_name' (device_name) if available, falling back to 'device_id'.
        If multiple devices share the same base name, the first keeps the name,
        and subsequent ones are numbered (2), (3), etc. according to connection order.
        """
        from collections import Counter

        base_names = []
        for d in devices:
            port = d.get("port", "")
            name = d.get("display_name") or d.get("device_name") or d.get("device_id")
            if not name:
                name = f"{default_type} ({port})" if port else default_type
            base_names.append(str(name).strip())

        counts = Counter(base_names)
        seen: Dict[str, int] = {}
        labels = []
        for name in base_names:
            if counts[name] > 1:
                idx = seen.get(name, 0) + 1
                seen[name] = idx
                if idx == 1:
                    labels.append(name)
                else:
                    labels.append(f"{name} ({idx})")
            else:
                labels.append(name)
        return labels

    def update_esp_devices(self, esps_info: List[Dict[str, Any]]) -> None:
        """
        Dynamically renders ESP32 scanners under the 'ESP32s' section:
        1. Connected ESPs (🟢 Green with session box & disconnect ✕ button)
        2. Discovered Free ESPs (⚪ Gray with + Connect action)
        3. Discovered Busy ESPs (🔴 Red with 🔒 Busy indicator)
        """
        self._esps_info = list(esps_info)
        self._esp_countdown_labels.clear()
        now = int(time.time())

        # Clear existing widgets and layouts from esp_layout into hidden sink to detach cleanly without top-level window flashing
        while self.esp_layout.count():
            item = self.esp_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(self._trash_sink)
                w.deleteLater()
            l = item.layout()
            if l:
                while l.count():
                    sub = l.takeAt(0)
                    if sub.widget():
                        sub.widget().hide()
                        sub.widget().setParent(self._trash_sink)
                        sub.widget().deleteLater()

        connected_identifiers = set()
        for esp in self._esps_info:
            if esp.get("port"):
                connected_identifiers.add(esp["port"])
                connected_identifiers.add(esp["port"].replace("BLE:", ""))
                self._connecting_esps.discard(esp["port"])
                self._connecting_esps.discard(esp["port"].replace("BLE:", ""))
                self._connecting_devices.discard(esp["port"])
                self._connecting_devices.discard(esp["port"].replace("BLE:", ""))
            if esp.get("device_id"):
                connected_identifiers.add(esp["device_id"])
                self._connecting_esps.discard(esp["device_id"])
                self._connecting_devices.discard(esp["device_id"])

        has_any_items = bool(self._esps_info)
        if not has_any_items:
            none_lbl = QLabel("No devices connected")
            none_lbl.setStyleSheet(f"font-size: 10px; color: {COLOR_TEXT_MUTED}; font-style: italic; border: none; background: transparent;")
            self.esp_layout.addWidget(none_lbl)
            return

        # 1. Render Connected ESPs (🟢 Green Badge with 2-line layout: Name + Session)
        esp_labels = self._disambiguate_labels(self._esps_info, default_type="ESP32")

        for idx, esp in enumerate(self._esps_info):
            port = esp.get("port", "")
            dev_id = esp.get("device_id")
            assigned_title = esp.get("assigned_session_title")
            assigned_end = esp.get("assigned_session_end")

            is_expired = bool(assigned_end and now > assigned_end)
            clean_title = ""
            if not assigned_title or is_expired:
                session_text = "Idle"
                is_idle = True
            else:
                is_idle = False
                clean_title = re.sub(r"\s*\(\d+\s+hours?\s+set\s+duration\)", "", assigned_title).strip()
                rem = max(0, assigned_end - now) if assigned_end else 0
                hours = rem // 3600
                mins = (rem % 3600) // 60
                cnt_str = f"({hours:02d}h {mins:02d}m remaining)" if hours > 0 else f"({mins:02d}m remaining)"
                session_text = f"{clean_title} {cnt_str}"

            label_text = esp_labels[idx]
            target_id = port or dev_id or ""

            card = QFrame()
            card.setFixedHeight(38)
            card.setStyleSheet("""
                QFrame {
                    background-color: #064e3b;
                    border: 1px solid #059669;
                    border-radius: 6px;
                    padding: 0px;
                }
            """)
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(8, 3, 6, 3)
            card_layout.setSpacing(4)
            card_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

            # Left vertical stack: Name on top, Session title / Idle underneath
            text_container = QWidget()
            text_container.setStyleSheet("background: transparent; border: none; padding: 0px;")
            text_layout = QVBoxLayout(text_container)
            text_layout.setContentsMargins(0, 0, 0, 0)
            text_layout.setSpacing(1)
            text_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

            name_lbl = QLabel(label_text)
            name_lbl.setStyleSheet("""
                QLabel {
                    color: #6ee7b7;
                    font-size: 11px;
                    font-weight: 600;
                    border: none;
                    background: transparent;
                    padding: 0px;
                }
            """)
            tip_parts = [f"Device: {label_text}"]
            if dev_id and dev_id != label_text:
                tip_parts.append(f"ID: {dev_id}")
            if port:
                tip_parts.append(f"Port: {port}")
            name_lbl.setToolTip("\n".join(tip_parts))
            text_layout.addWidget(name_lbl)

            session_lbl = QLabel(session_text)
            session_lbl.setToolTip(session_text)
            if is_idle:
                session_lbl.setStyleSheet("""
                    QLabel {
                        color: #94a3b8;
                        font-size: 10px;
                        font-style: italic;
                        border: none;
                        background: transparent;
                        padding: 0px;
                    }
                """)
            else:
                session_lbl.setStyleSheet("""
                    QLabel {
                        color: #a7f3d0;
                        font-size: 10px;
                        font-weight: 500;
                        border: none;
                        background: transparent;
                        padding: 0px;
                    }
                """)
            text_layout.addWidget(session_lbl)
            if not is_idle and assigned_end:
                self._esp_countdown_labels[target_id] = (session_lbl, clean_title, assigned_end)

            card_layout.addWidget(text_container)
            card_layout.addStretch()

            close_btn = QPushButton("✕")
            close_btn.setFixedSize(16, 16)
            close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            close_btn.setToolTip(f"Disconnect {label_text}")
            close_btn.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    color: #a7f3d0;
                    border: none;
                    font-size: 10px;
                    font-weight: 700;
                    padding: 0px;
                    border-radius: 3px;
                }
                QPushButton:hover {
                    background-color: #047857;
                    color: #ffffff;
                }
                QPushButton:pressed {
                    background-color: #065f46;
                    color: #d1fae5;
                }
            """)
            def _on_disconnect(target_p: str) -> None:
                clean_p = target_p.replace("BLE:", "")
                self._connecting_esps.discard(target_p)
                self._connecting_esps.discard(clean_p)
                self._connecting_devices.discard(target_p)
                self._connecting_devices.discard(clean_p)
                for d in self._ready_devices_info:
                    if d.get("address") in (target_p, clean_p):
                        d["is_connecting"] = False
                self.disconnect_device_requested.emit(target_p)

            close_btn.clicked.connect(lambda checked=False, p=target_id: _on_disconnect(p))
            card_layout.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

            self.esp_layout.addWidget(card)

    def update_phone_devices(self, phones_info: List[Dict[str, Any]]) -> None:
        """
        Dynamically renders Phone devices under the 'Phones' section:
        1. Connected Phones (🟢 Green with disconnect ✕ button)
        2. Discovered Nearby Phones (⚪ Gray with click-to-connect action)
        3. Connecting Phones (🔵 Dashed blue with Connecting... and ✕ cancel button)
        """
        self._phones_info = list(phones_info)

        # Clear existing widgets and layouts from phone_layout into hidden sink to detach cleanly without top-level window flashing
        while self.phone_layout.count():
            item = self.phone_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(self._trash_sink)
                w.deleteLater()
            l = item.layout()
            if l:
                while l.count():
                    sub = l.takeAt(0)
                    if sub.widget():
                        sub.widget().hide()
                        sub.widget().setParent(self._trash_sink)
                        sub.widget().deleteLater()

        connected_addrs = set()
        for p in self._phones_info:
            port = str(p.get("port", "")).replace("BLE:", "").strip().upper()
            dev_id = str(p.get("device_id", "")).strip().upper()
            raw_port = p.get("port", "")
            raw_dev_id = p.get("device_id", "")
            if raw_port:
                self._connecting_phones.discard(raw_port)
                self._connecting_phones.discard(raw_port.replace("BLE:", ""))
                self._connecting_devices.discard(raw_port)
                self._connecting_devices.discard(raw_port.replace("BLE:", ""))
            if raw_dev_id:
                self._connecting_phones.discard(raw_dev_id)
                self._connecting_devices.discard(raw_dev_id)
            if port:
                connected_addrs.add(port)
            if dev_id:
                connected_addrs.add(dev_id)

        # Discovered Phones (available or connecting, excluding already connected)
        discovered_to_render = []
        for d in self._discovered_phones_info:
            addr = str(d.get("address", "")).strip()
            if addr.upper() not in connected_addrs and f"BLE:{addr.upper()}" not in connected_addrs:
                discovered_to_render.append(d)

        if not self._phones_info and not discovered_to_render:
            none_lbl = QLabel("No devices connected")
            none_lbl.setStyleSheet(f"font-size: 10px; color: {COLOR_TEXT_MUTED}; font-style: italic; border: none; background: transparent;")
            self.phone_layout.addWidget(none_lbl)
            return

        # 1. Render Connected Phones (🟢 Green Pill Containers)
        phone_labels = self._disambiguate_labels(self._phones_info, default_type="Phone")

        for idx, phone in enumerate(self._phones_info):
            port = phone.get("port", "")
            dev_id = phone.get("device_id")
            label_text = phone_labels[idx]
            target_id = port or dev_id or ""

            card = QFrame()
            card.setFixedHeight(26)
            card.setStyleSheet("""
                QFrame {
                    background-color: #064e3b;
                    border: 1px solid #059669;
                    border-radius: 6px;
                    padding: 0px;
                }
            """)
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(8, 2, 6, 2)
            card_layout.setSpacing(4)
            card_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

            name_lbl = QLabel(label_text)
            tip_parts = [f"Device: {label_text}"]
            if dev_id and dev_id != label_text:
                tip_parts.append(f"ID: {dev_id}")
            if port:
                tip_parts.append(f"Port: {port}")
            name_lbl.setToolTip("\n".join(tip_parts))
            name_lbl.setStyleSheet("""
                QLabel {
                    color: #6ee7b7;
                    font-size: 11px;
                    font-weight: 600;
                    border: none;
                    background: transparent;
                    padding: 0px;
                }
            """)
            card_layout.addWidget(name_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
            card_layout.addStretch()

            close_btn = QPushButton("✕")
            close_btn.setFixedSize(16, 16)
            close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            close_btn.setToolTip(f"Disconnect {label_text}")
            close_btn.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    color: #a7f3d0;
                    border: none;
                    font-size: 10px;
                    font-weight: 700;
                    padding: 0px;
                    border-radius: 3px;
                }
                QPushButton:hover {
                    background-color: #047857;
                    color: #ffffff;
                }
                QPushButton:pressed {
                    background-color: #065f46;
                    color: #d1fae5;
                }
            """)
            def _on_disconnect_phone(target_p: str) -> None:
                clean_p = target_p.replace("BLE:", "")
                self._connecting_phones.discard(target_p)
                self._connecting_phones.discard(clean_p)
                self._connecting_devices.discard(target_p)
                self._connecting_devices.discard(clean_p)
                for d in self._ready_devices_info:
                    if d.get("address") in (target_p, clean_p):
                        d["is_connecting"] = False
                self.disconnect_device_requested.emit(target_p)

            close_btn.clicked.connect(lambda checked=False, p=target_id: _on_disconnect_phone(p))
            card_layout.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

            self.phone_layout.addWidget(card)

    def update_ready_devices(self, ready_devices: List[Dict[str, Any]]) -> None:
        """
        Dynamically renders unassigned/discovered BLE devices under 'Ready to connect'.
        """
        self._ready_devices_info = list(ready_devices)
        # Clear local connecting tracking if backend explicitly reports device is not connecting
        for d in self._ready_devices_info:
            addr = d.get("address")
            if addr and not d.get("is_connecting", False):
                self._connecting_devices.discard(addr)
                self._connecting_devices.discard(addr.replace("BLE:", ""))
                self._connecting_devices.discard(f"BLE:{addr}")

        # Clear existing widgets from ready_layout
        while self.ready_layout.count():
            item = self.ready_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(self._trash_sink)
                w.deleteLater()
            l = item.layout()
            if l:
                while l.count():
                    sub = l.takeAt(0)
                    if sub.widget():
                        sub.widget().hide()
                        sub.widget().setParent(self._trash_sink)
                        sub.widget().deleteLater()

        # Collect all connected identifiers across ESPs and Phones
        connected_ids = set()
        for esp in self._esps_info:
            p = str(esp.get("port", "")).replace("BLE:", "").strip().upper()
            d = str(esp.get("device_id", "")).strip().upper()
            if p:
                connected_ids.add(p)
                self._connecting_devices.discard(esp.get("port", ""))
                self._connecting_devices.discard(p)
            if d:
                connected_ids.add(d)
                self._connecting_devices.discard(d)
        for phone in self._phones_info:
            p = str(phone.get("port", "")).replace("BLE:", "").strip().upper()
            d = str(phone.get("device_id", "")).strip().upper()
            if p:
                connected_ids.add(p)
                self._connecting_devices.discard(phone.get("port", ""))
                self._connecting_devices.discard(p)
            if d:
                connected_ids.add(d)
                self._connecting_devices.discard(d)

        # Filter out devices that are already connected
        available_devices = []
        for d in self._ready_devices_info:
            addr = str(d.get("address", "")).strip()
            name = str(d.get("name", "")).strip()
            if (
                addr.upper() not in connected_ids
                and f"BLE:{addr.upper()}" not in connected_ids
                and (not name or name.upper() not in connected_ids)
            ):
                available_devices.append(d)

        if not available_devices:
            none_lbl = QLabel("No devices available")
            none_lbl.setStyleSheet(f"font-size: 10px; color: {COLOR_TEXT_MUTED}; font-style: italic; border: none; background: transparent;")
            self.ready_layout.addWidget(none_lbl)
            return

        for disc in available_devices:
            addr = disc.get("address", "")
            raw_name = (disc.get("name") or "").strip()
            is_busy = disc.get("is_busy", False)
            is_connecting = disc.get("is_connecting", False) or (addr in self._connecting_devices)

            is_mac = bool(
                not raw_name
                or raw_name.upper() == addr.upper()
                or re.match(r"^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$", raw_name)
            )
            display_name = f"BLE Device ({addr[-5:]})" if is_mac and len(addr) >= 5 else (raw_name or "BLE Device")

            card = QFrame()
            card.setFixedHeight(26)
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(8, 2, 6, 2)
            card_layout.setSpacing(4)
            card_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

            if is_busy:
                # 🔴 Red Badge - Busy / In use by another laptop
                card.setStyleSheet("""
                    QFrame {
                        background-color: #450a0a;
                        border: 1px solid #dc2626;
                        border-radius: 6px;
                        padding: 0px;
                    }
                """)
                name_lbl = QLabel(display_name)
                name_lbl.setStyleSheet("""
                    QLabel {
                        color: #fca5a5;
                        font-size: 11px;
                        font-weight: 600;
                        border: none;
                        background: transparent;
                        padding: 0px;
                    }
                """)
                card_layout.addWidget(name_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
                card_layout.addStretch()
                lock_lbl = QLabel("🔒 Busy")
                lock_lbl.setStyleSheet("""
                    QLabel {
                        color: #fca5a5;
                        font-size: 10px;
                        font-weight: 600;
                        border: none;
                        background: transparent;
                        padding: 0px;
                    }
                """)
                card_layout.addWidget(lock_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

            elif is_connecting:
                # 🔵 Connecting Badge - Establishing connection & awaiting authentication
                card.setStyleSheet("""
                    QFrame {
                        background-color: #1e293b;
                        border: 1px dashed #64748b;
                        border-radius: 6px;
                        padding: 0px;
                    }
                """)
                card.setCursor(Qt.CursorShape.ArrowCursor)
                card.setToolTip(f"Connecting to {display_name} ({addr})... Waiting for authentication")

                name_lbl = QLabel(display_name)
                name_lbl.setStyleSheet("""
                    QLabel {
                        color: #94a3b8;
                        font-size: 11px;
                        font-weight: 600;
                        border: none;
                        background: transparent;
                        padding: 0px;
                    }
                """)
                card_layout.addWidget(name_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
                card_layout.addStretch()

                conn_lbl = QLabel("Connecting...")
                conn_lbl.setStyleSheet("""
                    QLabel {
                        color: #38bdf8;
                        font-size: 10px;
                        font-weight: 600;
                        font-style: italic;
                        border: none;
                        background: transparent;
                        padding: 0px;
                    }
                """)
                card_layout.addWidget(conn_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

                cancel_btn = QPushButton("✕")
                cancel_btn.setFixedSize(16, 16)
                cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                cancel_btn.setToolTip(f"Cancel connection to {display_name}")
                cancel_btn.setStyleSheet("""
                    QPushButton {
                        background: transparent;
                        color: #94a3b8;
                        border: none;
                        font-size: 10px;
                        font-weight: 700;
                        padding: 0px;
                        border-radius: 3px;
                    }
                    QPushButton:hover {
                        background-color: #334155;
                        color: #f87171;
                    }
                    QPushButton:pressed {
                        background-color: #1e293b;
                        color: #ef4444;
                    }
                """)

                def _on_cancel(target_p: str) -> None:
                    clean_p = target_p.replace("BLE:", "")
                    self._connecting_devices.discard(target_p)
                    self._connecting_devices.discard(clean_p)
                    for d in self._ready_devices_info:
                        if d.get("address") in (target_p, clean_p):
                            d["is_connecting"] = False
                    self.update_ready_devices(self._ready_devices_info)
                    self.disconnect_device_requested.emit(target_p)

                cancel_btn.clicked.connect(lambda checked=False, a=addr: _on_cancel(a))
                card_layout.addWidget(cancel_btn, 0, Qt.AlignmentFlag.AlignVCenter)

            else:
                # ⚪ Gray Card - Available to connect
                card.setStyleSheet("""
                    QFrame {
                        background-color: #374151;
                        border: 1px solid #4b5563;
                        border-radius: 6px;
                        padding: 0px;
                    }
                    QFrame:hover {
                        background-color: #4b5563;
                        border-color: #60a5fa;
                    }
                """)
                card.setCursor(Qt.CursorShape.PointingHandCursor)
                card.setToolTip(f"Click to connect to {display_name} ({addr})")

                name_lbl = QLabel(display_name)
                name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                name_lbl.setStyleSheet("""
                    QLabel {
                        color: #f3f4f6;
                        font-size: 11px;
                        font-weight: 600;
                        border: none;
                        background: transparent;
                        padding: 0px;
                    }
                """)
                card_layout.addWidget(name_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
                card_layout.addStretch()

                connect_action_lbl = QLabel("+ Connect")
                connect_action_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                connect_action_lbl.setStyleSheet("""
                    QLabel {
                        color: #60a5fa;
                        font-size: 10px;
                        font-weight: 600;
                        border: none;
                        background: transparent;
                        padding: 0px;
                    }
                """)
                card_layout.addWidget(connect_action_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

                def _on_card_click(target_addr: str) -> None:
                    self._connecting_devices.add(target_addr)
                    clean_t = target_addr.replace("BLE:", "")
                    for d in self._ready_devices_info:
                        if d.get("address") in (target_addr, clean_t):
                            d["is_connecting"] = True
                    self.update_ready_devices(self._ready_devices_info)
                    self.connect_device_requested.emit(target_addr)

                card.mousePressEvent = lambda e, a=addr: _on_card_click(a)

            self.ready_layout.addWidget(card)

    def update_discovered_esps(self, discovered: List[Dict[str, Any]]) -> None:
        """Backward-compatible alias for update_ready_devices."""
        self.update_ready_devices(discovered)

    def update_discovered_phones(self, discovered: List[Dict[str, Any]]) -> None:
        """Backward-compatible alias for update_ready_devices."""
        self.update_ready_devices(discovered)


    def update_device_status(
        self,
        device_name: str,
        is_connected: bool,
        port: str = "",
        device_id: Optional[str] = None,
        display_name: Optional[str] = None,
    ) -> None:
        """Updates connection status lists for ESP32 and Phone."""
        # Clean up in-flight connecting state for this device regardless of outcome
        clean_p = port.replace("BLE:", "").strip() if port else ""
        for ident in (port, clean_p, device_id, display_name):
            if ident:
                self._connecting_devices.discard(ident)
                self._connecting_esps.discard(ident)
                self._connecting_phones.discard(ident)
        if not is_connected:
            if clean_p:
                for d in self._ready_devices_info:
                    if d.get("address") in (port, clean_p):
                        d["is_connecting"] = False
            elif not port and not device_id:
                self._connecting_devices.clear()
                self._connecting_esps.clear()
                self._connecting_phones.clear()

        dev_upper = device_name.strip().upper()
        if dev_upper == "ESP32":
            if is_connected:
                if device_id:
                    self._esps_info = [e for e in self._esps_info if e.get("device_id") != device_id or e.get("port") == port]

                found = False
                for e in self._esps_info:
                    if (device_id and e.get("device_id") == device_id) or (not device_id and e.get("port") == port):
                        found = True
                        if device_id:
                            e["device_id"] = device_id
                        if display_name:
                            e["display_name"] = display_name
                        if port:
                            e["port"] = port
                        break
                if not found:
                    self._esps_info.append({
                        "device_type": "ESP32",
                        "port": port,
                        "device_id": device_id or None,
                        "display_name": display_name or None,
                        "is_authenticated": True,
                        "assigned_session_id": None,
                        "assigned_session_title": None,
                        "assigned_session_end": None,
                    })
            else:
                if device_id:
                    self._esps_info = [e for e in self._esps_info if e.get("device_id") != device_id]
                elif port:
                    self._esps_info = [e for e in self._esps_info if e.get("port") != port]
                else:
                    self._esps_info = []
            self.update_esp_devices(self._esps_info)
        else:
            if is_connected:
                if device_id:
                    self._phones_info = [p for p in self._phones_info if p.get("device_id") != device_id or p.get("port") == port]

                found = False
                for p in self._phones_info:
                    if (device_id and p.get("device_id") == device_id) or (not device_id and p.get("port") == port):
                        found = True
                        if device_id:
                            p["device_id"] = device_id
                        if display_name:
                            p["display_name"] = display_name
                        if port:
                            p["port"] = port
                        break
                if not found:
                    self._phones_info.append({
                        "device_type": "PHONE",
                        "port": port,
                        "device_id": device_id or None,
                        "display_name": display_name or None,
                        "is_authenticated": True,
                    })
            else:
                if device_id:
                    self._phones_info = [p for p in self._phones_info if p.get("device_id") != device_id]
                elif port:
                    self._phones_info = [p for p in self._phones_info if p.get("port") != port]
                else:
                    self._phones_info = []
            self.update_phone_devices(self._phones_info)
        self.update_ready_devices(self._ready_devices_info)
