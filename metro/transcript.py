"""The transcript (the text of the OMA transcript PDF, pasted): every line "Databases 5 cr 4 27.10.2025" marks that course passed."""
import re

from . import courses
from .db import execute, query

LINE_RE = re.compile(
    r'^(?:([A-Z]{2}\d{2}[A-Z]{2}\d{2})\S*\s+)?(.+?)\s+(\d+(?:[.,]\d+)?)\s*(?:cr|op|ects)\s+([0-5]|H|S|Pass|Hyv\.?)\s+'
    r'(\d{1,2})\.(\d{1,2})\.(\d{4})$', re.I)


def norm(s):
    return re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).strip()


def slug(name):
    return 'T-' + re.sub(r'[^A-Z0-9]+', '-', name.upper()).strip('-')[:36]


def parse(text):
    out = []
    for raw in (text or '')[:60000].splitlines():
        m = LINE_RE.match(raw.strip())
        if m:
            code, name, cr, grade, d, mo, y = m.groups()
            out.append({'code': code or '', 'name': name.strip(), 'credits': float(cr.replace(',', '.')),
                        'grade': grade, 'date': f'{y}-{int(mo):02d}-{int(d):02d}'})
    return out


def apply(text):
    lines = parse(text)
    by_name = {norm(r['name']): r for r in query('SELECT * FROM courses')}
    matched, added = [], []
    for line in lines:
        row = (courses.find(line['code']) if line['code'] else None) or by_name.get(norm(line['name']))
        if row is None:
            row = courses.upsert(line['code'] or slug(line['name']), line['name'], 'transcript')
            added.append(line['name'])
        else:
            matched.append(row['name'] or line['name'])
        execute("UPDATE courses SET status = 'passed', credits = ?, grade = ?, passed_on = ? WHERE id = ?",
                (line['credits'], line['grade'], line['date'], row['id']))
    return {'lines': len(lines), 'matched': matched, 'added': added}
