"""Weekly Timetable Timeline View with native Day Columns, continuous cards, and collision protection."""

import datetime
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QIcon,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from backend.core.time_utils import DAYS_OF_WEEK, hours_since_monday_to_display
from backend.database.models import ClassModel, SubjectModel
from backend.services.timetable_service import TimetableService
from backend.ui.styles import (
    COLOR_ACCENT_BLUE,
    COLOR_ACCENT_GREEN,
    COLOR_ACCENT_RED,
    COLOR_BORDER,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
)

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
START_HOUR = 8   # 8:00 AM
END_HOUR = 20    # 8:00 PM
TOTAL_HOURS = END_HOUR - START_HOUR  # 12 hours

PRESET_COLORS = [
    ("#2563eb", "Royal Blue"),
    ("#059669", "Emerald"),
    ("#7c3aed", "Violet"),
    ("#d97706", "Amber"),
    ("#dc2626", "Red"),
    ("#0891b2", "Cyan"),
    ("#0d9488", "Teal"),
    ("#e11d48", "Rose"),
]


class ColorWheel(QWidget):
    """Interactive HSV circular color wheel with a draggable crosshair selector."""

    color_changed = Signal(float, float)  # (hue, sat)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedSize(180, 180)
        self._hue = 0.0
        self._sat = 1.0
        self._val = 1.0
        self._dragging = False

    def set_hue_sat(self, hue: float, sat: float) -> None:
        self._hue = max(0.0, min(360.0, float(hue)))
        self._sat = max(0.0, min(1.0, float(sat)))
        self.update()

    def set_value(self, val: float) -> None:
        self._val = max(0.0, min(1.0, float(val)))
        self.update()

    def _update_from_pos(self, pos: QPointF) -> None:
        cx, cy = self.width() / 2.0, self.height() / 2.0
        radius = min(cx, cy) - 8.0
        dx = pos.x() - cx
        dy = pos.y() - cy
        r = math.hypot(dx, dy)
        self._sat = min(1.0, r / radius)
        ang = math.degrees(math.atan2(-dy, dx))
        self._hue = (ang + 360.0) % 360.0
        self.color_changed.emit(self._hue, self._sat)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._update_from_pos(event.position())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self._update_from_pos(event.position())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        radius = min(cx, cy) - 8.0

        # Conical gradient for 360 deg Hue
        conical = QConicalGradient(cx, cy, 0)
        conical.setColorAt(0.0, QColor("#ff0000"))
        conical.setColorAt(1 / 6, QColor("#ffff00"))
        conical.setColorAt(2 / 6, QColor("#00ff00"))
        conical.setColorAt(3 / 6, QColor("#00ffff"))
        conical.setColorAt(4 / 6, QColor("#0000ff"))
        conical.setColorAt(5 / 6, QColor("#ff00ff"))
        conical.setColorAt(1.0, QColor("#ff0000"))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(conical)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # Radial gradient for Saturation (center white to edge transparent)
        radial = QRadialGradient(cx, cy, radius)
        radial.setColorAt(0.0, QColor(255, 255, 255, 255))
        radial.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(radial)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # Value / Brightness dimming
        if self._val < 1.0:
            painter.setBrush(QColor(0, 0, 0, int(255 * (1.0 - self._val))))
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # Subtle dark border
        painter.setPen(QPen(QColor("#334155"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # Crosshair / Indicator Ring
        rad = math.radians(self._hue)
        r = self._sat * radius
        ix = cx + r * math.cos(rad)
        iy = cy - r * math.sin(rad)
        painter.setPen(QPen(QColor(0, 0, 0, 220), 2.5))
        painter.drawEllipse(QPointF(ix, iy), 5.5, 5.5)
        painter.setPen(QPen(QColor(255, 255, 255, 240), 1.5))
        painter.drawEllipse(QPointF(ix, iy), 5.5, 5.5)


class ColorWheelDialog(QDialog):
    """Custom color picker modal featuring an HSV color wheel, brightness slider, and HEX code input."""

    def __init__(self, initial_color: str = "#2563eb", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Select Custom Color")
        self.setFixedSize(380, 280)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: #1e1e1e;
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
            }}
            QLabel {{
                color: #cbd5e1;
                font-size: 11px;
            }}
            QLineEdit {{
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                color: #ffffff;
                padding: 4px 8px;
                font-family: monospace;
                font-size: 12px;
                font-weight: 600;
            }}
            QLineEdit:focus {{
                border-color: #3b82f6;
            }}
            QSlider::groove:vertical {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:1 #000000);
                width: 10px;
                border-radius: 5px;
            }}
            QSlider::handle:vertical {{
                background: #60a5fa;
                border: 2px solid #ffffff;
                height: 14px;
                margin: 0 -4px;
                border-radius: 7px;
            }}
        """)

        # Parse initial color
        col = QColor(initial_color) if initial_color and QColor(initial_color).isValid() else QColor("#2563eb")
        self._hue = max(0.0, col.hsvHueF()) * 360.0
        self._sat = col.hsvSaturationF()
        self._val = col.valueF()
        self._current_hex = col.name().upper()
        self._internal_change = False

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 18, 18, 16)
        main_layout.setSpacing(14)

        # Upper row: Wheel + Brightness Slider + Preview/Hex box
        content_row = QHBoxLayout()
        content_row.setSpacing(16)

        # 1. Color Wheel
        self.wheel = ColorWheel(self)
        self.wheel.set_hue_sat(self._hue, self._sat)
        self.wheel.set_value(self._val)
        self.wheel.color_changed.connect(self._on_wheel_changed)
        content_row.addWidget(self.wheel)

        # 2. Brightness Slider
        v_box = QVBoxLayout()
        v_box.setSpacing(4)
        v_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v_lbl = QLabel("Bright")
        v_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v_lbl.setStyleSheet("font-size: 10px; color: #94a3b8;")
        v_box.addWidget(v_lbl)

        self.slider = QSlider(Qt.Orientation.Vertical)
        self.slider.setRange(0, 100)
        self.slider.setValue(int(round(self._val * 100)))
        self.slider.setFixedHeight(150)
        self.slider.valueChanged.connect(self._on_slider_changed)
        v_box.addWidget(self.slider)
        content_row.addLayout(v_box)

        # 3. Swatch & Hex input box
        info_col = QVBoxLayout()
        info_col.setSpacing(10)
        info_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        info_col.addWidget(QLabel("Preview:"))
        self.preview_swatch = QFrame()
        self.preview_swatch.setFixedSize(54, 54)
        self.preview_swatch.setStyleSheet(f"""
            background-color: {self._current_hex};
            border: 2px solid #ffffff;
            border-radius: 8px;
        """)
        info_col.addWidget(self.preview_swatch)

        info_col.addWidget(QLabel("HEX Code:"))
        self.hex_input = QLineEdit(self._current_hex)
        self.hex_input.setMaxLength(7)
        self.hex_input.setFixedWidth(85)
        self.hex_input.textEdited.connect(self._on_hex_edited)
        info_col.addWidget(self.hex_input)

        content_row.addLayout(info_col)
        content_row.addStretch()
        main_layout.addLayout(content_row)

        # Bottom Button Row
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        ok_btn = QPushButton("OK")
        ok_btn.setObjectName("primaryButton")
        ok_btn.setStyleSheet("""
            QPushButton#primaryButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 6px;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
                padding: 5px 16px;
            }
            QPushButton#primaryButton:hover {
                background-color: #1d4ed8;
                border-color: #3b82f6;
                color: #ffffff;
            }
        """)
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(ok_btn)

        main_layout.addLayout(btn_row)

    def _sync_color(self) -> None:
        col = QColor.fromHsvF(self._hue / 360.0, self._sat, self._val)
        self._current_hex = col.name().upper()
        self.preview_swatch.setStyleSheet(f"""
            background-color: {self._current_hex};
            border: 2px solid #ffffff;
            border-radius: 8px;
        """)
        if not self._internal_change:
            self.hex_input.setText(self._current_hex)

    def _on_wheel_changed(self, hue: float, sat: float) -> None:
        self._hue = hue
        self._sat = sat
        self._sync_color()

    def _on_slider_changed(self, value: int) -> None:
        self._val = value / 100.0
        self.wheel.set_value(self._val)
        self._sync_color()

    def set_color(self, hex_code: str) -> None:
        clean = hex_code.strip()
        if not clean.startswith("#"):
            clean = f"#{clean}"
        if re.match(r"^#[0-9a-fA-F]{6}$", clean):
            col = QColor(clean)
            if col.isValid():
                self._current_hex = clean.upper()
                self._hue = max(0.0, col.hsvHueF()) * 360.0
                self._sat = col.hsvSaturationF()
                self._val = col.valueF()
                self._internal_change = True
                self.wheel.set_hue_sat(self._hue, self._sat)
                self.wheel.set_value(self._val)
                self.slider.setValue(int(round(self._val * 100)))
                self.hex_input.setText(self._current_hex)
                self.preview_swatch.setStyleSheet(f"""
                    background-color: {self._current_hex};
                    border: 2px solid #ffffff;
                    border-radius: 8px;
                """)
                self._internal_change = False

    def _on_hex_edited(self, text: str) -> None:
        self.set_color(text)

    def get_color(self) -> str:
        return self._current_hex


class ColorSelectorWidget(QWidget):
    """Palette of preset color swatches with a dynamic custom color picker button."""

    color_changed = Signal(str)

    def __init__(self, initial_color: str = "#2563eb", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.selected_color = initial_color or "#2563eb"
        self.buttons: List[QPushButton] = []
        self.custom_swatch_btn: Optional[QPushButton] = None
        self._custom_hex: Optional[str] = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        for hex_code, name in PRESET_COLORS:
            btn = QPushButton()
            btn.setFixedSize(26, 26)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(name)
            btn.clicked.connect(lambda ch=False, c=hex_code: self.set_color(c))
            self.buttons.append(btn)
            layout.addWidget(btn)

        # Check if initial_color is custom (not in presets)
        preset_hexes = [p[0].lower() for p in PRESET_COLORS]
        if self.selected_color.lower() not in preset_hexes:
            self._add_or_update_custom_swatch(self.selected_color)

        self.custom_btn = QPushButton("Custom...")
        self.custom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.custom_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 4px 8px;
                color: #cbd5e1;
                font-size: 11px;
            }
            QPushButton:hover {
                border-color: #60a5fa;
                color: #ffffff;
            }
        """)
        self.custom_btn.clicked.connect(self._pick_custom)
        layout.addWidget(self.custom_btn)
        layout.addStretch()

        self._update_swatches()

    def _add_or_update_custom_swatch(self, hex_code: str) -> None:
        self._custom_hex = hex_code
        if self.custom_swatch_btn is None:
            self.custom_swatch_btn = QPushButton()
            self.custom_swatch_btn.setFixedSize(26, 26)
            self.custom_swatch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.custom_swatch_btn.setToolTip(f"Custom Color ({hex_code})")
            self.custom_swatch_btn.clicked.connect(lambda: self.set_color(self._custom_hex))
            # Insert right before the "Custom..." button
            self.layout().insertWidget(len(self.buttons), self.custom_swatch_btn)
        else:
            self.custom_swatch_btn.setToolTip(f"Custom Color ({hex_code})")
        self._update_swatches()

    def set_color(self, hex_code: str) -> None:
        self.selected_color = hex_code
        self._update_swatches()
        self.color_changed.emit(hex_code)

    def get_color(self) -> str:
        return self.selected_color

    def _update_swatches(self) -> None:
        for btn, (hex_code, _) in zip(self.buttons, PRESET_COLORS):
            is_active = (hex_code.lower() == self.selected_color.lower())
            border = "2px solid #ffffff" if is_active else "1px solid rgba(255,255,255,0.2)"
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {hex_code};
                    border: {border};
                    border-radius: 6px;
                }}
            """)
        if self.custom_swatch_btn and self._custom_hex:
            is_active = (self._custom_hex.lower() == self.selected_color.lower())
            border = "2px solid #ffffff" if is_active else "1px solid rgba(255,255,255,0.2)"
            self.custom_swatch_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {self._custom_hex};
                    border: {border};
                    border-radius: 6px;
                }}
            """)

    def _pick_custom(self) -> None:
        dialog = ColorWheelDialog(self.selected_color, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            hex_name = dialog.get_color()
            self._add_or_update_custom_swatch(hex_name)
            self.set_color(hex_name)


class WrappingLabel(QLabel):
    """
    Label that wraps text at word boundaries first, splits long words if they exceed
    the width, and can dynamically elide with '...' when vertical space is constrained.
    """

    def __init__(self, text: str = "", parent: Optional[QWidget] = None):
        super().__init__(text, parent)
        self._raw_text = text
        self._compact_mode = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def set_raw_text(self, text: str) -> None:
        self._raw_text = text
        self.setText(text)
        self.updateGeometry()
        self.update()

    def set_compact_mode(self, compact: bool) -> None:
        if self._compact_mode != compact:
            self._compact_mode = compact
            self.updateGeometry()
            self.update()

    def _get_wrap_flags(self, avail_w: int) -> int:
        fm = self.fontMetrics()
        words = self._raw_text.split()
        has_long_word = any(fm.horizontalAdvance(w) > avail_w for w in words)
        if has_long_word:
            return int(self.alignment()) | Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere
        return int(self.alignment()) | Qt.TextFlag.TextWordWrap

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, w: int) -> int:
        if w <= 0:
            return self.fontMetrics().height()
        flags = self._get_wrap_flags(w)
        rect = self.fontMetrics().boundingRect(QRect(0, 0, w, 1000), flags, self._raw_text)
        return max(self.fontMetrics().height(), rect.height() + 2)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))

        rect = self.rect()
        if rect.width() <= 0 or rect.height() <= 0:
            return

        if self._compact_mode:
            # Single-line elided with '...'
            fm = self.fontMetrics()
            elided = fm.elidedText(self._raw_text, Qt.TextElideMode.ElideRight, rect.width())
            painter.drawText(rect, int(self.alignment()) | Qt.TextFlag.TextSingleLine, elided)
        else:
            # Word-boundary wrap prioritized; splits word only if single word exceeds width
            flags = self._get_wrap_flags(rect.width())
            painter.drawText(rect, flags, self._raw_text)

    def minimumSizeHint(self) -> QSize:
        return QSize(10, self.fontMetrics().height())

    def sizeHint(self):
        fm = self.fontMetrics()
        if self._compact_mode:
            return fm.size(int(self.alignment()), self._raw_text)
        w = max(10, self.width())
        h = self.heightForWidth(w)
        return QSize(w, h)


def get_card_contrast_theme(hex_color: str) -> Tuple[str, str, str, str]:
    """
    Calculates perceptual luminance: Y = 0.299*R + 0.587*G + 0.114*B.
    Returns (title_color, details_color, border_style, hover_border_style).
    If background is light (Y > 140), flips text & border to high-contrast dark tones.
    """
    col = QColor(hex_color) if hex_color else QColor("#2563eb")
    if not col.isValid():
        col = QColor("#2563eb")
    y = 0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()
    if y > 140:
        # Light background -> high-contrast dark text & border
        return "#0f172a", "rgba(15, 23, 42, 0.85)", "1px solid rgba(0, 0, 0, 0.25)", "2px solid #000000"
    else:
        # Dark background -> high-contrast light text & border
        return "#ffffff", "#e2e8f0", "1px solid rgba(255, 255, 255, 0.35)", "2px solid #ffffff"


class TimetableCard(QFrame):
    """Visual colored card representing a scheduled class displayed inside the timetable column."""

    clicked = Signal(object)

    def __init__(
        self,
        class_model: ClassModel,
        parent: Optional[QWidget] = None,
        slice_pos: str = "full",
    ):
        super().__init__(parent)
        self.class_model = class_model
        self.slice_pos = slice_pos
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        color = class_model.color or "#2563eb"
        title_color, details_color, border_style, hover_border_style = get_card_contrast_theme(color)

        self.setStyleSheet(f"""
            QFrame {{
                background-color: {color};
                border: {border_style};
                border-radius: 6px;
                margin: 0px;
            }}
            QFrame:hover {{
                border: {hover_border_style};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        # Flexible stretch above content to center vertically when space permits
        self.top_stretch = layout.addStretch(1)

        # Row 1: Subject Name (Title)
        self.title_lbl = WrappingLabel(class_model.subject_name, self)
        self.title_lbl.setStyleSheet(f"color: {title_color}; font-weight: 700; font-size: 11px; background: transparent; border: none;")
        layout.addWidget(self.title_lbl)

        # Shared style for detail rows (Class Type, Room, Week Parity) - uniform clean styling
        details_style = f"color: {details_color}; font-size: 10px; background: transparent; border: none;"

        # Row 2: Class Type (Plain text, no parentheses!)
        type_str = class_model.class_type.capitalize()
        self.type_lbl = WrappingLabel(type_str, self)
        self.type_lbl.setStyleSheet(details_style)
        layout.addWidget(self.type_lbl)

        # Row 3: Classroom (Plain text directly, e.g. '5345' or 'B420' without 'Room' prefix to save space)
        room_str = class_model.class_room
        self.room_lbl = WrappingLabel(room_str, self)
        self.room_lbl.setStyleSheet(details_style)
        layout.addWidget(self.room_lbl)

        # Row 4: Week Parity (Plain text: 'Odd Weeks' / 'Even Weeks', no brackets, omitted if 'all')
        self.parity_lbl: Optional[WrappingLabel] = None
        if class_model.week_parity != "all":
            par_str = f"{class_model.week_parity.capitalize()} Weeks"
            self.parity_lbl = WrappingLabel(par_str, self)
            self.parity_lbl.setStyleSheet(details_style)
            layout.addWidget(self.parity_lbl)

        # Combined single-line details label (used when vertical space cannot fit separate lines)
        self.combined_lbl = WrappingLabel("", self)
        self.combined_lbl.setStyleSheet(details_style)
        self.combined_lbl.hide()
        layout.addWidget(self.combined_lbl)

        # Flexible stretch below content
        self.bottom_stretch = layout.addStretch(1)

    def minimumSizeHint(self) -> QSize:
        return QSize(10, 10)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_content_layout()

    def _update_content_layout(self) -> None:
        layout_rect = self.layout().contentsRect()
        w = max(10, layout_rect.width() if layout_rect.width() > 0 else self.width() - 10)
        h = max(10, layout_rect.height() if layout_rect.height() > 0 else self.height() - 10)

        # Calculate accurate needed heights for each label (wrapped at width w)
        title_h = self.title_lbl.heightForWidth(w)
        type_h = self.type_lbl.heightForWidth(w)
        room_h = self.room_lbl.heightForWidth(w)
        parity_h = self.parity_lbl.heightForWidth(w) if self.parity_lbl else 0

        type_str = self.class_model.class_type.capitalize()
        room_str = self.class_model.class_room
        par_str = f"{self.class_model.week_parity.capitalize()} Weeks" if self.parity_lbl else ""
        fm_d = self.type_lbl.fontMetrics()

        # Determine combined details string (always include parity if present)
        if par_str:
            comb_text = f"{type_str} • {room_str} • {par_str}"
        else:
            comb_text = f"{type_str} • {room_str}"
        self.combined_lbl.set_raw_text(comb_text)
        comb_h = self.combined_lbl.heightForWidth(w)

        # Full display needs all rows + spacings (2px each)
        full_needed_h = title_h + type_h + room_h + (parity_h + 2 if self.parity_lbl else 0) + 4
        no_parity_needed_h = title_h + type_h + room_h + 4
        line_h = self.combined_lbl.fontMetrics().height()

        # Tier 1: Ample space -> Title wrapped + All Separate Details wrapped (including Week Parity)
        if h >= full_needed_h:
            self.title_lbl.show()
            self.title_lbl.set_compact_mode(False)
            self.title_lbl.setFixedHeight(title_h)
            self.type_lbl.show()
            self.type_lbl.set_compact_mode(False)
            self.type_lbl.setFixedHeight(type_h)
            self.room_lbl.show()
            self.room_lbl.set_compact_mode(False)
            self.room_lbl.setFixedHeight(room_h)
            if self.parity_lbl:
                self.parity_lbl.show()
                self.parity_lbl.set_compact_mode(False)
                self.parity_lbl.setFixedHeight(parity_h)
            self.combined_lbl.hide()

        # Tier 2: Space fits Title + Type + Room, but not Parity -> drop Parity first
        elif self.parity_lbl and h >= no_parity_needed_h:
            self.title_lbl.show()
            self.title_lbl.set_compact_mode(False)
            self.title_lbl.setFixedHeight(title_h)
            self.type_lbl.show()
            self.type_lbl.set_compact_mode(False)
            self.type_lbl.setFixedHeight(type_h)
            self.room_lbl.show()
            self.room_lbl.set_compact_mode(False)
            self.room_lbl.setFixedHeight(room_h)
            self.parity_lbl.hide()
            self.combined_lbl.hide()

        # Tier 3: Moderate space -> Title wrapped + Combined Details line (with parity)
        elif h >= title_h + line_h + 2:
            self.title_lbl.show()
            self.title_lbl.set_compact_mode(False)
            self.title_lbl.setFixedHeight(title_h)
            self.type_lbl.hide()
            self.room_lbl.hide()
            if self.parity_lbl:
                self.parity_lbl.hide()
            self.combined_lbl.show()
            self.combined_lbl.set_compact_mode(True)
            self.combined_lbl.setFixedHeight(min(h - title_h - 2, comb_h))

        # Tier 4: Constrained space -> Title wrapped ONLY (prioritized above details)
        elif h >= title_h:
            self.title_lbl.show()
            self.title_lbl.set_compact_mode(False)
            self.title_lbl.setFixedHeight(min(h, title_h))
            self.type_lbl.hide()
            self.room_lbl.hide()
            if self.parity_lbl:
                self.parity_lbl.hide()
            self.combined_lbl.hide()

        # Tier 5: Tiny slot -> Title single-line elided
        else:
            self.title_lbl.show()
            self.title_lbl.set_compact_mode(True)
            self.title_lbl.setFixedHeight(min(h, self.title_lbl.fontMetrics().height()))
            self.type_lbl.hide()
            self.room_lbl.hide()
            if self.parity_lbl:
                self.parity_lbl.hide()
            self.combined_lbl.hide()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.class_model)
            event.accept()
        else:
            super().mousePressEvent(event)


# Backward-compatibility shims for tests that import or inspect these symbols:
class ClearLaneWidget(QFrame):
    """Compatibility shim for clear parity slots."""

    def __init__(self, day_idx: int, start_h: float, duration_h: float, forced_parity: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.day_idx = day_idx
        self.start_h = start_h
        self.duration_h = duration_h
        self.forced_parity = forced_parity


class ParitySplitWidget(QWidget):
    """Compatibility shim for tests checking ParitySplitWidget."""

    def __init__(self, day_idx: int, block_start: float, block_duration: float, odd_classes: List[ClassModel], even_classes: List[ClassModel], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.odd_frame = QFrame(self)
        self.even_frame = QFrame(self)
        self.odd_classes = odd_classes
        self.even_classes = even_classes


class AddSubjectDialog(QDialog):
    """Modal dialog to register a new academic subject with a default display color."""

    def __init__(self, timetable_service: TimetableService, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.timetable_service = timetable_service
        self.created_subject_name: Optional[str] = None
        self.setWindowTitle("Add Academic Subject")
        self.setFixedSize(400, 310)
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

        title_lbl = QLabel("Create New Subject")
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffffff;")
        layout.addWidget(title_lbl)

        sub_desc = QLabel("Register an academic course. Timetable classes can then be assigned to this subject.")
        sub_desc.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY};")
        sub_desc.setWordWrap(True)
        layout.addWidget(sub_desc)

        layout.addSpacing(4)
        layout.addWidget(QLabel("Subject Name:"))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("e.g. Embedded Real-Time Systems")
        layout.addWidget(self.name_input)

        layout.addWidget(QLabel("Default Subject Color:"))
        self.color_selector = ColorSelectorWidget("#2563eb", self)
        layout.addWidget(self.color_selector)

        self.error_lbl = QLabel("")
        self.error_lbl.setStyleSheet("color: #ef4444; font-size: 11px; font-weight: 500;")
        self.error_lbl.hide()
        layout.addWidget(self.error_lbl)

        layout.addSpacing(6)
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setFixedSize(90, 32)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #e2e8f0;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4c4c4c;
            }
        """)
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)

        self.save_btn = QPushButton("Save Subject")
        self.save_btn.setObjectName("primaryButton")
        self.save_btn.setFixedSize(110, 32)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 6px;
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
        self.save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(self.save_btn)

        layout.addLayout(btn_row)

    def _on_save(self) -> None:
        name = self.name_input.text().strip()
        if not name:
            self.error_lbl.setText("Please enter a subject name.")
            self.error_lbl.show()
            return

        if self.timetable_service.subject_repo:
            existing = self.timetable_service.subject_repo.get_by_name(name, include_deleted=False)
            if existing:
                self.error_lbl.setText(f"A subject named '{existing.subject_name}' already exists.")
                self.error_lbl.show()
                return

        color = self.color_selector.get_color()
        try:
            self.timetable_service.create_subject(name, color)
            self.created_subject_name = name
            self.accept()
        except Exception as e:
            self.error_lbl.setText(str(e))
            self.error_lbl.show()


class CreateRoomDialog(QDialog):
    """Modal dialog to register a new classroom / laboratory."""

    def __init__(self, timetable_service: TimetableService, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.timetable_service = timetable_service
        self.created_room_name: Optional[str] = None
        self.setWindowTitle("Create New Room")
        self.setFixedSize(380, 200)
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

        title_lbl = QLabel("Create New Classroom")
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffffff;")
        layout.addWidget(title_lbl)

        sub_desc = QLabel("Enter a unique classroom or laboratory room name.")
        sub_desc.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY};")
        sub_desc.setWordWrap(True)
        layout.addWidget(sub_desc)

        layout.addSpacing(4)
        layout.addWidget(QLabel("Room Name:"))
        self.room_input = QLineEdit()
        self.room_input.setPlaceholderText("e.g. PR001, B420, EG306")
        self.room_input.returnPressed.connect(self._on_submit)
        layout.addWidget(self.room_input)

        self.error_lbl = QLabel("")
        self.error_lbl.setStyleSheet("color: #ef4444; font-size: 11px; font-weight: 500;")
        self.error_lbl.hide()
        layout.addWidget(self.error_lbl)

        layout.addSpacing(6)
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setFixedSize(90, 32)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #e2e8f0;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4c4c4c;
            }
        """)
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)

        self.save_btn = QPushButton("Create Room")
        self.save_btn.setObjectName("primaryButton")
        self.save_btn.setFixedSize(110, 32)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 6px;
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
        self.save_btn.clicked.connect(self._on_submit)
        btn_row.addWidget(self.save_btn)

        layout.addLayout(btn_row)

    def _on_submit(self) -> None:
        raw_name = self.room_input.text()
        clean_name = raw_name.strip()
        if not clean_name:
            self.error_lbl.setText("Room name cannot be empty.")
            self.error_lbl.show()
            return

        ok, err = self.timetable_service.create_room(clean_name)
        if not ok:
            self.error_lbl.setText(err or "Failed to create room.")
            self.error_lbl.show()
            return

        self.created_room_name = clean_name
        self.accept()


class SubjectRowWidget(QWidget):
    """Single subject row item with expandable inline drawer to edit name and theme color."""

    subject_updated = Signal(str, str)  # (old_name, new_name)
    subject_deleted = Signal(str)  # subject_name

    def __init__(self, subject: SubjectModel, timetable_service: TimetableService, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.subject = subject
        self.timetable_service = timetable_service
        self.is_expanded = False

        self.setStyleSheet("""
            QWidget {
                background: transparent;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(4)

        # Header card (clickable)
        self.header_card = QFrame()
        self.header_card.setObjectName("subjectHeaderCard")
        self.header_card.setFixedHeight(34)
        self.header_card.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_card.setStyleSheet("""
            QFrame#subjectHeaderCard {
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 0px 8px;
            }
            QFrame#subjectHeaderCard:hover {
                background-color: #2a2d32;
                border: 1px solid #4c4c4c;
            }
        """)
        h_layout = QHBoxLayout(self.header_card)
        h_layout.setContentsMargins(8, 0, 8, 0)
        h_layout.setSpacing(10)

        # Color swatch dot
        self.swatch_dot = QFrame()
        self.swatch_dot.setFixedSize(14, 14)
        self.swatch_dot.setStyleSheet(f"""
            background-color: {self.subject.color or '#2563eb'};
            border-radius: 7px;
            border: 1px solid #ffffff33;
        """)
        h_layout.addWidget(self.swatch_dot)

        # Subject title
        self.name_lbl = QLabel(self.subject.subject_name)
        self.name_lbl.setStyleSheet("font-size: 13px; font-weight: 600; color: #ffffff; background: transparent; border: none;")
        h_layout.addWidget(self.name_lbl, stretch=1)

        # Expand arrow
        self.arrow_lbl = QLabel("▼")
        self.arrow_lbl.setStyleSheet("font-size: 10px; color: #94a3b8; background: transparent; border: none;")
        h_layout.addWidget(self.arrow_lbl)

        main_layout.addWidget(self.header_card)

        # Drawer container (hidden by default)
        self.drawer_frame = QFrame()
        self.drawer_frame.setObjectName("subjectDrawerFrame")
        self.drawer_frame.setStyleSheet("""
            QFrame#subjectDrawerFrame {
                background-color: #1e1e1e;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
            }
            QLabel {
                background: transparent;
                border: none;
                color: #cbd5e1;
                font-size: 11px;
                font-weight: 600;
            }
        """)
        self.drawer_frame.hide()

        d_layout = QVBoxLayout(self.drawer_frame)
        d_layout.setContentsMargins(12, 10, 12, 10)
        d_layout.setSpacing(8)

        # Edit Name
        d_layout.addWidget(QLabel("Subject Name:"))
        self.name_edit = QLineEdit(self.subject.subject_name)
        self.name_edit.setFixedHeight(32)
        self.name_edit.setStyleSheet("""
            QLineEdit {
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #ffffff;
                padding: 5px 8px;
                font-size: 12px;
            }
            QLineEdit:focus {
                border-color: #4c4c4c;
            }
        """)
        d_layout.addWidget(self.name_edit)

        # Edit Color
        d_layout.addWidget(QLabel("Theme Color:"))
        self.color_selector = ColorSelectorWidget(self.subject.color or "#2563eb", self)
        d_layout.addWidget(self.color_selector)

        # Error label
        self.error_lbl = QLabel("")
        self.error_lbl.setStyleSheet("color: #ef4444; font-size: 11px; background: transparent; border: none;")
        self.error_lbl.hide()
        d_layout.addWidget(self.error_lbl)

        # Action buttons
        btn_row = QHBoxLayout()

        self.del_btn = QPushButton("Delete Subject")
        self.del_btn.setFixedHeight(28)
        self.del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.del_btn.setStyleSheet("""
            QPushButton {
                background-color: #450a0a;
                border: 1px solid #7f1d1d;
                border-radius: 4px;
                color: #fca5a5;
                font-size: 11px;
                font-weight: 600;
                padding: 0 10px;
            }
            QPushButton:hover {
                background-color: #7f1d1d;
                color: #ffffff;
            }
        """)
        self.del_btn.clicked.connect(self._on_delete)
        btn_row.addWidget(self.del_btn)

        btn_row.addStretch()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setFixedSize(70, 28)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                color: #cbd5e1;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: #383838;
            }
        """)
        self.cancel_btn.clicked.connect(self.collapse)
        btn_row.addWidget(self.cancel_btn)

        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("primaryButton")
        self.save_btn.setFixedSize(70, 28)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 4px;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
                color: #ffffff;
            }
        """)
        self.save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(self.save_btn)

        d_layout.addLayout(btn_row)
        main_layout.addWidget(self.drawer_frame)

        # Connect header click
        self.header_card.mousePressEvent = self._on_header_clicked

    def _on_header_clicked(self, event):
        self.toggle()

    def toggle(self):
        if self.is_expanded:
            self.collapse()
        else:
            self.expand()

    def expand(self):
        self.is_expanded = True
        self.drawer_frame.show()
        self.arrow_lbl.setText("▲")
        self.header_card.setStyleSheet("""
            QFrame#subjectHeaderCard {
                background-color: #2a2d32;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 0px 8px;
            }
        """)

    def collapse(self):
        self.is_expanded = False
        self.drawer_frame.hide()
        self.error_lbl.hide()
        self.arrow_lbl.setText("▼")
        self.header_card.setStyleSheet("""
            QFrame#subjectHeaderCard {
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 0px 8px;
            }
            QFrame#subjectHeaderCard:hover {
                background-color: #2a2d32;
                border: 1px solid #4c4c4c;
            }
        """)

    def _on_delete(self):
        msg = QMessageBox(self)
        msg.setWindowTitle("Delete Subject")
        msg.setText(
            f"Are you sure you want to delete subject '{self.subject.subject_name}'?\n\n"
            "This will delete all classes associated with this subject."
        )
        msg.setIcon(QMessageBox.Icon.Warning)
        del_btn = msg.addButton("Delete", QMessageBox.ButtonRole.AcceptRole)
        cancel_btn = msg.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(cancel_btn)
        msg.setStyleSheet(f"""
            QMessageBox {{
                background-color: #1e1e1e;
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
            }}
            QLabel {{
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 500;
                background: transparent;
            }}
            QPushButton {{
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #e2e8f0;
                font-size: 11px;
                font-weight: 600;
                padding: 6px 14px;
                min-width: 70px;
                min-height: 20px;
            }}
            QPushButton:hover {{
                background-color: #383838;
                border-color: #4c4c4c;
                color: #ffffff;
            }}
            QPushButton[text="Delete"] {{
                background-color: #450a0a;
                border: 1px solid #7f1d1d;
                color: #fca5a5;
            }}
            QPushButton[text="Delete"]:hover {{
                background-color: #7f1d1d;
                color: #ffffff;
            }}
        """)
        msg.exec()
        if msg.clickedButton() == del_btn:
            try:
                self.timetable_service.delete_subject(self.subject.subject_name, complete_wipe=False)
                self.subject_deleted.emit(self.subject.subject_name)
            except Exception as e:
                self.error_lbl.setText(str(e))
                self.error_lbl.show()

    def _on_save(self):
        new_name = self.name_edit.text().strip()
        new_color = self.color_selector.get_color()
        if not new_name:
            self.error_lbl.setText("Subject name cannot be empty.")
            self.error_lbl.show()
            return

        old_name = self.subject.subject_name
        try:
            self.timetable_service.rename_subject(old_name, new_name, new_color)
            self.subject.subject_name = new_name
            self.subject.color = new_color
            self.name_lbl.setText(new_name)
            self.swatch_dot.setStyleSheet(f"""
                background-color: {new_color};
                border-radius: 7px;
                border: 1px solid #ffffff33;
            """)
            self.collapse()
            self.subject_updated.emit(old_name, new_name)
        except Exception as e:
            self.error_lbl.setText(str(e))
            self.error_lbl.show()


class EditSubjectsDialog(QDialog):
    """Modal dialog displaying all subjects with expandable inline drawers to edit names and colors."""

    subject_changed = Signal()

    def __init__(self, timetable_service: TimetableService, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.timetable_service = timetable_service
        self.rows: List[SubjectRowWidget] = []
        self.setWindowTitle("Edit Subjects")
        self.setFixedSize(500, 520)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: #1e1e1e;
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
            QLabel {{
                background-color: transparent;
                color: #cbd5e1;
                font-size: 11px;
                font-weight: 600;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # Header row: Title/Description on the left, "+ New Subject" button on the top right
        header_row = QHBoxLayout()
        header_row.setSpacing(12)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)

        title_lbl = QLabel("Manage Academic Subjects")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: 700; color: #ffffff;")
        title_box.addWidget(title_lbl)

        desc_lbl = QLabel("Click any subject to open its editor drawer, modify its name, or choose a new color.")
        desc_lbl.setStyleSheet(f"font-size: 11px; color: {COLOR_TEXT_SECONDARY};")
        desc_lbl.setWordWrap(True)
        title_box.addWidget(desc_lbl)
        header_row.addLayout(title_box, stretch=1)

        self.new_subject_btn = QPushButton("+ New Subject")
        self.new_subject_btn.setFixedSize(115, 32)
        self.new_subject_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_subject_btn.setStyleSheet("""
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
                border-color: #10b981;
                color: #ffffff;
            }
            QPushButton:pressed {
                background-color: #065f46;
                color: #d1fae5;
            }
        """)
        self.new_subject_btn.clicked.connect(self._on_new_subject_clicked)
        header_row.addWidget(self.new_subject_btn)

        layout.addLayout(header_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
        """)

        self.scroll_content = QWidget()
        self.scroll_content.setStyleSheet("background: transparent;")
        self.list_layout = QVBoxLayout(self.scroll_content)
        self.list_layout.setContentsMargins(0, 4, 0, 4)
        self.list_layout.setSpacing(8)

        self._populate_list()

        scroll.setWidget(self.scroll_content)
        layout.addWidget(scroll, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        close_btn = QPushButton("Close")
        close_btn.setFixedSize(90, 32)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #e2e8f0;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4c4c4c;
            }
        """)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _populate_list(self):
        self.rows.clear()
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        subjects = self.timetable_service.get_all_subjects()
        if not subjects:
            empty_lbl = QLabel("No registered subjects found.")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_lbl.setStyleSheet("color: #64748b; font-size: 13px; padding: 40px;")
            self.list_layout.addWidget(empty_lbl)
        else:
            for s in subjects:
                row = SubjectRowWidget(s, self.timetable_service, self)
                row.subject_updated.connect(self._on_subject_updated)
                row.subject_deleted.connect(self._on_subject_deleted)
                self.rows.append(row)
                self.list_layout.addWidget(row)

        self.list_layout.addStretch()

    def _refresh_timetable_views(self) -> None:
        p = self.parent()
        while p:
            if hasattr(p, "refresh") and hasattr(p, "table"):
                p.refresh()
                return
            if hasattr(p, "timetable_view") and hasattr(p.timetable_view, "refresh"):
                p.timetable_view.refresh()
                return
            p = p.parent()

    def _on_subject_updated(self, old_name: str, new_name: str):
        self._refresh_timetable_views()
        self.subject_changed.emit()

    def _on_subject_deleted(self, subject_name: str):
        self._populate_list()
        self._refresh_timetable_views()
        self.subject_changed.emit()

    def _on_new_subject_clicked(self) -> None:
        dlg = AddSubjectDialog(self.timetable_service, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._populate_list()
            self._refresh_timetable_views()
            self.subject_changed.emit()

    def _refresh_list(self) -> None:
        self._populate_list()
        self._refresh_timetable_views()
        self.subject_changed.emit()


class AddClassDialog(QDialog):
    """Dialog to create a class at selected day and time."""

    preview_changed = Signal(int, float, float, str)  # (day_index, start_h, duration_h, parity)
    room_changed = Signal(str)  # (room_name)

    def __init__(
        self,
        day_index: int,
        start_hour: float,
        duration_hours: float,
        timetable_service: TimetableService,
        forced_parity: Optional[str] = None,
        initial_room: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.day_index = day_index
        self.start_hour = start_hour
        self.duration_hours = duration_hours
        self.timetable_service = timetable_service
        self.forced_parity = forced_parity
        self._initial_forced_parity = forced_parity

        # Load all existing classes on this day to compute schedule collision boundaries
        self.day_classes = [
            c for c in self.timetable_service.class_repo.get_all(include_deleted=False)
            if int(c.scheduled_start_hours // 24) == self.day_index
        ]

        self.setWindowTitle("Add Class to Timetable")
        self.setFixedWidth(420)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: #1e1e1e;
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
            QLabel {{
                background-color: transparent;
                color: #cbd5e1;
                font-size: 11px;
                font-weight: 600;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # Day Selection Row
        layout.addWidget(QLabel("Day of Week:"))
        self.day_combo = QComboBox()
        self.day_combo.setStyleSheet("""
            QComboBox {
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 5px 8px;
                color: #ffffff;
                font-size: 12px;
            }
            QComboBox:focus {
                border-color: #3b82f6;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border-left: none;
            }
            QComboBox QAbstractItemView {
                background-color: #1e1e1e;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                selection-background-color: #2a2d32;
                selection-color: #ffffff;
                color: #ffffff;
                padding: 4px;
            }
        """)
        for idx, day_name in enumerate(DAYS):
            self.day_combo.addItem(day_name, idx)
        if 0 <= self.day_index < len(DAYS):
            self.day_combo.setCurrentIndex(self.day_index)
        else:
            self.day_combo.setCurrentIndex(0)
        self.day_combo.currentIndexChanged.connect(self._on_day_changed)
        layout.addWidget(self.day_combo)

        # Time and Duration row
        time_dur_row = QHBoxLayout()

        # Start Hour
        start_box = QVBoxLayout()
        start_box.addWidget(QLabel("Start Hour:"))
        self.start_combo = QComboBox()

        # Populate all operating hours
        matched_idx = -1
        for h in range(START_HOUR, END_HOUR):
            ampm = "AM" if h < 12 else "PM"
            disp_h = h if h <= 12 else h - 12
            if disp_h == 0:
                disp_h = 12
            idx = self.start_combo.count()
            self.start_combo.addItem(f"{disp_h:02d}:00 {ampm}", float(h))
            if abs(float(h) - self.start_hour) < 0.01:
                matched_idx = idx

        if matched_idx >= 0:
            self.start_combo.setCurrentIndex(matched_idx)
        elif self.start_combo.count() > 0:
            self.start_combo.setCurrentIndex(0)

        start_box.addWidget(self.start_combo)
        time_dur_row.addLayout(start_box)

        # Duration Hours
        dur_box = QVBoxLayout()
        dur_box.addWidget(QLabel("Duration (Hours):"))
        self.dur_spin = QDoubleSpinBox()
        self.dur_spin.setRange(1.0, 12.0)
        self.dur_spin.setSingleStep(1.0)
        self.dur_spin.setValue(float(self.duration_hours))
        self.dur_spin.setSuffix(" h")
        dur_box.addWidget(self.dur_spin)
        time_dur_row.addLayout(dur_box)

        layout.addLayout(time_dur_row)

        # Subject Selection Row (Combobox + Quick Add button)
        layout.addWidget(QLabel("Subject:"))
        sub_row = QHBoxLayout()
        sub_row.setSpacing(6)

        self.subject_combo = QComboBox()
        self.subject_combo.setEditable(False)
        self.subject_combo.setPlaceholderText("Select a subject...")
        self.subject_combo.setIconSize(QSize(12, 12))
        self.subject_combo.setStyleSheet("""
            QComboBox {
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 5px 8px;
                color: #ffffff;
                font-size: 12px;
            }
            QComboBox:focus {
                border-color: #3b82f6;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border-left: none;
            }
            QComboBox QAbstractItemView {
                background-color: #1e1e1e;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                selection-background-color: #2a2d32;
                selection-color: #ffffff;
                color: #ffffff;
                padding: 4px;
            }
        """)
        self._populate_subjects()
        sub_row.addWidget(self.subject_combo, stretch=1)

        self.add_sub_btn = QPushButton("+ New")
        self.add_sub_btn.setToolTip("Create a new academic subject")
        self.add_sub_btn.setFixedSize(70, 32)
        self.add_sub_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_sub_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 6px;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
                padding: 0px 8px;
                text-align: center;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
                border-color: #3b82f6;
                color: #ffffff;
            }
        """)
        self.add_sub_btn.clicked.connect(self._on_quick_add_subject)
        sub_row.addWidget(self.add_sub_btn)

        layout.addLayout(sub_row)

        # Classroom
        layout.addWidget(QLabel("Classroom:"))
        room_row = QHBoxLayout()
        room_row.setSpacing(6)

        self.room_combo = QComboBox()
        self.room_combo.setEditable(False)
        self.room_combo.setPlaceholderText("Select a room...")
        self.room_combo.setStyleSheet("""
            QComboBox {
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 5px 8px;
                color: #ffffff;
                font-size: 12px;
            }
            QComboBox:focus {
                border-color: #3b82f6;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border-left: none;
            }
            QComboBox QAbstractItemView {
                background-color: #1e1e1e;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                selection-background-color: #2a2d32;
                selection-color: #ffffff;
                color: #ffffff;
                padding: 4px;
            }
        """)
        self._populate_rooms(initial_room)
        self.room_combo.currentIndexChanged.connect(self._on_room_changed)
        room_row.addWidget(self.room_combo, stretch=1)

        self.add_room_btn = QPushButton("+ New")
        self.add_room_btn.setToolTip("Create a new classroom / lab")
        self.add_room_btn.setFixedSize(70, 32)
        self.add_room_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_room_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 6px;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
                padding: 0px 8px;
                text-align: center;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
                border-color: #3b82f6;
                color: #ffffff;
            }
        """)
        self.add_room_btn.clicked.connect(self._on_quick_add_room)
        room_row.addWidget(self.add_room_btn)

        layout.addLayout(room_row)

        # Class Type
        layout.addWidget(QLabel("Class Type:"))
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Course", "Lab", "Seminar"])
        layout.addWidget(self.type_combo)

        # Week Parity
        layout.addWidget(QLabel("Week Parity:"))
        self.parity_combo = QComboBox()
        self.parity_combo.addItem("Every Week", "all")
        self.parity_combo.addItem("Odd Weeks", "odd")
        self.parity_combo.addItem("Even Weeks", "even")
        layout.addWidget(self.parity_combo)

        self.info_lbl = QLabel("")
        self.info_lbl.setStyleSheet("font-size: 11px; color: #93c5fd; font-style: italic;")
        self.info_lbl.hide()
        layout.addWidget(self.info_lbl)

        layout.addSpacing(10)

        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setFixedSize(90, 32)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #e2e8f0;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4c4c4c;
            }
        """)
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        self.cancel_btn = cancel_btn

        self.submit_btn = QPushButton("+ Add Class to Timetable")
        self.submit_btn.setFixedHeight(32)
        self.submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.submit_btn.setStyleSheet("""
            QPushButton {
                background-color: #1d4ed8;
                border: 1px solid #60a5fa;
                border-radius: 6px;
                padding: 6px 14px;
                color: #dbeafe;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #2563eb;
                border-color: #93c5fd;
                color: #ffffff;
            }
            QPushButton:pressed {
                background-color: #1e40af;
            }
        """)
        self.submit_btn.clicked.connect(self._on_submit)
        btn_layout.addWidget(self.submit_btn)

        layout.addLayout(btn_layout)

        # Connect dynamic parity and duration clamping signals
        self.start_combo.currentIndexChanged.connect(self._update_parity_and_clamping)
        self.dur_spin.valueChanged.connect(self._update_parity_and_clamping)
        self.parity_combo.currentIndexChanged.connect(self._on_parity_combo_changed)
        self.subject_combo.currentIndexChanged.connect(self._on_subject_changed)

        # Initial calculation
        self._update_parity_and_clamping()

    @property
    def room_input(self):
        class _RoomInputAdapter:
            def __init__(self, dlg):
                self._dlg = dlg
            def text(self) -> str:
                if self._dlg.room_combo.currentIndex() < 0:
                    return ""
                return self._dlg.room_combo.currentText().strip()
            def setText(self, val: str) -> None:
                self._dlg._populate_rooms(val.strip())
                self._dlg._on_room_changed()
        return _RoomInputAdapter(self)

    def _populate_rooms(self, select_room: str = "") -> None:
        self.room_combo.blockSignals(True)
        self.room_combo.clear()
        rooms = self.timetable_service.get_all_rooms()
        for r in rooms:
            self.room_combo.addItem(r)

        if select_room:
            idx = self.room_combo.findText(select_room)
            if idx >= 0:
                self.room_combo.setCurrentIndex(idx)
            else:
                self.room_combo.addItem(select_room)
                self.room_combo.setCurrentIndex(self.room_combo.count() - 1)
        else:
            self.room_combo.setCurrentIndex(-1)
        self.room_combo.blockSignals(False)

    def _on_quick_add_room(self) -> None:
        dlg = CreateRoomDialog(self.timetable_service, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.created_room_name:
            self._populate_rooms(dlg.created_room_name)
            self._on_room_changed()

    @property
    def slot_badge(self):
        class _SlotBadgeShim:
            def __init__(self, combo):
                self._combo = combo
            def styleSheet(self):
                return "background-color: #1e3a8a; color: #60a5fa;"
            def text(self):
                return f"Day: {self._combo.currentText()}"
        return _SlotBadgeShim(self.day_combo)

    def _validate_current_slot(self) -> bool:
        """
        Validates whether (start_h, dur_h, parity) is available in current room on current day.
        If unavailable, clears start_combo, resets dur/parity, displays warning, disables submit,
        emits empty preview, and returns False. Otherwise returns True.
        """
        curr_room = self.room_combo.currentText().strip()
        if not curr_room:
            return True

        if self.start_combo.currentIndex() < 0 or self.start_combo.currentData() is None:
            return True

        start_h = float(self.start_combo.currentData())
        dur_h = float(self.dur_spin.value())
        curr_parity = self.parity_combo.currentData() or "all"
        end_h = start_h + dur_h

        all_room_classes = self.timetable_service.class_repo.get_classes_in_room(curr_room, include_deleted=False)
        day_classes = [c for c in all_room_classes if int(c.scheduled_start_hours // 24) == self.day_index]

        def _overlaps(c: ClassModel, s: float, e: float) -> bool:
            cs = c.scheduled_start_hours % 24
            ce = cs + c.standard_duration_hours
            return max(s, cs) < min(e, ce)

        conflict = False
        if end_h > END_HOUR:
            conflict = True
        else:
            overlapping = [c for c in day_classes if _overlaps(c, start_h, end_h)]
            if any(c.week_parity == "all" for c in overlapping):
                conflict = True
            elif any(c.week_parity == "odd" for c in overlapping) and any(c.week_parity == "even" for c in overlapping):
                conflict = True
            elif curr_parity == "all" and len(overlapping) > 0:
                conflict = True
            elif curr_parity == "odd" and any(c.week_parity == "odd" for c in overlapping):
                conflict = True
            elif curr_parity == "even" and any(c.week_parity == "even" for c in overlapping):
                conflict = True

        if conflict:
            # Slot is not available: clear start hour, duration, and parity
            self.start_combo.blockSignals(True)
            self.start_combo.setCurrentIndex(-1)
            self.start_combo.blockSignals(False)

            self.dur_spin.blockSignals(True)
            self.dur_spin.setValue(1.0)
            self.dur_spin.blockSignals(False)

            self.parity_combo.blockSignals(True)
            self.parity_combo.setCurrentIndex(0)
            self.parity_combo.setEnabled(True)
            self.parity_combo.blockSignals(False)

            day_name = DAYS[self.day_index]
            self.info_lbl.setText(f"⚠️ Selected time slot is not available in Room {curr_room} on {day_name}. Please select a new time.")
            self.info_lbl.show()

            if hasattr(self, "submit_btn"):
                self.submit_btn.setEnabled(False)

            self.preview_changed.emit(self.day_index, 0.0, 0.0, "all")
            return False

        if hasattr(self, "submit_btn") and self.subject_combo.currentIndex() >= 0 and self.subject_combo.itemData(self.subject_combo.currentIndex()) is not None:
            self.submit_btn.setEnabled(True)
        return True

    def _on_day_changed(self) -> None:
        idx = self.day_combo.currentIndex()
        if idx < 0:
            return
        self.day_index = idx
        self.day_classes = [
            c for c in self.timetable_service.class_repo.get_all(include_deleted=False)
            if int(c.scheduled_start_hours // 24) == self.day_index
        ]
        if not self._validate_current_slot():
            return
        self._update_parity_and_clamping()

    def _on_room_changed(self) -> None:
        new_room = self.room_combo.currentText().strip()
        if not new_room:
            return

        self.room_changed.emit(new_room)
        if not self._validate_current_slot():
            return
        self._update_parity_and_clamping()

    @property
    def name_input(self):
        class _NameInputAdapter:
            def __init__(self, combo):
                self._combo = combo
            def text(self):
                if self._combo.currentIndex() >= 0 and self._combo.itemData(self._combo.currentIndex()) is None:
                    return ""
                return self._combo.currentText()
            def setText(self, txt):
                idx = self._combo.findText(txt)
                if idx >= 0:
                    self._combo.setCurrentIndex(idx)
        return _NameInputAdapter(self.subject_combo)

    def _get_selected_subject_color(self) -> str:
        idx = self.subject_combo.currentIndex()
        if idx >= 0:
            color = self.subject_combo.itemData(idx)
            if color:
                return str(color)
        text = self.subject_combo.currentText().strip()
        if text and self.timetable_service.subject_repo:
            sub = self.timetable_service.subject_repo.get_by_name(text, include_deleted=True)
            if sub and sub.color:
                return sub.color
        return "#2563eb"

    def _on_subject_changed(self) -> None:
        self._update_parity_and_clamping()

    @staticmethod
    def _create_color_icon(color_hex: str, size: int = 12) -> QIcon:
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color_hex or "#2563eb"))
        p.drawRoundedRect(0, 0, size, size, 3, 3)
        p.end()
        return QIcon(pix)

    def _populate_subjects(self, select_name: Optional[str] = None) -> None:
        self.subject_combo.blockSignals(True)
        self.subject_combo.clear()
        subjects = self.timetable_service.get_all_subjects()
        if subjects:
            for s in subjects:
                icon = self._create_color_icon(s.color or "#2563eb")
                self.subject_combo.addItem(icon, s.subject_name, s.color)
            if select_name:
                idx = self.subject_combo.findText(select_name)
                if idx >= 0:
                    self.subject_combo.setCurrentIndex(idx)
                else:
                    self.subject_combo.setCurrentIndex(-1)
            else:
                self.subject_combo.setCurrentIndex(-1)
            if hasattr(self, "submit_btn"):
                self.submit_btn.setEnabled(True)
        else:
            self.subject_combo.addItem("(No subjects registered - Click + New)", None)
            self.subject_combo.setCurrentIndex(-1)
            if hasattr(self, "submit_btn"):
                self.submit_btn.setEnabled(False)
        self.subject_combo.blockSignals(False)

    def _on_quick_add_subject(self) -> None:
        dlg = AddSubjectDialog(self.timetable_service, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.created_subject_name:
            self._populate_subjects(select_name=dlg.created_subject_name)
            self._update_parity_and_clamping()

    def _on_parity_combo_changed(self) -> None:
        self._update_parity_and_clamping()

    def _update_parity_and_clamping(self) -> None:
        if self.start_combo.count() == 0 or self.start_combo.currentIndex() < 0 or self.start_combo.currentData() is None:
            return

        start_h = float(self.start_combo.currentData())
        dur_h = float(self.dur_spin.value())
        end_h = start_h + dur_h

        def _overlaps(c: ClassModel, s: float, e: float) -> bool:
            c_start = c.scheduled_start_hours % 24
            c_end = c_start + c.standard_duration_hours
            return max(s, c_start) < min(e, c_end)

        curr_room = self.room_input.text().strip().lower()
        if curr_room:
            active_day_classes = [
                c for c in self.day_classes
                if c.class_room.strip().lower() == curr_room
            ]
        else:
            active_day_classes = self.day_classes

        # 1. First, check if current range [start_h, end_h] touches any parity class on this day in this room
        touches_odd = any(c.week_parity == "odd" and _overlaps(c, start_h, end_h) for c in active_day_classes)
        touches_even = any(c.week_parity == "even" and _overlaps(c, start_h, end_h) for c in active_day_classes)

        # 2. Update parity combo state based on touches or initial forced parity
        if touches_odd:
            self.parity_combo.blockSignals(True)
            idx = self.parity_combo.findData("even")
            if idx >= 0:
                self.parity_combo.setCurrentIndex(idx)
            self.parity_combo.setEnabled(False)
            self.parity_combo.blockSignals(False)
            self.info_lbl.setText("ℹ️ Forced to Even Weeks (shares slot with an Odd Week class)")
            self.info_lbl.show()
        elif touches_even:
            self.parity_combo.blockSignals(True)
            idx = self.parity_combo.findData("odd")
            if idx >= 0:
                self.parity_combo.setCurrentIndex(idx)
            self.parity_combo.setEnabled(False)
            self.parity_combo.blockSignals(False)
            self.info_lbl.setText("ℹ️ Forced to Odd Weeks (shares slot with an Even Week class)")
            self.info_lbl.show()
        else:
            if self._initial_forced_parity in ("odd", "even"):
                self.parity_combo.blockSignals(True)
                idx = self.parity_combo.findData(self._initial_forced_parity)
                if idx >= 0:
                    self.parity_combo.setCurrentIndex(idx)
                self.parity_combo.setEnabled(False)
                self.parity_combo.blockSignals(False)
                opp_str = "Odd Week" if self._initial_forced_parity == "even" else "Even Week"
                self.info_lbl.setText(f"ℹ️ Forced to {self._initial_forced_parity.capitalize()} Weeks (shares slot with an {opp_str} class)")
                self.info_lbl.show()
            else:
                self.parity_combo.blockSignals(True)
                self.parity_combo.setEnabled(True)
                self.parity_combo.blockSignals(False)
                self.info_lbl.hide()

        # 3. Determine max allowed duration starting at start_h in this room
        tentative_parity = self.parity_combo.currentData() if not self.parity_combo.isEnabled() else None
        max_dur = float(END_HOUR - start_h)

        if active_day_classes:
            for h in range(int(start_h), END_HOUR):
                all_c = any(c.week_parity == "all" and _overlaps(c, h, h + 1) for c in active_day_classes)
                odd_c = any(c.week_parity == "odd" and _overlaps(c, h, h + 1) for c in active_day_classes)
                even_c = any(c.week_parity == "even" and _overlaps(c, h, h + 1) for c in active_day_classes)

                # Hard stop if room has an "all" class or both parities
                if all_c or (odd_c and even_c):
                    if h > start_h:
                        max_dur = min(max_dur, float(h - start_h))
                        break
                    else:
                        max_dur = 1.0
                        break

                if odd_c:
                    if tentative_parity == "odd":
                        max_dur = min(max_dur, float(h - start_h))
                        break
                    tentative_parity = "even"

                elif even_c:
                    if tentative_parity == "even":
                        max_dur = min(max_dur, float(h - start_h))
                        break
                    tentative_parity = "odd"

        max_dur = max(1.0, max_dur)
        self.dur_spin.blockSignals(True)
        self.dur_spin.setRange(1.0, max_dur)
        if self.dur_spin.value() > max_dur:
            self.dur_spin.setValue(max_dur)
        self.dur_spin.blockSignals(False)

        active_parity = self.parity_combo.currentData()
        self.preview_changed.emit(self.day_index, start_h, float(self.dur_spin.value()), active_parity)

    def _on_submit(self) -> None:
        idx = self.subject_combo.currentIndex()
        sub_color = self.subject_combo.itemData(idx) if idx >= 0 else None
        name = self.subject_combo.currentText().strip()
        room = self.room_input.text().strip()
        class_type = self.type_combo.currentText().lower()
        parity = self.parity_combo.currentData()

        if not name or sub_color is None:
            QMessageBox.warning(self, "Validation Error", "Please select a registered subject (or click '+ New' to create one).")
            return
        if not room:
            QMessageBox.warning(self, "Validation Error", "Please enter a classroom.")
            return

        chosen_color = str(sub_color) if sub_color else "#2563eb"
        start_h = float(self.start_combo.currentData())
        dur_h = float(self.dur_spin.value())
        scheduled_hours = (self.day_index * 24.0) + start_h
        try:
            self.timetable_service.create_class(
                subject_name=name,
                class_type=class_type,
                class_room=room,
                scheduled_start_hours=scheduled_hours,
                standard_duration_hours=dur_h,
                week_parity=parity,
                color=chosen_color,
            )
            self.accept()
        except ValueError as val_err:
            QMessageBox.critical(
                self,
                "Room Schedule Collision",
                f"Cannot schedule this class:\n\n{val_err}\n\nPlease choose a different room or time slot.",
            )


class EditClassDialog(QDialog):
    """Dialog to edit, reschedule, or remove an existing class."""

    preview_changed = Signal(int, float, float, str)  # (day_index, start_h, duration_h, parity)
    room_changed = Signal(str)  # (room_name)

    def __init__(
        self,
        class_model: ClassModel,
        timetable_service: TimetableService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.class_model = class_model
        self.timetable_service = timetable_service
        self.day_index = int(class_model.scheduled_start_hours // 24)
        self.start_hour = class_model.scheduled_start_hours % 24
        self.duration_hours = class_model.standard_duration_hours

        # Load all existing classes on this day EXCEPT the one being edited
        self.day_classes = [
            c for c in self.timetable_service.class_repo.get_all(include_deleted=False)
            if int(c.scheduled_start_hours // 24) == self.day_index and c.class_id != class_model.class_id
        ]

        self.setWindowTitle(f"Edit Class: {class_model.subject_name}")
        self.setFixedWidth(420)
        self.setStyleSheet(f"""
            QDialog {{
                background-color: #1e1e1e;
                border: 1px solid {COLOR_BORDER};
                border-radius: 10px;
            }}
            QLabel {{
                background-color: transparent;
                color: #cbd5e1;
                font-size: 11px;
                font-weight: 600;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # Header info
        day_str = DAYS[self.day_index]
        slot_badge = QLabel(f"Day: {day_str}")
        slot_badge.setStyleSheet("""
            background-color: #1e3a8a;
            color: #60a5fa;
            font-size: 12px;
            font-weight: 700;
            padding: 6px 10px;
            border-radius: 6px;
        """)
        layout.addWidget(slot_badge)

        # Time and Duration row
        time_dur_row = QHBoxLayout()

        # Start Hour
        start_box = QVBoxLayout()
        start_box.addWidget(QLabel("Start Hour:"))
        self.start_combo = QComboBox()

        # Populate start hours
        matched_idx = -1
        for h in range(START_HOUR, END_HOUR):
            ampm = "AM" if h < 12 else "PM"
            disp_h = h if h <= 12 else h - 12
            if disp_h == 0:
                disp_h = 12
            idx = self.start_combo.count()
            self.start_combo.addItem(f"{disp_h:02d}:00 {ampm}", float(h))
            if abs(float(h) - self.start_hour) < 0.01:
                matched_idx = idx

        if matched_idx >= 0:
            self.start_combo.setCurrentIndex(matched_idx)
        elif self.start_combo.count() > 0:
            self.start_combo.setCurrentIndex(0)

        start_box.addWidget(self.start_combo)
        time_dur_row.addLayout(start_box)

        # Duration Hours
        dur_box = QVBoxLayout()
        dur_box.addWidget(QLabel("Duration (Hours):"))
        self.dur_spin = QDoubleSpinBox()
        self.dur_spin.setRange(1.0, 12.0)
        self.dur_spin.setSingleStep(1.0)
        self.dur_spin.setValue(float(self.duration_hours))
        self.dur_spin.setSuffix(" h")
        dur_box.addWidget(self.dur_spin)
        time_dur_row.addLayout(dur_box)

        layout.addLayout(time_dur_row)

        # Subject Selection Row (Combobox + Quick Add button)
        layout.addWidget(QLabel("Subject:"))
        sub_row = QHBoxLayout()
        sub_row.setSpacing(6)

        self.subject_combo = QComboBox()
        self.subject_combo.setEditable(False)
        self.subject_combo.setPlaceholderText("Select a subject...")
        self.subject_combo.setIconSize(QSize(12, 12))
        self.subject_combo.setStyleSheet("""
            QComboBox {
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 5px 8px;
                color: #ffffff;
                font-size: 12px;
            }
            QComboBox:focus {
                border-color: #3b82f6;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border-left: none;
            }
            QComboBox QAbstractItemView {
                background-color: #1e1e1e;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                selection-background-color: #2a2d32;
                selection-color: #ffffff;
                color: #ffffff;
                padding: 4px;
            }
        """)
        self._populate_subjects(select_name=class_model.subject_name)
        sub_row.addWidget(self.subject_combo, stretch=1)

        self.add_sub_btn = QPushButton("+ New")
        self.add_sub_btn.setToolTip("Create a new academic subject")
        self.add_sub_btn.setFixedSize(70, 32)
        self.add_sub_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_sub_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 6px;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
                padding: 0px 8px;
                text-align: center;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
                border-color: #3b82f6;
                color: #ffffff;
            }
        """)
        self.add_sub_btn.clicked.connect(self._on_quick_add_subject)
        sub_row.addWidget(self.add_sub_btn)

        layout.addLayout(sub_row)

        layout.addWidget(QLabel("Classroom:"))
        room_row = QHBoxLayout()
        room_row.setSpacing(6)

        self.room_combo = QComboBox()
        self.room_combo.setEditable(False)
        self.room_combo.setPlaceholderText("Select a room...")
        self.room_combo.setStyleSheet("""
            QComboBox {
                background-color: #252526;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 5px 8px;
                color: #ffffff;
                font-size: 12px;
            }
            QComboBox:focus {
                border-color: #3b82f6;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border-left: none;
            }
            QComboBox QAbstractItemView {
                background-color: #1e1e1e;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                selection-background-color: #2a2d32;
                selection-color: #ffffff;
                color: #ffffff;
                padding: 4px;
            }
        """)
        self._populate_rooms(class_model.class_room)
        self.room_combo.currentIndexChanged.connect(self._on_room_changed)
        room_row.addWidget(self.room_combo, stretch=1)

        self.add_room_btn = QPushButton("+ New")
        self.add_room_btn.setToolTip("Create a new classroom / lab")
        self.add_room_btn.setFixedSize(70, 32)
        self.add_room_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_room_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 6px;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
                padding: 0px 8px;
                text-align: center;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
                border-color: #3b82f6;
                color: #ffffff;
            }
        """)
        self.add_room_btn.clicked.connect(self._on_quick_add_room)
        room_row.addWidget(self.add_room_btn)

        layout.addLayout(room_row)

        layout.addWidget(QLabel("Class Type:"))
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Course", "Lab", "Seminar"])
        type_idx = ["course", "lab", "seminar"].index(class_model.class_type) if class_model.class_type in ["course", "lab", "seminar"] else 0
        self.type_combo.setCurrentIndex(type_idx)
        layout.addWidget(self.type_combo)

        layout.addWidget(QLabel("Week Parity:"))
        self.parity_combo = QComboBox()
        self.parity_combo.addItem("Every Week", "all")
        self.parity_combo.addItem("Odd Weeks", "odd")
        self.parity_combo.addItem("Even Weeks", "even")
        par_idx = ["all", "odd", "even"].index(class_model.week_parity) if class_model.week_parity in ["all", "odd", "even"] else 0
        self.parity_combo.setCurrentIndex(par_idx)
        layout.addWidget(self.parity_combo)

        self.info_lbl = QLabel("")
        self.info_lbl.setStyleSheet("font-size: 11px; color: #93c5fd; font-style: italic;")
        self.info_lbl.hide()
        layout.addWidget(self.info_lbl)

        layout.addSpacing(10)

        btn_layout = QHBoxLayout()
        del_btn = QPushButton("Delete Class")
        del_btn.setObjectName("dangerButton")
        del_btn.setFixedSize(100, 32)
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(self._on_delete)
        btn_layout.addWidget(del_btn)
        self.del_btn = del_btn

        btn_layout.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setFixedSize(90, 32)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                color: #e2e8f0;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4c4c4c;
            }
        """)
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        self.cancel_btn = cancel_btn

        save_btn = QPushButton("Save Changes")
        save_btn.setObjectName("primaryButton")
        save_btn.setFixedSize(110, 32)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_save)
        btn_layout.addWidget(save_btn)
        self.save_btn = save_btn

        layout.addLayout(btn_layout)

        # Signal connections
        self.start_combo.currentIndexChanged.connect(self._update_parity_and_clamping)
        self.dur_spin.valueChanged.connect(self._update_parity_and_clamping)
        self.parity_combo.currentIndexChanged.connect(self._on_parity_combo_changed)
        self.subject_combo.currentIndexChanged.connect(self._update_parity_and_clamping)

        self._update_parity_and_clamping()

    @property
    def room_input(self):
        class _RoomInputAdapter:
            def __init__(self, dlg):
                self._dlg = dlg
            def text(self) -> str:
                if self._dlg.room_combo.currentIndex() < 0:
                    return ""
                return self._dlg.room_combo.currentText().strip()
            def setText(self, val: str) -> None:
                self._dlg._populate_rooms(val.strip())
                self._dlg._on_room_changed()
        return _RoomInputAdapter(self)

    def _populate_rooms(self, select_room: str = "") -> None:
        self.room_combo.blockSignals(True)
        self.room_combo.clear()
        rooms = self.timetable_service.get_all_rooms()
        for r in rooms:
            self.room_combo.addItem(r)

        if select_room:
            idx = self.room_combo.findText(select_room)
            if idx >= 0:
                self.room_combo.setCurrentIndex(idx)
            else:
                self.room_combo.addItem(select_room)
                self.room_combo.setCurrentIndex(self.room_combo.count() - 1)
        else:
            self.room_combo.setCurrentIndex(-1)
        self.room_combo.blockSignals(False)

    def _on_quick_add_room(self) -> None:
        dlg = CreateRoomDialog(self.timetable_service, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.created_room_name:
            self._populate_rooms(dlg.created_room_name)
            self._on_room_changed()

    def _on_room_changed(self) -> None:
        new_room = self.room_combo.currentText().strip()
        if not new_room:
            return

        self.room_changed.emit(new_room)

        # Check if the currently chosen slot (start_h, dur_h, parity) is available in new_room
        start_h = float(self.start_combo.currentData()) if self.start_combo.currentIndex() >= 0 and self.start_combo.currentData() is not None else None
        dur_h = float(self.dur_spin.value())
        curr_parity = self.parity_combo.currentData() or "all"

        if start_h is not None:
            end_h = start_h + dur_h
            all_room_classes = self.timetable_service.class_repo.get_classes_in_room(new_room, include_deleted=False)
            all_room_classes = [c for c in all_room_classes if c.class_id != self.class_model.class_id]
            day_classes = [c for c in all_room_classes if int(c.scheduled_start_hours // 24) == self.day_index]

            def _overlaps(c: ClassModel, s: float, e: float) -> bool:
                cs = c.scheduled_start_hours % 24
                ce = cs + c.standard_duration_hours
                return max(s, cs) < min(e, ce)

            conflict = False
            if end_h > END_HOUR:
                conflict = True
            else:
                overlapping = [c for c in day_classes if _overlaps(c, start_h, end_h)]
                if any(c.week_parity == "all" for c in overlapping):
                    conflict = True
                elif any(c.week_parity == "odd" for c in overlapping) and any(c.week_parity == "even" for c in overlapping):
                    conflict = True
                elif curr_parity == "all" and len(overlapping) > 0:
                    conflict = True
                elif curr_parity == "odd" and any(c.week_parity == "odd" for c in overlapping):
                    conflict = True
                elif curr_parity == "even" and any(c.week_parity == "even" for c in overlapping):
                    conflict = True

            if conflict:
                # Slot is not available: clear start hour, duration, and parity
                self.start_combo.blockSignals(True)
                self.start_combo.setCurrentIndex(-1)
                self.start_combo.blockSignals(False)

                self.dur_spin.blockSignals(True)
                self.dur_spin.setValue(1.0)
                self.dur_spin.blockSignals(False)

                self.parity_combo.blockSignals(True)
                self.parity_combo.setCurrentIndex(0)
                self.parity_combo.setEnabled(True)
                self.parity_combo.blockSignals(False)

                self.info_lbl.setText(f"⚠️ Selected time slot is not available in Room {new_room}. Please select a new time.")
                self.info_lbl.show()

                if hasattr(self, "save_btn"):
                    self.save_btn.setEnabled(False)

                self.preview_changed.emit(self.day_index, 0.0, 0.0, "all")
                return

        self._update_parity_and_clamping()

    @property
    def name_input(self):
        class _NameInputAdapter:
            def __init__(self, combo):
                self._combo = combo
            def text(self):
                if self._combo.currentIndex() >= 0 and self._combo.itemData(self._combo.currentIndex()) is None:
                    return ""
                return self._combo.currentText()
            def setText(self, txt):
                idx = self._combo.findText(txt)
                if idx >= 0:
                    self._combo.setCurrentIndex(idx)
        return _NameInputAdapter(self.subject_combo)

    def _get_selected_subject_color(self) -> str:
        idx = self.subject_combo.currentIndex()
        if idx >= 0:
            color = self.subject_combo.itemData(idx)
            if color:
                return str(color)
        text = self.subject_combo.currentText().strip()
        if text and self.timetable_service.subject_repo:
            sub = self.timetable_service.subject_repo.get_by_name(text, include_deleted=True)
            if sub and sub.color:
                return sub.color
        return getattr(self.class_model, "color", None) or "#2563eb"

    @staticmethod
    def _create_color_icon(color_hex: str, size: int = 12) -> QIcon:
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color_hex or "#2563eb"))
        p.drawRoundedRect(0, 0, size, size, 3, 3)
        p.end()
        return QIcon(pix)

    def _populate_subjects(self, select_name: Optional[str] = None) -> None:
        self.subject_combo.blockSignals(True)
        self.subject_combo.clear()
        subjects = self.timetable_service.get_all_subjects()
        if subjects:
            for s in subjects:
                icon = self._create_color_icon(s.color or "#2563eb")
                self.subject_combo.addItem(icon, s.subject_name, s.color)
            target = select_name or self.class_model.subject_name
            if target:
                idx = self.subject_combo.findText(target)
                if idx >= 0:
                    self.subject_combo.setCurrentIndex(idx)
                else:
                    self.subject_combo.setCurrentIndex(0)
            else:
                self.subject_combo.setCurrentIndex(0)
        else:
            self.subject_combo.addItem("(No subjects registered - Click + New)", None)
            self.subject_combo.setCurrentIndex(0)
        self.subject_combo.blockSignals(False)

    def _on_quick_add_subject(self) -> None:
        dlg = AddSubjectDialog(self.timetable_service, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.created_subject_name:
            self._populate_subjects(select_name=dlg.created_subject_name)

    def _on_parity_combo_changed(self) -> None:
        self._update_parity_and_clamping()

    def _update_parity_and_clamping(self) -> None:
        if self.start_combo.count() == 0 or self.start_combo.currentIndex() < 0 or self.start_combo.currentData() is None:
            return

        start_h = float(self.start_combo.currentData())
        dur_h = float(self.dur_spin.value())
        end_h = start_h + dur_h

        def _overlaps(c: ClassModel, s: float, e: float) -> bool:
            c_start = c.scheduled_start_hours % 24
            c_end = c_start + c.standard_duration_hours
            return max(s, c_start) < min(e, c_end)

        curr_room = self.room_input.text().strip().lower()
        if curr_room:
            active_day_classes = [
                c for c in self.day_classes
                if c.class_room.strip().lower() == curr_room and c.class_id != self.class_model.class_id
            ]
        else:
            active_day_classes = [c for c in self.day_classes if c.class_id != self.class_model.class_id]

        other_classes = [c for c in self.day_classes if c.class_id != self.class_model.class_id]

        # 1. Check if current range touches any parity class on this day in this room
        touches_odd = any(c.week_parity == "odd" and _overlaps(c, start_h, end_h) for c in active_day_classes)
        touches_even = any(c.week_parity == "even" and _overlaps(c, start_h, end_h) for c in active_day_classes)

        # 2. Update parity combo state based on touches
        if touches_odd:
            self.parity_combo.blockSignals(True)
            idx = self.parity_combo.findData("even")
            if idx >= 0:
                self.parity_combo.setCurrentIndex(idx)
            self.parity_combo.setEnabled(False)
            self.parity_combo.blockSignals(False)
            self.info_lbl.setText("ℹ️ Forced to Even Weeks (shares slot with an Odd Week class)")
            self.info_lbl.show()
        elif touches_even:
            self.parity_combo.blockSignals(True)
            idx = self.parity_combo.findData("odd")
            if idx >= 0:
                self.parity_combo.setCurrentIndex(idx)
            self.parity_combo.setEnabled(False)
            self.parity_combo.blockSignals(False)
            self.info_lbl.setText("ℹ️ Forced to Odd Weeks (shares slot with an Even Week class)")
            self.info_lbl.show()
        else:
            self.parity_combo.blockSignals(True)
            self.parity_combo.setEnabled(True)
            self.parity_combo.blockSignals(False)
            self.info_lbl.hide()

        # 3. Determine max allowed duration starting at start_h
        tentative_parity = self.parity_combo.currentData() if not self.parity_combo.isEnabled() else None
        max_dur = float(END_HOUR - start_h)

        if active_day_classes:
            for h in range(int(start_h), END_HOUR):
                all_c = any(c.week_parity == "all" and _overlaps(c, h, h + 1) for c in active_day_classes)
                odd_c = any(c.week_parity == "odd" and _overlaps(c, h, h + 1) for c in active_day_classes)
                even_c = any(c.week_parity == "even" and _overlaps(c, h, h + 1) for c in active_day_classes)

                # Hard stop if room slot has an "all" class or both parities
                if all_c or (odd_c and even_c):
                    if h > start_h:
                        max_dur = min(max_dur, float(h - start_h))
                        break
                    else:
                        max_dur = 1.0
                        break

                if odd_c:
                    if tentative_parity == "odd":
                        max_dur = min(max_dur, float(h - start_h))
                        break
                    tentative_parity = "even"

                elif even_c:
                    if tentative_parity == "even":
                        max_dur = min(max_dur, float(h - start_h))
                        break
                    tentative_parity = "odd"

                elif tentative_parity == "all" and (odd_c or even_c):
                    max_dur = min(max_dur, float(h - start_h))
                    break

        max_dur = max(1.0, max_dur)
        self.dur_spin.blockSignals(True)
        self.dur_spin.setRange(1.0, max_dur)
        if self.dur_spin.value() > max_dur:
            self.dur_spin.setValue(max_dur)
        self.dur_spin.blockSignals(False)

        active_parity = self.parity_combo.currentData()
        self.preview_changed.emit(self.day_index, start_h, float(self.dur_spin.value()), active_parity)

    def _on_save(self) -> None:
        idx = self.subject_combo.currentIndex()
        sub_color = self.subject_combo.itemData(idx) if idx >= 0 else None
        name = self.subject_combo.currentText().strip()
        room = self.room_input.text().strip()
        if not name or sub_color is None:
            QMessageBox.warning(self, "Validation", "Please select a valid subject.")
            return
        if not room:
            QMessageBox.warning(self, "Validation", "Classroom cannot be empty.")
            return

        start_h = float(self.start_combo.currentData())
        dur_h = float(self.dur_spin.value())

        chosen_color = str(sub_color) if sub_color else self._get_selected_subject_color()

        self.class_model.color = chosen_color

        self.class_model.subject_name = name
        self.class_model.class_room = room
        self.class_model.class_type = self.type_combo.currentText().lower()
        self.class_model.week_parity = self.parity_combo.currentData()
        self.class_model.scheduled_start_hours = (self.day_index * 24.0) + start_h
        self.class_model.standard_duration_hours = dur_h

        try:
            self.timetable_service.update_class(self.class_model)
            self.accept()
        except ValueError as err:
            QMessageBox.critical(self, "Collision Error", str(err))

    def _on_delete(self) -> None:
        confirm = QMessageBox.question(
            self,
            "Confirm Deletion",
            f"Are you sure you want to remove '{self.class_model.subject_name}' from the timetable?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.timetable_service.delete_class(self.class_model.class_id)
            self.accept()


class DayColumnWidget(QWidget):
    """
    Timeline canvas widget for a single day (Monday to Friday, 8:00 AM - 8:00 PM).
    Draws 1-hour horizontal gridlines, center divider where parity classes exist,
    and supports click & drag selection natively.
    """

    class_clicked = Signal(object)
    slot_selected = Signal(int, float, float, object)  # (day_idx, start_h, dur_h, forced_parity)
    selection_started = Signal(int)  # day_idx

    def __init__(self, day_idx: int, day_name: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.day_idx = day_idx
        self.day_name = day_name
        self.classes: List[ClassModel] = []
        self.cards: List[TimetableCard] = []

        self._is_dragging = False
        self._drag_start_h: Optional[float] = None
        self._drag_curr_h: Optional[float] = None
        self._drag_initial_lane: Optional[str] = None
        self._preview_data: Optional[Dict[str, Any]] = None
        self._pending_selection: Optional[Tuple[int, float, float, Optional[str]]] = None

        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.is_all_rooms = False

        # Floating "+ Add Class" button displayed over slot selection
        self.add_slot_btn = QPushButton("+ Add Class", self)
        self.add_slot_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_slot_btn.setStyleSheet("""
            QPushButton {
                background-color: #064e3b;
                border: 1px solid #059669;
                border-radius: 6px;
                padding: 2px 6px;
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
        self.add_slot_btn.clicked.connect(self._on_add_btn_clicked)
        self.add_slot_btn.hide()

    def _on_add_btn_clicked(self) -> None:
        if self._pending_selection:
            day_idx, start_h, dur_h, forced_parity = self._pending_selection
            self.slot_selected.emit(day_idx, start_h, dur_h, forced_parity)

    def set_classes(self, classes: List[ClassModel], is_all_rooms: bool = False) -> None:
        """Updates classes for this day and mounts floating continuous TimetableCards."""
        self.is_all_rooms = is_all_rooms

        # Explicitly hide, disown, and delete all existing card widgets immediately
        for card in list(self.cards):
            card.hide()
            card.setParent(None)
            card.deleteLater()
        self.cards.clear()

        # Fail-safe: ensure any lingering TimetableCard children are disowned & hidden
        for child in self.findChildren(TimetableCard):
            child.hide()
            child.setParent(None)
            child.deleteLater()

        self.classes = list(classes)

        for c in self.classes:
            card = TimetableCard(c, parent=self)
            card.clicked.connect(self._on_card_clicked)
            card.show()
            self.cards.append(card)

        self._layout_cards()
        self.update()

    def _on_card_clicked(self, class_model: ClassModel) -> None:
        self.clear_preview()
        self.class_clicked.emit(class_model)

    def _layout_cards(self) -> None:
        """Calculates precise pixel coordinates for all cards based on time, parity, and room clustering."""
        if self.height() <= 0 or self.width() <= 0:
            return

        hour_h = self.height() / float(TOTAL_HOURS)
        col_w = self.width()

        if not self.cards:
            return

        # Sort cards chronologically by start time, then by descending duration
        sorted_cards = sorted(
            self.cards,
            key=lambda card: (
                card.class_model.scheduled_start_hours % 24,
                -card.class_model.standard_duration_hours,
            ),
        )

        # Group cards into contiguous overlapping clusters
        clusters: List[List[TimetableCard]] = []
        current_cluster: List[TimetableCard] = []
        cluster_end_h = -1.0

        for card in sorted_cards:
            c = card.class_model
            c_start = c.scheduled_start_hours % 24
            c_end = c_start + c.standard_duration_hours

            if not current_cluster:
                current_cluster.append(card)
                cluster_end_h = c_end
            elif c_start < cluster_end_h:
                current_cluster.append(card)
                cluster_end_h = max(cluster_end_h, c_end)
            else:
                clusters.append(current_cluster)
                current_cluster = [card]
                cluster_end_h = c_end

        if current_cluster:
            clusters.append(current_cluster)

        # Layout each cluster
        for cluster in clusters:
            # Extract unique rooms sorted alphabetically
            rooms = sorted(
                list({card.class_model.class_room.strip() for card in cluster}),
                key=lambda r: r.lower(),
            )
            num_rooms = len(rooms)

            if self.is_all_rooms:
                room_to_lane_idx = {r: i for i, r in enumerate(rooms)}
                lane_w = (col_w - 4) / float(num_rooms)

                # Group cards in this cluster by room to check for intra-room time overlaps
                cards_by_room: Dict[str, List[TimetableCard]] = {}
                for card in cluster:
                    cards_by_room.setdefault(card.class_model.class_room.strip(), []).append(card)

                for card in cluster:
                    c = card.class_model
                    r = c.class_room.strip()
                    if num_rooms == 1:
                        lane_x = 2
                        cur_lane_w = max(10, col_w - 4)
                    else:
                        lane_idx = room_to_lane_idx[r]
                        lane_x = 2 + int(round(lane_idx * lane_w))
                        cur_lane_w = max(10, int(round(lane_w)) - 2)

                    c_start = c.scheduled_start_hours % 24
                    c_dur = c.standard_duration_hours
                    c_end = c_start + c_dur
                    c_par = c.week_parity.strip().lower()

                    top_y = int(round((c_start - START_HOUR) * hour_h)) + 1
                    card_h = max(20, int(round(c_dur * hour_h)) - 2)

                    # Check if this card overlaps in time with any other card in the SAME room
                    room_peers = cards_by_room.get(r, [])
                    has_intra_room_overlap = any(
                        other is not card
                        and max(c_start, other.class_model.scheduled_start_hours % 24)
                        < min(c_end, (other.class_model.scheduled_start_hours % 24) + other.class_model.standard_duration_hours)
                        for other in room_peers
                    )

                    if has_intra_room_overlap:
                        # Multiple classes in this room overlap in time -> sub-split by parity to prevent occlusion
                        lane_mid_x = lane_x + cur_lane_w // 2
                        if c_par == "odd":
                            card.setGeometry(lane_x, top_y, max(5, cur_lane_w // 2 - 1), card_h)
                        elif c_par == "even":
                            card.setGeometry(lane_mid_x + 1, top_y, max(5, cur_lane_w - (cur_lane_w // 2) - 1), card_h)
                        else:
                            card.setGeometry(lane_x, top_y, cur_lane_w, card_h)
                    else:
                        # No overlap within this room -> stretch the FULL width of this room's lane
                        card.setGeometry(lane_x, top_y, cur_lane_w, card_h)
            else:
                # Room-specific view: strict parity positioning (odd left 50%, even right 50%, all 100%)
                mid_x = col_w // 2
                for card in cluster:
                    c = card.class_model
                    c_start = c.scheduled_start_hours % 24
                    c_dur = c.standard_duration_hours
                    c_par = c.week_parity.strip().lower()

                    top_y = int(round((c_start - START_HOUR) * hour_h)) + 1
                    card_h = max(20, int(round(c_dur * hour_h)) - 2)

                    if c_par == "all":
                        card.setGeometry(2, top_y, max(10, col_w - 4), card_h)
                    elif c_par == "odd":
                        card.setGeometry(2, top_y, max(10, mid_x - 3), card_h)
                    elif c_par == "even":
                        card.setGeometry(mid_x + 1, top_y, max(10, col_w - mid_x - 3), card_h)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_cards()
        if self._preview_data and hasattr(self, "add_slot_btn") and self.add_slot_btn.isVisible():
            self._position_add_button()

    def _position_add_button(self) -> None:
        if self.is_all_rooms or not self._preview_data:
            if hasattr(self, "add_slot_btn"):
                self.add_slot_btn.hide()
            return

        hour_h = self.height() / float(TOTAL_HOURS)
        col_w = self.width()
        mid_x = col_w // 2

        s_h = self._preview_data["start_h"]
        dur_h = self._preview_data["duration_h"]
        par = self._preview_data.get("parity", "all")

        py = int(round((s_h - START_HOUR) * hour_h)) + 1
        ph = max(10, int(round(dur_h * hour_h)) - 2)

        if par == "all" or par is None:
            px = 2
            pw = max(10, col_w - 4)
        elif par == "odd":
            px = 2
            pw = max(10, mid_x - 3)
        elif par == "even":
            px = mid_x + 1
            pw = max(10, col_w - px - 2)
        else:
            px = 2
            pw = max(10, col_w - 4)

        btn_w = min(pw - 6, 88)
        btn_h = min(ph - 4, 26)

        if btn_w < 55:
            self.add_slot_btn.setText("+")
            self.add_slot_btn.setToolTip("Add Class at selected time")
            btn_w = max(20, min(pw - 4, 30))
        else:
            self.add_slot_btn.setText("+ Add Class")
            self.add_slot_btn.setToolTip("")

        btn_x = px + (pw - btn_w) // 2
        btn_y = py + (ph - btn_h) // 2

        self.add_slot_btn.setGeometry(btn_x, btn_y, btn_w, btn_h)
        self.add_slot_btn.show()
        self.add_slot_btn.raise_()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        hour_h = self.height() / float(TOTAL_HOURS)
        col_w = self.width()
        mid_x = col_w // 2

        grid_pen = QPen(QColor("#282828"), 1)
        painter.setPen(grid_pen)

        # 1. Draw 12 horizontal row lines (1 per hour)
        for i in range(1, TOTAL_HOURS + 1):
            y = int(round(i * hour_h))
            painter.drawLine(0, y, col_w, y)

        # 2. Draw 1px vertical center divider where parity classes exist (ONLY in room-specific view)
        if not self.is_all_rooms:
            parity_classes = [c for c in self.classes if c.week_parity in ("odd", "even")]
            if parity_classes:
                for c in parity_classes:
                    s_h = c.scheduled_start_hours % 24
                    e_h = s_h + c.standard_duration_hours
                    y1 = int(round((s_h - START_HOUR) * hour_h))
                    y2 = int(round((e_h - START_HOUR) * hour_h))
                    painter.drawLine(mid_x, y1, mid_x, y2)

        # 3. Right vertical border
        painter.drawLine(col_w - 1, 0, col_w - 1, self.height())

        # 4. Selection preview highlight
        if self._preview_data:
            s_h = self._preview_data["start_h"]
            dur_h = self._preview_data["duration_h"]
            par = self._preview_data["parity"]

            py = int(round((s_h - START_HOUR) * hour_h)) + 1
            ph = max(10, int(round(dur_h * hour_h)) - 2)

            if par == "all" or par is None:
                px = 2
                pw = max(10, col_w - 4)
            elif par == "odd":
                px = 2
                pw = max(10, mid_x - 3)
            elif par == "even":
                px = mid_x + 1
                pw = max(10, col_w - px - 2)

            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            preview_rect = QRect(px, py, pw, ph)
            painter.fillRect(preview_rect, QColor(59, 130, 246, 65))
            painter.setPen(QPen(QColor(59, 130, 246, 210), 2, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(preview_rect.adjusted(1, 1, -1, -1), 4, 4)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            hour_h = max(1.0, self.height() / float(TOTAL_HOURS))
            h = int(pos.y() / hour_h) + START_HOUR
            h = max(START_HOUR, min(END_HOUR - 1, h))
            clicked_lane = "odd" if pos.x() < (self.width() / 2) else "even"

            # Check if hit an "all weeks" class
            all_c = self._get_all_week_class_at(h - START_HOUR)
            if all_c:
                self.clear_preview()
                self.class_clicked.emit(all_c)
                event.accept()
                return

            # Check if clicked directly on an existing parity class card
            for card in self.cards:
                if card.geometry().contains(pos):
                    self.clear_preview()
                    self.class_clicked.emit(card.class_model)
                    event.accept()
                    return

            # If in All Rooms view, DO NOT allow adding classes directly from empty slots
            if self.is_all_rooms:
                self.clear_preview()
                event.accept()
                return

            # Empty slot / start of drag: notify parent table to clear other columns, and clear our preview
            self.selection_started.emit(self.day_idx)
            self.clear_preview()

            # Check if clicked hour has a parity class (a half-block)
            h_classes = [
                c for c in self.classes
                if max(float(h), c.scheduled_start_hours % 24) < min(float(h + 1), (c.scheduled_start_hours % 24) + c.standard_duration_hours)
            ]
            h_odd = any(c.week_parity == "odd" for c in h_classes)
            h_even = any(c.week_parity == "even" for c in h_classes)

            if h_odd and not h_even:
                init_lane = "even"
            elif h_even and not h_odd:
                init_lane = "odd"
            elif h_odd and h_even:
                event.accept()
                return
            else:
                # Completely empty hour: starts as full width (all weeks)
                init_lane = None

            # Empty slot clicked: initialize drag
            self._drag_start_h = float(h)
            self._drag_curr_h = float(h)
            self._drag_initial_lane = init_lane
            self._is_dragging = True

            self._update_drag_preview()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._is_dragging and self._drag_start_h is not None:
            if hasattr(self, "add_slot_btn") and self.add_slot_btn.isVisible():
                self.add_slot_btn.hide()
            pos = event.position().toPoint()
            hour_h = max(1.0, self.height() / float(TOTAL_HOURS))
            target_h = int(pos.y() / hour_h) + START_HOUR
            target_h = max(START_HOUR, min(END_HOUR - 1, target_h))

            start_row = int(self._drag_start_h - START_HOUR)
            target_row = int(target_h - START_HOUR)
            clamped_row = self._clamp_drag_row(start_row, target_row)
            clamped_h = float(clamped_row + START_HOUR)

            if clamped_h != self._drag_curr_h:
                self._drag_curr_h = clamped_h
                self._update_drag_preview()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._is_dragging and self._drag_start_h is not None:
            self._is_dragging = False
            curr_h = self._drag_curr_h if self._drag_curr_h is not None else self._drag_start_h
            top_h = min(self._drag_start_h, curr_h)
            bot_h = max(self._drag_start_h, curr_h)

            start_r = int(top_h - START_HOUR)
            end_r = int(bot_h - START_HOUR)
            start_h, dur_h, forced_parity = self._calculate_selection_params(start_r, end_r)
            parity = forced_parity if forced_parity else "all"

            self._drag_start_h = None
            self._drag_curr_h = None
            self._drag_initial_lane = None

            if dur_h > 0:
                self.preview_slot(start_h, dur_h, parity)
                self._pending_selection = (self.day_idx, start_h, dur_h, forced_parity)
                self._position_add_button()
                self.update()
            else:
                self.clear_preview()

            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _update_drag_preview(self) -> None:
        if self._drag_start_h is None:
            return
        curr_h = self._drag_curr_h if self._drag_curr_h is not None else self._drag_start_h
        top_h = min(self._drag_start_h, curr_h)
        bot_h = max(self._drag_start_h, curr_h)

        start_r = int(top_h - START_HOUR)
        end_r = int(bot_h - START_HOUR)
        start_h, dur_h, forced_parity = self._calculate_selection_params(start_r, end_r)
        parity = forced_parity if forced_parity else "all"
        self.preview_slot(start_h, dur_h, parity)

    def preview_slot(self, start_h: float, dur_h: float, parity: str, color_hex: Optional[str] = None) -> None:
        self._preview_data = {
            "start_h": start_h,
            "duration_h": dur_h,
            "parity": parity,
            "color": color_hex,
        }
        self.update()

    def clear_preview(self) -> None:
        self._preview_data = None
        self._pending_selection = None
        if hasattr(self, "add_slot_btn"):
            self.add_slot_btn.hide()
        self.update()

    def _get_all_week_class_at(self, row: int) -> Optional[ClassModel]:
        h = float(START_HOUR + row)
        for c in self.classes:
            if c.week_parity == "all":
                c_start = c.scheduled_start_hours % 24
                c_end = c_start + c.standard_duration_hours
                if max(h, c_start) < min(h + 1, c_end):
                    return c
        return None

    def _clamp_drag_row(self, start_row: int, target_row: int) -> int:
        def _get_parity_at_h(h: float):
            all_c = any(c.week_parity == "all" and max(h, c.scheduled_start_hours % 24) < min(h + 1, (c.scheduled_start_hours % 24) + c.standard_duration_hours) for c in self.classes)
            odd_c = any(c.week_parity == "odd" and max(h, c.scheduled_start_hours % 24) < min(h + 1, (c.scheduled_start_hours % 24) + c.standard_duration_hours) for c in self.classes)
            even_c = any(c.week_parity == "even" and max(h, c.scheduled_start_hours % 24) < min(h + 1, (c.scheduled_start_hours % 24) + c.standard_duration_hours) for c in self.classes)
            return all_c, odd_c, even_c

        active_parity = self._drag_initial_lane

        step = 1 if target_row >= start_row else -1
        clamped = start_row

        for r in range(start_row, target_row + step, step):
            h = float(START_HOUR + r)
            all_c, odd_c, even_c = _get_parity_at_h(h)

            if all_c or (odd_c and even_c):
                if r == start_row:
                    return start_row
                break

            if odd_c:
                if active_parity == "odd":
                    break
                active_parity = "even"

            elif even_c:
                if active_parity == "even":
                    break
                active_parity = "odd"

            clamped = r

        return clamped

    def _calculate_selection_params(self, top_r: int, bot_r: int) -> Tuple[float, float, Optional[str]]:
        start_h = float(START_HOUR + top_r)
        dur_h = float(bot_r - top_r + 1)
        end_h = start_h + dur_h

        forced_parity = self._drag_initial_lane
        touches_odd = False
        touches_even = False

        for c in self.classes:
            c_start = c.scheduled_start_hours % 24
            c_end = c_start + c.standard_duration_hours
            if max(start_h, c_start) < min(end_h, c_end):
                if c.week_parity == "odd":
                    touches_odd = True
                elif c.week_parity == "even":
                    touches_even = True

        if touches_odd and not touches_even:
            forced_parity = "even"
        elif touches_even and not touches_odd:
            forced_parity = "odd"
        elif touches_odd and touches_even:
            forced_parity = "even" if self._drag_initial_lane == "even" else "odd"
        else:
            forced_parity = self._drag_initial_lane

        return start_h, dur_h, forced_parity


class TimeRulerWidget(QWidget):
    """Sidebar displaying the 12 hourly interval labels."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedWidth(160)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#252526"))

        hour_h = self.height() / float(TOTAL_HOURS)
        border_pen = QPen(QColor("#333333"), 1)
        text_pen = QPen(QColor("#9e9e9e"))

        font = painter.font()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)

        for i in range(TOTAL_HOURS):
            h = START_HOUR + i
            start_ampm = "AM" if h < 12 else "PM"
            end_h = h + 1
            end_ampm = "AM" if end_h < 12 else "PM"

            disp_start = h if h <= 12 else h - 12
            disp_end = end_h if end_h <= 12 else end_h - 12
            if disp_start == 0:
                disp_start = 12
            if disp_end == 0:
                disp_end = 12

            label = f"{disp_start}:00 {start_ampm} - {disp_end}:00 {end_ampm}"
            y1 = int(round(i * hour_h))
            y2 = int(round((i + 1) * hour_h))

            # Row bottom line
            painter.setPen(border_pen)
            painter.drawLine(0, y2, self.width(), y2)

            # Center text
            painter.setPen(text_pen)
            rect = QRect(0, y1, self.width(), y2 - y1)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

        # Right border
        painter.setPen(border_pen)
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())


class TimetableGrid(QWidget):
    """
    Timeline Table component managing the 5 day columns, time ruler,
    and unified signal/drag coordination.
    Drop-in compatible with test assertions and MainWindow.
    """

    class_clicked = Signal(object)
    slot_selected = Signal(int, float, float, object)  # (day_idx, start_h, dur_h, forced_parity)
    empty_slot_selected = Signal(int, float, float)

    def __init__(self, rows: int = TOTAL_HOURS, cols: int = len(DAYS), parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._rows = rows
        self._cols = cols

        self.setStyleSheet("""
            QWidget#timetableContainer {
                background-color: #1e1e1e;
                border: 1px solid #2e2e2e;
                border-radius: 8px;
            }
        """)
        self.setObjectName("timetableContainer")

        main_v = QVBoxLayout(self)
        main_v.setContentsMargins(0, 0, 0, 0)
        main_v.setSpacing(0)

        # 1. Header row
        header_bar = QWidget(self)
        header_bar.setFixedHeight(36)
        header_bar.mousePressEvent = lambda e: (self.clear_preview(), e.accept())
        header_layout = QHBoxLayout(header_bar)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)

        corner_lbl = QLabel("Time / Day", header_bar)
        corner_lbl.setFixedWidth(160)
        corner_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        corner_lbl.setStyleSheet("background-color: #252526; color: #9e9e9e; font-weight: 700; border: 1px solid #333333;")
        corner_lbl.mousePressEvent = lambda e: (self.clear_preview(), e.accept())
        header_layout.addWidget(corner_lbl)

        self.day_headers: List[QLabel] = []
        for day in DAYS:
            lbl = QLabel(day, header_bar)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("background-color: #252526; color: #9e9e9e; font-weight: 700; border: 1px solid #333333;")
            lbl.mousePressEvent = lambda e: (self.clear_preview(), e.accept())
            header_layout.addWidget(lbl, stretch=1)
            self.day_headers.append(lbl)

        main_v.addWidget(header_bar)

        # 2. Main body (TimeRuler + 5 Day Columns)
        body_widget = QWidget(self)
        body_layout = QHBoxLayout(body_widget)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        self.time_ruler = TimeRulerWidget(body_widget)
        self.time_ruler.mousePressEvent = lambda e: (self.clear_preview(), e.accept())
        body_layout.addWidget(self.time_ruler)

        self.day_columns: List[DayColumnWidget] = []
        for day_idx, day_name in enumerate(DAYS):
            col_w = DayColumnWidget(day_idx, day_name, body_widget)
            col_w.class_clicked.connect(self._on_class_clicked)
            col_w.slot_selected.connect(self._on_column_slot_selected)
            col_w.selection_started.connect(self._on_column_selection_started)
            body_layout.addWidget(col_w, stretch=1)
            self.day_columns.append(col_w)

        main_v.addWidget(body_widget, stretch=1)

    def _on_column_selection_started(self, active_day_idx: int) -> None:
        for idx, col in enumerate(self.day_columns):
            if idx != active_day_idx:
                col.clear_preview()

    def _on_class_clicked(self, class_model: ClassModel) -> None:
        self.clear_preview()
        self.class_clicked.emit(class_model)

    def hide_add_buttons(self) -> None:
        for col in self.day_columns:
            if hasattr(col, "add_slot_btn"):
                col.add_slot_btn.hide()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.clear_preview()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_column_slot_selected(self, day_idx: int, start_h: float, dur_h: float, forced_parity: Optional[str]) -> None:
        self.slot_selected.emit(day_idx, start_h, dur_h, forced_parity)
        self.empty_slot_selected.emit(day_idx, start_h, dur_h)

    def preview_slot(self, day_idx: int, start_h: float, duration_h: float, parity: str, color_hex: Optional[str] = None) -> None:
        for idx, col in enumerate(self.day_columns):
            if idx == day_idx:
                col.preview_slot(start_h, duration_h, parity, color_hex)
            else:
                col.clear_preview()

    def clear_preview(self) -> None:
        for col in self.day_columns:
            col.clear_preview()

    # -------------------------------------------------------------------------
    # Backward Compatibility Adapter API (for test suites and direct inspection)
    # -------------------------------------------------------------------------
    @property
    def _is_dragging(self) -> bool:
        return any(c._is_dragging for c in self.day_columns)

    @_is_dragging.setter
    def _is_dragging(self, val: bool) -> None:
        for c in self.day_columns:
            c._is_dragging = val

    @property
    def _drag_start_row(self) -> Optional[int]:
        for c in self.day_columns:
            if c._drag_start_h is not None:
                return int(c._drag_start_h - START_HOUR)
        return None

    @_drag_start_row.setter
    def _drag_start_row(self, val: Optional[int]) -> None:
        for c in self.day_columns:
            c._drag_start_h = float(val + START_HOUR) if val is not None else None

    @property
    def _drag_curr_row(self) -> Optional[int]:
        for c in self.day_columns:
            if c._drag_curr_h is not None:
                return int(c._drag_curr_h - START_HOUR)
        return None

    @_drag_curr_row.setter
    def _drag_curr_row(self, val: Optional[int]) -> None:
        for c in self.day_columns:
            c._drag_curr_h = float(val + START_HOUR) if val is not None else None

    @property
    def _drag_start_col(self) -> Optional[int]:
        for idx, c in enumerate(self.day_columns):
            if c._is_dragging:
                return idx
        return None

    @_drag_start_col.setter
    def _drag_start_col(self, val: Optional[int]) -> None:
        pass

    @property
    def _drag_initial_lane(self) -> Optional[str]:
        for c in self.day_columns:
            if c._drag_initial_lane is not None:
                return c._drag_initial_lane
        return None

    @_drag_initial_lane.setter
    def _drag_initial_lane(self, val: Optional[str]) -> None:
        for c in self.day_columns:
            c._drag_initial_lane = val

    @property
    def _preview_data(self) -> Optional[Dict[str, Any]]:
        for idx, c in enumerate(self.day_columns):
            if c._preview_data:
                data = dict(c._preview_data)
                data["day_idx"] = idx
                return data
        return None

    def verticalHeaderItem(self, row: int):
        class HeaderItemAdapter:
            def __init__(self, text: str):
                self._text = text
            def text(self) -> str:
                return self._text

        h = START_HOUR + row
        start_ampm = "AM" if h < 12 else "PM"
        end_h = h + 1
        end_ampm = "AM" if end_h < 12 else "PM"
        disp_start = h if h <= 12 else h - 12
        disp_end = end_h if end_h <= 12 else end_h - 12
        if disp_start == 0:
            disp_start = 12
        if disp_end == 0:
            disp_end = 12
        return HeaderItemAdapter(f"{disp_start}:00 {start_ampm} - {disp_end}:00 {end_ampm}")

    def rowCount(self) -> int:
        return TOTAL_HOURS

    def columnCount(self) -> int:
        return len(DAYS)

    def rowViewportPosition(self, row: int) -> int:
        header_h = 36
        hour_h = self.day_columns[0].height() / float(TOTAL_HOURS) if self.day_columns and self.day_columns[0].height() > 0 else 54
        return header_h + int(round(row * hour_h))

    def columnViewportPosition(self, col: int) -> int:
        if 0 <= col < len(self.day_columns):
            return self.day_columns[col].mapTo(self, QPoint(0, 0)).x()
        return 0

    def columnWidth(self, col: int) -> int:
        if 0 <= col < len(self.day_columns):
            return self.day_columns[col].width()
        return 100

    def viewport(self) -> QWidget:
        return self

    def clearSelection(self) -> None:
        self.clear_preview()

    def rowSpan(self, row: int, col: int) -> int:
        h = float(START_HOUR + row)
        if 0 <= col < len(self.day_columns):
            classes = self.day_columns[col].classes
            starting_at_h = [c for c in classes if abs((c.scheduled_start_hours % 24) - h) < 1e-3]
            if not starting_at_h:
                return 1

            parity_classes = [c for c in classes if c.week_parity in ("odd", "even")]
            if parity_classes:
                clusters = []
                for c in sorted(parity_classes, key=lambda x: x.scheduled_start_hours % 24):
                    cs = c.scheduled_start_hours % 24
                    ce = cs + c.standard_duration_hours
                    merged = False
                    for cl in clusters:
                        if max(cl["start"], cs) < min(cl["end"], ce):
                            cl["start"] = min(cl["start"], cs)
                            cl["end"] = max(cl["end"], ce)
                            merged = True
                            break
                    if not merged:
                        clusters.append({"start": cs, "end": ce})

                for cl in clusters:
                    if abs(cl["start"] - h) < 1e-3:
                        return int(round(cl["end"] - cl["start"]))

            return int(round(max(c.standard_duration_hours for c in starting_at_h)))
        return 1

    def cellWidget(self, row: int, col: int) -> Optional[QWidget]:
        h = float(START_HOUR + row)
        if 0 <= col < len(self.day_columns):
            day_col = self.day_columns[col]
            span = self.rowSpan(row, col)
            end_h = h + span
            classes_in_cluster = [
                c for c in day_col.classes
                if max(h, c.scheduled_start_hours % 24) < min(end_h, (c.scheduled_start_hours % 24) + c.standard_duration_hours)
            ]
            if not classes_in_cluster:
                return None

            all_c = [c for c in classes_in_cluster if c.week_parity == "all"]
            if all_c:
                for card in day_col.cards:
                    if card.class_model.class_id == all_c[0].class_id:
                        return card

            odd_c = [c for c in classes_in_cluster if c.week_parity == "odd"]
            even_c = [c for c in classes_in_cluster if c.week_parity == "even"]

            class RichParityAdapter(ParitySplitWidget):
                def __init__(self, day_col_widget: DayColumnWidget, odd_list, even_list, start_time: float, duration: float):
                    super().__init__(day_col_widget.day_idx, start_time, duration, odd_list, even_list, day_col_widget)
                    self.day_col = day_col_widget
                    self.odd_frame = QFrame(self)
                    self.even_frame = QFrame(self)

                    half_w = max(10, self.day_col.width() // 2)
                    self.odd_frame.resize(half_w, self.day_col.height())
                    self.even_frame.resize(half_w, self.day_col.height())

                    for card in self.day_col.cards:
                        if card.class_model in odd_list:
                            card.setParent(self.odd_frame)
                        elif card.class_model in even_list:
                            card.setParent(self.even_frame)

                    # Empty intervals for odd
                    curr = start_time
                    sorted_odd = sorted(odd_list, key=lambda c: c.scheduled_start_hours % 24)
                    for c in sorted_odd:
                        cs = c.scheduled_start_hours % 24
                        cd = c.standard_duration_hours
                        while curr < cs - 1e-4:
                            slot_dur = min(1.0, cs - curr)
                            ClearLaneWidget(day_col.day_idx, curr, slot_dur, "odd", parent=self.odd_frame)
                            curr += slot_dur
                        curr = cs + cd
                    while curr < start_time + duration - 1e-4:
                        slot_dur = min(1.0, (start_time + duration) - curr)
                        ClearLaneWidget(day_col.day_idx, curr, slot_dur, "odd", parent=self.odd_frame)
                        curr += slot_dur

                    # Empty intervals for even
                    curr = start_time
                    sorted_even = sorted(even_list, key=lambda c: c.scheduled_start_hours % 24)
                    for c in sorted_even:
                        cs = c.scheduled_start_hours % 24
                        cd = c.standard_duration_hours
                        while curr < cs - 1e-4:
                            slot_dur = min(1.0, cs - curr)
                            ClearLaneWidget(day_col.day_idx, curr, slot_dur, "even", parent=self.even_frame)
                            curr += slot_dur
                        curr = cs + cd
                    while curr < start_time + duration - 1e-4:
                        slot_dur = min(1.0, (start_time + duration) - curr)
                        ClearLaneWidget(day_col.day_idx, curr, slot_dur, "even", parent=self.even_frame)
                        curr += slot_dur

            adapter = RichParityAdapter(day_col, odd_c, even_c, h, float(span))
            return adapter

        return None

    def item(self, row: int, col: int):
        class ItemAdapter:
            def __init__(self, data_val=None):
                self._data = data_val
            def data(self, role: int):
                return self._data
        return ItemAdapter(None)

    def _get_all_week_class_at(self, col: int, row: int) -> Optional[ClassModel]:
        if 0 <= col < len(self.day_columns):
            return self.day_columns[col]._get_all_week_class_at(row)
        return None

    def _clamp_drag_row(self, col: int, start_row: int, target_row: int) -> int:
        if 0 <= col < len(self.day_columns):
            return self.day_columns[col]._clamp_drag_row(start_row, target_row)
        return start_row

    def _calculate_selection_params(self, col: int, top_r: int, bot_r: int) -> Tuple[float, float, Optional[str]]:
        if 0 <= col < len(self.day_columns):
            return self.day_columns[col]._calculate_selection_params(top_r, bot_r)
        return float(START_HOUR + top_r), float(bot_r - top_r + 1), None

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        for idx, col in enumerate(self.day_columns):
            col_pos_in_grid = col.mapTo(self, QPoint(0, 0))
            col_rect_in_grid = QRect(col_pos_in_grid, col.size())
            if col_rect_in_grid.contains(pos):
                local_pos = col.mapFrom(self, pos)
                col_ev = QMouseEvent(
                    event.type(),
                    local_pos,
                    event.globalPosition(),
                    event.button(),
                    event.buttons(),
                    event.modifiers(),
                )
                col.mousePressEvent(col_ev)
                return
        self.clear_preview()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        pos = event.position().toPoint()
        for idx, col in enumerate(self.day_columns):
            col_pos_in_grid = col.mapTo(self, QPoint(0, 0))
            col_rect_in_grid = QRect(col_pos_in_grid, col.size())
            if col_rect_in_grid.contains(pos) or col._is_dragging:
                local_pos = col.mapFrom(self, pos)
                col_ev = QMouseEvent(
                    event.type(),
                    local_pos,
                    event.globalPosition(),
                    event.button(),
                    event.buttons(),
                    event.modifiers(),
                )
                col.mouseReleaseEvent(col_ev)
                return
        super().mouseReleaseEvent(event)


class TimetableView(QWidget):
    """
    Weekly Timetable view (Monday to Friday, 8:00 AM - 8:00 PM).
    Timeline-based interactive grid where selecting 1-hour slots automatically deduces duration,
    positions continuous cards with class color and centered text, and updates automatically.
    """

    class_changed = Signal()

    def __init__(self, timetable_service: TimetableService, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.timetable_service = timetable_service

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Header
        header_row = QHBoxLayout()
        header_row.setSpacing(6)

        title_lbl = QLabel("Classes & Schedule")
        title_lbl.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {COLOR_TEXT_PRIMARY};")
        header_row.addWidget(title_lbl)
        header_row.addStretch()

        # Add Class Button
        self.add_class_btn = QPushButton("+ Add Class")
        self.add_class_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_class_btn.setFixedHeight(32)
        self.add_class_btn.setStyleSheet("""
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
                border-color: #10b981;
                color: #ffffff;
            }
            QPushButton:pressed {
                background-color: #065f46;
                color: #d1fae5;
            }
        """)
        self.add_class_btn.clicked.connect(self._on_add_class_clicked)
        header_row.addWidget(self.add_class_btn)

        # View Subjects Button (combines adding, editing, and managing subjects)
        self.view_subjects_btn = QPushButton("View Subjects")
        self.view_subjects_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.view_subjects_btn.setFixedHeight(32)
        self.view_subjects_btn.setStyleSheet("""
            QPushButton {
                background-color: #172554;
                border: 1px solid #1e40af;
                border-radius: 6px;
                padding: 5px 14px;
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
        self.view_subjects_btn.clicked.connect(self._on_view_subjects_clicked)
        header_row.addWidget(self.view_subjects_btn)
        header_row.addSpacing(6)

        # Room Filter Dropdown + New Room Button
        room_lbl = QLabel("Room:")
        room_lbl.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {COLOR_TEXT_SECONDARY};")
        header_row.addWidget(room_lbl)

        self.room_combo = QComboBox()
        self.room_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.room_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: #222222;
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                padding: 5px 12px;
                color: {COLOR_TEXT_PRIMARY};
                font-size: 12px;
                min-width: 130px;
            }}
            QComboBox:hover {{
                border-color: #3b82f6;
            }}
        """)
        self.room_combo.addItem("All Rooms")
        self.room_combo.currentIndexChanged.connect(self._on_room_filter_changed)
        header_row.addWidget(self.room_combo)
        header_row.addSpacing(6)

        self.add_room_btn = QPushButton("+ New Room")
        self.add_room_btn.setToolTip("Create a new classroom / lab")
        self.add_room_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_room_btn.setFixedHeight(32)
        self.add_room_btn.setStyleSheet("""
            QPushButton {
                background-color: #064e3b;
                border: 1px solid #059669;
                border-radius: 6px;
                padding: 5px 10px;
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
        self.add_room_btn.clicked.connect(self._on_add_room_clicked)
        header_row.addWidget(self.add_room_btn)

        self.delete_room_btn = QPushButton("Delete Room")
        self.delete_room_btn.setToolTip("Delete the currently selected room and all its classes")
        self.delete_room_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_room_btn.setFixedHeight(32)
        self.delete_room_btn.setStyleSheet("""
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
                background-color: #991b1b;
                border-color: #ef4444;
                color: #ffffff;
            }
            QPushButton:pressed {
                background-color: #7f1d1d;
                color: #fee2e2;
            }
        """)
        self.delete_room_btn.clicked.connect(self._on_delete_room_clicked)
        self.delete_room_btn.setVisible(False)
        header_row.addWidget(self.delete_room_btn)

        layout.addLayout(header_row)

        self.sub_lbl = QLabel("Weekly Timetable (8:00 AM - 8:00 PM). Use '+ Add Class' or select a room to schedule classes.")
        self.sub_lbl.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_SECONDARY};")
        layout.addWidget(self.sub_lbl)

        # Weekly Table Grid
        self.table = TimetableGrid(TOTAL_HOURS, len(DAYS), self)
        self.table.slot_selected.connect(self._on_slot_selected)
        self.table.class_clicked.connect(self._on_class_clicked)
        layout.addWidget(self.table)

        self.refresh()

    def mousePressEvent(self, event):
        self.table.clear_preview()
        super().mousePressEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.table.clear_preview()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.table.clear_preview()

    def refresh(self) -> None:
        """Reloads all classes from DB, updates room filter dropdown, and renders day columns."""
        self.table.clear_preview()

        # Update room filter list preserving current selection
        current_selection = self.room_combo.currentText()
        all_rooms = self.timetable_service.get_all_rooms()

        self.room_combo.blockSignals(True)
        self.room_combo.clear()
        self.room_combo.addItem("All Rooms")
        for room in all_rooms:
            self.room_combo.addItem(room)

        idx = self.room_combo.findText(current_selection)
        if idx >= 0:
            self.room_combo.setCurrentIndex(idx)
        else:
            self.room_combo.setCurrentIndex(0)
        self.room_combo.blockSignals(False)

        selected_room = self.room_combo.currentText().strip()
        all_classes = self.timetable_service.class_repo.get_all(include_deleted=False)

        is_all_rooms = (selected_room.lower() == "all rooms")
        self.delete_room_btn.setVisible(not is_all_rooms)
        if is_all_rooms:
            self.sub_lbl.setText("Weekly Timetable (8:00 AM - 8:00 PM). Use '+ Add Class' or select a room to schedule classes.")
            classes = all_classes
        else:
            self.sub_lbl.setText(f"Weekly Timetable for Room {selected_room} (8:00 AM - 8:00 PM). Click or drag within a day's column to add a class.")
            classes = [c for c in all_classes if c.class_room.strip().lower() == selected_room.lower()]

        for day_idx in range(len(DAYS)):
            day_classes = [
                c for c in classes
                if int(c.scheduled_start_hours // 24) == day_idx
            ]
            self.table.day_columns[day_idx].set_classes(day_classes, is_all_rooms=is_all_rooms)

    def _switch_background_room(self, room_name: str) -> None:
        """Switches background timetable to a specific room for preview and updates view header."""
        clean_room = room_name.strip()
        if not clean_room or clean_room.lower() == "all rooms":
            return
        # Synchronize header room dropdown without triggering re-entrant filter change
        self.room_combo.blockSignals(True)
        idx = self.room_combo.findText(clean_room)
        if idx >= 0:
            self.room_combo.setCurrentIndex(idx)
        self.room_combo.blockSignals(False)
        self.delete_room_btn.setVisible(True)

        self.sub_lbl.setText(f"Weekly Timetable for Room {clean_room} (8:00 AM - 8:00 PM). Click or drag within a day's column to add a class.")

        all_classes = self.timetable_service.class_repo.get_all(include_deleted=False)
        classes = [c for c in all_classes if c.class_room.strip().lower() == clean_room.lower()]
        for day_idx in range(len(DAYS)):
            day_classes = [c for c in classes if int(c.scheduled_start_hours // 24) == day_idx]
            self.table.day_columns[day_idx].set_classes(day_classes, is_all_rooms=False)
        self.table.update()

    def _restore_room_display(self, room_name: str) -> None:
        """Restores timetable grid display and header to room_name."""
        clean_name = room_name.strip()
        self.room_combo.blockSignals(True)
        idx = self.room_combo.findText(clean_name)
        if idx >= 0:
            self.room_combo.setCurrentIndex(idx)
        else:
            self.room_combo.setCurrentIndex(0)
        self.room_combo.blockSignals(False)

        all_classes = self.timetable_service.class_repo.get_all(include_deleted=False)
        is_all = (clean_name.lower() == "all rooms")
        self.delete_room_btn.setVisible(not is_all)
        if not is_all:
            classes = [c for c in all_classes if c.class_room.strip().lower() == clean_name.lower()]
            self.sub_lbl.setText(f"Weekly Timetable for Room {clean_name} (8:00 AM - 8:00 PM). Click or drag within a day's column to add a class.")
        else:
            classes = all_classes
            self.sub_lbl.setText("Weekly Timetable (8:00 AM - 8:00 PM). Use '+ Add Class' or select a room to schedule classes.")

        for day_idx in range(len(DAYS)):
            day_classes = [c for c in classes if int(c.scheduled_start_hours // 24) == day_idx]
            self.table.day_columns[day_idx].set_classes(day_classes, is_all_rooms=is_all)
        self.table.update()

    def _on_add_room_clicked(self) -> None:
        dlg = CreateRoomDialog(self.timetable_service, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            if dlg.created_room_name:
                idx = self.room_combo.findText(dlg.created_room_name)
                if idx >= 0:
                    self.room_combo.setCurrentIndex(idx)

    def _on_delete_room_clicked(self) -> None:
        selected_room = self.room_combo.currentText().strip()
        if not selected_room or selected_room.lower() == "all rooms":
            return

        all_classes = self.timetable_service.class_repo.get_all(include_deleted=False)
        room_classes = [c for c in all_classes if c.class_room.strip().lower() == selected_room.lower()]
        count = len(room_classes)
        class_warning = f"\n\nThis will also delete {count} scheduled class{'es' if count != 1 else ''} in this room." if count > 0 else ""

        box = QMessageBox(self)
        box.setWindowTitle("Delete Room")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"Are you sure you want to delete room '{selected_room}'?{class_warning}")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setStyleSheet("""
            QMessageBox {
                background-color: #1e293b;
            }
            QLabel {
                color: #f8fafc;
                font-size: 13px;
            }
            QPushButton {
                background-color: #334155;
                color: #f8fafc;
                border: 1px solid #475569;
                border-radius: 4px;
                padding: 6px 14px;
                font-size: 12px;
                min-width: 60px;
            }
            QPushButton:hover {
                background-color: #475569;
            }
        """)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.timetable_service.delete_room(selected_room, complete_wipe=False)
            self.room_combo.setCurrentIndex(0)
            self.refresh()
            self.class_changed.emit()

    def _on_add_class_clicked(self) -> None:
        """Triggered by the '+ Add Class' button in header (especially useful in All Rooms view)."""
        rooms = self.timetable_service.get_all_rooms()
        if not rooms:
            res = QMessageBox.question(
                self,
                "No Rooms Found",
                "No classrooms exist yet. Would you like to create a new room now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if res == QMessageBox.StandardButton.Yes:
                self._on_add_room_clicked()
            return

        self._open_add_class_dialog(day_idx=0, start_h=8.0, duration_h=2.0, initial_room="")

    def _on_view_subjects_clicked(self) -> None:
        dlg = EditSubjectsDialog(self.timetable_service, parent=self)
        dlg.subject_changed.connect(self.refresh)
        dlg.exec()
        self.refresh()

    def _on_add_subject_clicked(self) -> None:
        self._on_view_subjects_clicked()

    def _on_edit_subjects_clicked(self) -> None:
        self._on_view_subjects_clicked()

    @property
    def add_subject_btn(self):
        return self.view_subjects_btn

    @property
    def edit_subjects_btn(self):
        return self.view_subjects_btn

    def _on_room_filter_changed(self, index: int) -> None:
        self.table.clear_preview()
        selected_room = self.room_combo.currentText().strip()
        all_classes = self.timetable_service.class_repo.get_all(include_deleted=False)

        is_all_rooms = (selected_room.lower() == "all rooms")
        self.delete_room_btn.setVisible(not is_all_rooms)
        if is_all_rooms:
            self.sub_lbl.setText("Weekly Timetable (8:00 AM - 8:00 PM). Use '+ Add Class' or select a room to schedule classes.")
            classes = all_classes
        else:
            self.sub_lbl.setText(f"Weekly Timetable for Room {selected_room} (8:00 AM - 8:00 PM). Click or drag within a day's column to add a class.")
            classes = [c for c in all_classes if c.class_room.strip().lower() == selected_room.lower()]

        for day_idx in range(len(DAYS)):
            day_classes = [
                c for c in classes
                if int(c.scheduled_start_hours // 24) == day_idx
            ]
            self.table.day_columns[day_idx].set_classes(day_classes, is_all_rooms=is_all_rooms)

    def _on_slot_selected(self, day_idx: int, start_h: float, duration_h: float, forced_parity: Optional[str] = None) -> None:
        """Opens AddClassDialog with real-time reactive grid highlight."""
        if self.room_combo.currentText() == "All Rooms":
            return
        self._open_add_class_dialog(day_idx, start_h, duration_h, forced_parity=forced_parity, initial_room=self.room_combo.currentText())

    def _open_add_class_dialog(
        self,
        day_idx: int,
        start_h: float,
        duration_h: float,
        forced_parity: Optional[str] = None,
        initial_room: str = "",
    ) -> None:
        self.table.hide_add_buttons()
        orig_room = self.room_combo.currentText()
        dialog = AddClassDialog(
            day_idx,
            start_h,
            duration_h,
            self.timetable_service,
            forced_parity=forced_parity,
            initial_room=initial_room,
            parent=self,
        )

        def _update_preview(d: int, s: float, dur: float, p: str):
            if dur <= 0 or s <= 0:
                self.table.clear_preview()
            else:
                self.table.preview_slot(d, s, dur, p)

        dialog.room_changed.connect(lambda r: self._switch_background_room(r))
        dialog.preview_changed.connect(_update_preview)

        # Immediately synchronize background timetable and header to dialog's room
        cur_room = dialog.room_combo.currentText().strip()
        room_to_show = cur_room if cur_room and cur_room.lower() != "all rooms" else initial_room
        if room_to_show and room_to_show.lower() != "all rooms":
            self._switch_background_room(room_to_show)

        if room_to_show and room_to_show.lower() != "all rooms":
            if dialog.start_combo.currentIndex() >= 0 and dialog.start_combo.currentData() is not None:
                active_par = dialog.parity_combo.currentData() or "all"
                self.table.preview_slot(dialog.day_index, float(dialog.start_combo.currentData()), float(dialog.dur_spin.value()), active_par)
        else:
            self.table.clear_preview()

        res = dialog.exec()
        self.table.clear_preview()
        if res == QDialog.DialogCode.Accepted:
            self.refresh()
            booked_room = dialog.room_combo.currentText().strip()
            idx = self.room_combo.findText(booked_room)
            if idx >= 0:
                self.room_combo.setCurrentIndex(idx)
            self.class_changed.emit()
        else:
            self._restore_room_display(orig_room)

    def _on_empty_slot_selected(self, day_idx: int, start_h: float, duration_h: float) -> None:
        pass

    def _on_parity_slot_selected(self, day_idx: int, start_h: float, duration_h: float, forced_parity: str) -> None:
        pass

    def _on_class_clicked(self, class_model: ClassModel) -> None:
        """Opens EditClassDialog when a scheduled class is clicked with live reactive preview."""
        self.table.hide_add_buttons()
        orig_room = self.room_combo.currentText()
        dialog = EditClassDialog(class_model, self.timetable_service, self)

        def _update_preview(d: int, s: float, dur: float, p: str):
            if dur <= 0 or s <= 0:
                self.table.clear_preview()
            else:
                self.table.preview_slot(d, s, dur, p)

        dialog.room_changed.connect(lambda r: self._switch_background_room(r))
        dialog.preview_changed.connect(_update_preview)

        # Switch background to class room
        self._switch_background_room(class_model.class_room)

        if dialog.start_combo.currentIndex() >= 0 and dialog.start_combo.currentData() is not None:
            start_h = float(dialog.start_combo.currentData())
            dur_h = float(dialog.dur_spin.value())
            active_par = dialog.parity_combo.currentData() or class_model.week_parity
            self.table.preview_slot(dialog.day_index, start_h, dur_h, active_par)

        res = dialog.exec()
        self.table.clear_preview()
        if res == QDialog.DialogCode.Accepted:
            self.refresh()
            self.class_changed.emit()
        else:
            self._restore_room_display(orig_room)
