"""EVALUATION: does the right page come back? Labelled questions (eval_set.json on the real pages, eval_demo.json on the
demo pages), each with the page(s) that answer it.

For keyword-only, vector-only and hybrid retrieval:
- Recall@3: the share of questions whose expected page is among the first three pages returned.
- MRR: the mean of 1 / (the rank of the first expected page), 0 when it is not in the first ten.
The result is saved with the settings it ran with, so a change to chunking or fusion can be compared with the last run.
"""
import json
import os
import threading
import time
import traceback

from ..db import now_iso, set_setting, setting
from . import chunking, embeddings, search

EVAL_FILE = os.path.join(os.path.dirname(__file__), 'eval_set.json')         # labelled on Metropolia's real pages
DEMO_FILE = os.path.join(os.path.dirname(__file__), 'eval_demo.json')        # the same questions, on the demo pages
# two more sets on Metropolia's real pages: 'more' was written before the search was tuned and used to choose its settings
# with the main set; 'test' was written after and kept untouched until the settings were chosen, to check them
SETS = {'more': os.path.join(os.path.dirname(__file__), 'eval_more.json'),
        'test': os.path.join(os.path.dirname(__file__), 'eval_test.json')}


def load(path=None):
    """The answer key for what is searched now: Metropolia's real pages behind the login, else the demo pages (their
    addresses differ, so one key scores the other as all wrong)."""
    if path is None:
        from .sources import in_use
        path = EVAL_FILE if in_use() else DEMO_FILE
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _hit(url, expected):
    return any(e in url for e in expected)


def readable(questions):
    """The questions whose answer page is in the index and may be used now, and the rest (their page is not read yet,
    or not kept up to date): a page that was never read cannot be found, so it is not counted as a miss."""
    from ..db import query
    ok = search.usable()
    urls = [r['url'] for r in query('SELECT url, source, fetched_at FROM kb_documents') if ok(r['source'], r['fetched_at'])]
    have = [q for q in questions if any(_hit(u, q['expect']) for u in urls)]
    return have, [q for q in questions if q not in have]


MODES = ('keyword', 'vector', 'hybrid', 'rerank', 'hyde')


def run(questions=None, k=3, modes=MODES, progress=None, save=True):
    questions = questions if questions is not None else load()
    asked, unread = readable(questions)
    result = {'at': now_iso(), 'k': k, 'questions': len(asked), 'unread': [q['q'] for q in unread], 'methods': {}, 'rows': [],
              'config': {'chunk_words': chunking.TARGET_WORDS, 'overlap_words': chunking.OVERLAP_WORDS, 'rrf_k': search.RRF_K,
                         'embed_model': embeddings.model() if embeddings.available() else None}}
    rows = {q['q']: {'q': q['q'], 'expect': q['expect']} for q in asked}
    for mode in modes:
        if mode in ('rerank', 'hyde'):
            from ..ai import llm
            if not llm.ready():
                result['methods'][mode] = {'skipped': 'needs the local model'}
                continue
        if mode == 'vector' and not embeddings.available():
            result['methods'][mode] = {'skipped': f'needs the embedding model ({embeddings.model()}) in Ollama'}
            continue
        hits, rr, used = 0, 0.0, mode
        t0 = time.time()
        for i, q in enumerate(asked, 1):
            if progress:
                progress(mode, i, len(asked))
            urls, used = search.ranked_documents(q['q'], mode, k=10)
            rank = next((i for i, u in enumerate(urls, 1) if _hit(u, q['expect'])), None)
            if rank and rank <= k:
                hits += 1
            rr += 1.0 / rank if rank else 0.0
            rows[q['q']][mode] = rank
        result['methods'][mode] = {'recall': hits, 'recall_pct': round(100 * hits / max(1, len(asked))),
                                   'mrr': round(rr / max(1, len(asked)), 3), 'ran_as': used,
                                   'seconds_per_question': round((time.time() - t0) / max(1, len(asked)), 2)}
    result['rows'] = list(rows.values())
    if save:                                   # the page shows the main set's last run
        set_setting('kb_eval', result)
    return result


# ------------------------------------------------------------------ from the page: in the background, with its progress
# (with the local AI, "+ rerank" and "+ HyDE" ask the model once per question: a few minutes in all)

_running = threading.Lock()
NAMES = {'keyword': 'Keyword', 'vector': 'Semantic', 'hybrid': 'Hybrid', 'rerank': '+ rerank', 'hyde': '+ HyDE'}


def progress_state():
    p = setting('kb_eval_progress') or {'running': False}
    if p.get('running') and not _running.locked():          # saved by an app that has stopped since
        return {'running': False}
    return p


def start(app):
    """Runs the evaluation in a thread on the data the page shows now. False when one already runs."""
    if not _running.acquire(blocking=False):
        return False
    from flask import g
    from ..db import demo_on
    demo = demo_on()

    def work():
        try:
            with app.app_context():
                g.force_demo, g.real_only = demo, not demo       # the same data as the page that started it
                set_setting('kb_eval_progress', {'running': True, 'step': 'Starting', 'done': 0, 'total': 0})

                def step(mode, done, total):
                    set_setting('kb_eval_progress', {'running': True, 'step': NAMES.get(mode, mode), 'done': done, 'total': total})
                run(progress=step)
                set_setting('kb_eval_progress', {'running': False})
        except Exception:  # noqa: BLE001 - shown on the page
            with app.app_context():
                g.force_demo, g.real_only = demo, not demo
                set_setting('kb_eval_progress', {'running': False, 'error': traceback.format_exc(limit=2)[-300:]})
        finally:
            _running.release()

    threading.Thread(target=work, daemon=True, name='metro-eval').start()
    return True


def last():
    return setting('kb_eval')
