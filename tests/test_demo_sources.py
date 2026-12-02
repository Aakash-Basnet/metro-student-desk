"""The demo pages stand in for Metropolia's own pages until reading them is allowed: the real crawler is off by default."""
from metro.rag import demo_pages, evaluate, ingest, search, sources


def test_real_sources_off_by_default(app, monkeypatch):
    monkeypatch.delenv('METRO_REAL_SOURCES', raising=False)
    assert not sources.real_on()
    assert sources.shown() == demo_pages.SOURCES
    assert ingest.auto_check() is None                        # the timer reads nothing
    assert ingest.start(app) is False                         # nor does the button


def test_real_sources_on_only_when_allowed(monkeypatch):
    monkeypatch.setenv('METRO_REAL_SOURCES', '1')
    assert sources.real_on() and sources.shown() == sources.SOURCES


def test_demo_pages_load_and_answer(app, client, monkeypatch):
    monkeypatch.delenv('METRO_REAL_SOURCES', raising=False)
    t = demo_pages.load()
    assert t['new'] == len(demo_pages.PAGES)
    assert demo_pages.load().get('same') == len(demo_pages.PAGES)   # a second load changes nothing
    urls, _ = search.ranked_documents('How do I apply for a student exchange?', 'keyword', k=3)
    assert urls[0].endswith('/student-exchange')
    # the keyword search alone finds most labelled questions' page in the top three
    r = evaluate.run(modes=('keyword',))
    assert r['methods']['keyword']['recall'] >= 20
    page = client.get('/helpdesk/demo/demo-guide/student-exchange')
    assert page.status_code == 200 and b'demo page' in page.data
    assert client.get('/helpdesk/demo/demo-guide/nope').status_code == 404
    html = client.get('/knowledge').data
    assert b'Load the demo pages' in html and b'Read changes' not in html


def test_crawl_route_refuses_while_off(client, monkeypatch):
    monkeypatch.delenv('METRO_REAL_SOURCES', raising=False)
    r = client.post('/knowledge/crawl', follow_redirects=True)
    assert b'off until Metropolia allows it' in r.data


def test_forget_removes_pages_of_sources_not_in_use(app, client, monkeypatch):
    monkeypatch.delenv('METRO_REAL_SOURCES', raising=False)
    from metro.rag import index
    from metro.db import query
    index.upsert('https://guide.test/en/old', 'An old real page', 'student-guide', 'x', [('A', ['Some text here.'])])
    demo_pages.load()
    assert b'Pages read before' in client.get('/knowledge').data
    client.post('/knowledge/forget')
    assert not query("SELECT 1 FROM kb_documents WHERE source = 'student-guide'")
    assert query("SELECT COUNT(*) AS n FROM kb_documents", one=True)['n'] == len(demo_pages.PAGES)


def test_demo_pages_come_back_by_themselves(app, client, monkeypatch):
    monkeypatch.delenv('METRO_REAL_SOURCES', raising=False)
    from metro.db import query
    assert client.get('/knowledge').status_code == 200          # an empty index: the page loads the demo pages
    assert query("SELECT COUNT(*) AS n FROM kb_documents WHERE url LIKE '/helpdesk/demo/%'", one=True)['n'] == len(demo_pages.PAGES)
    assert demo_pages.ensure() is None                            # all there: nothing to do
