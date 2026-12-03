"""The knowledge base: cleaning, chunking, the three searches, the fusion, the grounded answer and its checked citations.

The pages here are small made-up test pages; nothing is fetched. A fake embedder stands in for bge-m3.
"""
import json
import zlib

import pytest

from metro.ai import bot, llm
from metro.cli import seed_demo
from metro.db import query
from metro.rag import answer, chunking, clean, embeddings, evaluate, index, ingest, mydata, search


@pytest.fixture(autouse=True)
def _pages_in_use(monkeypatch):
    """These tests are about the search itself, on test pages kept under Metropolia's source names: as the owner, logged in,
    with the pages switched on (the demo never searches them: test_demo_sources)."""
    from metro.rag import sources
    monkeypatch.setattr(sources, 'in_use', lambda: True)

PAGES = {
    'https://guide.test/en/enrolment': ('Enrollment for the academic year', [
        ('How to enrol', ['Enrol as attending or non-attending in OMA by the deadline every spring.',
                          'If you miss the enrolment deadline, you lose your right to study and must apply for reinstatement.'])]),
    'https://guide.test/en/psychologist': ('Study psychologist', [
        ('Support for studying', ['A study psychologist helps with motivation, concentration and stress related to studying.',
                                  'Book an appointment with the study psychologist through the booking calendar.'])]),
    'https://guide.test/en/rooms': ('Campus rooms', [
        ('Room codes', ['Room MPA1010 is on the first floor of the A wing at Myllypuro campus.'])]),
    'https://guide.test/en/printing': ('Printing', [
        ('Printers', ['Students print with the multifunction printers using their user account and the print quota.'])]),
}

VOCAB = {'enrol': 0, 'enrolment': 0, 'enrollment': 0, 'register': 0, 'registration': 0, 'semester': 0, 'attending': 0,
         'motivation': 1, 'concentrate': 1, 'concentration': 1, 'overwhelmed': 1, 'stress': 1, 'psychologist': 1,
         'room': 2, 'campus': 2, 'floor': 2, 'print': 3, 'printers': 3, 'printing': 3}


def fake_embed(texts, timeout=0):
    """A stand-in for the embedding model: words of the same meaning share a dimension, other words land in hashed ones."""
    out = []
    for t in texts:
        v = [0.0] * 32
        for w in t.lower().replace('.', ' ').replace(',', ' ').split():
            v[VOCAB[w] if w in VOCAB else 4 + zlib.crc32(w.encode()) % 28] += 1.0 if w in VOCAB else 0.15
        out.append(embeddings.normalise(v))
    return out


@pytest.fixture
def kb(app, monkeypatch):
    monkeypatch.setattr(embeddings, 'available', lambda: True)
    monkeypatch.setattr(embeddings, 'embed', fake_embed)
    for url, (title, sections) in PAGES.items():
        index.upsert(url, title, 'student-guide', 'during-studies', sections)
    index.embed_missing()
    return app


def test_clean_keeps_content_and_drops_chrome():
    html = '''<html lang="en"><head><title>Exams | Student's Guide</title><script>var x=1</script></head><body>
      <header><nav><a href="/en/a">Menu item</a></nav></header>
      <div class="eu-cookie-compliance">We use cookies</div>
      <main><h1>Exams</h1><p>Resits are held <b>twice</b> a term.</p><h2>Registering</h2><ul><li>Register in OMA.</li></ul>
        <nav class="pager">Next page</nav></main>
      <footer>Metropolia footer</footer></body></html>'''
    p = clean.parse(html, 'https://guide.test/en/exams')
    assert p['title'] == 'Exams'
    assert 'Resits are held twice a term.' in p['text'] and '- Register in OMA.' in p['text'] and '## Registering' in p['text']
    for junk in ('cookies', 'Menu item', 'footer', 'var x', 'Next page'):
        assert junk not in p['text']
    assert 'https://guide.test/en/a' in p['links']
    assert clean.from_text(p['text']) == p['sections']


def test_chunks_follow_size_and_keep_every_word():
    para = ' '.join(f'word{i}.' for i in range(130))
    sections = [('First', [para, para]), ('Second', [para, para, para]), ('Third', ['A short last part.'])]
    chunks = chunking.chunk(sections)
    assert all(len(c['text'].split()) <= chunking.TARGET_WORDS + chunking.OVERLAP_WORDS + 2 for c in chunks)
    joined = ' '.join(c['text'] for c in chunks)
    assert 'A short last part.' in joined and joined.count('word129.') >= 5
    assert chunks[0]['heading'] == 'First' and any(c['heading'] == 'Second' for c in chunks)
    assert chunks[-1]['heading'] == 'Third' or 'A short last part.' in chunks[-1]['text']


def test_rrf_matches_the_guide_example():
    # keyword ranks: A1 C2 B4 D8, vector ranks: B1 C2 D3 A8 -> C is strong in both and comes first
    kw = ['A', 'C', 'x1', 'B', 'x2', 'x3', 'x4', 'D']
    vec = ['B', 'C', 'D', 'y1', 'y2', 'y3', 'y4', 'A']
    order, scores = search.rrf([kw, vec], k=60)                # the guide's constant
    assert order[0] == 'C'
    assert scores['C'] == pytest.approx(2 / 62)
    assert scores['A'] == pytest.approx(1 / 61 + 1 / 68)


def test_keyword_finds_exact_codes_and_vector_finds_meaning(kb):
    top = search.search('Where is room MPA1010?', mode='keyword')
    assert top['chunks'][0]['url'].endswith('/rooms') and top['enough']
    # no shared words with the page: only the vector search finds it
    assert not search.search('I am overwhelmed and cannot concentrate', mode='keyword')['enough']
    vec = search.search('I am overwhelmed and cannot concentrate', mode='vector')
    assert vec['chunks'][0]['url'].endswith('/psychologist') and vec['enough']
    hyb = search.search('I am overwhelmed and cannot concentrate', mode='hybrid')
    assert hyb['mode'] == 'hybrid' and hyb['chunks'][0]['url'].endswith('/psychologist')


def test_fts_syntax_in_a_question_is_harmless(kb):
    for q in ['"unbalanced', 'NEAR(a b) OR AND', 'printing* -x ^y', '']:
        search.search(q, mode='keyword')


def test_unchanged_pages_are_not_indexed_again(kb):
    title, sections = PAGES['https://guide.test/en/printing']
    assert index.upsert('https://guide.test/en/printing', title, 'student-guide', 'x', sections) == 'same'
    assert index.upsert('https://guide.test/en/printing', title, 'student-guide', 'x', sections + [('New', ['Colour costs more.'])]) == 'changed'
    assert search.search('colour', mode='keyword')['chunks']
    index.delete('https://guide.test/en/printing')
    assert not query("SELECT 1 FROM kb_fts WHERE kb_fts MATCH 'printers'")


def test_answer_says_not_found_rather_than_guess(kb):
    r = answer.ask('What is the exact deadline to submit my thesis in 2028?', use_ai=False)
    assert r['insufficient_evidence'] and r['citations'] == [] and 'could not find' in r['answer']


def test_answer_without_ai_quotes_the_sources(kb):
    r = answer.ask('How do I enrol for the academic year?', use_ai=False)
    assert not r['insufficient_evidence'] and r['made_by'] == 'rules'
    assert r['citations'][0]['url'] == 'https://guide.test/en/enrolment'
    assert 'OMA' in r['answer'] and '[S1]' in r['answer']


def test_citations_are_checked(kb, monkeypatch):
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: {
        'answer': 'Enrol in OMA every spring [S1]. Call 555-0100 for help [S9].', 'citations': ['S1', 'S9', 'http://fake'],
        'insufficient_evidence': False})
    r = answer.ask('How do I enrol?', use_ai=True)
    assert [c['id'] for c in r['citations']] == ['S1']
    assert r['citations'][0]['url'] == 'https://guide.test/en/enrolment'   # from the index, not from the model
    assert '[S9]' not in r['answer'] and '[S1]' in r['answer']


def test_contact_details_not_in_the_sources_are_removed(kb, monkeypatch):
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: {
        'answer': 'Enrol in OMA [S1]. Email help@example.com or call +358 40 123 4567, see https://made.up/page.', 'citations': ['S1']})
    r = answer.ask('How do I enrol?', use_ai=True)
    for fake in ('help@example.com', '+358 40 123 4567', 'https://made.up'):
        assert fake not in r['answer']
    assert 'OMA' in r['answer']
    kept, removed = answer.check_details('Write to kirjasto@metropolia.fi.', ['Contact kirjasto@metropolia.fi for help'])
    assert 'kirjasto@metropolia.fi' in kept and not removed


def test_model_saying_insufficient_is_respected(kb, monkeypatch):
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: {'answer': 'x', 'citations': [], 'insufficient_evidence': True})
    assert answer.ask('How do I enrol?', use_ai=True)['insufficient_evidence']


def test_bot_tool_numbers_sources_and_strips_unknown_ids(kb):
    sources = {}
    r = bot.run_tool('search_knowledge', {'query': 'enrol academic year'}, sources)
    assert r['found'] and r['passages'][0]['id'] == 'S1' and 'S1' in sources
    again = bot.run_tool('search_knowledge', {'query': 'printers print quota'}, sources)
    assert again['passages'][0]['id'] not in [p['id'] for p in r['passages']] or again['passages'][0]['title'] in [p['title'] for p in r['passages']]
    text, cites = bot._sources_meta('Enrol in OMA [S1]. Something else [S42].', sources)
    assert '[S42]' not in text and [c['id'] for c in cites] == ['S1']
    assert bot.run_tool('search_knowledge', {'query': 'quantum chromodynamics lecture'}, {})['found'] is False


def test_bot_routes_questions(app):
    assert bot._forced('How do I apply for a resit?')[0] == 'search_knowledge'
    assert bot._forced('What does the ER diagram assignment ask?')[0] == 'search_knowledge'
    assert bot._forced('What is due this week?')[0] == 'deadlines'
    assert bot._forced('Where can I find a study psychologist?')[0] == 'search_knowledge'
    assert bot._forced('hi') is None and bot._forced('remind me on friday to call') is None


def test_my_data_is_searchable(app):
    seed_demo()
    t = mydata.refresh(force=True)
    assert t['new'] > 10
    r = search.search('ER diagram library books loans', mode='keyword')
    assert r['chunks'][0]['url'].startswith('/assignments#a-')
    top3 = [c['url'] for c in search.search('Week 3 normalisation Databases', mode='keyword')['chunks'][:3]]
    assert '/courses/TX00EY22' in top3
    assert mydata.refresh(force=True)['new'] == 0          # nothing changed: nothing indexed again
    query('SELECT 1')
    from metro.db import execute
    execute("DELETE FROM assignments WHERE title = 'Project plan'")
    assert mydata.refresh(force=True)['gone'] == 1


def test_evaluation_compares_the_methods(kb):
    qs = [{'q': 'Where is room MPA1010?', 'expect': ['/rooms']},
          {'q': 'I feel overwhelmed', 'expect': ['/psychologist']},
          {'q': 'how to enrol', 'expect': ['/enrolment']}]
    r = evaluate.run(qs)
    assert r['methods']['keyword']['recall'] == 2
    assert r['methods']['vector']['recall'] >= 2
    assert r['methods']['hybrid']['recall'] == 3


def test_crawl_is_polite_and_incremental(app, monkeypatch):
    from metro.rag import sources
    src = {'key': 'test-guide', 'name': 'Test', 'start': 'https://guide.test/en', 'prefix': 'https://guide.test/en/',
           'skip': ['/en/news'], 'max_pages': 10}
    monkeypatch.setattr(ingest, 'SOURCES', [src])
    monkeypatch.setattr(ingest, 'DELAY_SECONDS', 0)
    monkeypatch.setattr(ingest.time, 'sleep', lambda s: None)
    body = '<html><body><main><h1>{t}</h1><p>{p}</p></main></body></html>'
    words = ' '.join(['enrolment'] * 30)
    calls = []

    class Res:
        def __init__(self, status, text='', headers=None, url=''):
            self.status_code, self.text, self.headers, self.url, self.encoding = status, text, headers or {}, url, 'utf-8'

    state = {'second': False}

    def get(self, url, headers=None, timeout=0):
        calls.append((url, dict(headers or {})))
        if url.endswith('robots.txt'):
            return Res(200, 'User-agent: *\nDisallow: /en/private\n')
        if url.endswith('sitemap.xml'):
            locs = ''.join(f'<url><loc>https://guide.test/en/{p}</loc></url>' for p in ('a', 'b', 'private', 'news/x', 'gone'))
            return Res(200, f'<urlset>{locs}</urlset>')
        if url.endswith('/gone'):
            return Res(404)
        if state['second'] and (headers or {}).get('If-None-Match'):
            return Res(304)
        return Res(200, body.format(t=url[-1].upper(), p=words), {'Content-Type': 'text/html', 'ETag': f'"{url[-1]}"'}, url)

    monkeypatch.setattr(ingest.requests.Session, 'get', get)
    t = ingest.crawl()['test-guide']
    assert t['new'] == 2 and t['skipped'] == 1 and t['gone'] == 1       # private: robots.txt; news: the skip list
    assert not any('/news/' in u or '/private' in u for u, _ in calls)
    state['second'] = True
    t = ingest.crawl()['test-guide']
    assert t['same'] == 2 and t['new'] == 0
    assert any(h.get('If-None-Match') == '"a"' for _, h in calls)


def test_pages_and_api(kb, client):
    assert client.get('/knowledge').status_code == 200
    r = client.post('/api/ask', json={'question': 'Where is room MPA1010?', 'mode': 'keyword'}).get_json()
    assert set(r) >= {'answer', 'citations', 'insufficient_evidence', 'retrieval'}
    assert r['citations'][0]['url'] == 'https://guide.test/en/rooms'
    assert client.post('/api/ask', json={'question': ''}).status_code == 400
    assert client.post('/api/ask', json={'question': 'x' * 1001}).status_code == 400


def test_assistant_without_ai_answers_from_the_sources(kb, client):
    r = client.post('/assistant', json={'text': 'How do I enrol for the academic year?'}).get_json()
    assert r['made_by'] == 'rules' and r['sources'][0]['url'] == 'https://guide.test/en/enrolment'
    h = client.get('/assistant').get_json()['messages']
    assert h[-1]['sources'][0]['id'] == 'S1'
    assert json.loads(query("SELECT meta FROM chat WHERE role = 'assistant'", one=True)['meta'])['sources']


def test_answers_get_one_shape():
    para = 'Enrolment is required every year [S2]. The period is 1 to 31 May [S1]. Missing it ends the right to study [S2].'
    assert answer.organise(para) == ('Enrolment is required every year [S2].\n- The period is 1 to 31 May [S1].\n'
                                     '- Missing it ends the right to study [S2].')
    already = 'Two are due.\n- Essay: Fri\n- Quiz: Mon'
    assert answer.organise(already) == already
    assert answer.organise('Yes. You can.') == 'Yes. You can.'


def _fake_site(monkeypatch, pages, sitemap=True):
    """A site for the crawler: pages {path: lastmod}; returns the list of page requests made."""
    from metro.rag import ingest as ing
    calls = []

    class Res:
        def __init__(self, status, text='', headers=None, url=''):
            self.status_code, self.text, self.headers, self.url, self.encoding = status, text, headers or {}, url, 'utf-8'

    def get(self, url, headers=None, timeout=0):
        if url.endswith('robots.txt'):
            return Res(200, 'User-agent: *\n')
        if url.endswith('sitemap.xml'):
            if not sitemap:
                return Res(404)
            return Res(200, '<urlset>' + ''.join(f'<url><loc>https://g.test/en/{p}</loc><lastmod>{m}</lastmod></url>'
                                                 for p, m in pages.items()) + '</urlset>')
        calls.append(url)
        body = f"<html><body><main><h1>{url[-1]}</h1><p>{' '.join(['enrolment'] * 30)} {url}</p></main></body></html>"
        return Res(200, body, {'Content-Type': 'text/html'}, url)

    monkeypatch.setattr(ing.requests.Session, 'get', get)
    monkeypatch.setattr(ing.time, 'sleep', lambda s: None)
    monkeypatch.setattr(ing, 'SOURCES', [{'key': 'student-guide', 'name': 'Test', 'start': 'https://g.test/en',
                                          'prefix': 'https://g.test/en/', 'skip': [], 'max_pages': 50}])
    return calls


def test_reading_changes_asks_only_for_what_changed(app, monkeypatch):
    from metro import clock
    from metro.rag import ingest as ing
    old = '2026-01-01T10:00:00+02:00'
    pages = {'a': old, 'b': old, 'c': old}
    calls = _fake_site(monkeypatch, pages)
    assert ing.crawl()['student-guide']['new'] == 3 and len(calls) == 3
    calls.clear()
    t = ing.crawl()['student-guide']                            # nothing changed: not one page is asked for
    assert calls == [] and t['same'] == 3
    pages['b'] = clock.iso(clock.now() + __import__('datetime').timedelta(minutes=1))   # b changed after we read it
    del pages['c']                                              # c left the site
    pages['d'] = old                                            # d is new
    t = ing.crawl()['student-guide']
    assert sorted(calls) == ['https://g.test/en/b', 'https://g.test/en/d'] and t['gone'] == 1
    assert (setting_of('kb_checked')['student-guide'])['mode'] == 'changes'
    calls.clear()
    ing.crawl(full=True)                                        # read everything again
    assert len(calls) == 3


def setting_of(key):
    from metro.db import setting
    return setting(key)


def test_a_site_without_a_sitemap_is_read_again_daily(app, monkeypatch):
    from metro.rag import ingest as ing
    calls = _fake_site(monkeypatch, {}, sitemap=False)
    ing.crawl()
    first = len(calls)
    assert first >= 1
    ing.crawl()                                                 # within the day: not read again
    assert len(calls) == first
    ing.crawl(full=True)
    assert len(calls) > first


def test_the_timer_and_the_words_for_time(app, monkeypatch):
    from datetime import timedelta
    from metro import clock, filters
    from metro.db import set_setting
    from metro.rag import ingest as ing
    assert ing.due_sources() == []                              # never read: the first full read is the student's
    _fake_site(monkeypatch, {'a': '2026-01-01T10:00:00+02:00'})
    ing.crawl()
    assert ing.due_sources() == []                              # just checked
    checked = setting_of('kb_checked')
    checked['student-guide']['at'] = clock.iso(clock.now() - timedelta(days=2))
    set_setting('kb_checked', checked)
    assert ing.due_sources() == ['student-guide']
    assert ing.next_check('student-guide') <= clock.now()             # due now: the daily check is on, always
    assert filters.ago(clock.iso(clock.now() - timedelta(minutes=5))) == '5 minutes ago'
    assert filters.ago(clock.iso(clock.now() - timedelta(days=1, hours=2))) == 'yesterday'
    assert filters.until(clock.now() + timedelta(hours=20, minutes=5)) == 'in about 20 hours'


def test_rerank_is_a_third_vote(kb, monkeypatch):
    from metro.rag import search as s
    monkeypatch.setattr(llm, 'ready', lambda: True)
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: {'best': [99, 'x']})          # nonsense: the fused order stays
    plain = [c['id'] for c in s.search('enrol academic year printing', mode='hybrid', rerank_on=False)['chunks']]
    same = [c['id'] for c in s.search('enrol academic year printing', mode='hybrid', rerank_on=True)['chunks']]
    assert plain == same
    assert s.search('enrol', mode='hybrid')['chunks']                                    # off by default: no model call


def test_hyde_is_a_third_vote_used_only_to_search(kb, monkeypatch):
    from metro.rag import search as s
    monkeypatch.setattr(llm, 'ready', lambda: True)
    asked = []
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: asked.append(a[1]) or {'passage': 'Imagined text: a study psychologist helps with stress.'})
    r = s.search('I feel overwhelmed', mode='hybrid', expand=True)
    assert asked and r['mode'] == 'hybrid+hyde'
    assert r['chunks'][0]['url'].endswith('/psychologist')               # the imagined passage bridged the words
    assert 'Imagined text' not in str(r['chunks'])                        # it is never a passage of the answer
    asked.clear()
    s.search('enrol', mode='keyword')                                      # keyword-only: no model call
    assert asked == []


def test_the_fusion_counts_each_page_once(app):
    """A long page with many passages near the top of one search must not push out the page the other search found."""
    meta = {c: {'document_id': d, 'source': 'my-data', 'fetched_at': ''} for c, d in
            [('p1', 'P'), ('p2', 'P'), ('p3', 'P'), ('p4', 'P'), ('q1', 'Q'), ('r1', 'R')]}
    order, scores = search.fuse([['p1', 'p2', 'p3', 'p4', 'q1'], ['q1', 'r1']], meta)
    pages = list(dict.fromkeys(meta[c]['document_id'] for c in order))
    assert pages[:2] == ['Q', 'P']             # Q: 2nd page in one list, 1st in the other; P: four passages but one page
    assert order.index('p1') < order.index('p2')   # within a page, its best passage first


def test_page_cards_find_an_overview_page_by_its_title(kb):
    """The page card (title + headings) is embedded with the passages and searched in hybrid mode."""
    from metro.db import query
    assert not query('SELECT 1 FROM kb_documents WHERE card IS NULL')
    found = search.cards('enrolment')
    assert found and query('SELECT url FROM kb_documents d JOIN kb_chunks c ON c.document_id = d.id WHERE c.id = ?',
                           (found[0],), one=True)['url'].endswith('/enrolment')
    assert index.card_text('Library', ['Library', 'Opening hours', 'Opening hours', 'E-books']) == 'Library. Opening hours; E-books'


def test_missing_page_cards_are_filled_in_the_background(kb, monkeypatch):
    """Pages read before page cards existed get theirs from the background check, between crawls."""
    from metro.db import execute, query
    from metro.rag import ingest, sources
    execute('UPDATE kb_documents SET card = NULL')
    monkeypatch.setattr(sources, 'in_use', lambda: True)
    monkeypatch.setattr(ingest, 'due_sources', lambda: [])
    ingest.auto_check()
    assert not query('SELECT 1 FROM kb_documents WHERE card IS NULL')
