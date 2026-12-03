"""EVALUATION: does the right page come back? Labelled questions (eval_set.json on the real pages, eval_demo.json on the
demo pages), each with the page(s) that answer it.

For keyword-only, vector-only and hybrid retrieval:
- Recall@3: the share of questions whose expected page is among the first three pages returned.
- MRR: the mean of 1 / (the rank of the first expected page), 0 when it is not in the first ten.
The result is saved with the settings it ran with, so a change to chunking or fusion can be compared with the last run.
"""
import json
import os
import time

from ..db import now_iso, set_setting, setting
from . import chunking, embeddings, search

EVAL_FILE = os.path.join(os.path.dirname(__file__), 'eval_set.json')         # labelled on Metropolia's real pages
DEMO_FILE = os.path.join(os.path.dirname(__file__), 'eval_demo.json')        # the same questions, on the demo pages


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


def run(questions=None, k=3, modes=('keyword', 'vector', 'hybrid', 'rerank', 'hyde')):
    questions = questions if questions is not None else load()
    result = {'at': now_iso(), 'k': k, 'questions': len(questions), 'methods': {}, 'rows': [],
              'config': {'chunk_words': chunking.TARGET_WORDS, 'overlap_words': chunking.OVERLAP_WORDS, 'rrf_k': search.RRF_K,
                         'embed_model': embeddings.model() if embeddings.available() else None}}
    rows = {q['q']: {'q': q['q'], 'expect': q['expect']} for q in questions}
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
        for q in questions:
            urls, used = search.ranked_documents(q['q'], mode, k=10)
            rank = next((i for i, u in enumerate(urls, 1) if _hit(u, q['expect'])), None)
            if rank and rank <= k:
                hits += 1
            rr += 1.0 / rank if rank else 0.0
            rows[q['q']][mode] = rank
        result['methods'][mode] = {'recall': hits, 'recall_pct': round(100 * hits / max(1, len(questions))),
                                   'mrr': round(rr / max(1, len(questions)), 3), 'ran_as': used,
                                   'seconds_per_question': round((time.time() - t0) / max(1, len(questions)), 2)}
    result['rows'] = list(rows.values())
    set_setting('kb_eval', result)
    return result


def last():
    return setting('kb_eval')
