"""The vector store is FAISS (the architecture guide): it finds exactly what a plain cosine computation finds, it is saved next
to the database and reloaded, and it is rebuilt when the chunks change."""
import os

import numpy as np

from metro.rag import embeddings, index, search
from tests.test_rag import PAGES, fake_embed


def _load(app, monkeypatch):
    monkeypatch.setattr(embeddings, 'available', lambda: True)
    monkeypatch.setattr(embeddings, 'embed', fake_embed)
    for url, (title, sections) in PAGES.items():
        index.upsert(url, title, 'student-guide', 'x', sections)
    index.embed_missing()
    search._cache['key'] = None


def test_faiss_finds_what_an_exact_cosine_finds(app, monkeypatch):
    _load(app, monkeypatch)
    rows = search._rows()
    mat = np.array([embeddings.unpack(r['embedding']) for r in rows], dtype='float32')
    for q in ['How do I enrol?', 'I feel stressed', 'Where is room MPA1010?', 'printing']:
        qv = np.array(fake_embed([q])[0], dtype='float32')
        cos = dict(zip([r['id'] for r in rows], (float(x) for x in mat @ qv)))
        exact = sorted(cos.values(), reverse=True)[:3]
        got = search.vector(q, k=3)
        assert all(abs(s - e) < 1e-5 for (_, s), e in zip(got, exact))        # the same top scores (ties may swap ids)
        assert all(abs(cos[i] - s) < 1e-5 for i, s in got)                    # and each id has exactly that score


def test_the_index_is_saved_reloaded_and_rebuilt(app, monkeypatch):
    _load(app, monkeypatch)
    search.vector('enrol', k=1)
    path = search.index_path()
    assert os.path.exists(path) and os.path.exists(path + '.json')
    search._cache['key'] = None
    assert search._load_or_build(search._key())[1] == 'loaded'          # the saved file, not a rebuild
    index.upsert('https://guide.test/en/new', 'Parking', 'student-guide', 'x', [('Cars', ['Park in the P1 garage.'])])
    index.embed_missing()
    assert search._load_or_build(search._key())[1] == 'built'           # the chunks changed: built again
    assert search.vector('Where do I park my car?', k=1)
