"""The demo pages stand in for Metropolia's own pages until reading them is allowed: the real crawler is off by default."""
from metro.rag import demo_pages, evaluate, ingest, search, sources


def test_real_sources_off_by_default(app, monkeypatch):
    monkeypatch.delenv('METRO_REAL_SOURCES', raising=False)
    assert not sources.real_on()
    assert sources.shown() == demo_pages.SOURCES
    assert ingest.auto_check() is None                        # the timer reads nothing
    assert ingest.start(app) is False                         # nor does the button


def test_real_sources_on_only_when_allowed(app, monkeypatch):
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
    assert b'only behind your login' in r.data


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


def test_metropolia_pages_are_never_used_in_the_demo(app, monkeypatch):
    """Metropolia's condition: its pages only behind the owner's login. Pages left in the store (from an earlier read)
    are not searched while they are not in use, however fresh."""
    from metro.rag import index
    index.upsert('https://guide.test/en/parking', 'Parking on campus', 'student-guide', 'x',
                 [('Parking', ['Students park their bicycles in the courtyard parking area.'])])
    monkeypatch.setattr(sources, 'in_use', lambda: False)
    assert not search.search('Where can I park my bicycle?', mode='keyword')['chunks']
    monkeypatch.setattr(sources, 'in_use', lambda: True)
    assert search.search('Where can I park my bicycle?', mode='keyword')['chunks'][0]['source'] == 'student-guide'


def test_behind_the_login_no_demo_page_is_used(app, monkeypatch):
    """Demo pages left in your own database (loaded before Metropolia's pages were on) never answer behind the login:
    a real answer, or the evaluation, must not come from a made-up page."""
    monkeypatch.delenv('METRO_REAL_SOURCES', raising=False)
    demo_pages.load()
    assert search.ranked_documents('How do I apply for a student exchange?', 'keyword', k=3)[0]   # the demo: found
    monkeypatch.setattr(sources, 'in_use', lambda: True)                                          # logged in, pages on
    urls, _ = search.ranked_documents('How do I apply for a student exchange?', 'keyword', k=3)
    assert not any('/helpdesk/demo/' in u for u in urls)


def test_a_reading_cut_off_by_a_restart_is_not_shown_as_running(app, monkeypatch):
    from metro.db import set_setting
    set_setting('kb_progress', {'running': True, 'step': 'Reading Library guides', 'done': 5, 'total': 23})
    p = ingest.progress_state()                                       # no reading runs in this app: it was cut off
    assert p['running'] is False and p['step'].startswith('Interrupted')
    monkeypatch.setattr(sources, 'real_on', lambda: True)
    assert set(ingest.due_sources()) == set(ingest.AUTO_EVERY)        # never finished, so due: it resumes by itself


def test_the_evaluation_uses_the_answer_key_of_what_is_searched(app, monkeypatch):
    """The demo pages and Metropolia's pages have different addresses: each is scored with its own answer key."""
    demo = evaluate.load()
    assert not any('academic-calendar/' in e for q in demo for e in q['expect'])      # demo slugs
    monkeypatch.setattr(sources, 'in_use', lambda: True)
    real = evaluate.load()
    assert [q['q'] for q in real][:5] == [q['q'] for q in demo][:5] and real != demo
    assert any('academic-calendar/' in e for q in real for e in q['expect'])          # Metropolia's own addresses


def test_the_demo_never_keeps_metropolia_pages_or_answers_that_quote_them(app, monkeypatch):
    """Pages read into the demo by an earlier version, and chat answers that quoted them, are removed when the demo is shown."""
    import json
    from flask import g
    from metro.db import execute, now_iso, query
    from metro.rag import index
    index.upsert('https://opiskelijan.metropolia.fi/en/exams', 'Exams', 'student-guide', 'x', [('Exams', ['Exam rules.'])])
    execute("INSERT INTO chat (role, content, created_at) VALUES ('user', 'When is my exam?', ?)", (now_iso(),))
    execute("INSERT INTO chat (role, content, meta, created_at) VALUES ('assistant', 'See the guide [S1].', ?, ?)",
            (json.dumps({'sources': [{'url': 'https://opiskelijan.metropolia.fi/en/exams'}]}), now_iso()))
    execute("INSERT INTO chat (role, content, created_at) VALUES ('user', 'Hello', ?)", (now_iso(),))
    g.force_demo = True                                    # the demo is shown
    demo_pages.ensure()
    assert not query("SELECT 1 FROM kb_documents WHERE source = 'student-guide'")
    assert [r['content'] for r in query('SELECT content FROM chat')] == ['Hello']


def test_a_question_whose_page_is_not_read_is_not_counted(app):
    demo_pages.load()
    qs = [{'q': 'How do I apply for a student exchange?', 'expect': ['student-exchange']},
          {'q': 'Where is the sauna?', 'expect': ['/never-read-sauna']}]
    r = evaluate.run(qs, modes=('keyword',))
    assert r['questions'] == 1 and r['unread'] == ['Where is the sauna?']
    assert r['methods']['keyword']['recall'] == 1


def test_the_evaluation_runs_in_the_background(app, client, monkeypatch):
    import threading
    started = threading.Event()
    monkeypatch.setattr(evaluate, 'run', lambda **kw: started.set())
    r = client.post('/knowledge/eval')
    assert r.status_code == 302 and started.wait(5)        # the page answers at once; the run goes on by itself
    for _ in range(50):
        if not evaluate._running.locked():
            break
        __import__('time').sleep(0.05)
    assert client.get('/knowledge/eval/progress').get_json()['running'] is False


def test_example_questions_come_from_your_own_data(app, client):
    from metro.db import execute, now_iso
    execute("INSERT INTO courses (code, name, status, source, created_at) VALUES ('TX01', 'Signals and Systems', 'running', 'you', ?)", (now_iso(),))
    html = client.get('/knowledge').data.decode()
    assert 'What is due in Signals and Systems?' in html and 'ER diagram' not in html
