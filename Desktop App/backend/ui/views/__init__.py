"""UI Views Package exporting all main tabs."""

from backend.ui.views.active_sessions_dialog import ActiveSessionsDialog
from backend.ui.views.advanced_view import AdvancedView
from backend.ui.views.attendance_view import AttendanceView
from backend.ui.views.connect_esp_session_dialog import ConnectEspSessionDialog
from backend.ui.views.dropped_scans_dialog import DroppedScansDialog
from backend.ui.views.erase_database_dialog import EraseDatabaseDialog
from backend.ui.views.main_view import MainView
from backend.ui.views.sessions_view import SessionsView
from backend.ui.views.students_view import StudentsView
from backend.ui.views.target_devices_dialog import TargetDevicesDialog
from backend.ui.views.timetable_view import TimetableView

__all__ = [
    "ActiveSessionsDialog",
    "AdvancedView",
    "AttendanceView",
    "ConnectEspSessionDialog",
    "DroppedScansDialog",
    "EraseDatabaseDialog",
    "MainView",
    "TimetableView",
    "SessionsView",
    "StudentsView",
    "TargetDevicesDialog",
]
