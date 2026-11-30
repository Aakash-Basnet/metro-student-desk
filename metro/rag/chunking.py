"""Split a document into chunks that follow its headings and paragraphs.

About 300 words a chunk (roughly 400 tokens) with about 50 words of overlap, so a sentence at a boundary is found from both sides.
A new heading starts a new chunk once the current one has some substance; a very long paragraph is split by sentences.
"""
import re

TARGET_WORDS = 300
MIN_WORDS = 90
OVERLAP_WORDS = 50


def _words(s):
    return len(s.split())


def _pieces(paragraph):
    """A paragraph longer than a chunk, cut at sentence ends."""
    if _words(paragraph) <= TARGET_WORDS:
        return [paragraph]
    out, cur = [], ''
    for sent in re.split(r'(?<=[.!?])\s+', paragraph):
        if cur and _words(cur) + _words(sent) > TARGET_WORDS:
            out.append(cur)
            cur = ''
        cur = f'{cur} {sent}'.strip()
        while _words(cur) > TARGET_WORDS:      # one sentence longer than a chunk
            w = cur.split()
            out.append(' '.join(w[:TARGET_WORDS]))
            cur = ' '.join(w[TARGET_WORDS:])
    return out + ([cur] if cur else [])


def chunk(sections):
    """sections: [(heading, [paragraph, ...])] -> [{'heading', 'text'}]."""
    chunks = []
    cur, heading, fresh = [], '', False      # fresh: cur has text beyond the overlap

    def flush(keep_overlap):
        nonlocal cur, fresh
        text = '\n'.join(cur).strip()
        if text and fresh:
            chunks.append({'heading': heading, 'text': text})
        tail = ' '.join(text.split()[-OVERLAP_WORDS:]) if keep_overlap and text else ''
        cur, fresh = ([f'… {tail}'] if tail else []), False

    for head, paras in sections:
        if fresh and _words('\n'.join(cur)) >= MIN_WORDS:
            flush(keep_overlap=False)            # a new section: start clean at its heading
        if not fresh:
            cur, heading = [], head              # no overlap carried into a new heading
        elif head and not heading:
            heading = head
        for p in paras:
            for piece in _pieces(p):
                if fresh and _words('\n'.join(cur)) + _words(piece) > TARGET_WORDS:
                    flush(keep_overlap=True)
                    heading = head or heading
                cur.append(piece)
                fresh = True
    flush(keep_overlap=False)
    return chunks
