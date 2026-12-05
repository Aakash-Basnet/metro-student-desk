"""Template filters: times in the student's zone, and short relative days."""
from . import clock


def when(iso, fmt='%a %d %b %H:%M'):
    d = clock.local(iso) if iso else None
    return d.strftime(fmt) if d else ''


def rel(days):
    if days is None:
        return 'no deadline'
    if days < -1:
        return f'{-days} days late'
    if days == -1:
        return 'yesterday'
    if days == 0:
        return 'today'
    if days == 1:
        return 'tomorrow'
    return f'in {days} days'


def day(d, fmt='%a %d %b'):
    return clock.as_date(d).strftime(fmt) if d else ''


def ago(iso):
    """How long ago a moment was, in plain words: just now, 5 minutes ago, 3 hours ago, yesterday, 4 days ago."""
    if not iso:
        return 'never'
    s = (clock.now() - clock.parse(iso)).total_seconds()
    if s < 60:
        return 'just now'
    if s < 3600:
        n = int(s // 60)
        return f"{n} minute{'s' if n != 1 else ''} ago"
    if s < 86400:
        n = int(s // 3600)
        return f"{n} hour{'s' if n != 1 else ''} ago"
    n = int(s // 86400)
    return 'yesterday' if n == 1 else f'{n} days ago'


def until(dt):
    """How long until a moment: in about 20 hours, in 3 days, soon."""
    if not dt:
        return ''
    s = (dt - clock.now()).total_seconds()
    if s <= 60:
        return 'soon'
    if s < 3600:
        return f'in about {int(s // 60)} minutes'
    if s < 86400:
        return f'in about {int(s // 3600)} hours'
    return f'in {int(s // 86400)} days'


def lesson_note(note, start=None):
    """A lesson's note, short: "moved from 10:00" when it moved within the same day, else as stored."""
    if note and start and note.startswith('moved from '):
        day_part = clock.local(start).strftime('%a %d %b')
        if note[len('moved from '):].startswith(day_part + ' '):
            return 'moved from ' + note[len('moved from ') + len(day_part) + 1:]
    return note


def register(app):
    app.jinja_env.filters.update(when=when, rel=rel, day=day, left=clock.days_left, ago=ago, until=until,
                                 lesson_note=lesson_note)
