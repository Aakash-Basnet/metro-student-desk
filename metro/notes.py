"""Quick notes: one to three lines on a course, maybe a chapter or a topic, with a day. Not a notebook.

Added from the course page, from Today, or by telling the assistant ("note for Databases chapter 3: normal forms are on the
exam"). Indexed in the knowledge base (rag/mydata.py) so Metro Helpdesk finds them; the assistant's latest_note tool answers
"what was my last note on Databases chapter 3?".
"""
from . import clock
from .db import execute, now_iso, query

MAX = 300


def find_course(key):
    """The course a name or code points to (running or planned first), or None."""
    key = str(key or '').strip()
    if not key:
        return None
    rows = query("SELECT * FROM courses WHERE code = ? OR name LIKE ? OR code LIKE ? ORDER BY status = 'passed', LENGTH(name)",
                 (key.upper(), f'%{key}%', f'%{key}%'))
    return rows[0] if rows else None


def add(course_code, text, chapter='', day=None):
    text = ' '.join(str(text or '').split())[:MAX]
    if not text:
        raise ValueError('A note needs some text.')
    day = day or clock.today()
    nid = execute('INSERT INTO notes (course_code, chapter, text, on_date, created_at) VALUES (?, ?, ?, ?, ?)',
                  (course_code, str(chapter or '').strip()[:80], text, day.isoformat(), now_iso()))
    return query('SELECT * FROM notes WHERE id = ?', (nid,), one=True)


def of_course(code):
    return query('SELECT * FROM notes WHERE course_code = ? ORDER BY on_date DESC, id DESC', (code,))


def latest(course_code, chapter=''):
    """The newest note of a course, of one chapter or topic when given (its words, e.g. "3" or "normal forms")."""
    chapter = str(chapter or '').strip()
    if chapter:
        row = query('SELECT * FROM notes WHERE course_code = ? AND (chapter LIKE ? OR text LIKE ?) ORDER BY on_date DESC, id DESC LIMIT 1',
                    (course_code, f'%{chapter}%', f'%{chapter}%'), one=True)
        if row:
            return row
    return None if chapter else query('SELECT * FROM notes WHERE course_code = ? ORDER BY on_date DESC, id DESC LIMIT 1',
                                      (course_code,), one=True)


def delete(nid):
    execute('DELETE FROM notes WHERE id = ?', (nid,))
