"""The student's courses: from the timetable's course codes and from Moodle's enrolments, one row per course code."""
import re

from .db import execute, now_iso, query

CODE_RE = re.compile(r'\b([A-Z]{2}\d{2}[A-Z]{2}\d{2})(?:-\d+)?\b')


def base_code(text):
    """TX00EY22-3015 -> TX00EY22; '' when the text has no Metropolia course code."""
    m = CODE_RE.search(text or '')
    return m.group(1) if m else ''


def upsert(code, name='', source='', moodle_id=None, summary=''):
    """Add a course, or fill in what an existing one lacks. A name the student typed is never overwritten."""
    row = query('SELECT * FROM courses WHERE code = ?', (code,), one=True)
    if row is None and moodle_id is not None:
        row = query('SELECT * FROM courses WHERE moodle_id = ?', (moodle_id,), one=True)
    if row is None:
        execute(
            'INSERT INTO courses (code, name, moodle_id, summary, source, created_at) VALUES (?, ?, ?, ?, ?, ?)',
            (code, name, moodle_id, summary, source, now_iso()),
        )
        return query('SELECT * FROM courses WHERE code = ?', (code,), one=True)
    fields = {}
    if moodle_id is not None and row['moodle_id'] != moodle_id:
        fields['moodle_id'] = moodle_id
    if name and (not row['name'] or (source == 'moodle' and row['source'] != 'you')):
        fields['name'] = name
    if summary:
        fields['summary'] = summary
    if fields:
        sets = ', '.join(f'{k} = ?' for k in fields)
        execute(f'UPDATE courses SET {sets} WHERE id = ?', (*fields.values(), row['id']))
    return query('SELECT * FROM courses WHERE id = ?', (row['id'],), one=True)


def all_courses():
    return query("SELECT * FROM courses ORDER BY status = 'passed', name COLLATE NOCASE")


def find(code):
    return query('SELECT * FROM courses WHERE code = ?', (code,), one=True)


def name_of(code):
    row = find(code)
    return row['name'] if row and row['name'] else code
