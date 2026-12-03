"""Store a document: its metadata, its chunks, the keyword index (FTS5) and a vector per chunk.

A document whose cleaned text has not changed (same hash) is left as it is: nothing is chunked or embedded again.
"""
import hashlib

from ..ai import llm
from ..db import execute, get_db, now_iso, query, set_setting, setting
from . import chunking, clean, embeddings


def _bump():
    """The index changed: the vector cache in search.py loads it again."""
    set_setting('kb_version', (setting('kb_version', 0) or 0) + 1)


def upsert(url, title, source, category, sections, lang='en', etag='', last_modified=''):
    """Returns 'new', 'changed' or 'same'."""
    content = clean.to_text(sections)
    digest = hashlib.sha256(f'{title}\n{content}'.encode()).hexdigest()
    old = query('SELECT id, content_hash FROM kb_documents WHERE url = ?', (url,), one=True)
    if old and old['content_hash'] == digest:
        execute('UPDATE kb_documents SET fetched_at = ?, etag = ?, last_modified = ? WHERE id = ?',
                (now_iso(), etag, last_modified, old['id']))
        return 'same'
    if not old and query('SELECT 1 FROM kb_documents WHERE content_hash = ?', (digest,), one=True):
        return 'same'      # the same page under another address (the wiki has two): indexed once
    db = get_db()
    if old:
        _drop_chunks(old['id'])
        db.execute('UPDATE kb_documents SET title = ?, source = ?, category = ?, lang = ?, content = ?, content_hash = ?, etag = ?, '
                   'last_modified = ?, fetched_at = ?, card = NULL WHERE id = ?',
                   (title, source, category, lang, content, digest, etag, last_modified, now_iso(), old['id']))
        doc_id = old['id']
    else:
        doc_id = db.execute('INSERT INTO kb_documents (url, title, source, category, lang, content, content_hash, etag, last_modified, '
                            'fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                            (url, title, source, category, lang, content, digest, etag, last_modified, now_iso())).lastrowid
    for i, c in enumerate(chunking.chunk(sections)):
        cid = db.execute('INSERT INTO kb_chunks (document_id, chunk_index, heading, text) VALUES (?, ?, ?, ?)',
                         (doc_id, i, c['heading'], c['text'])).lastrowid
        db.execute('INSERT INTO kb_fts (rowid, title, heading, text) VALUES (?, ?, ?, ?)', (cid, title, c['heading'], c['text']))
    db.commit()
    _bump()
    return 'changed' if old else 'new'


def _drop_chunks(doc_id):
    db = get_db()
    for r in db.execute('SELECT id FROM kb_chunks WHERE document_id = ?', (doc_id,)).fetchall():
        db.execute('DELETE FROM kb_fts WHERE rowid = ?', (r['id'],))
    db.execute('DELETE FROM kb_chunks WHERE document_id = ?', (doc_id,))


def delete(url):
    row = query('SELECT id FROM kb_documents WHERE url = ?', (url,), one=True)
    if row:
        _drop_chunks(row['id'])
        execute('DELETE FROM kb_documents WHERE id = ?', (row['id'],))
        _bump()


def card_text(title, headings):
    """A page card: what the page is about, in a few words. Overview pages (a list of services, of links, of phone numbers)
    have passages that do not say it; their title and headings do ("Oma and Student desktop. OMA (Peppi)")."""
    heads = [h for h in dict.fromkeys(headings) if h and h != title]
    return f"{title}. {'; '.join(heads)}" if heads else title


def embed_text(title, heading, text):
    """What is embedded: the chunk with its page title and section, so a short chunk still knows what it is about."""
    return f"{title}{' — ' + heading if heading else ''}\n{text}"


def embed_missing(limit=None, progress=None):
    """Embed the chunks with no vector, or a vector of another model. Returns how many; 0 when the model is not there."""
    if not embeddings.available():
        return 0
    m = embeddings.model()
    rows = query('SELECT c.id, c.heading, c.text, d.title FROM kb_chunks c JOIN kb_documents d ON d.id = c.document_id '
                 'WHERE c.embedding IS NULL OR c.embed_model != ? ORDER BY c.id' + (f' LIMIT {int(limit)}' if limit else ''), (m,))
    done = 0
    for i in range(0, len(rows), embeddings.BATCH):
        part = rows[i:i + embeddings.BATCH]
        try:
            vecs = embeddings.embed([embed_text(r['title'], r['heading'], r['text']) for r in part])
        except llm.AIUnavailable:
            break
        db = get_db()
        for r, v in zip(part, vecs):
            db.execute('UPDATE kb_chunks SET embedding = ?, embed_model = ? WHERE id = ?', (embeddings.pack(v), m, r['id']))
        db.commit()
        done += len(part)
        if progress:
            progress(done, len(rows))
    done += _embed_cards(m)
    if done:
        _bump()
    return done


def _embed_cards(m):
    """The page cards with no vector, or a vector of another model."""
    docs = query('SELECT id, title FROM kb_documents WHERE card IS NULL OR card_model != ? ORDER BY id', (m,))
    heads = {}
    for r in query('SELECT document_id, heading FROM kb_chunks ORDER BY document_id, chunk_index'):
        heads.setdefault(r['document_id'], []).append(r['heading'])
    done = 0
    for i in range(0, len(docs), embeddings.BATCH):
        part = docs[i:i + embeddings.BATCH]
        try:
            vecs = embeddings.embed([card_text(d['title'], heads.get(d['id'], [])) for d in part])
        except llm.AIUnavailable:
            break
        db = get_db()
        for d, v in zip(part, vecs):
            db.execute('UPDATE kb_documents SET card = ?, card_model = ? WHERE id = ?', (embeddings.pack(v), m, d['id']))
        db.commit()
        done += len(part)
    return done


def stats():
    by_source = query('SELECT d.source, COUNT(DISTINCT d.id) AS docs, COUNT(c.id) AS chunks, '
                      'SUM(CASE WHEN c.embedding IS NOT NULL AND c.embed_model = ? THEN 1 ELSE 0 END) AS embedded, '
                      'MAX(d.fetched_at) AS fetched FROM kb_documents d LEFT JOIN kb_chunks c ON c.document_id = d.id GROUP BY d.source',
                      (embeddings.model(),))
    return {r['source']: dict(r) for r in by_source}
