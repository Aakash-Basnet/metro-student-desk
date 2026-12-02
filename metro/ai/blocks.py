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


def build(name, args, result):
    """The card for one tool call, or None (the knowledge search answers in text with its sources)."""
    if name == 'deadlines' and isinstance(result, list):
        return {'type': 'groups', 'title': 'Deadlines', 'icon': 'assignments', 'cat': 'cat-due', 'count': len(result),
                'groups': _due_groups(result), 'empty': 'Nothing due.'}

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
                'empty': f"No classes on {_day_label(result['date'])}."}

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
                'groups': [{'label': 'Coming', 'cat': 'cat-due', 'items': items}] if items else [], 'empty': 'No exams coming.'}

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
            words = {'Late': 'late', 'Next 2 days': 'in the next 2 days', 'This week': 'later this week', 'Later': 'after that'}
            parts = [f'{v} {words.get(k, k.lower())}' for k, v in groups.items()]
            return f"{n} due soon: {', '.join(parts)}."
        if c['title'] == 'Classes':
            if not n:
                return c.get('empty') or 'No classes.'
            day = next(iter(groups), '').split(' · ')[0]
            when = day.lower() if day in ('Today', 'Tomorrow') else f'on {day}'
            return f"{n} {'class' if n == 1 else 'classes'} {when}." if day else f'{n} classes.'
        if c['title'] == 'What to study':
            return f"{n} {'thing' if n == 1 else 'things'} to study today." if n else 'Nothing planned for today.'
        if c['title'] == 'Exams':
            if not n:
                return 'No exams coming.'
            e = c['groups'][0]['items'][0]
            return f"Your next exam: {e['title']}, {e['right']} ({e['tag']})." + (f' {n - 1} more after it.' if n > 1 else '')
        if c['title'] == 'Credits':
            d = c['data']
            return (f"You have {d['passed']:g} of {d['target']:g} credits; {d['still_needed']:g} still needed "
                    f"({d['still_needed_after_running']:g} after the {d['running']:g} running now).")
        if c['title'].startswith('Course · '):
            return f"{c['title'][9:]}: {', '.join(g['label'] for g in c['groups'])}."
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
