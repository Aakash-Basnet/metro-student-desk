"""Time in the student's zone. Everything is stored in UTC and shown in local time."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .db import setting

DEFAULT_TZ = 'Europe/Helsinki'


def tz():
    try:
        return ZoneInfo(setting('timezone', DEFAULT_TZ))
    except Exception:
        return ZoneInfo(DEFAULT_TZ)


def now():
    return datetime.now(timezone.utc)


def today():
    return now().astimezone(tz()).date()


def parse(iso):
    if not iso:
        return None
    d = datetime.fromisoformat(iso)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def local(iso_or_dt):
    d = parse(iso_or_dt) if isinstance(iso_or_dt, str) else iso_or_dt
    return d.astimezone(tz()) if d else None


def local_day(iso):
    d = local(iso)
    return d.date() if d else None


def day_bounds(day):
    """The UTC start and end of a local day."""
    start = datetime.combine(day, time(0, 0), tzinfo=tz()).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time(0, 0), tzinfo=tz()).astimezone(timezone.utc)
    return start, end


def monday_of(day):
    return day - timedelta(days=day.weekday())


def iso(d):
    return d.astimezone(timezone.utc).isoformat(timespec='seconds')


def days_left(iso_due):
    d = local_day(iso_due)
    return (d - today()).days if d else None


def as_time(s):
    """'15:00', '15.30', '3pm', '3 pm', '9' -> 'HH:MM'; '' when it is not a time of day."""
    import re as _re
    m = _re.search(r'\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\b', str(s or '').strip().lower())
    if not m:
        return ''
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap == 'pm' and h < 12:
        h += 12
    if ap == 'am' and h == 12:
        h = 0
    return f'{h:02d}:{mi:02d}' if h < 24 and mi < 60 else ''


def as_date(s):
    return date.fromisoformat(s) if isinstance(s, str) else s
