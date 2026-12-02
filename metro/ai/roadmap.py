"""A STUDY ROADMAP FOR A COURSE, built by the local model in the background.

Its source: the course's own Moodle page (its sections and activities, read by the token sync), a PDF of the course (its
implementation plan), or a few words. A small model loses its way in one long answer, so it works in small steps: first the outline
(stages and topic titles in order), then the outcomes of one stage at a time. The code puts it together and checks it.
"""
import json
import re
import threading
import traceback

from ..db import now_iso
from . import llm

SOURCE_CHARS = 9000

SYSTEM = (
    'You are an experienced university teacher who turns a course into a study roadmap for one student. '
    'A good roadmap follows the course in its own order, moves in small steps, and ends each stage with something the student '
    'can do. Topic titles are short and specific (not "Introduction"). Outcomes are concrete and checkable. '
    'You answer with ONE JSON object and nothing else.'
)


def course_source(code):
    """The course's Moodle page as text: its description, then each section with its activities."""
    from ..db import query
    c = query('SELECT * FROM courses WHERE code = ?', (code,), one=True)
    items = query('SELECT * FROM course_items WHERE course_code = ? ORDER BY position', (code,))
    lines = []
    if c and c['summary']:
        lines.append(f"Course description: {c['summary']}")
    section = None
    for it in items:
        if it['section'] != section:
            section = it['section']
            lines.append(f'\nSection: {section or "(no name)"}')
        lines.append(f"- {it['name']} ({it['kind']})")
    return '\n'.join(lines)[:SOURCE_CHARS]


def learner_text(inp):
    head = [f"The student takes the course \"{inp['course']}\" and wants it as a roadmap to follow week by week.",
            f"What they already know: {inp.get('level') or 'not said'}. Hours a week for this course: {inp.get('hours') or 'not said'}."]
    if inp.get('source'):
        return '\n'.join(head + ['THE COURSE (use ITS topics in ITS order; do not invent topics it does not teach):', inp['source']])
    return '\n'.join(head + [f"What they say about it: {inp.get('about') or 'nothing more'}",
                             'There is no course document: plan the topics such a course normally teaches, in the usual order.'])


def _str(v, n):
    return re.sub(r'\s+', ' ', str(v or '')).strip()[:n]


def outline(inp):
    o = llm.ask_json(SYSTEM, '\n'.join([
        learner_text(inp), '',
        'Plan the roadmap. Answer with this JSON:',
        '{"title": "short name", "description": "one or two sentences on what it gives",',
        ' "goal": "the final goal: what the student can build or do at the very end, in one sentence",',
        ' "waves": [{"title": "name of a stage", "result": "what the student can do at the end of it"}],',
        ' "topics": [{"title": "short specific topic", "wave": 1, "needs": ["title of an EARLIER topic it builds on"]}]}',
        'Rules: 2 to 4 waves; 8 to 24 topics in learning order; every wave has 2 to 8 topics; no two topics about the same thing.',
        '"needs" lists the 0 to 3 earlier topics that must be learned first (any earlier topic, not only the one before it); '
        'a topic that starts something new needs nothing. Use the exact titles of topics that come BEFORE it in your list.',
    ]), num_predict=2500, timeout=600, temperature=0.4, num_ctx=12288)
    waves = [{'title': _str(w.get('title'), 80), 'result': _str(w.get('result'), 240)}
             for w in (o.get('waves') or []) if isinstance(w, dict) and w.get('title')][:4]
    if not waves:
        waves = [{'title': 'The course', 'result': ''}]
    seen, topics = set(), []
    for t in o.get('topics') or []:
        if not isinstance(t, dict):
            continue
        title = _str(t.get('title'), 100)
        key = re.sub(r'[^a-z0-9]+', ' ', title.lower()).strip()
        if not title or key in seen:
            continue
        seen.add(key)
        try:
            wave = int(t.get('wave') or 1)
        except (TypeError, ValueError):
            wave = 1
        needs = [_str(x, 100) for x in (t.get('needs') or []) if isinstance(x, str)] if isinstance(t.get('needs'), list) else []
        topics.append({'title': title, 'wave': min(max(wave, 1), len(waves)), 'needs': needs})
    if len(topics) < 3:
        raise llm.AIUnavailable('The outline had too few topics.')
    topics.sort(key=lambda t: t['wave'])  # stable: the order inside a wave stays
    topics = topics[:24]
    link_prerequisites(topics)
    return {'title': _str(o.get('title'), 100) or inp['course'], 'description': _str(o.get('description'), 400),
            'goal': _str(o.get('goal'), 240), 'waves': waves, 'topics': topics}


def _key(title):
    return re.sub(r'[^a-z0-9]+', ' ', (title or '').lower()).strip()


def link_prerequisites(topics):
    """The model's "needs" (titles) -> 'requires' (indexes of EARLIER topics), checked by the code:
    only a topic that comes before it (so there is never a loop), at most three, none twice.
    A topic with no needs needs nothing: it starts a strand of its own and is open from the start (nothing is made up)."""
    for i, t in enumerate(topics):
        earlier = {_key(x['title']): j for j, x in enumerate(topics[:i])}
        req = []
        for n in t.pop('needs', []) or []:
            k = _key(n)
            j = earlier.get(k)
            if j is None:   # a near miss: "Kotlin basics" for "Kotlin basics and syntax"
                j = next((jj for kk, jj in earlier.items() if k and (kk.startswith(k) or k.startswith(kk))), None)
            if j is not None and j not in req:
                req.append(j)
        t['requires'] = req[:3]
    return topics


def link_numbers(topics, links):
    """The linking pass's answer ({"links": [{"topic": 5, "needs": [1, 3]}]}, 1-based) -> 'requires' (0-based), checked:
    only earlier topics, at most three, none twice. A topic the answer leaves out needs nothing."""
    got = {}
    for l in links or []:
        if not isinstance(l, dict):
            continue
        try:
            n = int(l.get('topic'))
            needs = [int(x) for x in (l.get('needs') or []) if str(x).strip().lstrip('-').isdigit()]
        except (TypeError, ValueError):
            continue
        got[n] = [m - 1 for m in dict.fromkeys(needs) if 1 <= m < n]
    for i, t in enumerate(topics):
        t['requires'] = got.get(i + 1, [])[:3]
    return topics


def relink(topics, course):
    """The LINKING PASS: one call that works out which earlier topics each topic really builds on.
    Numbers, not titles (a small model keeps numbers straight). It is what makes the tree a tree and not a line."""
    lines = [f"{i}. [stage {t['wave']}] {t['title']}" for i, t in enumerate(topics, 1)]
    o = llm.ask_json(SYSTEM, '\n'.join([
        f'The topics of a study roadmap for "{course}", numbered in learning order, with their stage:', *lines, '',
        'For every topic, give the numbers of the EARLIER topics it truly builds on: the ones a student must know first because '
        'this topic uses them directly.',
        'Rules:',
        '- A topic can build on any earlier topic, also one from a much earlier stage.',
        '- Often a topic does NOT build on the topic just before it: two topics can be independent strands.',
        '- A topic that starts something new (a tool, a separate skill) builds on nothing: an empty list.',
        '- At most 3 numbers per topic, only numbers smaller than its own.',
        'Answer with JSON: {"links": [{"topic": 2, "needs": [1]}, {"topic": 3, "needs": []}]}',
    ]), num_predict=1800, timeout=600, temperature=0.2, num_ctx=8192)
    return link_numbers(topics, o.get('links'))


def details(inp, plan, wave_no):
    wave = plan['waves'][wave_no - 1]
    mine = [t for t in plan['topics'] if t['wave'] == wave_no]
    if not mine:
        return
    o = llm.ask_json(SYSTEM, '\n'.join([
        learner_text(inp)[:4000], '',
        f"Stage {wave_no}: {wave['title']}. At its end: {wave['result'] or 'not said'}.",
        'Its topics, in order:', *[f"- {t['title']}" for t in mine], '',
        'For EVERY topic above give 2 to 4 outcomes (what the student can do after it) and the minutes it needs.',
        'Answer with this JSON: {"topics": [{"title": "the same title", "outcomes": ["..."], "minutes": 90}]}',
    ]), num_predict=2500, timeout=600, temperature=0.3, num_ctx=12288)
    got = {re.sub(r'[^a-z0-9]+', ' ', _str(t.get('title'), 100).lower()).strip(): t
           for t in (o.get('topics') or []) if isinstance(t, dict)}
    for i, t in enumerate(mine):
        g = got.get(re.sub(r'[^a-z0-9]+', ' ', t['title'].lower()).strip())
        if g is None and i < len(o.get('topics') or []):
            g = o['topics'][i] if isinstance(o['topics'][i], dict) else None
        outs = [_str(x, 160) for x in (g or {}).get('outcomes') or [] if _str(x, 160)][:4]
        try:
            minutes = max(20, min(600, int((g or {}).get('minutes') or 90)))
        except (TypeError, ValueError):
            minutes = 90
        t['outcomes'] = outs or [f"Explain {t['title']} in your own words"]
        t['minutes'] = minutes


def start(app, code, about='', pdf_text='', level='', hours=5):
    """Create the roadmap row and build it in a background thread; returns its id."""
    from ..db import execute, query
    row = query('SELECT * FROM courses WHERE code = ?', (code,), one=True)
    name = (row['name'] if row else '') or code
    source = pdf_text.strip()[:SOURCE_CHARS] if pdf_text.strip() else course_source(code)
    rid = execute("INSERT INTO roadmaps (course_code, title, status, progress, hours_week, created_at) "
                  "VALUES (?, ?, 'building', 'Waiting for the model', ?, ?)", (code, name, int(hours or 5), now_iso()))
    inp = {'course': name, 'about': about, 'source': source, 'level': level, 'hours': hours}
    from ..db import demo_on
    threading.Thread(target=_build, args=(app, rid, inp, demo_on()), daemon=True).start()
    return rid


def _build(app, rid, inp, demo=False):
    from flask import g
    with app.app_context():
        g.force_demo = demo           # built into the same data it was asked from (the demo or the real data)
        build(rid, inp)


def build(rid, inp):
    """Outline, then each stage's outcomes, then save; in the caller's app context. Failure is written on the roadmap."""
    from ..db import execute

    def progress(text):
        execute('UPDATE roadmaps SET progress = ? WHERE id = ?', (text, rid))

    try:
        progress('Planning the outline')
        plan = outline(inp)
        progress(f"Outline ready: {len(plan['topics'])} topics in {len(plan['waves'])} stages")
        progress('Working out which topics build on which')
        try:
            relink(plan['topics'], inp['course'])
        except llm.AIUnavailable:
            pass                      # the outline's own "needs" stay
        for w in range(1, len(plan['waves']) + 1):
            progress(f"Writing stage {w} of {len(plan['waves'])}")
            details(inp, plan, w)
        save(rid, plan)
        return True
    except Exception as e:  # noqa: BLE001 - shown on the roadmap
        traceback.print_exc()
        execute("UPDATE roadmaps SET status = 'failed', error = ? WHERE id = ?", (str(e)[:300], rid))
        return False


def save(rid, plan):
    from ..db import execute
    for pos, t in enumerate(plan['topics'], 1):
        execute('INSERT INTO topics (roadmap_id, wave, wave_title, position, title, outcomes, minutes, requires) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (rid, t['wave'], plan['waves'][t['wave'] - 1]['title'], pos, t['title'],
                 json.dumps([{'text': o, 'done': False} for o in t.get('outcomes', [])]), t.get('minutes', 90),
                 json.dumps([j + 1 for j in t.get('requires', [])])))
    execute("UPDATE roadmaps SET title = ?, description = ?, goal = ?, status = 'ready', progress = 'Ready' WHERE id = ?",
            (plan['title'], plan['description'], plan.get('goal', ''), rid))


# ------------------------------------------------------------------ prerequisites: what is locked, and the tree

def unlocked(topic, done_positions):
    """A topic is open when every topic it requires is done."""
    return all(p in done_positions for p in json.loads(topic['requires'] or '[]'))


def tree(topics, goal):
    """The layout of the tree, top-down: one band per stage (its heading, then its topics side by side, wrapping into more
    lines), lines running down from each required topic to the topics it unlocks through a wide gap between the stages, and
    the final goal at the bottom, reached from the topics nothing else builds on. Coordinates in px, for an SVG behind HTML
    nodes. Nothing is cut off at the side: a stage with many topics wraps."""
    width, node_w, node_h, gap_x, line_gap, stage_gap, head_h, pad, per_line = 1060, 220, 58, 28, 46, 72, 28, 14, 4
    stages = sorted({t['wave'] for t in topics})
    done = {t['position'] for t in topics if t['done']}
    nodes, at, columns = [], {}, []
    y = pad
    for wave in stages:
        mine = [t for t in topics if t['wave'] == wave]
        columns.append({'x': pad, 'y': y, 'label': f"Stage {wave} · {mine[0]['wave_title']}"})
        y += head_h
        for k in range(0, len(mine), per_line):
            line = mine[k:k + per_line]
            line_w = len(line) * node_w + (len(line) - 1) * gap_x
            x0 = (width - line_w) / 2                         # each line centred: the tree reads from the middle
            for i, t in enumerate(line):
                x = x0 + i * (node_w + gap_x)
                state = 'done' if t['done'] else 'open' if unlocked(t, done) else 'locked'
                needs = [p for p in json.loads(t['requires'] or '[]')]
                nodes.append({'id': t['id'], 'pos': t['position'], 'title': t['title'], 'x': x, 'y': y, 'state': state,
                              'needs': needs})
                at[t['position']] = (x, y)
            y += node_h + line_gap
        y += stage_gap - line_gap
    gx, gy = (width - node_w) / 2, y
    height = gy + node_h + pad
    needed = {p for n in nodes for p in n['needs']}
    last_stage = stages[-1] if stages else None
    wave_of = {t['position']: t['wave'] for t in topics}
    edges = []
    for n in nodes:
        for p in n['needs']:
            if p in at:
                (x1, y1), (x2, y2) = at[p], (n['x'], n['y'])
                edges.append({'d': _curve(x1, y1, x2, y2, node_w, node_h), 'state': n['state'], 'from': p, 'to': n['pos']})
    for n in nodes:
        # the ends of the last stage lead to the goal (an earlier dead end would draw a line across the whole map)
        if n['pos'] not in needed and wave_of[n['pos']] == last_stage:
            edges.append({'d': _curve(n['x'], n['y'], gx, gy, node_w, node_h), 'state': 'goal', 'from': n['pos'], 'to': 'goal'})
    return {'nodes': nodes, 'edges': edges, 'columns': columns, 'width': width, 'height': height,
            'goal': {'x': gx, 'y': gy, 'text': goal, 'reached': bool(topics) and len(done) == len(topics)},
            'node_w': node_w, 'node_h': node_h}


def _curve(x1, y1, x2, y2, w, h):
    """A line from one topic (top-left x1, y1) to another (x2, y2): down from the bottom middle to the top middle; two topics
    on the same line join side to side."""
    if abs(y1 - y2) < 1:
        a, b = (x1 + w, x2) if x2 > x1 else (x1, x2 + w)
        ym, lift = y1 + h / 2, 18
        return f'M {a} {ym} C {a} {ym - lift}, {b} {ym - lift}, {b} {ym}'
    sx, sy, ex, ey = x1 + w / 2, y1 + h, x2 + w / 2, y2
    mid = (sy + ey) / 2
    return f'M {sx} {sy} C {sx} {mid}, {ex} {mid}, {ex} {ey}'
