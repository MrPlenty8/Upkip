from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.config import get_settings


def now() -> datetime:
    return datetime.now(UTC)


def _holidays() -> set[date]:
    return {date.fromisoformat(d.strip()) for d in get_settings().business_holidays.split(",") if d.strip()}


def add_business_minutes(start: datetime, minutes: int) -> datetime:
    """Advance `start` by working minutes (Mon-Fri, configured hours and holidays)."""
    s = get_settings()
    tz = ZoneInfo(s.business_timezone)
    opens, closes = time(s.business_start_hour), time(s.business_end_hour)
    holidays = _holidays()
    current = start.astimezone(tz)
    remaining = timedelta(minutes=minutes)
    while True:
        day_open = datetime.combine(current.date(), opens, tz)
        day_close = datetime.combine(current.date(), closes, tz)
        working = current.weekday() < 5 and current.date() not in holidays
        if working and current < day_close:
            current = max(current, day_open)
            if current + remaining <= day_close:
                return (current + remaining).astimezone(UTC)
            remaining -= day_close - current
        current = datetime.combine(current.date() + timedelta(days=1), opens, tz)
