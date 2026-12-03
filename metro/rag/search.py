"""RETRIEVAL: keyword search, vector search, and the two merged by reciprocal rank fusion (RRF).

Keyword (SQLite FTS5, BM25): exact words, course codes, room numbers, acronyms ("OMA", "MPA1010").
Vector (embeddings, cosine): the meaning, when the words differ ("I can't concentrate" -> the study psychologist).
RRF merges the two by rank, not by score: a BM25 score and a cosine similarity are not on the same scale.
"""
import json
import re
import threading

import faiss
import numpy as np

from .. import clock
from ..db import query, setting
from . import embeddings

# The fusion: chosen on two labelled sets (58 questions) and checked on a third, untouched one (24): see DEVELOPMENT.md.
RRF_K = 10               # small: first place in one search counts more than tenth place in two
CANDIDATES = 20          # passages kept after the fusion
POOL = 60                # passages asked of each search before the fusion (many are of the same page)
WEIGHTS = {'keyword': 0.5, 'vector': 1.0, 'hyde': 1.0, 'card': 0.5, 'rerank': 1.0}   # each search's vote in the fusion
PER_DOCUMENT = 2         # at most this many chunks of one page in the answer, so the sources vary
MIN_COSINE = 0.45        # a signal, not a calibrated probability: below it a vector match alone is weak
MIN_COVERAGE = 0.34      # the share of the question's words the best chunk has, for a keyword-only match
STALE_AFTER = __import__('datetime').timedelta(days=7)   # a page of Metropolia's not refreshed for a week is left out

STOP = set('''a an and are as at be been but by can could do does did for from had has have how i if in into is it its me my of on or
our so that the their them then there these they this to was we were what when where which who why will with would you your
please tell about get got need want find know any some there's what's i'm im should shall may might also just than'''.split())


def terms(q):
    words = re.findall(r'\w+', q.lower())
    return [w for w in dict.fromkeys(words) if w not in STOP and (len(w) > 1 or w.isdigit())]


def match_expr(q):
    """The FTS5 query: every meaningful word, quoted (no FTS syntax from the user gets through), any of them may match."""
    return ' OR '.join('"' + t.replace('"', '') + '"' for t in terms(q))


def keyword(q, k=CANDIDATES, source=None):
    expr = match_expr(q)
    if not expr:
        return []
    sql = ('SELECT f.rowid AS id, bm25(kb_fts, 4.0, 2.0, 1.0) AS score FROM kb_fts f '
           'JOIN kb_chunks c ON c.id = f.rowid JOIN kb_documents d ON d.id = c.document_id WHERE kb_fts MATCH ?')
    args = [expr]
    if source:
        sql += ' AND d.source = ?'
        args.append(source)
    sql += ' ORDER BY score LIMIT ?'
    args.append(k)
    return [(r['id'], -r['score']) for r in query(sql, args)]   # bm25(): lower is better


# ------------------------------------------------------------------ vectors: a FAISS index, saved next to the database
# The architecture guide's vector store: FAISS, built from the chunk embeddings, saved to a file and reloaded. The chunk ids are
# the index's own ids (IndexIDMap2); the text and metadata stay in SQLite. The file is rebuilt when the chunks change
# (kb_version) or the embedding model does, so the index and the embeddings always match.

_cache = {'key': None, 'index': None, 'sources': {}}
_lock = threading.Lock()


def engine():
    """What the vector search runs on, for the Helpdesk page."""
    return 'FAISS IndexFlatIP (exact inner product, saved to disk)'


def index_path():
    from ..db import db_path
    return db_path() + '.faiss'                 # the demo and the real data each keep their own


def _key():
    return {'kb_version': setting('kb_version', 0) or 0, 'model': embeddings.model()}


def _rows():
    return query('SELECT c.id, c.embedding, d.source FROM kb_chunks c JOIN kb_documents d ON d.id = c.document_id '
                 'WHERE c.embedding IS NOT NULL AND c.embed_model = ? ORDER BY c.id', (embeddings.model(),))


def build_index(rows):
    """A FAISS index of normalised vectors (inner product = cosine), keyed by chunk id. None when there are no vectors."""
    if not rows:
        return None
    mat = np.array([embeddings.unpack(r['embedding']) for r in rows], dtype='float32')
    index = faiss.IndexIDMap2(faiss.IndexFlatIP(mat.shape[1]))
    index.add_with_ids(mat, np.array([r['id'] for r in rows], dtype='int64'))
    return index


def _load_or_build(key):
    """The saved index when it matches the chunks and the model; else built again from SQLite and saved."""
    path = index_path()
    try:
        with open(path + '.json', encoding='utf-8') as f:
            if json.load(f) == key:
                return faiss.read_index(path), 'loaded'
    except (OSError, ValueError, RuntimeError):
        pass
    index = build_index(_rows())
    if index is not None:
        try:
            faiss.write_index(index, path)
            with open(path + '.json', 'w', encoding='utf-8') as f:
                json.dump(key, f)
        except (OSError, RuntimeError):
            pass                                # a read-only folder: the index still works from memory
    return index, 'built'


def _vectors():
    from ..db import db_path
    key = _key()
    with _lock:
        if _cache['key'] != (db_path(), key):
            index, _ = _load_or_build(key)
            sources = {r['id']: r['source'] for r in query(
                'SELECT c.id, d.source FROM kb_chunks c JOIN kb_documents d ON d.id = c.document_id '
                'WHERE c.embedding IS NOT NULL AND c.embed_model = ?', (embeddings.model(),))}
            _cache.update(key=(db_path(), key), index=index, sources=sources)
        return _cache['index'], _cache['sources']


def vector(q, k=CANDIDATES, source=None, qvec=None):
    """[(chunk id, cosine)] from the FAISS index; empty when there is no embedding model or no vectors yet."""
    index, sources = _vectors()
    if index is None or index.ntotal == 0:
        return []
    if qvec is None:
        if not embeddings.available():
            return []
        qvec = embeddings.embed([q])[0]
    found = k * 4 if source else k              # a source filter is applied after: ask for more
    sims, ids = index.search(np.array([qvec], dtype='float32'), min(found, index.ntotal))
    scored = [(int(i), float(sim)) for sim, i in zip(sims[0], ids[0]) if i >= 0 and (not source or sources.get(int(i)) == source)]
    return scored[:k]


_cards = {'key': None, 'first': [], 'matrix': None}


def cards(q=None, k=30, qvec=None):
    """The page cards nearest the question (title and headings, one vector a page) -> [first passage id of each page]."""
    from ..db import db_path
    key = (db_path(), setting('kb_version', 0) or 0, embeddings.model())
    with _lock:
        if _cards['key'] != key:
            rows = query('SELECT d.id, d.card, MIN(c.id) AS first FROM kb_documents d JOIN kb_chunks c ON c.document_id = d.id '
                         'WHERE d.card IS NOT NULL AND d.card_model = ? GROUP BY d.id', (embeddings.model(),))
            _cards.update(key=key, first=[r['first'] for r in rows],
                          matrix=np.array([embeddings.unpack(r['card']) for r in rows], dtype='float32') if rows else None)
    if _cards['matrix'] is None:
        return []
    if qvec is None:
        qvec = embeddings.embed([q])[0]
    sims = _cards['matrix'] @ np.array(qvec, dtype='float32')
    return [_cards['first'][i] for i in np.argsort(-sims)[:k]]


def rrf(rankings, k=None, weights=None):
    """RRF(d) = sum over the searches of weight / (k + rank of d in that search)."""
    k = RRF_K if k is None else k
    scores = {}
    for i, ranking in enumerate(rankings):
        w = weights[i] if weights else 1.0
        for rank, cid in enumerate(ranking, start=1):
            scores[cid] = scores.get(cid, 0.0) + w / (k + rank)
    return sorted(scores, key=scores.get, reverse=True), scores


def chunks_by_id(ids):
    if not ids:
        return {}
    rows = query(f"SELECT c.id, c.heading, c.text, c.chunk_index, d.id AS document_id, d.title, d.url, d.source, d.category, "
                 f"d.fetched_at FROM kb_chunks c JOIN kb_documents d ON d.id = c.document_id WHERE c.id IN ({','.join('?' * len(ids))})",
                 list(ids))
    return {r['id']: dict(r) for r in rows}


def unknown(q):
    """The question's words that appear nowhere in the index ("resit" when no page mentions resits)."""
    out = []
    for t in terms(q):
        if not query('SELECT 1 FROM kb_fts WHERE kb_fts MATCH ? LIMIT 1', ['"' + t.replace('"', '') + '"']):
            out.append(t)
    return out


def coverage(q, chunk):
    ts = terms(q)
    if not ts:
        return 0.0
    hay = f"{chunk['title']} {chunk['heading']} {chunk['text']}".lower()
    stem = lambda t: t if len(t) <= 5 else t[:max(5, len(t) - 3)]  # noqa: E731 - "registering" finds "registration"
    return sum(1 for t in ts if stem(t) in hay) / len(ts)


RERANK_TOP = 15


def rerank(q, chunks):
    """The local model reads the fused top passages and says which ones answer the question, best first (numbers back).
    Those come first, in its order; the rest keep the fused order. Any trouble: the fused order stays."""
    from ..ai import llm
    lines = [f"{i}. {c['title']}{' — ' + c['heading'] if c['heading'] else ''}: {' '.join(c['text'].split())[:280]}"
             for i, c in enumerate(chunks, 1)]
    try:
        out = llm.ask_json('You judge search results for a university student. JSON only.', '\n'.join([
            f'Question: {q}', '', 'Passages:', *lines, '',
            'Which passages actually help answer the question? Give their numbers, the most useful first. '
            'Leave out passages that only share words with the question.',
            'Answer with JSON: {"best": [3, 1]}']), num_predict=120, timeout=60, temperature=0)
        best = [int(x) for x in out.get('best') or [] if str(x).isdigit() and 1 <= int(x) <= len(chunks)]
    except (llm.AIUnavailable, ValueError, TypeError):
        return chunks
    order = list(dict.fromkeys(best)) + [i for i in range(1, len(chunks) + 1) if i not in best]
    return [chunks[i - 1] for i in order]


def hypothetical(q):
    """HyDE: a short passage the model imagines would answer the question, in a student guide's words. It is ONLY used to
    search (it bridges "overwhelmed" to "support, someone to listen"); it is never shown and never cited."""
    from ..ai import llm
    try:
        out = llm.ask_json('You write short passages for a university student guide. JSON only.', '\n'.join([
            f'Question of a student: {q}',
            "Write the passage of a university's student guide that would answer it, in 2 to 3 sentences, with the usual names "
            'of the services and words a guide uses. It is only used to search; do not mind if a detail is not exact.',
            'Answer with JSON: {"passage": "..."}']), num_predict=160, timeout=60, temperature=0.2)
        return ' '.join(str(out.get('passage') or '').split())[:700]
    except llm.AIUnavailable:
        return ''


def fuse(rankings, meta, weights=None):
    """RRF over PAGES, not passages: each search's list is first cut to the pages that may be used now, each page once, at
    its best passage. Fused passage by passage, one long page took several places in a list (seven of the top ten for a
    question about stress) and pushed the page that answers out of reach. -> (passage ids, best page first; {id: score})."""
    ok = usable()
    weights = weights or [1.0] * len(rankings)
    keep = [[c for c in r if c in meta and ok(meta[c]['source'], meta[c].get('fetched_at'))] for r in rankings]
    pages = [list(dict.fromkeys(meta[c]['document_id'] for c in r)) for r in keep]
    page_order, page_score = rrf(pages, weights=weights)
    _, chunk_score = rrf(keep, weights=weights)
    at = {d: i for i, d in enumerate(page_order)}
    order = sorted(chunk_score, key=lambda c: (at[meta[c]['document_id']], -chunk_score[c]))
    return order, {c: page_score[meta[c]['document_id']] for c in order}


def usable():
    """-> ok(source, fetched_at): may a page of this source be used now? Metropolia's conditions: its pages only behind the
    owner's login, and only while kept up to date (a week). Behind the login never a made-up demo page."""
    from .demo_pages import SOURCES as DEMO_SOURCES
    from .sources import BY_KEY, in_use
    demo_keys = {x['key'] for x in DEMO_SOURCES}
    real = in_use()
    stale_before = clock.iso(clock.now() - STALE_AFTER)

    def ok(source, fetched_at):
        if source in BY_KEY:
            return real and (fetched_at or '') >= stale_before
        return not (real and source in demo_keys)
    return ok


def search(q, k=5, mode='hybrid', source=None, rerank_on=None, expand=None):
    """The evidence for a question: {'chunks': [...], 'mode': used, 'signals': {...}, 'enough': bool}.

    mode: 'hybrid' (both, fused), 'keyword' or 'vector'. Hybrid falls back to keyword-only without an embedding model.
    """
    kw = keyword(q, k=POOL, source=source) if mode in ('hybrid', 'keyword') else []
    vec, qvec = [], None
    if mode in ('hybrid', 'vector'):
        try:
            qvec = embeddings.embed([q])[0] if embeddings.available() else None
            vec = vector(q, k=POOL, source=source, qvec=qvec) if qvec is not None else []
        except Exception:  # noqa: BLE001 - Ollama stopped mid-way: keyword-only
            vec = []
    used = mode if mode != 'hybrid' else ('hybrid' if vec else 'keyword')
    rankings = [r for r in ([c for c, _ in kw], [c for c, _ in vec]) if r]
    weights = [WEIGHTS['keyword']] * bool(kw) + [WEIGHTS['vector']] * bool(vec)
    if mode == 'hybrid' and vec and not source:
        try:
            card = cards(qvec=qvec)        # another vote: the pages whose title and headings are nearest the question
        except Exception:  # noqa: BLE001
            card = []
        if card:
            rankings.append(card)
            weights.append(WEIGHTS['card'])
    if expand is None:
        expand = mode == 'hybrid' and bool(setting('kb_expand', True))   # measured: Recall@3 25 -> 26, MRR 0.79 -> 0.87
    if expand and vec:
        from ..ai import llm
        hyp = hypothetical(q) if llm.ready() else ''
        if hyp:
            # the imagined passage searched by meaning is a THIRD vote: it cannot overrule the question's own two searches
            try:
                hv = vector(hyp, k=POOL, source=source)
            except Exception:  # noqa: BLE001
                hv = []
            if hv:
                rankings.append([c for c, _ in hv])
                weights.append(WEIGHTS['hyde'])
                vec = vec + [x for x in hv if x[0] not in dict(vec)]
                used = 'hybrid+hyde'
    meta = chunks_by_id({c for r in rankings for c in r})
    order, fused = fuse(rankings, meta, weights)
    kw_rank = {c: i for i, (c, _) in enumerate(kw, 1)}
    vec_rank = {c: i for i, (c, _) in enumerate(vec, 1)}
    cos = dict(vec)
    if rerank_on is None:
        rerank_on = mode == 'hybrid' and bool(setting('kb_rerank', False))
    if rerank_on and kw + vec:
        from ..ai import llm
        if llm.ready():
            top = [meta[c] for c in order if c in meta][:RERANK_TOP]
            ranked = [c['id'] for c in rerank(q, top)]
            # the model's order is a THIRD vote in the fusion (next to keyword and semantic), not the final word:
            # it lifts a page both searches missed, but cannot overrule two searches that agree
            pairs = [(r, w) for r, w in (([c for c, _ in kw], WEIGHTS['keyword']), ([c for c, _ in vec], WEIGHTS['vector']),
                                         (ranked, WEIGHTS['rerank'])) if r]
            order, fused = fuse([r for r, _ in pairs], meta, [w for _, w in pairs])
    picked, per_doc = [], {}
    ok = usable()
    for cid in order:
        c = meta.get(cid)
        if not c or per_doc.get(c['document_id'], 0) >= PER_DOCUMENT:
            continue
        if not ok(c['source'], c.get('fetched_at')):
            continue
        per_doc[c['document_id']] = per_doc.get(c['document_id'], 0) + 1
        c.update(rrf=round(fused[cid], 5), keyword_rank=kw_rank.get(cid), vector_rank=vec_rank.get(cid),
                 cosine=round(cos[cid], 3) if cid in cos else None)
        picked.append(c)
        if len(picked) >= k:
            break
    best_cos = max((x[1] for x in vec), default=None)
    cover = coverage(q, picked[0]) if picked else 0.0
    # Is there enough evidence? Signals, not probabilities: a strong vector match, or the keywords cover the question and
    # most of its words are in the sources at all (a question about "resits" is not answered with a page about "applying").
    ts = terms(q)
    missing = unknown(q) if kw and ts else []
    kw_ok = bool(kw) and cover >= MIN_COVERAGE and len(missing) / max(1, len(ts)) < 0.5
    enough = bool(picked) and ((best_cos is not None and best_cos >= MIN_COSINE) or kw_ok)
    return {'chunks': picked, 'mode': used, 'enough': enough,
            'signals': {'keyword_hits': len(kw), 'vector_hits': len(vec), 'best_cosine': round(best_cos, 3) if best_cos else None,
                        'coverage': round(cover, 2), 'unknown_words': missing}}


def ranked_documents(q, mode, k=3):
    """The first k distinct pages for a question (for the evaluation). mode 'rerank' = hybrid + the model's reranking."""
    r = search(q, k=CANDIDATES, mode='hybrid' if mode in ('rerank', 'hyde') else mode, rerank_on=(mode == 'rerank'),
               expand=(mode == 'hyde'))
    urls = []
    for c in r['chunks']:
        if c['url'] not in urls:
            urls.append(c['url'])
    return urls[:k], r['mode']
