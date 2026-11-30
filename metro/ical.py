"""A small iCalendar reader: enough for the Lukkarikone timetable and the Moodle calendar export."""
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

DATE_RE = re.compile(r'^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?)?(Z)?$')


def unfold(text):
    return re.sub(r'\n[ \t]', '', str(text).replace('\r\n', '\n'))


def unescape(s):
    s = re.sub(r'\\n', ' ', s or '', flags=re.I)
    return re.sub(r'\\([,;\\])', r'\1', s).strip()


def parse_date(value, params, default_tz):
    m = DATE_RE.match(value.strip())
    if not m:
        return None, False
    y, mo, d, h, mi, s = (int(x or 0) for x in m.groups()[:6])
    timed = m.group(4) is not None
    if m.group(7):
        return datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc), timed
    zm = re.search(r'TZID=([^;:]+)', params)
    try:
        zone = ZoneInfo(zm.group(1)) if zm else ZoneInfo(default_tz)
    except Exception:  # a Windows zone name or a made-up one: the student's zone
        zone = ZoneInfo(default_tz)
    return datetime(y, mo, d, h, mi, s, tzinfo=zone).astimezone(timezone.utc), timed


def parse(text, default_tz='Europe/Helsinki'):
    """Every VEVENT: uid, start, end, timed, summary, location, description, categories, cancelled."""
    events = []
    for raw in unfold(text).split('BEGIN:VEVENT')[1:]:
        body = raw.split('END:VEVENT')[0]

        def get(name, body=body):
            m = re.search(rf'^{name}((?:;[^:\n]*)?):(.*)$', body, re.M)
            return (m.group(1) or '', m.group(2).strip()) if m else None

        uid = get('UID')
        start = get('DTSTART')
        if not uid or not start:
            continue
        s, timed = parse_date(start[1], start[0], default_tz)
        end = get('DTEND')
        e = parse_date(end[1], end[0], default_tz)[0] if end else s
        if not s:
            continue
        status = get('STATUS')
        events.append({
            'uid': uid[1],
            'start': s,
            'end': e or s,
            'timed': timed,
            'summary': unescape(get('SUMMARY')[1]) if get('SUMMARY') else '',
            'location': unescape(get('LOCATION')[1]) if get('LOCATION') else '',
            'description': unescape(get('DESCRIPTION')[1]) if get('DESCRIPTION') else '',
            'categories': unescape(get('CATEGORIES')[1]) if get('CATEGORIES') else '',
            'cancelled': bool(status and status[1].upper() == 'CANCELLED'),
        })
    return events
