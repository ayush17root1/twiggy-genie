"""Opening-hours evaluation in Asia/Kolkata (handles midnight-crossing ranges)."""

from datetime import datetime

from app.commerce.clock import to_ist


def _parse_hhmm(value: str) -> int:
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid HH:MM time: {value!r}")
    hours, minutes = int(parts[0]), int(parts[1])
    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        raise ValueError(f"Time out of range: {value!r}")
    return hours * 60 + minutes


def is_within_open_hours(open_hours: str, now: datetime) -> bool:
    """Return True if `now` (evaluated in IST) falls inside `open_hours` (`HH:MM-HH:MM`)."""
    if not open_hours or "-" not in open_hours:
        return False
    try:
        start_str, end_str = open_hours.split("-", 1)
        start_min = _parse_hhmm(start_str)
        end_min = _parse_hhmm(end_str)
    except ValueError:
        # Fail closed if hours cannot be parsed.
        return False

    local = to_ist(now)
    current_min = local.hour * 60 + local.minute

    if start_min == end_min:
        return True
    if start_min < end_min:
        return start_min <= current_min < end_min
    # Crosses midnight, e.g. 18:00-02:00
    return current_min >= start_min or current_min < end_min


def is_restaurant_open(is_open_flag: bool, open_hours: str, now: datetime) -> bool:
    """A restaurant accepts orders only if `is_open` is True AND current IST time is in hours."""
    return bool(is_open_flag) and is_within_open_hours(open_hours, now)
