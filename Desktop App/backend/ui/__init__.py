"""Desktop User Interface Package (PySide6)."""

from backend.ui.event_bridge import QtEventBridge
from backend.ui.main_window import MainWindow
from backend.ui.sidebar import SidebarWidget
from backend.ui.styles import DARK_THEME_QSS

__all__ = ["MainWindow", "SidebarWidget", "QtEventBridge", "DARK_THEME_QSS"]
