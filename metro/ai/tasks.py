"""AI TASKS, made by themselves after every sync:

- every open assignment with a deadline gets a plan: a few steps, each on a day before the deadline, placed around the days that
  are full of lessons; the code checks every date (never after the deadline, never in the past);
- two reminders per deadline (3 days before, the day before), the second one written by the model;
- WHAT TO STUDY TODAY: up to three things for the time today leaves, from the plan's steps, the deadlines and the roadmaps.

Without the model the same is done by plain rules, and the page says so ("made without AI").
"""
from datetime import timedelta

from .. import clock, timetable
from ..db import execute, log_sync, now_iso, query, set_setting, setting
from . import llm

SYSTEM = (
    'You plan coursework for a university student at Metropolia (Helsinki). You break one assignment into a few concrete steps '
    'and put each step on a day, so that it is done calmly before the deadline. Avoid days with many lesson hours. '
    'Steps are short and specific (not "Work on it") and use only what the assignment says: never invent chapter names or content. '
    'Answer with ONE JSON object.'
)


WEEKDAYS = r'(?:mon|tues|wednes|thurs|fri|satur|sun)day'
MONTHS = r'(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*'
_DATE = (rf'(?:(?:{WEEKDAYS},?\s*)?(?:{MONTHS}\s+\d{{1,2}}(?:st|nd|rd|th)?|\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTHS}'
         rf'|\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}\.\d{{1,2}}\.?(?:\d{{2,4}})?)|{WEEKDAYS})')


def no_dates(text):
    """A reminder shows on its own day, so the model's dates and weekdays are taken out (measured: "On Tuesday, December 5"
    for a Saturday, and "On 2026-12-04")."""
    import re
    t = re.sub(rf'^\s*(?:on|by)\s+{_DATE}\s*,?\s*', '', text, flags=re.I)
    t = re.sub(rf'\s*,?\s*\b(?:on|by|before)\s+{_DATE}\b', '', t, flags=re.I)
    t = re.sub(r'\s{2,}', ' ', t).strip(' ,')
    return (t[:1].upper() + t[1:]) if t else text


def invented_names(title, description):
    """'Review chapter 1: Sets and Logic' keeps only 'chapter 1' when the assignment does not name it (measured: the model
    named chapters the course never mentioned, though the prompt forbids it)."""
    import re

    def keep(m):
        name = m.group(2).strip()
        return m.group(0) if name.lower() in description.lower() else m.group(1)
    return re.sub(r'(\bchapters?\s+\d+(?:\s*(?:,|and|to|-)\s*\d+)*)\s*:\s*([^,.;()]+)', keep, title, flags=re.I).strip()


def last_work_day(due_iso):
    due = clock.local(due_iso)
    last = due.date() - timedelta(days=1) if due.hour < 12 else due.date()
    return max(last, clock.today())


def lesson_load(start, end):
    """{day: lesson hours} between two local days."""
    load = {}
    for l in timetable.between(clock.day_bounds(start)[0], clock.day_bounds(end)[1]):
        d = clock.local_day(l['start'])
        load[d] = load.get(d, 0) + (clock.parse(l['end']) - clock.parse(l['start'])).total_seconds() / 3600
    return load


def planned_minutes(start, end, skip_assignment=None):
    """{day: minutes of open steps already planned} (the other assignments' plans)."""
    rows = query("SELECT t.on_date, SUM(t.minutes) AS m FROM tasks t JOIN assignments a ON a.id = t.assignment_id "
                 "WHERE t.kind = 'step' AND t.done = 0 AND a.status = 'open' AND t.on_date BETWEEN ? AND ? AND a.id != ? "
                 "GROUP BY t.on_date", (start.isoformat(), end.isoformat(), skip_assignment or 0))
    return {clock.as_date(r['on_date']): r['m'] for r in rows}


def room_minutes(day, load):
    """The study time a day has: the waking hours minus its lessons, 3 hours kept free and about 3 for meals and travel."""
    return max(30, int((float(setting('waking_hours', 16)) - 6 - load.get(day, 0)) * 60))


def _ai_plan(a, today, last):
    load = lesson_load(today, last)
    used = planned_minutes(today, last, a['id'])
    days = []
    d = today
    while d <= last and len(days) < 21:
        days.append(f"{d.isoformat()} {d.strftime('%a')}: {round(load.get(d, 0), 1)} h of lessons, "
                    f"{used.get(d, 0)} min already planned for other work, {room_minutes(d, load)} min of study time in all")
        d += timedelta(days=1)
    prompt = '\n'.join([
        f"Assignment: {a['title']}",
        f"Course: {a['course_name'] or a['course_code']}",
        f"What it asks: {(a['description'] or 'not given')[:1500]}",
        f"Today: {today.isoformat()} ({today.strftime('%A')}). Deadline: {clock.local(a['due']).strftime('%Y-%m-%d %H:%M')}.",
        'The days you may use, with the lessons already on them:',
        *days,
        '',
        'Answer with this JSON:',
        '{"steps": [{"title": "short concrete step", "minutes": 60, "day": "YYYY-MM-DD"}], '
        '"reminder": "one short sentence for the day before the deadline, with no date or weekday in it"}',
        ('This is an EXAM: plan revision sessions, the last one a final review; there is nothing to hand in.'
         if timetable.is_exam(a['title']) else 'The last step is checking and handing in.'),
        'Rules: 2 to 5 steps, in order; every day is one of the days above; minutes between 15 and 240;',
        'spread the steps out and do not fill a day beyond its study time.',
    ])
    out = llm.ask_json(SYSTEM, prompt, num_predict=700, timeout=180)
    steps = []
    for s in out.get('steps') or []:
        title = invented_names(str(s.get('title') or '').strip()[:140], a['description'] or '')
        if not title:
            continue
        try:
            day = clock.as_date(str(s.get('day'))[:10])
        except ValueError:
            day = None
        try:
            minutes = int(s.get('minutes') or 60)
        except (TypeError, ValueError):
            minutes = 60
        steps.append({'title': title, 'day': day, 'minutes': max(15, min(240, minutes))})
    if not steps:
        raise llm.AIUnavailable('The model gave no steps.')
    return steps[:5], no_dates(str(out.get('reminder') or '').strip()[:200])


def _code_plan(a, today, last):
    span = (last - today).days
    names = (['List what the exam covers', 'Revise and practise', 'Final review']
             if timetable.is_exam(a['title']) else ['Read the brief and list what is asked', 'Do the main work', 'Check it and hand it in'])
    if span < 2:
        return [{'title': n, 'day': last, 'minutes': m} for n, m in zip(names, (20, 90, 20))], ''
    days = [today, today + timedelta(days=span // 2), last]
    return [{'title': n, 'day': d, 'minutes': m} for n, d, m in zip(names, days, (20, 120, 30))], ''


def _fix_days(steps, today, last):
    """Every step on a day from today to the last work day, never earlier than the step before it."""
    prev = today
    span = max(0, (last - today).days)
    for i, s in enumerate(steps):
        d = s['day']
        if d is None:
            d = today + timedelta(days=round(span * (i + 1) / len(steps)))
        d = min(max(d, prev, today), last)
        s['day'] = prev = d
    return steps


def _balance(steps, a, today, last):
    """A step on a day already full moves to the next day with room (never past the last work day, never before the step before)."""
    load = lesson_load(today, last)
    used = planned_minutes(today, last, a['id'])
    prev = today
    for s in steps:
        d = max(s['day'], prev)
        while d < last and used.get(d, 0) + s['minutes'] > room_minutes(d, load):
            d += timedelta(days=1)
        s['day'] = prev = d
        used[d] = used.get(d, 0) + s['minutes']
    return steps


def plan_assignment(a, use_ai=True):
    today = clock.today()
    last = last_work_day(a['due'])
    made_by = 'code'
    steps = reminder = None
    if use_ai:
        try:
            steps, reminder = _ai_plan(a, today, last)
            made_by = 'ai'
        except llm.AIUnavailable:
            steps = None
    if steps is None:
        steps, reminder = _code_plan(a, today, last)
    steps = _balance(_fix_days(steps, today, last), a, today, last)
    execute('DELETE FROM tasks WHERE assignment_id = ? AND done = 0', (a['id'],))
    for s in steps:
        execute("INSERT INTO tasks (assignment_id, kind, title, on_date, minutes, made_by, created_at) "
                "VALUES (?, 'step', ?, ?, ?, ?, ?)", (a['id'], s['title'], s['day'].isoformat(), s['minutes'], made_by, now_iso()))
    due_day = clock.local_day(a['due'])
    for days_before, text in ((3, f"Due in 3 days: {a['title']}"), (1, reminder or f"Due tomorrow: {a['title']}")):
        d = due_day - timedelta(days=days_before)
        if d >= today:
            execute("INSERT INTO tasks (assignment_id, kind, title, on_date, minutes, made_by, created_at) "
                    "VALUES (?, 'reminder', ?, ?, 0, ?, ?)",
                    (a['id'], text, d.isoformat(), made_by if days_before == 1 and reminder else 'code', now_iso()))
    execute('UPDATE assignments SET planned_for = ? WHERE id = ?', (a['due'], a['id']))
    return made_by


def plan_all(limit=10):
    """Plan every open assignment with a coming deadline that has no plan yet, or whose deadline moved."""
    rows = query("SELECT * FROM assignments WHERE status = 'open' AND due IS NOT NULL AND due > ? "
                 "AND (planned_for IS NULL OR planned_for != due) ORDER BY due LIMIT ?", (clock.iso(clock.now()), limit))
    use_ai = llm.ready()
    tally = {'ai': 0, 'code': 0}
    for a in rows:
        tally[plan_assignment(a, use_ai)] += 1
    if rows:
        log_sync('ai-tasks', True, f"planned {len(rows)} assignments ({tally['ai']} by AI, {tally['code']} by rules)")
        set_setting('study_today', None)  # the day changed: asked again
    return tally


# ------------------------------------------------------------------ today

def tasks_for(day):
    """The open steps and reminders of a day, and the late steps (their day passed, not done) while their assignment is still
    due. Once the deadline has passed, its old steps no longer show: the calendar export cannot say it was handed in."""
    return query(
        "SELECT t.*, a.title AS a_title, a.course_code, a.due, a.url FROM tasks t "
        "LEFT JOIN assignments a ON a.id = t.assignment_id "
        "WHERE t.done = 0 AND (a.id IS NULL OR a.status = 'open') AND "
        "(t.on_date = ? OR (t.kind = 'step' AND t.on_date < ? AND (a.due IS NULL OR a.due >= ?))) "
        "ORDER BY t.on_date, t.at_time = '', t.at_time, t.kind DESC, a.due",
        (day.isoformat(), day.isoformat(), clock.iso(clock.now())))


def next_topics(limit=3):
    """The next topic to study on each ready roadmap: the first one not done whose prerequisites are all done (never a locked one)."""
    import json as _json
    out = []
    for r in query("SELECT id, title, course_code FROM roadmaps WHERE status = 'ready' ORDER BY id"):
        rows = query('SELECT * FROM topics WHERE roadmap_id = ? ORDER BY position', (r['id'],))
        done = {t['position'] for t in rows if t['done']}
        for t in rows:
            if not t['done'] and all(p in done for p in _json.loads(t['requires'] or '[]')):
                d = dict(t)
                d.update(roadmap=r['title'], course_code=r['course_code'], roadmap_id=r['id'])
                out.append(d)
                break
        if len(out) >= limit:
            break
    return out


def free_hours(day):
    lessons = sum((clock.parse(l['end']) - clock.parse(l['start'])).total_seconds() / 3600 for l in timetable.on_day(day))
    # the waking hours minus the lessons, the 3 hours kept free and about 3 for meals and travel
    return max(0.5, float(setting('waking_hours', 16)) - 6 - lessons), lessons


def _days(due):
    n = clock.days_left(due)
    return 'late' if n < 0 else 'today' if n == 0 else 'tomorrow' if n == 1 else f'in {n} days'


def study_slots(day):
    """WHAT to study today, chosen by the code: the closest deadlines first (with today's step of their plan when there is
    one), then exactly one roadmap topic that is open. The dates in the reasons are worked out here, never by the model."""
    steps = {t['assignment_id']: t for t in tasks_for(day) if t['kind'] == 'step'}
    near = query("SELECT * FROM assignments WHERE status = 'open' AND due IS NOT NULL AND due < ? ORDER BY due LIMIT 6",
                 (clock.iso(clock.now() + timedelta(days=7)),))
    slots = []
    for a in near:
        if len(slots) == 2:
            break
        step = steps.get(a['id'])
        due = clock.local(a['due']).strftime('%a %d %b %H:%M')
        slots.append({'kind': 'deadline', 'assignment_id': a['id'], 'step_id': step['id'] if step else None,
                      'title': step['title'] if step else f"Work on {a['title']}",
                      'minutes': step['minutes'] if step else 60, 'assignment': a['title'],
                      'course': a['course_name'] or a['course_code'],
                      'why': f"{a['title']} is due {due} ({_days(a['due'])})", 'url': f"/assignments#a-{a['id']}"})
    topic = next(iter(next_topics(1)), None)
    if topic:
        slots.append({'kind': 'roadmap', 'topic_id': topic['id'], 'title': topic['title'], 'minutes': topic['minutes'],
                      'why': f"Next open topic of your roadmap {topic['roadmap']}",
                      'url': f"/roadmaps/{topic['roadmap_id']}#t{topic['id']}"})
    return slots


def _still_open(it):
    """Is a suggestion still to do (its step, assignment or topic not done)?"""
    if it.get('kind') == 'roadmap':
        t = query('SELECT done FROM topics WHERE id = ?', (it.get('topic_id'),), one=True)
        return bool(t) and not t['done']
    a = query("SELECT status FROM assignments WHERE id = ?", (it.get('assignment_id'),), one=True)
    if not a or a['status'] != 'open':
        return False
    if it.get('step_id'):
        s = query('SELECT done FROM tasks WHERE id = ?', (it['step_id'],), one=True)
        return bool(s) and not s['done']
    return True


def react():
    """Something was ticked: a suggestion of today that is done is replaced at once by the next one the code would pick
    (the next closest deadline's step, or the next open topic), without asking the model. The others keep their words."""
    cached = setting('study_today')
    day = clock.today()
    if not cached or cached.get('date') != day.isoformat():
        return None
    keep = [it for it in cached['items'] if _still_open(it)]
    if len(keep) == len(cached['items']):
        return cached
    taken = {(it.get('kind'), it.get('assignment_id'), it.get('topic_id')) for it in keep}
    fresh = [it for it in study_slots(day) if (it['kind'], it.get('assignment_id'), it.get('topic_id')) not in taken]
    want_roadmap = any(it.get('kind') == 'roadmap' for it in cached['items']) and not any(it.get('kind') == 'roadmap' for it in keep)
    items = list(keep)
    for it in fresh:
        if len(items) >= len(cached['items']):
            break
        if it['kind'] == 'roadmap' and not want_roadmap and any(x.get('kind') == 'roadmap' for x in items):
            continue
        items.append({**it, 'next': True})
    order = {'deadline': 0, 'roadmap': 1}
    items.sort(key=lambda x: order.get(x.get('kind'), 0))
    cached['items'] = items
    set_setting('study_today', cached)
    return cached


def study_today(refresh=False):
    day = clock.today()
    cached = setting('study_today')
    if cached and cached.get('date') == day.isoformat() and not refresh:
        return cached
    free, lesson_h = free_hours(day)
    items = study_slots(day)
    made_by = 'code'
    if items and llm.ready():
        try:
            _ai_words(day, free, items)
            made_by = 'ai'
        except llm.AIUnavailable:
            pass
    result = {'items': items, 'note': '', 'made_by': made_by, 'date': day.isoformat(), 'free_hours': round(free, 1)}
    set_setting('study_today', result)
    return result


def _ai_words(day, free, items):
    """The model only writes each slot's concrete action and its minutes; WHAT is studied and WHY stay the code's."""
    lines = [f"Today is {day.strftime('%A %d %B %Y')}. Time free for study: about {round(free, 1)} hours.",
             'The things to study today, in this order:',
             *[f"{i}. {it['title']} ({'for the assignment ' + it['assignment'] if it['kind'] == 'deadline' else 'a roadmap topic'}; "
               f"{it['why']})" for i, it in enumerate(items, 1)],
             '',
             'For EACH numbered thing write one short, concrete action for today (what exactly to do, under 15 words) and the '
             'minutes it needs. The minutes together must fit in the free time.',
             'Answer with JSON: {"items": [{"n": 1, "action": "...", "minutes": 45}]}']
    out = llm.ask_json('You are a calm study coach. You make a plan concrete. JSON only.', '\n'.join(lines),
                       num_predict=400, timeout=120, temperature=0.3)
    got = {}
    for x in out.get('items') or []:
        try:
            got[int(x.get('n'))] = x
        except (TypeError, ValueError, AttributeError):
            continue
    budget = max(30, int(free * 60))
    for i, it in enumerate(items, 1):
        g = got.get(i) or {}
        action = str(g.get('action') or '').strip()[:140]
        if action:
            it['title'] = action
        try:
            it['minutes'] = max(15, min(180, int(g.get('minutes') or it['minutes'])))
        except (TypeError, ValueError):
            pass
    while sum(it['minutes'] for it in items) > budget and any(it['minutes'] > 15 for it in items):
        for it in items:
            it['minutes'] = max(15, it['minutes'] - 15)
    if not got:
        raise llm.AIUnavailable('No usable answer.')
