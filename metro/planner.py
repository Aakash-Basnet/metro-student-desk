"""What is coming: assignments by date, exams apart, each class as a bar, and the next four weeks with how full each is."""
from collections import defaultdict
from datetime import timedelta

from . import clock, timetable
from .db import query, setting

DEFAULT_MINUTES = 120   # an assignment without an AI plan counts as two hours of work
FREE_HOURS = 3          # kept free every day when a week's room is counted
WEEKS = 4


def assignment_rows(status='open'):
    rows = query('SELECT * FROM assignments WHERE status = ? ORDER BY due IS NULL, due, title', (status,))
    out = []
    for a in rows:
        d = dict(a)
        d['days_left'] = clock.days_left(a['due']) if a['due'] else None
        d['exam'] = timetable.is_exam(a['title'])
        out.append(d)
    return out


def level(days_left):
    if days_left is None:
        return 'none'
    if days_left < 0:
        return 'late'
    if days_left <= 2:
        return 'soon'
    if days_left <= 7:
        return 'week'
    return 'later'


def grouped_open():
    groups = {'late': [], 'soon': [], 'week': [], 'later': [], 'none': []}
    for a in assignment_rows('open'):
        if not a['exam']:
            groups[level(a['days_left'])].append(a)
    return groups


def exams():
    """The timetable's exams and any open assignment called an exam: their own cards, with the days left."""
    out = []
    now = clock.now()
    for l in timetable.between(now, now + timedelta(days=60)):
        if timetable.is_exam(l['title']):
            out.append({'kind': 'lesson', 'title': l['title'], 'code': l['code'], 'at': l['start'],
                        'place': l['location'], 'days_left': clock.days_left(l['start'])})
    for a in assignment_rows('open'):
        if a['exam'] and a['due']:
            out.append({'kind': 'assignment', 'id': a['id'], 'title': a['title'], 'code': a['course_code'],
                        'at': a['due'], 'place': '', 'days_left': a['days_left']})
    return sorted(out, key=lambda e: e['at'])


def classes():
    """Each course of the timetable once: its first and last lesson, its lessons and hours a week."""
    rows = query("SELECT * FROM lessons WHERE status = 'active' AND code != '' ORDER BY start")
    by = defaultdict(list)
    for l in rows:
        by[l['code'].split('-')[0]].append(l)
    week0 = clock.monday_of(clock.today())
    out = []
    for code, ls in by.items():
        first, last = clock.local_day(ls[0]['start']), clock.local_day(ls[-1]['end'])
        hours = defaultdict(float)
        for l in ls:
            hours[clock.monday_of(clock.local_day(l['start']))] += (clock.parse(l['end']) - clock.parse(l['start'])).total_seconds() / 3600
        nxt = next((l for l in ls if clock.parse(l['end']) > clock.now()), None)
        out.append({
            'code': code, 'title': ls[0]['title'], 'first': first, 'last': last, 'lessons': len(ls),
            'week_hours': round(hours.get(week0, 0), 1),
            'avg_hours': round(sum(hours.values()) / max(1, len(hours)), 1),
            'next': nxt,
        })
    return sorted(out, key=lambda c: c['first'])


def bar_span(items):
    """The window the class bars are drawn in."""
    if not items:
        return None
    start = min(c['first'] for c in items)
    end = max(c['last'] for c in items)
    return start, end, max(1, (end - start).days + 1)


def work_minutes(a):
    """The work an open assignment still needs: what its plan's open steps say, else a default."""
    row = query("SELECT COUNT(*) AS n, COALESCE(SUM(CASE WHEN done = 0 THEN minutes END), 0) AS m "
                "FROM tasks WHERE assignment_id = ? AND kind = 'step'", (a['id'],), one=True)
    return int(row['m']) if row['n'] else DEFAULT_MINUTES


def ahead():
    """The next four weeks from this Monday: lesson hours, work due, and how full each is against the waking hours."""
    today = clock.today()
    first = clock.monday_of(today)
    waking = float(setting('waking_hours', 16))
    room_day = max(0.0, waking - FREE_HOURS) * 60
    lessons = timetable.between(clock.day_bounds(today)[0], clock.day_bounds(first + timedelta(days=WEEKS * 7 - 1))[1])
    mins_by_day = defaultdict(float)
    for l in lessons:
        mins_by_day[clock.local_day(l['start'])] += (clock.parse(l['end']) - clock.parse(l['start'])).total_seconds() / 60
    open_rows = [a for a in assignment_rows('open') if a['due']]
    weeks = []
    for w in range(WEEKS):
        start = first + timedelta(days=w * 7)
        end = start + timedelta(days=6)
        days = [start + timedelta(days=i) for i in range(7) if start + timedelta(days=i) >= today]
        lesson_mins = sum(mins_by_day.get(d, 0) for d in days)
        due = [a for a in open_rows if (clock.local_day(a['due']) <= end if w == 0
                                         else start <= clock.local_day(a['due']) <= end)]
        work = sum(work_minutes(a) for a in due)
        room = room_day * len(days)
        weeks.append({
            'start': start, 'end': end,
            'label': 'This week' if w == 0 else 'Next week' if w == 1 else f"Week of {start.strftime('%d %b')}",
            'lesson_hours': round(lesson_mins / 60, 1), 'work_hours': round(work / 60, 1),
            'fill': min(1.5, (lesson_mins + work) / room) if room else 0,
            'due': sorted(due, key=lambda a: a['due']),
        })
    return weeks


def degree():
    rows = [dict(r) for r in query('SELECT * FROM courses ORDER BY grp, name COLLATE NOCASE')]
    passed = sum(r['credits'] or 0 for r in rows if r['status'] == 'passed')
    running = sum(r['credits'] or 0 for r in rows if r['status'] == 'running')
    groups = defaultdict(list)
    for r in rows:
        groups[r['grp'] or 'Not in the programme'].append(r)
    return {'passed': passed, 'running': running, 'target': float(setting('target_credits', 240)),
            'groups': dict(groups), 'count': len(rows)}
