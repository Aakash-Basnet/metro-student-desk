"""The owner's login: the demo is the open view; logging in turns the demo off and the real data on. Metropolia's pages are
used only behind it (Metropolia Communications' condition), with the crawler's contact, refreshed, and dropped when stale."""
import json
import re

import pytest

from metro import create_app


@pytest.fixture
def owned(tmp_path):
    app = create_app({'TESTING': True, 'OWNER_LOGIN': True, 'DATABASE': str(tmp_path / 'real.db'), 'BACKGROUND_SYNC': False})
    with app.app_context():
        from metro.db import set_setting
        set_setting('ai_on', False)
        yield app


def _csrf(client, path='/login'):
    return re.search(r'name="csrf" (?:value|content)="([^"]+)"', client.get(path).get_data(as_text=True)).group(1)


def _login(client, pw='correct horse'):
    return client.post('/login', data={'csrf': _csrf(client), 'password': pw})


def test_without_a_password_only_the_demo(owned):
    c = owned.test_client()
    assert 'No password is set yet' in c.get('/login').get_data(as_text=True)
    html = c.get('/').get_data(as_text=True)
    assert '<b>Demo data.</b>' in html and 'Log in for your data' in html
    assert c.post('/login', data={'csrf': _csrf(c), 'password': 'anything'}).status_code == 302
    assert '<b>Demo data.</b>' in c.get('/').get_data(as_text=True)                  # still the demo: fail-safe


def test_login_turns_the_demo_off_and_logout_on(owned):
    from metro import owner
    with pytest.raises(ValueError):
        owner.set_password('short')
    owner.set_password('correct horse')
    stored = open(owned.config['OWNER_FILE'], encoding='utf-8').read()
    assert 'correct horse' not in stored and json.loads(stored)['password_hash']      # only the hash is kept
    c = owned.test_client()
    assert c.post('/login', data={'password': 'correct horse'}).status_code == 302     # no form token: refused
    assert '<b>Demo data.</b>' in c.get('/').get_data(as_text=True)
    _login(c)
    html = c.get('/').get_data(as_text=True)
    assert '<b>Demo data.</b>' not in html and 'Your data' in html and 'Log out' in html
    c.post('/logout', data={'csrf': _csrf(c, '/')})
    assert '<b>Demo data.</b>' in c.get('/').get_data(as_text=True)


def test_wrong_attempts_lock_and_next_stays_on_site(owned):
    from metro import owner
    owner.set_password('correct horse')
    c = owned.test_client()
    for _ in range(5):
        _login(c, 'wrong')
    assert owner.locked_until()
    _login(c)                                                                         # right, but locked
    assert '<b>Demo data.</b>' in c.get('/').get_data(as_text=True)
    d = owner.load()
    d['locked_until'] = ''
    owner.save(d)
    r = c.post('/login', data={'csrf': _csrf(c), 'password': 'correct horse', 'next': '//evil.example'})
    assert r.headers['Location'].endswith('/')                                       # never to another site


def test_metropolia_pages_only_behind_the_login(owned, monkeypatch):
    from metro import owner
    from metro.rag import ingest, sources
    monkeypatch.delenv('METRO_REAL_SOURCES', raising=False)
    owner.set_password('correct horse')
    c = owned.test_client()
    r = c.post('/settings/metropolia', data={'csrf': _csrf(c, '/'), 'on': '1', 'contact': 'me@metropolia.fi'})
    assert '/login' in r.headers['Location'] and not owner.pages_on()                 # not logged in: refused
    _login(c)
    c.post('/settings/metropolia', data={'csrf': _csrf(c, '/settings'), 'on': '1', 'contact': ''})
    assert not owner.pages_on()                                                       # no contact: refused
    started = []
    monkeypatch.setattr(ingest, 'start', lambda app, *a, **k: started.append(1) or True)   # never the real site in a test
    c.post('/settings/metropolia', data={'csrf': _csrf(c, '/settings'), 'on': '1', 'contact': 'me@metropolia.fi'})
    assert owner.pages_on() and 'contact: me@metropolia.fi' in sources.user_agent()
    assert started == [1]                                                             # switched on: the first read starts
    assert 'Source pages: Metropolia' in c.get('/knowledge').get_data(as_text=True)   # credited, while logged in
    c.post('/logout', data={'csrf': _csrf(c, '/')})
    assert 'Source pages: Metropolia' not in c.get('/knowledge').get_data(as_text=True)  # logged out: the demo pages
    owner.set_pages(True, '')                                                          # no contact: the crawler refuses
    with owned.test_request_context():
        with pytest.raises(RuntimeError):
            ingest.crawl(['student-guide'], 1)


def test_a_stale_page_is_left_out(owned, monkeypatch):
    from datetime import timedelta
    from metro import clock
    from metro.db import execute
    from metro.rag import index, search, sources
    monkeypatch.setattr(sources, 'in_use', lambda: True)            # logged in, the pages switched on
    index.upsert('https://opiskelijan.metropolia.fi/en/printing', 'Printing', 'student-guide', 'x',
                 [('Printing', ['Print with the web print service and release the job with your key card.'])])
    assert search.search('print key card', mode='keyword')['chunks']
    execute('UPDATE kb_documents SET fetched_at = ?', (clock.iso(clock.now() - timedelta(days=8)),))
    assert not search.search('print key card', mode='keyword')['chunks']               # not refreshed for a week: out


def test_the_demo_and_your_data_answer_differently(tmp_path, monkeypatch):
    """The same question, logged out and logged in: each answer comes from its own data, nothing crosses over. No outer app
    context here, so every request starts fresh, as in the real app."""
    import sqlite3
    from datetime import timedelta
    from metro import clock, owner
    from metro.ai import llm
    monkeypatch.setattr(llm, 'ready', lambda: True)
    monkeypatch.setattr(llm, 'chat', lambda *a, **k: {'content': ''})       # the code's routes and cards answer
    app = create_app({'TESTING': True, 'OWNER_LOGIN': True, 'DATABASE': str(tmp_path / 'real.db'), 'BACKGROUND_SYNC': False})
    with app.app_context():
        owner.set_password('correct horse')
    c = app.test_client()
    c.get('/')                                                                 # logged out: the demo fills itself
    c.get('/login')
    with app.app_context():                                                    # YOUR data: written straight into its file
        from metro.db import init_db
        init_db()
    con = sqlite3.connect(str(tmp_path / 'real.db'))
    con.execute("INSERT INTO assignments (external_id, source, course_code, course_name, title, due, status, created_at) "
                "VALUES ('real:1', 'moodle', 'TX99', 'My real course', 'My real essay', ?, 'open', ?)",
                (clock.iso(clock.now() + timedelta(days=2)), clock.iso(clock.now())))
    con.commit()
    con.close()

    def ask(q):
        r = c.post('/assistant', json={'text': q}).get_json()
        return r['answer'] + ' ' + str(r.get('cards'))

    demo = ask('What is due this week?')
    assert 'My real essay' not in demo and 'Sprint 2 review report' in demo          # the demo's own deadlines
    _login(c)
    mine = ask('What is due this week?')
    assert 'My real essay' in mine and 'Sprint 2 review report' not in mine          # only yours
    c.post('/logout', data={'csrf': _csrf(c, '/')})
    hist = str(c.get('/assistant').get_json())
    assert 'My real essay' not in hist and 'What is due this week?' in hist          # the demo's chat, not yours


def test_setup_once_from_the_terminal(app, monkeypatch):
    """flask --app app setup: the password, the links and the contact, once; the links are never printed or stored plainly."""
    from metro import owner, sync
    from metro.db import query
    monkeypatch.setattr(sync, 'run_all', lambda: [('timetable', True, {})])        # no network in a test
    answers = '\n'.join(['correct horse', 'correct horse',
                         'https://lukkarit.example/ical/secret111', 'n',
                         'https://moodle.example/calendar/export_execute.php?t=secret222', 'n',
                         'me@example.com']) + '\n'
    out = app.test_cli_runner().invoke(args=['setup'], input=answers)
    assert out.exit_code == 0, out.output
    assert 'secret111' not in out.output and 'secret222' not in out.output
    assert 'Ready.' in out.output
    stored = str([dict(r) for r in query('SELECT * FROM settings')])
    assert 'secret111' not in stored and 'secret222' not in stored                # encrypted at rest
    assert owner.has_password() and owner.pages_on() and owner.contact() == 'me@example.com'
    from metro import moodle, timetable
    from metro.links import urls
    assert len(urls(timetable.KEY)) == 1 and len(moodle.calendar_links()) == 1


def test_the_password_from_settings(owned):
    """The first password is set in Settings (then logged in); changing it asks the current one; only the hash is kept."""
    from metro import owner
    c = owned.test_client()
    page = c.get('/settings').get_data(as_text=True)
    assert 'Set password' in page and 'Your login' in page
    t = _csrf(c, '/settings')
    assert 'not the same' in c.post('/settings/password', data={'csrf': t, 'new': 'correct horse', 'again': 'other horse'},
                                     follow_redirects=True).get_data(as_text=True)
    c.post('/settings/password', data={'csrf': t, 'new': 'correct horse', 'again': 'correct horse'})
    assert owner.has_password() and 'correct horse' not in open(owned.config['OWNER_FILE'], encoding='utf-8').read()
    page = c.get('/settings').get_data(as_text=True)
    assert 'Logged in' in page and 'Lukkarikone: your timetable' in page               # straight to adding the links
    t = _csrf(c, '/settings')
    assert 'Wrong password' in c.post('/settings/password', data={'csrf': t, 'current': 'nope nope', 'new': 'battery staple',
                                                                   'again': 'battery staple'}, follow_redirects=True).get_data(as_text=True)
    c.post('/settings/password', data={'csrf': t, 'current': 'correct horse', 'new': 'battery staple', 'again': 'battery staple'})
    assert owner.check('battery staple')[0]
    other = owned.test_client()                                    # someone else cannot replace a set password
    other.post('/settings/password', data={'csrf': _csrf(other, '/settings'), 'new': 'evil evil1', 'again': 'evil evil1'})
    assert owner.check('battery staple')[0]
