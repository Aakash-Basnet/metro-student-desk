"""The assistant's answers as organised cards, made by the code from what the tools really returned (never from the model's text).

One shape for every card, so the page has one way to draw it:
    {'type': 'groups', 'title': ..., 'icon': ..., 'cat': ..., 'groups': [{'label', 'cat', 'items': [ITEM]}], 'empty': ...}
    ITEM = {'title', 'sub', 'right', 'tag', 'tag_cls', 'url', 'time', 'time_end'}  (all optional except title)
    {'type': 'confirm', 'ok': bool, 'text': ...}
The model only writes the short first line above the card.
"""
from .. import clock, filters


def _due_groups(rows):
    """Assignments by how soon they are due: late, the next 2 days, this week, later."""
    order = [('Late', 'cat-late'), ('Next 2 days', 'cat-due'), ('This week', 'cat-due'), ('Later', 'cat-plain')]
    groups = {label: [] for label, _ in order}
    for a in rows:
        d = a['days_left']
        label = 'Late' if d < 0 else 'Next 2 days' if d <= 2 else 'This week' if d <= 7 else 'Later'
        groups[label].append({'title': a['title'], 'sub': a['course'], 'right': a['due'], 'url': f"/assignments#a-{a['id']}",
                              'tag': filters.rel(d), 'tag_cls': 'late' if d < 0 else 'soon' if d <= 2 else ''})
    return [{'label': label, 'cat': cat, 'items': groups[label]} for label, cat in order if groups[label]]


def _day_label(iso):
    d = clock.as_date(iso)
    t = clock.today()
    name = 'Today' if d == t else 'Tomorrow' if (d - t).days == 1 else d.strftime('%A')
    return f"{name} · {d.strftime('%d %b')}"


def _no_classes(iso):
    """'No classes tomorrow (06 Dec).', 'No classes on Saturday (13 Dec).'"""
    name, date = _day_label(iso).split(' · ')
    when = name.lower() if name in ('Today', 'Tomorrow') else f'on {name}'
    return f"No classes {when} ({date})."


def build(name, args, result):
    """The card for one tool call, or None (the knowledge search answers in text with its sources)."""
    if name == 'deadlines' and isinstance(result, list):
        return {'type': 'groups', 'title': 'Deadlines', 'icon': 'assignments', 'cat': 'cat-due', 'count': len(result),
                'groups': _due_groups(result), 'empty': 'Nothing due.', 'data': result,
                'focus': (args or {}).get('focus', ''), 'label': (args or {}).get('label', '')}

    if name == 'assignments' and isinstance(result, list):
        open_ = [{'title': a['title'], 'right': a['due'], 'url': f"/assignments#a-{a['id']}"} for a in result if a['status'] == 'open']
        done = [{'title': a['title'], 'right': a['due'], 'tag': 'handed in', 'tag_cls': 'ok', 'url': f"/assignments#a-{a['id']}"}
                for a in result if a['status'] != 'open']
        return {'type': 'groups', 'title': f"Assignments · {args.get('course') or ''}".strip(' ·'), 'icon': 'assignments',
                'cat': 'cat-due', 'count': len(result), 'empty': 'No assignments found for that course.',
                'groups': [g for g in ({'label': 'Open', 'cat': 'cat-due', 'items': open_},
                                       {'label': 'Handed in', 'cat': 'cat-learn', 'items': done}) if g['items']]}

    if name == 'classes' and isinstance(result, dict):
        items = [{'time': l['start'], 'time_end': l['end'], 'title': l['title'], 'sub': l['room'] or 'No room',
                  'tag': l['note'] or '', 'tag_cls': 'soon' if l['note'] else '',
                  'url': f"/courses/{(l['code'] or '').split('-')[0]}" if l['code'] else ''} for l in result['lessons']]
        return {'type': 'groups', 'title': 'Classes', 'icon': 'calendar', 'cat': 'cat-class', 'count': len(items),
                'groups': [{'label': _day_label(result['date']), 'cat': 'cat-class', 'items': items}] if items else [],
                'empty': _no_classes(result['date'])}

    if name == 'study_today' and isinstance(result, dict):
        items = [{'title': it.get('title', ''), 'sub': it.get('why', ''), 'right': f"{it.get('minutes', '')} min"}
                 for it in result.get('items') or []]
        label = f"About {result.get('free_hours')} h free today" if result.get('free_hours') else 'Today'
        return {'type': 'groups', 'title': 'What to study', 'icon': 'bot', 'cat': 'cat-study', 'count': len(items),
                'numbered': True, 'groups': [{'label': label, 'cat': 'cat-study', 'items': items}] if items else [],
                'empty': 'Nothing planned for today.'}

    if name == 'reminders' and isinstance(result, list):
        steps = [{'title': t['text'], 'sub': t['for'] or '', 'url': '/'} for t in result if t['kind'] == 'step']
        mine = [{'title': t['text'], 'url': '/', 'right': t.get('time') or ''} for t in result if t['kind'] != 'step']
        return {'type': 'groups', 'title': 'Reminders and steps', 'icon': 'bell', 'cat': 'cat-study', 'count': len(result),
                'empty': 'Nothing for that day.',
                'groups': [g for g in ({'label': 'From your plans', 'cat': 'cat-study', 'items': steps},
                                       {'label': 'Your reminders', 'cat': 'cat-due', 'items': mine}) if g['items']]}

    if name == 'exams' and isinstance(result, list):
        items = [{'title': e['title'], 'sub': e['place'] or e['course'] or '', 'right': e['when'],
                  'tag': filters.rel(e['days_left']), 'tag_cls': 'soon' if (e['days_left'] or 0) <= 7 else ''} for e in result]
        return {'type': 'groups', 'title': 'Exams', 'icon': 'assignments', 'cat': 'cat-due', 'count': len(items),
                'groups': [{'label': 'Coming', 'cat': 'cat-due', 'items': items}] if items else [], 'empty': 'No exams coming.',
                'data': result, 'nth': (args or {}).get('nth', 1)}

    if name == 'credits' and isinstance(result, dict):
        fmt = lambda n: f"{n:g} cr"  # noqa: E731
        items = [{'title': 'Passed', 'right': fmt(result['passed'])}, {'title': 'Running now', 'right': fmt(result['running'])},
                 {'title': 'Still needed', 'right': fmt(result['still_needed']), 'sub': f"{fmt(result['still_needed_after_running'])} after the running courses"},
                 {'title': 'Degree', 'right': fmt(result['target'])}]
        return {'type': 'groups', 'title': 'Credits', 'icon': 'degree', 'cat': 'cat-learn', 'count': 4, 'url': '/degree',
                'groups': [{'label': 'Your degree', 'cat': 'cat-learn', 'items': items}], 'data': result}

    if name == 'course_content' and isinstance(result, dict) and result.get('found'):
        return {'type': 'groups', 'title': f"Course · {result['course']}", 'icon': 'book', 'cat': 'cat-learn',
                'count': sum(len(x['items']) for x in result['sections']),
                'groups': [{'label': x['section'], 'cat': 'cat-learn',
                            'items': [{'title': i, 'url': f"/courses/{result['code']}"} for i in x['items']]} for x in result['sections']]}

    if name == 'week_classes' and isinstance(result, dict):
        groups = [{'label': _day_label(d['date']), 'cat': 'cat-class', 'items': [
            {'time': l['start'], 'time_end': l['end'], 'title': l['title'], 'sub': l['room'] or 'No room', 'tag': l['note'] or '',
             'tag_cls': 'soon' if l['note'] else '', 'url': f"/courses/{(l['code'] or '').split('-')[0]}" if l['code'] else ''}
            for l in d['lessons']]} for d in result['by_day']]
        return {'type': 'groups', 'title': 'Classes over days', 'icon': 'calendar', 'cat': 'cat-class',
                'count': sum(len(g['items']) for g in groups), 'groups': groups, 'empty': 'No classes in those days.',
                'days': len(groups)}

    if name == 'look_ahead' and isinstance(result, list):
        groups = [{'label': f"{w['week']} · {w['full_percent']}% full", 'cat': 'cat-due' if w['full_percent'] >= 80 else 'cat-plain',
                   'items': [{'title': f"{w['lesson_hours']:g} h of lessons, {w['work_hours']:g} h of work due", 'url': '/ahead'}]
                   + [{'title': a['title'], 'right': a['due'], 'url': '/assignments'} for a in w['due']]} for w in result]
        return {'type': 'groups', 'title': 'Look ahead', 'icon': 'ahead', 'cat': 'cat-due', 'count': len(result), 'groups': groups,
                'data': result, 'which': (args or {}).get('which', '')}

    if name == 'degree_groups' and isinstance(result, dict) and result.get('found'):
        items = [{'title': g['group'], 'right': f"{g['missing']:g} cr missing",
                  'sub': f"{g['passed']:g} passed + {g['running']:g} running of {g['needs']:g}", 'url': '/degree'} for g in result['groups']]
        return {'type': 'groups', 'title': 'Degree by group', 'icon': 'degree', 'cat': 'cat-learn', 'count': len(items),
                'groups': [{'label': result['programme'], 'cat': 'cat-learn', 'items': items}], 'data': result}

    if name == 'notes_list' and isinstance(result, dict):
        items = [{'title': n['text'], 'sub': f"{n['course']}{' · ' + n['chapter'] if n['chapter'] else ''}", 'right': n['date'],
                  'url': f"/courses/{n['code']}#notes"} for n in result['notes']]
        return {'type': 'groups', 'title': 'Notes', 'icon': 'book', 'cat': 'cat-learn', 'count': len(items),
                'groups': [{'label': result['course'] or 'All courses', 'cat': 'cat-learn', 'items': items}] if items else [],
                'empty': 'No notes yet.'}

    if name == 'roadmaps_list' and isinstance(result, list):
        items = [{'title': r['title'], 'sub': f"Next: {r['next_topic']}" if r.get('next_topic') else (r['course'] or ''),
                  'right': f"{r['done']}/{r['topics']} topics", 'url': f"/roadmaps/{r['id']}"} for r in result]
        return {'type': 'groups', 'title': 'Roadmaps', 'icon': 'roadmap', 'cat': 'cat-study', 'count': len(items),
                'groups': [{'label': 'Your roadmaps', 'cat': 'cat-study', 'items': items}] if items else [],
                'empty': 'No roadmaps yet.', 'data': result}

    if name == 'sync_status' and isinstance(result, dict):
        def when(x):
            return ('ok · ' if x['ok'] else 'failed · ') + x['at'] if x else 'never'
        items = [{'title': 'Timetable (Lukkarikone)', 'sub': f"{result['timetable_links']} link(s)", 'right': when(result['last_sync']['timetable']), 'url': '/settings'},
                 {'title': 'Moodle deadlines', 'sub': f"{result['moodle_calendar_links']} link(s)", 'right': when(result['last_sync']['moodle calendar']), 'url': '/settings'},
                 {'title': 'AI plans', 'right': when(result['last_sync']['AI tasks']), 'url': '/settings'},
                 {'title': 'Local AI', 'right': result['local_ai'], 'url': '/settings'},
                 {'title': 'Moodle token', 'right': str(result['moodle_token']), 'url': '/settings'}]
        return {'type': 'groups', 'title': 'Connections', 'icon': 'plug', 'cat': 'cat-plain', 'count': len(items),
                'groups': [{'label': 'Sources and their last sync', 'cat': 'cat-plain', 'items': items}], 'data': result}

    if name == 'oma_record' and isinstance(result, dict):
        items = ([{'title': f"{t['semester']}", 'right': f"{t['credits']} cr · grade {t['grade']}", 'url': '/degree?view=oma'} for t in result['passed_by_semester']]
                 + [{'title': x['course'], 'sub': x['status'], 'right': f"until {x['signup_until']}" if x['signup_until'] else '', 'url': '/degree?view=oma'}
                    for x in result['signups']])
        return {'type': 'groups', 'title': 'OMA record (mock)', 'icon': 'lock', 'cat': 'cat-exam', 'count': len(items),
                'groups': [{'label': 'A mock: made-up student, until Metropolia allows reading OMA', 'cat': 'cat-exam', 'items': items}],
                'data': result, 'focus': (args or {}).get('focus', '')}

    if name == 'registration_advice' and isinstance(result, dict) and 'picks' in result:
        url = '/degree?view=oma#advisor'
        picks = [{'title': p['name'], 'sub': p['reason'], 'right': f"{p['credits']} cr · by {p['closes']}", 'url': url,
                  'tag': 'added by the check' if p.get('added') else ''} for p in result['picks']]
        nope = [{'title': x['name'], 'sub': x['why'], 'url': url} for x in result['not_possible']]
        groups = [{'label': f"Sign up for ({result['total']} of {result['room']} cr)", 'cat': 'cat-study', 'items': picks}]
        if nope:
            groups.append({'label': 'Not possible', 'cat': 'cat-plain', 'items': nope})
        return {'type': 'groups', 'title': 'Registration advice', 'icon': 'bot', 'cat': 'cat-study', 'count': len(picks),
                'groups': groups, 'data': result, 'focus': (args or {}).get('focus', '')}

    if name == 'mark_assignment_done' and isinstance(result, dict):
        if result.get('ok'):
            return {'type': 'confirm', 'ok': True, 'text': f"Marked as handed in: {result['marked']}"}
        return {'type': 'confirm', 'ok': False, 'text': result.get('say') or 'Nothing was changed.'}

    if name == 'add_note' and isinstance(result, dict):
        if result.get('ok'):
            where = result['course'] + (f", {result['chapter']}" if result.get('chapter') else '')
            return {'type': 'confirm', 'ok': True, 'text': f"Note saved on {where}: {result['text']}", 'url': result['url'],
                    'link': 'Open the notes'}
        return {'type': 'confirm', 'ok': False, 'text': result.get('say') or 'The note was not saved.'}

    if name == 'latest_note' and isinstance(result, dict):
        if not result.get('found'):
            return {'type': 'confirm', 'ok': False,
                    'text': f"No note on {result.get('course', 'that course')}{', ' + result['chapter'] if result.get('chapter') else ''} yet."}
        label = result['course'] + (f" · {result['chapter']}" if result.get('chapter') else '')
        return {'type': 'groups', 'title': 'Your latest note', 'icon': 'assignments', 'cat': 'cat-study', 'count': None,
                'groups': [{'label': label, 'cat': 'cat-study',
                            'items': [{'title': result['text'], 'sub': f"Written {result['date']}", 'url': result['url']}]}]}

    if name == 'build_roadmap' and isinstance(result, dict):
        if result.get('ok'):
            return {'type': 'confirm', 'ok': True, 'text': f"Building a roadmap for {result['course']} (about a minute).",
                    'url': result['url'], 'link': 'Open the roadmap'}
        return {'type': 'confirm', 'ok': False, 'text': result.get('say') + (
            ' ' + ', '.join(result['matches']) if result.get('matches') else '')}

    if name in ('complete_task', 'move_reminder', 'delete_reminder') and isinstance(result, dict):
        if result.get('ok'):
            text = {'complete_task': lambda r: f"Ticked off: {r['done']}",
                    'move_reminder': lambda r: f"Moved to {r['date']}: {r['moved']}",
                    'delete_reminder': lambda r: f"Deleted: {r['deleted']}"}[name](result)
            return {'type': 'confirm', 'ok': True, 'text': text}
        if result.get('matches'):
            return {'type': 'groups', 'title': 'Which one?', 'icon': 'bell', 'cat': 'cat-due', 'count': len(result['matches']),
                    'groups': [{'label': 'Matching reminders and steps', 'cat': 'cat-due',
                                'items': [{'title': m['text'], 'right': m['day']} for m in result['matches']]}]}
        return {'type': 'confirm', 'ok': False, 'text': 'Nothing was changed: no open reminder or step matches.'}

    if name == 'add_reminder' and isinstance(result, dict):
        if result.get('ok'):
            return {'type': 'confirm', 'ok': True, 'text': f"Reminder added for {result['date']}: {result['text']}"}
        return {'type': 'confirm', 'ok': False, 'text': result.get('say') or 'No reminder was added.'}
    return None


def code_lead(cards):
    """The first line for a data card, written by the code from the card itself (exact counts, never a model's guess).
    None for other cards (an action's confirmation keeps the model's line)."""
    for c in cards:
        if c.get('type') != 'groups':
            continue
        n = c.get('count') or 0
        groups = {g['label']: len(g['items']) for g in c.get('groups') or []}
        if c['title'] == 'Deadlines':
            if not n:
                return 'Nothing is due.'
            data = c.get('data') or []
            if c.get('focus') == 'urgent' and data:
                a = min(data, key=lambda x: x['days_left'])
                state = f"{-a['days_left']} days late" if a['days_left'] < 0 else 'due today' if a['days_left'] == 0 else f"due {a['due']}"
                when = ' next week' if c.get('label') == 'next week' else ''
                return (f"Most urgent{when}: {a['title']} ({a['course']}), {state}."
                        + (f' Then {len(data) - 1} more.' if len(data) > 1 else ''))
            if c.get('label') == 'next week':
                return f"{n} due next week: " + '; '.join(f"{a['title']} ({a['due']})" for a in data[:4]) + '.'
            words = {'Late': 'late', 'Next 2 days': 'in the next 2 days', 'This week': 'later this week', 'Later': 'after that'}
            parts = [f'{v} {words.get(k, k.lower())}' for k, v in groups.items()]
            return f"{n} due soon: {', '.join(parts)}."
        if c['title'] == 'Classes':
            if not n:
                return c.get('empty') or 'No classes.'
            day = next(iter(groups), '').split(' · ')[0]
            when = day.lower() if day in ('Today', 'Tomorrow') else f'on {day}'
            head = f"{n} {'class' if n == 1 else 'classes'} {when}" if day else f'{n} classes'
            items = c['groups'][0]['items'] if c.get('groups') else []
            if 0 < len(items) <= 3:              # few: say them, with the room (the question is often "where")
                return head + ': ' + '; '.join(f"{it['title']} {it['time']}–{it['time_end']} in {it['sub']}" for it in items) + '.'
            return head + '.'
        if c['title'] == 'What to study':
            return f"{n} {'thing' if n == 1 else 'things'} to study today." if n else 'Nothing planned for today.'
        if c['title'] == 'Exams':
            if not n:
                return 'No exams coming.'
            k = min(int(c.get('nth') or 1), n) - 1           # "and the one after that?": the second
            e, d = c['groups'][0]['items'][k], c['data'][k]
            where = f", {d['place']}" if d.get('place') else ''
            first = 'Your next exam' if k == 0 else 'The exam after that'
            return f"{first}: {e['title']}, {e['right']} ({e['tag']}){where}." + (f' {n - 1 - k} more after it.' if n - 1 - k > 0 else '')
        if c['title'] == 'Credits':
            d = c['data']
            return (f"You have {d['passed']:g} of {d['target']:g} credits; {d['still_needed']:g} still needed "
                    f"({d['still_needed_after_running']:g} after the {d['running']:g} running now).")
        if c['title'].startswith('Course · '):
            return f"{c['title'][9:]}: {', '.join(g['label'] for g in c['groups'])}."
        if c['title'] == 'Classes over days':
            return f"{n} {'class' if n == 1 else 'classes'} on {c['days']} {'day' if c['days'] == 1 else 'days'}." if n else 'No classes in those days.'
        if c['title'] == 'Look ahead':
            if c.get('which') == 'next' and len(c['data']) > 1:
                w = c['data'][1]
                return (f"Next week is {w['full_percent']}% full: {w['lesson_hours']:g} h of lessons and {w['work_hours']:g} h of work "
                        f"due ({len(w['due'])} deadline{'s' if len(w['due']) != 1 else ''}).")
            w = max(c['data'], key=lambda x: x['full_percent'])
            return f"The fullest of the next four weeks: {w['week'].lower()} ({w['full_percent']}% full, {w['work_hours']:g} h of work due)."
        if c['title'] == 'Degree by group':
            d = c['data']
            asked = next((g for g in d['groups'] if d.get('asked') and g['group'].lower().startswith(d['asked'][:5])), None)
            if asked:
                return (f"{asked['group']}: {asked['missing']:g} cr still missing ({asked['passed']:g} passed and "
                        f"{asked['running']:g} running of {asked['needs']:g}).")
            g = max(d['groups'], key=lambda x: x['missing'])
            return f"Most missing: {g['group']} ({g['missing']:g} cr). {len(d['groups'])} groups in {d['programme']}."
        if c['title'] == 'Notes':
            return f"{n} {'note' if n == 1 else 'notes'}, newest first." if n else 'No notes yet.'
        if c['title'] == 'Roadmaps':
            if not n:
                return 'No roadmaps yet.'
            parts = [f"{r['title']}: {r['done']} of {r['topics']} topics done" + (f"; next: {r['next_topic']}" if r.get('next_topic') else '')
                     for r in c['data'][:3]]
            return '. '.join(parts) + '.'
        if c['title'] == 'Connections':
            d = c['data']
            return (f"Timetable: {d['timetable_links']} link(s), Moodle: {d['moodle_calendar_links']} link(s); the local AI is {d['local_ai']}.")
        if c['title'] == 'OMA record (mock)':
            d = c['data']
            if c.get('focus') == 'signups' and d['signups']:
                parts = [f"{x['course']} ({x['status'].lower()}{', until ' + x['signup_until'] if x['signup_until'] else ''})" for x in d['signups']]
                return f"Signups in the mock (a made-up student): {'; '.join(parts)}. The real ones come from OMA once Metropolia allows it."
            if c.get('focus') == 'pace' and d.get('pace'):
                p = d['pace']
                parts = f"{p['running']} running now" + (f", {p['passed']} passed" if p['passed'] else '') \
                    + (f", {p['enrolled']} enrolled for spring" if p['enrolled'] else '') \
                    + (f", {p['picks']} from the advisor's picks" if p['picks'] else '')
                state = 'On track' if p['on_track'] else f"{p['short']} credits short"
                tip = '' if p['on_track'] or p['picks'] else " Ask the advisor which courses to sign up for to close it."
                return (f"{state}: {p['total']} of {p['target']} credits in {p['year']} ({parts}); last year {p['last_year']}.{tip} "
                        f"On the OMA mock until Metropolia allows reading OMA.")
            if c.get('focus') == 'now':
                return (f"Running now in the mock (a made-up student): {', '.join(d['running_now'])}. "
                        f"The real record is read once Metropolia allows it.")
            return (f"This is the mock (a made-up student, {d['student']}): grade {d['grade']}, {d['credits_passed']:g} of "
                    f"{d['target']} credits. The real OMA record is read once Metropolia allows it.")
        if c['title'] == 'Registration advice':
            d = c['data']
            if c.get('focus') == 'not' and d['not_possible']:
                return ('Not possible next semester: ' + '; '.join(f"{x['name']} ({x['why']})" for x in d['not_possible'])
                        + '. On the OMA mock until Metropolia allows reading OMA.')
            names = ', '.join(p['name'] for p in d['picks'])
            first = min((p['closes'] for p in d['picks']), default='')
            p = d.get('pace')
            year = (f" That makes {p['total']} of {p['target']} credits in {p['year']}"
                    f"{': on track' if p['on_track'] else ', ' + str(p['short']) + ' short'}." if p and p['picks'] else '')
            return (f"Sign up for {names} ({d['total']} of {d['room']} cr){', the first signup closes ' + first if first else ''}.{year} "
                    f"On the OMA mock until Metropolia allows reading OMA; you register in OMA yourself.")
        if c['title'] == 'Reminders and steps':
            return f"{n} {'reminder or step' if n == 1 else 'reminders and steps'}." if n else 'Nothing for that day.'
    return None


def lead(text, has_cards):
    """With cards below it, the model's text is cut to its first line: the card holds the details."""
    if not has_cards:
        return text
    for line in (text or '').splitlines():
        line = line.strip()
        if line and not line.startswith(('- ', '• ', '* ')):
            return line
    return ''
