"""Time utilities for deterministic, timezone-safe calculations."""

import time
from datetime import datetime, date
from typing import Optional, Tuple

DAYS_OF_WEEK = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday"
]


def get_current_epoch() -> int:
    """Returns current system time as an integer Unix epoch timestamp (seconds)."""
    return int(time.time())


def hours_since_monday_to_display(hours: float) -> Tuple[str, str]:
    """
    Converts floating-point hours since Monday 00:00 (0.0 to 168.0) into
    a human-readable day name and 24-hour time string.
    
    Example:
        10.0  -> ("Monday", "10:00")
        38.5  -> ("Tuesday", "14:30")
        112.0 -> ("Friday", "16:00")
    """
    normalized_hours = hours % 168.0
    day_idx = int(normalized_hours // 24)
    day_idx = max(0, min(6, day_idx))
    day_name = DAYS_OF_WEEK[day_idx]

    remaining_hours = normalized_hours % 24.0
    hh = int(remaining_hours)
    mm = int(round((remaining_hours - hh) * 60))
    if mm == 60:
        hh += 1
        mm = 0

    time_str = f"{hh:02d}:{mm:02d}"
    return day_name, time_str


def current_hours_since_monday(dt: Optional[datetime] = None) -> float:
    """
    Calculates the hours elapsed since Monday 00:00 for a given datetime
    (or current local datetime if omitted).
    """
    if dt is None:
        dt = datetime.now()

    # dt.weekday(): Monday is 0, Sunday is 6
    day_offset_hours = dt.weekday() * 24.0
    day_time_hours = dt.hour + (dt.minute / 60.0) + (dt.second / 3600.0)
    return day_offset_hours + day_time_hours


def get_current_week_parity(reference_monday: Optional[date] = None) -> str:
    """
    Calculates academic calendar week parity ('odd' or 'even').
    Defaults to ISO calendar week if reference_monday is omitted.
    """
    today = date.today()
    if reference_monday is not None:
        delta_days = (today - reference_monday).days
        week_num = (delta_days // 7) + 1
    else:
        week_num = today.isocalendar()[1]

    return "odd" if (week_num % 2 == 1) else "even"


def format_epoch(epoch: int, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """Formats an integer epoch timestamp into a readable datetime string."""
    return datetime.fromtimestamp(epoch).strftime(fmt)
