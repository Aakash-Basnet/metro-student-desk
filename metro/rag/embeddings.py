"""Text to vectors with a local embedding model through Ollama (bge-m3 by default: multilingual, so Finnish and English pages
match the same question). Vectors are normalised, so cosine similarity is a plain dot product.

The model and the stored vectors must match: when the model changes, every chunk is embedded again (index.embed_missing).
"""
import math
from array import array

import requests

from ..ai import llm
from ..db import setting

DEFAULT_MODEL = 'bge-m3'
BATCH = 16


def model():
    return setting('embed_model', DEFAULT_MODEL)


def available():
    """The AI is on in Settings, Ollama runs and the embedding model is pulled. Without it the search is keyword-only."""
    s = llm.status()
    names = s.get('models') or []
    return s['running'] and (model() in names or f'{model()}:latest' in names)


def embed(texts, timeout=120):
    """[text] -> [normalised vector]. Raises llm.AIUnavailable when Ollama or the model is missing."""
    out = []
    for i in range(0, len(texts), BATCH):
        try:
            res = requests.post(f'{llm.base()}/api/embed', timeout=timeout,
                                json={'model': model(), 'input': [t[:6000] for t in texts[i:i + BATCH]]})
        except requests.RequestException as e:
            raise llm.AIUnavailable('Ollama is not running.') from e
        if res.status_code != 200:
            raise llm.AIUnavailable(f'Embedding failed (HTTP {res.status_code}): {res.text[:200]}')
        out.extend(normalise(v) for v in res.json().get('embeddings', []))
    return out


def normalise(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def pack(v):
    return array('f', v).tobytes()


def unpack(b):
    a = array('f')
    a.frombytes(b)
    return a
