"""THE ASSISTANT'S TEST SET: fixed questions on the demo data, run through the whole assistant (the local model, the tools and
the code's checks). Each question says which tool it should use and words its answer must contain, or that it must be refused
because the sources do not cover it. `flask --app demo ai-eval` runs it on a copy of the demo database, so the actions in it
(a reminder, a note, a hand-in) change nothing.
"""
import json
import os
import statistics
import time

EVAL_FILE = os.path.join(os.path.dirname(__file__), 'eval_assistant.json')


def load(path=EVAL_FILE):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _card_text(cards):
    out = []
    for c in cards or []:
        out += [str(c.get('title') or ''), str(c.get('text') or '')]
        for g in c.get('groups') or []:
            out.append(str(g.get('label') or ''))
            for it in g.get('items') or []:
                out += [str(it.get(k) or '') for k in ('title', 'sub', 'right', 'tag')]
    return ' '.join(out)


def score(case, reply):
    """(passed, why) for one question and the assistant's reply."""
    answer = reply.get('answer') or ''
    if case.get('refuse'):
        from .bot import NOT_VERIFIED
        if not NOT_VERIFIED.search(answer):
            return False, 'answered instead of saying it could not verify'
        if reply.get('sources'):
            return False, 'refused but still cited sources'
        return True, ''
    tools = reply.get('tools') or []
    if case.get('tool') and case['tool'] not in tools:
        return False, f"used {', '.join(tools) or 'no tool'}, not {case['tool']}"
    text = f'{answer} {_card_text(reply.get("cards"))}'.lower()
    if not any(e.lower() in text for e in case['expect']):
        return False, f"the answer lacks {' / '.join(case['expect'])}"
    if case.get('lead') and not any(e.lower() in answer.lower() for e in case['lead']):
        return False, f"the first line lacks {' / '.join(case['lead'])}"      # the card may be right while the sentence is not
    if case.get('cites') and not reply.get('sources'):
        return False, 'no source cited'
    return True, ''


def run(cases=None, progress=None):
    """Every question on its own (a cleared chat), through bot.reply. -> {'kinds': {...}, 'rows': [...], 'total', 'passed', ...}"""
    from ..db import execute
    from . import bot
    cases = cases if cases is not None else load()
    rows = []
    for case in cases:
        execute('DELETE FROM chat')
        t0 = time.time()
        try:
            reply = bot.reply(case['q'])
        except Exception as e:  # noqa: BLE001 - a failure is a result too
            reply = {'answer': f'error: {e}'}
        secs = round(time.time() - t0, 1)
        ok, why = score(case, reply)
        rows.append({'kind': case['kind'], 'q': case['q'], 'ok': ok, 'why': why, 'seconds': secs,
                     'answer': (reply.get('answer') or '')[:300], 'tools': reply.get('tools') or []})
        if progress:
            progress(rows[-1])
    kinds = {}
    for r in rows:
        k = kinds.setdefault(r['kind'], {'passed': 0, 'total': 0, 'seconds': []})
        k['total'] += 1
        k['passed'] += r['ok']
        k['seconds'].append(r['seconds'])
    for k in kinds.values():
        k['median_seconds'] = round(statistics.median(k.pop('seconds')), 1)
    return {'kinds': kinds, 'rows': rows, 'total': len(rows), 'passed': sum(r['ok'] for r in rows),
            'median_seconds': round(statistics.median([r['seconds'] for r in rows]), 1) if rows else 0}
