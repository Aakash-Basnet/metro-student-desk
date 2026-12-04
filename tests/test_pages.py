from metro.ai import bot
from metro.cli import seed_demo
from metro.db import query


def test_every_page_renders(app, client):
    seed_demo()
    for path in ['/', '/assignments', '/classes', '/ahead', '/degree', '/roadmaps', '/assistant', '/settings', '/courses/TX00EY22', '/courses', '/knowledge']:
        r = client.get(path)
        assert r.status_code == 200, path
    assert b'Databases exam' in client.get('/assignments').data


def _class_day():
    """The demo has classes Monday to Friday: 'tomorrow' when that is a weekday, else Monday, so the tests pass on any day.
    -> (what the student asks, the day's label, how the first line names it)"""
    from datetime import timedelta
    from metro import clock
    if (clock.today() + timedelta(days=1)).weekday() < 5:
        return 'tomorrow', 'Tomorrow', ' tomorrow'
    return 'monday', 'Monday', ' on Monday'


def test_tick_an_assignment(app, client):
    seed_demo()
    a = query("SELECT * FROM assignments WHERE status = 'open' LIMIT 1", one=True)
    client.post(f"/assignments/{a['id']}/done")
    assert query('SELECT status FROM assignments WHERE id = ?', (a['id'],), one=True)['status'] == 'submitted'
    client.post(f"/assignments/{a['id']}/open")
    assert query('SELECT status FROM assignments WHERE id = ?', (a['id'],), one=True)['status'] == 'open'


def test_bot_tools(app):
    seed_demo()
    due = bot.run_tool('deadlines', {'days': 7})
    assert due and all(d['days_left'] <= 7 for d in due)
    r = bot.run_tool('mark_assignment_done', {'assignment': 'ER diagram'})
    assert r['ok'] and r['marked'] == 'ER diagram for the library system'
    assert bot.run_tool('mark_assignment_done', {'assignment': 'zzz'})['ok'] is False
    assert bot.run_tool('add_reminder', {'text': 'Book a room', 'date': '2030-01-04'})['ok']


def test_assistant_without_ai(app, client):
    # the AI is off: the knowledge search answers by rules; no page is about resits, so it says it could not find it
    r = client.post('/assistant', json={'text': 'How do I apply for a resit?'})
    assert r.status_code == 200 and 'could not find' in r.get_json()['answer']


def test_bot_dates_are_worked_out_by_code(app):
    from datetime import timedelta
    from metro import clock
    today = clock.today()
    fri = bot._day('friday')
    assert fri.weekday() == 4 and today < fri <= today + timedelta(days=7)
    assert bot._day('tomorrow') == today + timedelta(days=1)
    assert bot.run_tool('add_reminder', {'text': 'x', 'date': '2020-01-01'})['ok'] is False
    assert bot._route('What should I study today?')[0] == 'study_today'
    assert bot._route('Any classes tomorrow?') == ('classes', {'date': 'tomorrow'})


def test_assignments_are_listed(app, client):
    seed_demo()
    html = client.get('/assignments').get_data(as_text=True)
    assert 'Sprint 2 review report' in html and 'No open assignments' not in html


def test_bot_answers_come_as_organised_cards(app):
    from metro.ai import blocks
    seed_demo()
    due = bot.run_tool('deadlines', {'days': 14})
    card = blocks.build('deadlines', {'days': 14}, due)
    labels = [g['label'] for g in card['groups']]
    assert labels[0] == 'Late' and 'Next 2 days' in labels and card['count'] == len(due)
    assert all(it['url'].startswith('/assignments#a-') for g in card['groups'] for it in g['items'])
    late = card['groups'][0]['items'][0]
    assert late['tag_cls'] == 'late' and late['title'] == 'Reflection essay, sprint 1'
    ask, label, _ = _class_day()
    cls = blocks.build('classes', {}, bot.run_tool('classes', {'date': ask}))
    assert cls['groups'][0]['label'].startswith(label) and cls['groups'][0]['items'][0]['time']
    ok = blocks.build('add_reminder', {}, bot.run_tool('add_reminder', {'text': 'Book a room', 'date': 'friday'}))
    assert ok['type'] == 'confirm' and ok['ok'] and 'Book a room' in ok['text']
    assert blocks.build('search_knowledge', {}, {'found': False}) is None
    # with a card below it, the model's text keeps only its first line
    assert blocks.lead('You have four due.\n- Essay: Fri\n- Quiz: Mon', True) == 'You have four due.'


def test_today_groups_its_cards(app, client):
    seed_demo()
    html = client.get('/').get_data(as_text=True)
    assert 'Late · 1' in html and 'Next 2 days · 1' in html and 'This week · 2' in html


def test_demo_and_real_data_are_apart(tmp_path, monkeypatch):
    """Everything in tmp_path: the test never opens the real files in instance/."""
    from metro import create_app
    from metro.ai import llm
    from metro.db import demo_on, query as q, set_demo
    monkeypatch.setattr(llm, 'ready', lambda: False)                 # quick: no model
    real = create_app({'TESTING': True, 'BACKGROUND_SYNC': False, 'DATABASE': str(tmp_path / 'metro.db')})
    assert real.config['DEMO_DATABASE'] == str(tmp_path / 'demo.db') and real.config['MODE_FILE'] == str(tmp_path / 'mode')
    demo = create_app({'TESTING': True, 'DATABASE': str(tmp_path / 'only-demo.db')}, demo=True)
    assert demo.config['DEMO'] and not demo.config['BACKGROUND_SYNC'] and demo.config['DEMO_DATABASE'] == demo.config['DATABASE']
    # `seed` always fills the DEMO database, never the real one
    r = real.test_cli_runner().invoke(args=['seed', '--reset'])
    assert r.exit_code == 0, r.output
    with real.app_context():
        assert not q('SELECT 1 FROM assignments LIMIT 1')            # the real data: still empty
    client = real.test_client()
    with real.test_request_context():
        assert not demo_on()
        set_demo(True)
        assert demo_on()
        set_demo(False)
    # the switch in the sidebar: on shows the demo, off shows the real data again; nothing is deleted
    client.post('/demo')
    assert 'Demo data' in client.get('/').get_data(as_text=True) and b'Sprint 2 review report' in client.get('/assignments').data
    client.post('/demo')
    assert b'Sprint 2 review report' not in client.get('/assignments').data
    client.post('/demo')
    assert b'Sprint 2 review report' in client.get('/assignments').data   # still there
    assert b'nothing is synced' in client.post('/sync', follow_redirects=True).data


def test_clean_demo_keeps_real_data(app):
    from metro.cli import clean_demo
    from metro.db import execute, now_iso
    seed_demo()
    # real data next to the demo: a real lesson and a real Moodle deadline, and one of the demo's course codes in real use
    execute("INSERT INTO lessons (uid, title, code, location, start, end, status) VALUES "
            "('real-1', 'Real course', 'TX00RE01-3001', 'MPA1', '2030-01-01T08:00:00+00:00', '2030-01-01T10:00:00+00:00', 'active')")
    execute("INSERT INTO assignments (external_id, source, course_code, title, due, status, created_at) VALUES "
            "('mcal:1', 'moodle-calendar', 'TX00EY22', 'Real homework', '2030-01-02T21:59:00+00:00', 'open', ?)", (now_iso(),))
    n = clean_demo()
    assert n['assignments'] == 11 and n['lessons'] > 40
    assert query("SELECT COUNT(*) AS n FROM lessons WHERE uid LIKE 'demo-%'", one=True)['n'] == 0
    assert query("SELECT title FROM assignments", one=False)[0]['title'] == 'Real homework'
    assert query("SELECT 1 FROM lessons WHERE uid = 'real-1'", one=True)
    assert query("SELECT 1 FROM courses WHERE code = 'TX00EY22'", one=True)          # used by real data: kept
    assert not query("SELECT 1 FROM courses WHERE code = 'TX00EY45'", one=True)      # demo only: gone
    assert not query("SELECT 1 FROM tasks WHERE assignment_id NOT IN (SELECT id FROM assignments)", one=True)


def test_asking_for_a_roadmap_goes_to_the_builder(app):
    seed_demo()
    assert bot._forced('Make me a roadmap for Mobile Application Development') == \
        ('build_roadmap', {'course': 'Mobile Application Development'})
    r = bot.run_tool('build_roadmap', {'course': 'Mobile'})
    assert r['ok'] is False and 'local model' in r['say']        # tests run without the model
    assert bot.run_tool('build_roadmap', {'course': 'Underwater basket weaving'})['ok'] is False


def test_clean_demo_gives_a_shared_course_back_its_real_name(app):
    from metro.cli import clean_demo
    from metro.db import execute
    seed_demo()
    execute("INSERT INTO lessons (uid, title, code, location, start, end, status) VALUES "
            "('real-db', 'Tietokannat', 'TX00EY22-3099', 'MPA1', '2030-01-01T08:00:00+00:00', '2030-01-01T10:00:00+00:00', 'active')")
    n = clean_demo()
    c = query("SELECT * FROM courses WHERE code = 'TX00EY22'", one=True)
    assert c['name'] == 'Tietokannat' and c['summary'] == '' and c['credits'] is None and c['source'] == 'timetable'
    assert n['course page items'] == 35 and not query('SELECT 1 FROM course_items', one=True)   # both demo courses' pages


def test_course_this_week_and_dated_sections(app, client):
    from metro.db import execute
    seed_demo()
    execute("INSERT INTO course_items (course_code, section, name, kind, position) VALUES "
            "('TX00EY22', '4.11. Oppitunnilla', 'Kotitehtävä 3', 'assign', 900), ('TX00EY22', 'Lesson 9: 28.8.', 'Slides', 'resource', 901)")
    html = client.get('/courses/TX00EY22').get_data(as_text=True)
    assert 'This week in this course' in html and 'ER diagram for the library system' in html     # homework due this week
    assert 'Lessons and their homework' in html and 'Kotitehtävä 3' in html and '4.11. Oppitunnilla' in html


def test_notifications_are_off_until_turned_on(app, client):
    from metro.db import execute
    seed_demo()
    assert client.get('/notify/today').get_json() == {'on': False}
    client.post('/settings/notify', data={'on': '1'})
    from metro import clock
    from datetime import timedelta
    from datetime import datetime, time
    late_today = datetime.combine(clock.today(), time(23, 58), tzinfo=clock.tz())        # today, whatever the hour now
    execute("UPDATE assignments SET due = ? WHERE title = 'Sprint 2 review report'", (clock.iso(late_today),))
    r = client.get('/notify/today').get_json()
    assert r['on'] and r['summary']['title'].startswith('Today') and 'late' in r['summary']['body']
    assert [d['title'] for d in r['deadlines']] == ['Due today: Sprint 2 review report']
    client.post('/settings/notify', data={})
    assert client.get('/notify/today').get_json() == {'on': False}


def test_data_cards_get_a_first_line_from_the_code(app):
    from metro.ai import blocks
    seed_demo()
    card = blocks.build('deadlines', {'days': 7}, bot.run_tool('deadlines', {'days': 7}))
    line = blocks.code_lead([card])
    assert line.startswith(f"{card['count']} due soon: 1 late") and line.endswith('.')
    ask, _, named = _class_day()
    cls = blocks.build('classes', {}, bot.run_tool('classes', {'date': ask}))
    lead = blocks.code_lead([cls])
    assert named in lead and 'on tomorrow' not in lead and ' in ' in lead      # a few classes: named, with the room
    assert blocks.code_lead([{'type': 'confirm', 'ok': True, 'text': 'x'}]) is None       # an action keeps the model's line


def test_a_day_without_classes_is_said_plainly(app):
    from datetime import timedelta
    from metro import clock
    from metro.ai import blocks
    tomorrow = clock.today() + timedelta(days=1)
    card = blocks.build('classes', {}, {'date': tomorrow.isoformat(), 'lessons': []})
    assert card['empty'] == f"No classes tomorrow ({tomorrow.strftime('%d %b')})."
    later = clock.today() + timedelta(days=4)
    card = blocks.build('classes', {}, {'date': later.isoformat(), 'lessons': []})
    assert card['empty'] == f"No classes on {later.strftime('%A')} ({later.strftime('%d %b')})."
    assert blocks.code_lead([card]) == card['empty']


def test_oma_record_is_a_marked_mock(client):
    assert client.get('/oma').status_code == 302                    # the old address: now a view of Degree
    html = client.get('/degree?view=oma').data.decode()
    assert 'From OMA (mock)' in html and 'Your record' in html
    assert '<strong>A mock.</strong> What Metro could read from OMA' in html
    assert 'Aino Virtanen' in html and 'Databases' in html and 'Signup until' in html
    from metro import oma_demo
    r = oma_demo.view()
    assert r['credits'] == 18 and r['grade'] == 4                     # 4, 5, 3, 4 weighted by credits: a whole number
    assert [t['label'] for t in r['terms']] == ['Spring 2026', 'Autumn 2025']   # Communication Skills, graded in January: autumn


def test_the_two_views_of_the_demo_record_agree():
    """The demo's own record and its OMA mock show the same courses: passed, running now and next semester."""
    from metro import cli, oma_demo
    mine = {c[0]: c[4] for c in cli.DEMO_COURSES}
    assert all(mine.get(n[0]) == 'planned' for n in oma_demo.NEXT)
    assert {c[0] for c in oma_demo.RUNNING} <= {k for k, v in mine.items() if v == 'running'}
    assert {c[0] for c in oma_demo.PASSED} == {k for k, v in mine.items() if v == 'passed'}
