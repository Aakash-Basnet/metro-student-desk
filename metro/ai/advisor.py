"""THE REGISTRATION ADVISOR: which courses to sign up for next semester, before the signup closes.

Metropolia's problem: students who miss a signup or pick courses that do not move their degree forward graduate late. The
student's study plan (PSP) lists courses, but not all of them are offered, and choosing from the offering is left to the
student.

How it works (the code decides what is possible and checks the answer; the model chooses and explains):
1. The code checks every implementation against the rules the school's own system checks: the signup window, the
   prerequisites, seats, a clash with what the student is already enrolled in, the teaching language, whether it is in the
   study plan. Each one becomes possible (with notes) or not possible (with the reason).
2. The local model chooses from the possible ones: the modules that lack the most credits, the signups that close first,
   a sensible load. It gives a reason for each pick.
3. The code checks the model's answer: only possible courses, no clash between the picks, not over the credit room. A wrong
   answer falls back to a plain-rules choice, and the page says so.
It only advises: the student registers in OMA. It never schedules hours or follows up: that is not its job.

Until Metropolia allows reading OMA, it runs on the OMA mock (metro/oma_demo.py).
"""
import json

from .. import clock, oma_demo
from ..db import set_setting, setting
from . import llm

LOAD = 30            # credits a semester: the pace of a 240-credit degree in four years

SYSTEM = '''You are the course registration advisor of a Metropolia student. You get the courses the student CAN register for
next semester (already checked against the rules) and the student's situation. Choose the best set and explain each choice.
Rules:
1. Choose only from the given course codes. Never invent a course.
2. Prefer courses for the modules that lack the most credits, and signups that close soonest.
3. Do not choose two courses that clash (the "clashes_with" field). Fill the credit room as fully as you can without going over
   it: leaving room unused delays graduation.
4. A reason is one short sentence for this student (which module it fills, what it builds on, when the signup closes).
   Use course names, not codes. A course the student finishes this semester is NOT completed yet: say "finishing this semester".
Answer with JSON: {"picks": [{"code": "...", "reason": "..."}], "summary": "one sentence"}'''


def _overlap(a, b):
    return a[0] == b[0] and a[1] < b[2] and b[1] < a[2]


def _clash(x, y):
    return any(_overlap(s, t) for s in x['slots'] for t in y['slots'])


def check(today=None):
    """Every implementation of the offering with its verdict: {'possible': [...], 'not_possible': [...], 'already': [...]}."""
    today = today or clock.today()
    rec = oma_demo.record()
    offers = oma_demo.offerings(today)
    already = [o for o in offers if o['already']]
    gap = {m['key']: m['missing'] for m in rec['modules']}
    possible, not_possible = [], []
    for o in offers:
        if o['already']:
            continue
        why, notes = [], []
        if o['code'] in rec['passed']:
            why.append('already passed')
        if o['closes'] < today:
            why.append(f"signup closed on {o['closes'].strftime('%a %d %b')}")
        elif o['opens'] > today:
            why.append(f"signup opens on {o['opens'].strftime('%a %d %b')}")
        for need in o['needs']:
            if need.endswith('cr'):
                if rec['credits'] < int(need[:-2]):
                    why.append(f"needs {need[:-2]} credits first (you have {rec['credits']})")
            elif need in rec['running']:
                notes.append(f"builds on {rec['names'][need]}, which you finish this semester")
            elif need not in rec['passed']:
                why.append(f'needs {need} first')
        taken, _, cap = o['seats'].partition('/')
        if cap and taken == cap:
            why.append(f"full ({o['seats']} seats)")
        for a in already:
            if _clash(o, a):
                why.append(f"clashes with {a['name']}, which you are already {a['already']} in")
        if o['language'] != rec['language']:
            if o['language'].lower() in o['name'].lower():      # a course of that language is taught in it: fine
                notes.append(f"taught in {o['language']}")
            else:
                why.append(f"taught in {o['language']} only")
        if not o['in_plan']:
            notes.append('not in your study plan: it counts as an elective only with your PSP advisor\'s approval')
        if gap.get(o['module_key'], 0) <= 0:
            why.append(f"{o['module']} has no credits missing")
        item = {**o, 'closes_in': (o['closes'] - today).days, 'gap': gap.get(o['module_key'], 0), 'notes': notes, 'why': why}
        (not_possible if why else possible).append(item)
    for p in possible:
        p['clashes_with'] = [q['code'] for q in possible if q is not p and _clash(p, q)]
    room = max(0, LOAD - sum(a['credits'] for a in already))
    return {'possible': possible, 'not_possible': not_possible, 'already': already, 'room': room, 'record': rec}


def validate(picks, c):
    """The model's picks, checked by the code: known and possible, no clash between them, within the credit room."""
    by_code = {p['code']: p for p in c['possible']}
    out, used = [], 0
    for pick in picks:
        p = by_code.get(str(pick.get('code', '')).strip())
        if not p or any(x['code'] == p['code'] for x in out):
            continue
        if any(_clash(p, x) for x in out) or used + p['credits'] > c['room']:
            continue
        out.append({**p, 'reason': _names(str(pick.get('reason') or '').strip()[:240], c)})
        used += p['credits']
    return out


def _names(text, c):
    """Course codes in the model's sentence become names; a running course is never called completed."""
    import re
    names = {**c['record']['names'], **{p['code']: p['name'] for p in c['possible'] + c['not_possible'] + c['already']}}
    text = re.sub(r'\(?\b(TX00[A-Z]{2}\d{2})\b\)?', lambda m: names.get(m.group(1), m.group(0)), text)
    for code in c['record']['running']:
        n = names.get(code, '')
        if n:
            text = re.sub(rf'\b(a )?(completed|finished|passed) (prerequisite )?\(?{re.escape(n)}\)?', f'{n} (finishing this semester)',
                          text, flags=re.I)
    return text


def _fill(picks, c):
    """The most credits the room allows (so the year reaches 55 where it can), keeping as many of the chosen picks as fit.
    Every set of possible courses without a clash is tried (a semester's offering is small); ties keep more of the chosen
    picks, then the bigger module gaps and the signups that close first. -> (picks, codes swapped out)"""
    from itertools import combinations
    pool = sorted(c['possible'], key=lambda p: (-p['gap'], p['closes_in'], p['code']))[:16]
    chosen = {p['code'] for p in picks}
    best, best_key = [], None
    for n in range(len(pool) + 1):
        for combo in combinations(pool, n):
            total = sum(p['credits'] for p in combo)
            if total > c['room'] or any(_clash(a, b) for a, b in combinations(combo, 2)):
                continue
            key = (total, sum(p['code'] in chosen for p in combo), sum(p['gap'] for p in combo), -sum(p['closes_in'] for p in combo))
            if best_key is None or key > best_key:
                best, best_key = list(combo), key
    if sum(p['credits'] for p in best) <= sum(p['credits'] for p in picks):
        return picks, set()                    # the choice already fills as much as possible: it stays as it is
    kept = {p['code']: p for p in picks}
    out = [kept.get(p['code']) or {**p, 'reason': f"Added by the check to fill the credit room: {p['module']} still lacks {p['gap']} cr.",
                                   'added': True} for p in best]
    order = [p['code'] for p in picks]         # the model's order first, then what the check added
    out.sort(key=lambda p: (order.index(p['code']) if p['code'] in order else len(order)))
    return out, chosen - {p['code'] for p in best}


def by_rules(c):
    """The plain-rules choice: the biggest module gaps first, then the signup that closes first; no clash, within the room."""
    order = sorted(c['possible'], key=lambda p: (-p['gap'], p['closes_in'], p['code']))
    picks = [{'code': p['code'], 'reason': f"{p['module']}: {p['gap']} cr still missing; signup closes "
                                         f"{p['closes'].strftime('%a %d %b')}."} for p in order]
    return validate(picks, c)


def _prompt(c):
    rec = c['record']
    lines = [f"Credit room next semester: {c['room']} cr (already: " +
             ', '.join(f"{a['name']} {a['credits']} cr ({a['already']})" for a in c['already']) + ').',
             'Credits still missing per module: ' + ', '.join(f"{m['name']} {m['missing']}" for m in rec['modules']) + '.',
             f"Fill the room exactly if the credits allow it (for {c['room']} cr: e.g. " + ' + '.join(['5'] * (c['room'] // 5)) +
             '): every credit short of the room leaves the year short of 55.' if c['room'] % 5 == 0 and c['room'] else
             f"Fill the room as fully as the credits allow.",
             'Courses the student can register for:']
    for p in c['possible']:
        lines.append(json.dumps({'code': p['code'], 'name': p['name'], 'credits': p['credits'], 'module': p['module'],
                                 'module_missing': p['gap'], 'signup_closes_in_days': p['closes_in'],
                                 'clashes_with': p['clashes_with'], 'notes': p['notes']}, ensure_ascii=False))
    return '\n'.join(lines)


def advise(use_ai=True, today=None):
    """The advice, made now: picks with reasons and checks, the courses not possible with why, and who chose."""
    today = today or clock.today()
    c = check(today)
    made_by, summary, picks = 'code', '', []
    if use_ai and c['possible']:
        try:
            out = llm.ask_json(SYSTEM, _prompt(c), num_predict=700, timeout=180)
            picks = validate(out.get('picks') or [], c)
            summary = str(out.get('summary') or '').strip()[:300]
            made_by = 'ai' if picks else 'code'
        except llm.AIUnavailable:
            picks = []
    if not picks:
        picks, summary = by_rules(c), ''
    # the check completes the choice: the most credits the room allows, so the year reaches 55 where it can (measured
    # 2026-12-03: the model picked a 3-credit course, 18 of 20 cr, and the year ended 2 short)
    picks, swapped = _fill(picks, c)
    if swapped:                                  # the model's sentence named a course that is no longer picked
        gone = ', '.join(p['name'] for p in c['possible'] if p['code'] in swapped)
        summary = f"The check swapped out {gone} for courses that fill the credit room."
    for p in picks:
        checks = [f"signup open until {p['closes'].strftime('%a %d %b')} ({p['closes_in']} days)",
                  'prerequisites met' if p['needs'] else 'no prerequisites',
                  f"seats {p['seats']}" if p['seats'] else '', 'no clash with your other courses'] + p['notes']
        p['checks'] = [x for x in checks if x]
        if not p.get('reason'):
            p['reason'] = f"{p['module']}: {p['gap']} cr still missing."
    picked = {p['code'] for p in picks}
    skipped = [{'code': p['code'], 'name': p['name'], 'why': 'possible, but ' +
                ('swapped out by the check, so the credit room is filled' if p['code'] in swapped
                 else 'it clashes with ' + ', '.join(q['name'] for q in picks if _clash(p, q)) if any(_clash(p, q) for q in picks)
                 else 'there is no credit room left' if sum(q['credits'] for q in picks) + p['credits'] > c['room']
                 else 'lower priority this time')} for p in c['possible'] if p['code'] not in picked]
    result = {
        'date': today.isoformat(), 'made_by': made_by, 'summary': summary, 'room': c['room'],
        'total': sum(p['credits'] for p in picks),
        'already': [{'code': a['code'], 'name': a['name'], 'credits': a['credits'], 'status': a['already']} for a in c['already']],
        'picks': [{k: p[k] for k in ('code', 'name', 'credits', 'module', 'reason', 'checks', 'language')}
                  | {'closes': p['closes'].strftime('%a %d %b'), 'added': bool(p.get('added'))} for p in picks],
        'skipped': skipped,
        'not_possible': [{'code': p['code'], 'name': p['name'], 'why': '; '.join(p['why'])} for p in c['not_possible']],
        'pace': oma_demo.pace(today, picks=sum(p['credits'] for p in picks)),
    }
    set_setting('reg_advice', result)
    return result


def latest(today=None):
    """Today's advice if it was made today, else None (the page asks for a new one)."""
    today = today or clock.today()
    r = setting('reg_advice')
    return r if r and r.get('date') == today.isoformat() else None
