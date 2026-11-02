"""Modern Dark Theme Stylesheet and visual constants for RFID Attendance UI."""

DARK_THEME_QSS = """
/* Global Window & Widget Settings */
QMainWindow, QWidget {
    background-color: #181818;
    color: #f1f1f1;
    font-family: "Segoe UI", "Inter", -apple-system, BlinkMacSystemFont, sans-serif;
    font-size: 13px;
}

QLabel {
    background-color: transparent;
}

/* Scrollbars */
QScrollBar:vertical {
    border: none;
    background: #181818;
    width: 8px;
    margin: 0px 0px 0px 0px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #333333;
    min-height: 25px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #444444;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    border: none;
    background: #181818;
    height: 8px;
    margin: 0px 0px 0px 0px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal {
    background: #333333;
    min-width: 25px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal:hover {
    background: #444444;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

/* Text Inputs */
QLineEdit {
    background-color: #252526;
    border: 1px solid #3c3c3c;
    border-radius: 6px;
    padding: 7px 12px;
    color: #f1f1f1;
    selection-background-color: #094771;
}
QLineEdit:focus {
    border: 1px solid #007acc;
    background-color: #2a2a2b;
}
QLineEdit:disabled {
    background-color: #1c1c1c;
    color: #6e6e6e;
    border-color: #2e2e2e;
}

/* ComboBoxes (Dropdowns) */
QComboBox {
    background-color: #252526;
    border: 1px solid #3c3c3c;
    border-radius: 6px;
    padding: 6px 12px;
    color: #f1f1f1;
    min-width: 100px;
}
QComboBox:focus, QComboBox:hover {
    border: 1px solid #007acc;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 25px;
    border-left: none;
}
QComboBox::down-arrow {
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #9e9e9e;
    width: 0;
    height: 0;
    margin-right: 8px;
}
QComboBox QAbstractItemView {
    background-color: #252526;
    border: 1px solid #3c3c3c;
    border-radius: 6px;
    padding: 4px;
    color: #f1f1f1;
    selection-background-color: #37373d;
    selection-color: #ffffff;
    outline: none;
}

/* Standard Buttons */
QPushButton {
    background-color: #2d2d2d;
    border: 1px solid #3c3c3c;
    border-radius: 6px;
    padding: 7px 14px;
    color: #e2e8f0;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #383838;
    border-color: #4c4c4c;
    color: #ffffff;
}
QPushButton:pressed {
    background-color: #222222;
}
QPushButton:disabled {
    background-color: #1c1c1c;
    color: #6e6e6e;
    border-color: #2a2a2a;
}

/* Primary Action Buttons (Electric Blue Tinted Badge) */
QPushButton#primaryButton {
    background-color: #172554;
    border: 1px solid #1e40af;
    border-radius: 6px;
    padding: 5px 12px;
    color: #93c5fd;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#primaryButton:hover {
    background-color: #1d4ed8;
    border-color: #3b82f6;
    color: #ffffff;
}
QPushButton#primaryButton:pressed {
    background-color: #1e3a8a;
}

/* Accent Green Action Buttons (Emerald Green Tinted Badge) */
QPushButton#successButton {
    background-color: #064e3b;
    border: 1px solid #059669;
    border-radius: 6px;
    padding: 5px 12px;
    color: #6ee7b7;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#successButton:hover {
    background-color: #047857;
    border-color: #10b981;
    color: #ffffff;
}
QPushButton#successButton:pressed {
    background-color: #065f46;
}

/* Danger / Delete Action Buttons (Ruby Red Tinted Badge) */
QPushButton#dangerButton {
    background-color: #241416;
    border: 1px solid #7f1d1d;
    border-radius: 6px;
    padding: 5px 10px;
    color: #f87171;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#dangerButton:hover {
    background-color: #450a0a;
    border-color: #dc2626;
    color: #ffffff;
}
QPushButton#dangerButton:pressed {
    background-color: #3b1114;
}

/* Tables & Lists */
QTableWidget, QTableView {
    background-color: #1e1e1e;
    border: 1px solid #2e2e2e;
    border-radius: 8px;
    gridline-color: #282828;
    color: #f1f1f1;
    selection-background-color: #37373d;
    selection-color: #ffffff;
    outline: none;
}
QTableWidget::item {
    padding: 8px 10px;
    border-bottom: 1px solid #282828;
}
QTableWidget::item:hover {
    background-color: #262626;
}
QTableWidget::item:selected {
    background-color: #37373d;
    color: #ffffff;
}
QHeaderView::section {
    background-color: #252526;
    color: #9e9e9e;
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    padding: 8px 10px;
    border: none;
    border-bottom: 2px solid #333333;
}

/* Panels and Cards */
QFrame#cardFrame {
    background-color: #222222;
    border: 1px solid #2e2e2e;
    border-radius: 10px;
}
QFrame#activeSessionCard {
    background-color: #222222;
    border: 1px solid #2e2e2e;
    border-radius: 10px;
}
QFrame#activeSessionCard:hover {
    border-color: #444444;
    background-color: #282828;
}
QFrame#selectedSessionCard {
    background-color: #222222;
    border: 2px solid #00e676;
    border-radius: 10px;
}

/* Modals & Dialogs */
QDialog {
    background-color: #1e1e1e;
    color: #f1f1f1;
}
"""

# Color Constants for Inline Badges and Dynamic Rendering
COLOR_BG_DARK = "#181818"
COLOR_BG_CARD = "#222222"
COLOR_BORDER = "#2e2e2e"
COLOR_TEXT_PRIMARY = "#f1f1f1"
COLOR_TEXT_SECONDARY = "#9e9e9e"
COLOR_TEXT_MUTED = "#6e6e6e"

COLOR_ACCENT_GREEN = "#00e676"   # Neon Green
COLOR_ACCENT_BLUE = "#3b82f6"    # Electric Blue
COLOR_ACCENT_ORANGE = "#f59e0b"  # Amber/Warning
COLOR_ACCENT_RED = "#ef4444"     # Coral Red
COLOR_ACCENT_PURPLE = "#a855f7"  # Seminar Purple
