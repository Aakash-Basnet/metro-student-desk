"""The student's own data as documents in the same index: courses (with their Moodle page), assignments (with their plans),
roadmaps and the degree. So "what does the ER diagram assignment ask?" or "what is in week 3 of Databases?" is found like a page.

Times are written as dates, never as "in 3 days", so a document does not go stale. Only changed documents are chunked and
embedded again (the hash in index.upsert); this runs after every sync and before a search when it is older than a minute.
Everything stays on this computer: the embeddings come from the local Ollama.
"""
import json
import time

from .. import clock
from ..db import query, set_setting, setting
from . import index

SOURCE = 'my-data'
EVERY_SECONDS = 60


def _when(iso):
    return clock.local(iso).strftime('%A %d %B %Y at %H:%M') if iso else 'no deadline'


def documents():
    docs = []
    for c in query('SELECT * FROM courses ORDER BY code'):
        code = c['code']
        about = [f"Course {c['name'] or code}, code {code}. Status: {c['status']}."]
        if c['credits']:
            about.append(f"Credits: {c['credits']:g}.")
        if c['grade']:
            about.append(f"Grade: {c['grade']}.")
        if c['grp']:
            about.append(f"Degree group: {c['grp']}.")
        sections = [('', [' '.join(about)] + ([c['summary']] if c['summary'] else []))]
        rows = query('SELECT title, due, status FROM assignments WHERE course_code = ? ORDER BY due IS NULL, due', (code,))
        if rows:
            sections.append(('Assignments', [f"- {a['title']}: due {_when(a['due'])}, {'handed in' if a['status'] == 'submitted' else 'open'}"
                                             for a in rows]))
        lessons = query("SELECT start, end, location FROM lessons WHERE status = 'active' AND (code = ? OR code LIKE ?) "
                        'AND end > ? ORDER BY start LIMIT 6', (code, f'{code}-%', clock.iso(clock.now())))
        if lessons:
            sections.append(('Next lessons', [f"- {clock.local(l['start']).strftime('%A %d %B %H:%M')}–"
                                              f"{clock.local(l['end']).strftime('%H:%M')} in {l['location'] or 'no room'}" for l in lessons]))
        section = None
        items = []
        for it in query('SELECT section, name, kind FROM course_items WHERE course_code = ? ORDER BY position', (code,)):
            if it['section'] != section:
                if items:
                    sections.append((f'Moodle: {section or "General"}', items))
                section, items = it['section'], []
            items.append(f"- {it['name']} ({it['kind']})")
        if items:
            sections.append((f'Moodle: {section or "General"}', items))
        docs.append({'url': f'/courses/{code}', 'title': f"Course: {c['name'] or code} ({code})", 'category': 'courses',
                     'sections': sections})

    for a in query('SELECT * FROM assignments ORDER BY id'):
        body = [f"Assignment \"{a['title']}\" of the course {a['course_name'] or a['course_code']} ({a['course_code']}).",
                f"Deadline: {_when(a['due'])}. Status: {'handed in' if a['status'] == 'submitted' else 'open, not handed in'}."]
        if a['grade']:
            body.append(f"Grade: {a['grade']}.")
        sections = [('', body + ([f"What it asks: {a['description']}"] if a['description'] else []))]
        steps = query("SELECT title, on_date, minutes, done FROM tasks WHERE assignment_id = ? AND kind = 'step' ORDER BY on_date", (a['id'],))
        if steps:
            sections.append(('Plan', [f"- {clock.as_date(s['on_date']).strftime('%a %d %b')}: {s['title']} ({s['minutes']} min)"
                                      f"{', done' if s['done'] else ''}" for s in steps]))
        docs.append({'url': f"/assignments#a-{a['id']}", 'title': f"Assignment: {a['title']}", 'category': 'assignments',
                     'sections': sections})

    for r in query("SELECT * FROM roadmaps WHERE status = 'ready'"):
        sections = [('', [f"Study roadmap for {r['course_code']}: {r['title']}. {r['description']}"
                          + (f" Final goal: {r['goal']}" if r['goal'] else '')])]
        stage = None
        rows = query('SELECT * FROM topics WHERE roadmap_id = ? ORDER BY position', (r['id'],))
        titles = {t['position']: t['title'] for t in rows}
        for t in rows:
            if t['wave'] != stage:
                stage = t['wave']
                sections.append((f"Stage {t['wave']}: {t['wave_title']}", []))
            outs = '; '.join(o['text'] for o in json.loads(t['outcomes']))
            needs = [titles[p] for p in json.loads(t['requires'] or '[]') if p in titles]
            sections[-1][1].append(f"- {t['title']} ({t['minutes']} min{', done' if t['done'] else ''})"
                                   f"{'; first learn: ' + ', '.join(needs) if needs else ''}: {outs}")
        docs.append({'url': f"/roadmaps/{r['id']}", 'title': f"Roadmap: {r['title']}", 'category': 'roadmaps', 'sections': sections})

    for n in query('SELECT n.*, c.name AS course_name FROM notes n LEFT JOIN courses c ON c.code = n.course_code ORDER BY n.id'):
        where = n['course_name'] or n['course_code']
        docs.append({'url': f"/courses/{n['course_code']}#note-{n['id']}",   # one address per note (the index keys by it)
                     'title': f"Note on {where}{', ' + n['chapter'] if n['chapter'] else ''} ({clock.as_date(n['on_date']).strftime('%d %b %Y')})",
                     'category': 'notes', 'sections': [('', [f"My note on the course {where}"
                                                              f"{' (' + n['chapter'] + ')' if n['chapter'] else ''}, written "
                                                              f"{clock.as_date(n['on_date']).strftime('%A %d %B %Y')}: {n['text']}"])]})

    passed = query("SELECT COALESCE(SUM(credits), 0) AS n FROM courses WHERE status = 'passed'", one=True)['n']
    running = query("SELECT COALESCE(SUM(credits), 0) AS n FROM courses WHERE status = 'running'", one=True)['n']
    lines = [f"Credits passed: {passed:g} of {setting('target_credits', 240):g}. Credits running now: {running:g}."]
    lines += [f"- {c['name'] or c['code']} ({c['code']}): {c['status']}{', grade ' + c['grade'] if c['grade'] else ''}"
              f"{', ' + format(c['credits'], 'g') + ' cr' if c['credits'] else ''}" for c in query('SELECT * FROM courses ORDER BY status, code')]
    docs.append({'url': '/degree', 'title': 'Degree: credits and courses', 'category': 'degree', 'sections': [('', lines)]})
    return docs


def refresh(force=False):
    """Index the student's data again where it changed; remove what is gone. Returns the tally."""
    last = setting('kb_mydata_at', 0) or 0
    if not force and time.time() - last < EVERY_SECONDS:
        return None
    set_setting('kb_mydata_at', time.time())
    tally = {'new': 0, 'changed': 0, 'same': 0, 'gone': 0}
    urls = set()
    for d in documents():
        urls.add(d['url'])
        tally[index.upsert(d['url'], d['title'], SOURCE, d['category'], d['sections'])] += 1
    for row in query('SELECT url FROM kb_documents WHERE source = ?', (SOURCE,)):
        if row['url'] not in urls:
            index.delete(row['url'])
            tally['gone'] += 1
    if tally['new'] or tally['changed']:
        index.embed_missing()
    return tally
