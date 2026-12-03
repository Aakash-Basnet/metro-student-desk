"""The timetable (Lukkarikone's iCalendar link or an .ics file): lessons from yesterday to 60 days ahead.

A lesson that moved is noted ("moved from Tue 2 Dec 10:00"), one that left the feed is cancelled. Only the title, the course code,
the room and the times are kept: teachers' names are not stored.
"""
import re
from datetime import timedelta

import requests

from . import clock, courses, ical, links
from .db import execute, log_sync, now_iso, query, setting

ONLINE = re.compile(r'teams|zoom|etä|online|verkko|distance', re.I)
EXAM = re.compile(r'\b(exam|examination|midterm|final test|tentti|tentin|koe|kokeen|uusinta)\b', re.I)
TITLE_RE = re.compile(r'^(.*?)\s+([A-Z]{2}\d{2}[A-Z]{2}\d{2}(?:-\d+)?)$')


def split_title(summary):
    """'Databases TX00EY22-3015' -> ('Databases', 'TX00EY22-3015')."""
    m = TITLE_RE.match(summary.strip())
    return (m.group(1)[:100], m.group(2)) if m else (summary.strip()[:100], '')


def is_exam(title):
    return bool(EXAM.search(title or ''))


KEY, OLD_KEY = 'timetable_links', 'timetable_link'   # several links; the old single one moves into the list


def save_link(url, label=''):
    """Adds a timetable link (a student can have several: their group, an elective, a language course).
    Returns False when the same link is saved already."""
    url = (url or '').strip()
    if not re.match(r'^(https?|webcal)://', url):
        raise ValueError('That is not a calendar link (it should start with https://).')
    return links.add(KEY, re.sub(r'^webcal://', 'https://', url), label, OLD_KEY)


def saved():
    return links.all_links(KEY, OLD_KEY)


def link():
    """Is any timetable link saved (the first one, or '')."""
    u = links.urls(KEY, OLD_KEY)
    return u[0] if u else ''


def forget_link(link_id):
    links.remove(KEY, link_id)


def _fetch(url):
    res = requests.get(url, timeout=15, headers={'Accept': 'text/calendar, text/plain, */*'})
    if res.status_code != 200:
        raise ValueError(f'The timetable answered HTTP {res.status_code}.')
    if 'BEGIN:VCALENDAR' not in res.text:
        raise ValueError('The link did not return a calendar.')
    return ical.parse(res.text, setting('timezone', clock.DEFAULT_TZ))


def refresh():
    """Read every timetable link and apply them together; returns what changed.

    The lessons of all links are merged first, so one link never cancels another's lessons. When a link cannot be read,
    nothing is marked cancelled this time (a network error must not empty the timetable)."""
    urls = links.urls(KEY, OLD_KEY)
    if not urls:
        return None
    events, failed = {}, []
    for i, url in enumerate(urls, 1):
        try:
            for e in _fetch(url):
                events[e['uid']] = e
        except Exception as e:  # noqa: BLE001 - reported below, the other links still count
            failed.append(f'link {i}: {links.safe_error(e)}')
    if failed and not events:
        log_sync('timetable', False, '; '.join(failed))
        raise ValueError('; '.join(failed))
    result = apply(list(events.values()), cancel_missing=not failed)
    log_sync('timetable', not failed, describe(result) + (f" ({'; '.join(failed)})" if failed else ''))
    return result


def import_text(text):
    """An uploaded .ics file: its lessons are added and updated, but it cancels nothing (it may be only part of the week)."""
    if 'BEGIN:VCALENDAR' not in (text or ''):
        raise ValueError('This is not a calendar (no BEGIN:VCALENDAR in it). Export the timetable as .ics.')
    return apply(ical.parse(text, setting('timezone', clock.DEFAULT_TZ)), cancel_missing=False)


def describe(r):
    return f"{r['total']} lessons: {r['added']} new, {r['moved']} moved, {r['removed']} cancelled"


def _when(dt):
    return clock.local(dt).strftime('%a %d %b %H:%M')


def apply(events, cancel_missing=True):
    now = clock.now()
    start, end = now - timedelta(days=1), now + timedelta(days=60)
    feed = [e for e in events if e['timed'] and not e['cancelled'] and e['end'] > e['start']
            and e['end'] > start and e['start'] < end]
    one = {}                                  # one lesson per course and time, even when two links carry it
    for e in sorted(feed, key=lambda e: e['uid']):
        one.setdefault(((split_title(e['summary'])[1] or split_title(e['summary'])[0]), e['start'], e['end']), e)
    feed = list(one.values())
    have = {r['uid']: r for r in query('SELECT * FROM lessons WHERE start < ? AND end > ?',
                                       (clock.iso(end), clock.iso(start)))}
    seen = set()
    added = moved = removed = 0
    for e in feed:
        seen.add(e['uid'])
        title, code = split_title(e['summary'])
        row = have.get(e['uid'])
        s, en = clock.iso(e['start']), clock.iso(e['end'])
        if row is None:
            execute(
                'INSERT INTO lessons (uid, title, code, location, online, start, end, status, seen_at) '
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                (e['uid'], title, code, e['location'][:140], 1 if ONLINE.search(e['location']) else 0, s, en, now_iso()),
            )
            added += 1
        else:
            changed = row['start'] != s or row['end'] != en
            note, note_at = row['note'], row['note_at']
            if changed:
                note, note_at = f"moved from {_when(clock.parse(row['start']))}", now_iso()
                moved += 1
            elif note == 'cancelled':
                note = ''
            execute(
                'UPDATE lessons SET title = ?, code = ?, location = ?, online = ?, start = ?, end = ?, '
                "status = 'active', note = ?, note_at = ?, seen_at = ? WHERE uid = ?",
                (title, code, e['location'][:140], 1 if ONLINE.search(e['location']) else 0, s, en,
                 note, note_at, now_iso(), e['uid']),
            )
        if code:
            courses.upsert(courses.base_code(code), title, 'timetable')
    # the same lesson under a new id (the feed renumbered it, or two links carry it): same course, same start and end
    fresh = {((split_title(e['summary'])[1] or split_title(e['summary'])[0]), clock.iso(e['start']), clock.iso(e['end'])) for e in feed}
    for uid, row in have.items():
        if not cancel_missing or uid.startswith('own:') or uid in seen:
            continue                          # own exams and events are never cancelled by a feed
        if ((row['code'] or row['title']), row['start'], row['end']) in fresh:
            execute('DELETE FROM lessons WHERE uid = ?', (uid,))     # not cancelled: it is still there, under its new id
            continue
        if row['status'] == 'active' and clock.parse(row['end']) > now:
            execute("UPDATE lessons SET status = 'removed', note = 'cancelled', note_at = ? WHERE uid = ?",
                    (now_iso(), uid))
            removed += 1
    return {'added': added, 'moved': moved, 'removed': removed, 'total': len(feed)}


def between(start, end):
    return query("SELECT * FROM lessons WHERE status = 'active' AND start < ? AND end > ? ORDER BY start",
                 (clock.iso(end), clock.iso(start)))


def on_day(day):
    return between(*clock.day_bounds(day))


def recent_changes():
    """Lessons that moved or were cancelled in the last three days and have not happened yet."""
    since = clock.iso(clock.now() - timedelta(days=3))
    return query('SELECT * FROM lessons WHERE note_at > ? AND end > ? ORDER BY note_at DESC LIMIT 6',
                 (since, clock.iso(clock.now())))
