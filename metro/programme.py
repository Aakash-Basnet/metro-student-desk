"""A degree programme from a JSON file: its groups (with the credits each needs) and its courses, into the Degree page.

The format is generic, so any student's programme works:
    {"title": "...", "credits": 240,
     "groups":  [{"key": "core", "name": "Core studies", "credits": 60}],
     "courses": [{"code": "TX00EW83", "name": "Software 1", "credits": 15, "group": "core"}]}
A course's "group" is a group's key or name. A course without a code gets one made from its name (NC-...).

A course the student already has (from the timetable, Moodle, a transcript or by hand) is matched by its code, else by its name;
it keeps its status and grade and only gets the group and credits it lacks. Nothing is duplicated.
"""
import glob
import json
import os
import re

from flask import current_app

from .db import execute, now_iso, query, set_setting, setting


class ProgrammeError(ValueError):
    pass


def code_for(course):
    code = str(course.get('code') or '').strip().upper()
    if code:
        return code[:40]
    slug = re.sub(r'[^A-Z0-9]+', '-', str(course.get('name') or '').upper()).strip('-')
    return f'NC-{slug}'[:40]


def parse(data):
    """Checks the file and gives {'title', 'credits', 'groups': [...], 'courses': [...]} or raises ProgrammeError."""
    if isinstance(data, (bytes, str)):
        try:
            data = json.loads(data)
        except ValueError as e:
            raise ProgrammeError('That is not a JSON file.') from e
    if not isinstance(data, dict) or not isinstance(data.get('courses'), list) or not data['courses']:
        raise ProgrammeError('The file has no "courses" list.')
    groups = []
    for g in data.get('groups') or []:
        if isinstance(g, dict) and g.get('name'):
            groups.append({'key': str(g.get('key') or g['name']), 'name': str(g['name'])[:60],
                           'credits': float(g.get('credits') or 0)})
    by_key = {g['key']: g['name'] for g in groups} | {g['name']: g['name'] for g in groups}
    courses = []
    for c in data['courses']:
        if not isinstance(c, dict) or not c.get('name'):
            continue
        try:
            credits = float(c.get('credits')) if c.get('credits') is not None else None
        except (TypeError, ValueError):
            credits = None
        courses.append({'code': code_for(c), 'name': str(c['name'])[:120], 'credits': credits,
                        'group': by_key.get(str(c.get('group') or ''), str(c.get('group') or ''))[:60]})
    if not courses:
        raise ProgrammeError('No course in the file has a name.')
    return {'title': str(data.get('title') or 'Degree programme')[:160], 'credits': float(data.get('credits') or 0),
            'groups': groups, 'courses': courses}


def _norm(name):
    return re.sub(r'[^a-z0-9äöå]+', ' ', (name or '').lower()).strip()


def apply(data):
    """Import a programme. Returns {'added', 'matched', 'title'}."""
    p = parse(data)
    names = {_norm(r['name']): r for r in query('SELECT * FROM courses') if r['name']}
    added = matched = 0
    for c in p['courses']:
        row = query('SELECT * FROM courses WHERE code = ?', (c['code'],), one=True) or names.get(_norm(c['name']))
        if row:
            execute("UPDATE courses SET grp = CASE WHEN grp = '' THEN ? ELSE grp END, "
                    'credits = COALESCE(credits, ?), name = CASE WHEN name = \'\' THEN ? ELSE name END WHERE id = ?',
                    (c['group'], c['credits'], c['name'], row['id']))
            matched += 1
        else:
            execute("INSERT INTO courses (code, name, credits, grp, status, source, created_at) VALUES (?, ?, ?, ?, 'planned', 'programme', ?)",
                    (c['code'], c['name'], c['credits'], c['group'], now_iso()))
            added += 1
    set_setting('programme', {'title': p['title'], 'credits': p['credits'], 'groups': p['groups']})
    if p['credits']:
        set_setting('target_credits', p['credits'])
    return {'added': added, 'matched': matched, 'title': p['title']}


def progress():
    """Per group of the programme: the credits it needs, passed, running and planned, and what is still missing."""
    prog = setting('programme')
    if not prog:
        return None
    rows = query('SELECT grp, status, COALESCE(credits, 0) AS cr FROM courses')
    out = []
    for g in prog['groups']:
        mine = [r for r in rows if r['grp'] == g['name']]
        passed = sum(r['cr'] for r in mine if r['status'] == 'passed')
        running = sum(r['cr'] for r in mine if r['status'] == 'running')
        planned = sum(r['cr'] for r in mine if r['status'] == 'planned')
        out.append({**g, 'passed': passed, 'running': running, 'planned': planned,
                    'missing': max(0.0, g['credits'] - passed - running)})
    return {'title': prog['title'], 'credits': prog['credits'], 'groups': out}


def files_here():
    """Programme files kept beside the app (import/*.programme.json), for a one-click import."""
    folder = os.path.join(os.path.dirname(current_app.root_path), 'import')
    return sorted(os.path.basename(f) for f in glob.glob(os.path.join(folder, '*.programme.json')))


def read_file(name):
    folder = os.path.join(os.path.dirname(current_app.root_path), 'import')
    if name not in files_here():
        raise ProgrammeError('No such programme file.')
    with open(os.path.join(folder, name), encoding='utf-8') as f:
        return f.read()
