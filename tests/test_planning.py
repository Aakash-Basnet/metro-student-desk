import json
from datetime import datetime, time, timedelta

from metro import clock, courses, planner, transcript
from metro.ai import llm, roadmap, tasks
from metro.db import execute, now_iso, query


def add_assignment(title, days, hour=23, status='open'):
    due = clock.iso(datetime.combine(clock.today() + timedelta(days=days), time(hour, 59), tzinfo=clock.tz()))
    return execute("INSERT INTO assignments (external_id, source, course_code, course_name, title, due, status, created_at) "
                   "VALUES (?, 'demo', 'TX00EY22', 'Databases', ?, ?, ?, ?)", (f'x:{title}', title, due, status, now_iso()))


def test_rules_plan_stays_before_the_deadline(app):
    aid = add_assignment('ER diagram', 6)
    a = query('SELECT * FROM assignments WHERE id = ?', (aid,), one=True)
    assert tasks.plan_assignment(a, use_ai=False) == 'code'
    steps = query("SELECT * FROM tasks WHERE assignment_id = ? AND kind = 'step' ORDER BY on_date", (aid,))
    days = [clock.as_date(s['on_date']) for s in steps]
    assert days == sorted(days) and days[0] >= clock.today() and days[-1] <= clock.today() + timedelta(days=6)
    reminders = query("SELECT * FROM tasks WHERE assignment_id = ? AND kind = 'reminder'", (aid,))
    assert {r['on_date'] for r in reminders} == {(clock.today() + timedelta(days=d)).isoformat() for d in (3, 5)}


def test_ai_plan_dates_are_checked(app, monkeypatch):
    aid = add_assignment('SQL part 2', 4)
    far = (clock.today() + timedelta(days=30)).isoformat()
    past = (clock.today() - timedelta(days=3)).isoformat()
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: {'steps': [
        {'title': 'Read the brief', 'minutes': 5, 'day': past},
        {'title': 'Write the queries', 'minutes': 999, 'day': far},
        {'title': 'Hand in', 'minutes': 20, 'day': 'not a date'}], 'reminder': 'SQL part 2 is due tomorrow night.'})
    a = query('SELECT * FROM assignments WHERE id = ?', (aid,), one=True)
    assert tasks.plan_assignment(a, use_ai=True) == 'ai'
    steps = query("SELECT * FROM tasks WHERE assignment_id = ? AND kind = 'step' ORDER BY id", (aid,))
    assert steps[0]['on_date'] == clock.today().isoformat()                       # never in the past
    assert steps[1]['on_date'] == (clock.today() + timedelta(days=4)).isoformat()  # never after the deadline
    assert steps[1]['minutes'] == 240 and steps[0]['minutes'] == 15
    assert steps[2]['on_date'] >= steps[1]['on_date']
    r = query("SELECT * FROM tasks WHERE assignment_id = ? AND kind = 'reminder' AND made_by = 'ai'", (aid,), one=True)
    assert r['title'] == 'SQL part 2 is due tomorrow night.'


def test_plan_all_replans_a_moved_deadline(app):
    aid = add_assignment('Report', 5)
    tasks.plan_all()
    assert tasks.plan_all() == {'ai': 0, 'code': 0}
    execute('UPDATE assignments SET due = ? WHERE id = ?', (clock.iso(clock.now() + timedelta(days=9)), aid))
    assert tasks.plan_all()['code'] == 1


def test_groups_and_exams(app):
    add_assignment('Late one', -2)
    add_assignment('Soon one', 1)
    add_assignment('Midterm exam', 10)
    g = planner.grouped_open()
    assert [a['title'] for a in g['late']] == ['Late one'] and [a['title'] for a in g['soon']] == ['Soon one']
    assert [e['title'] for e in planner.exams()] == ['Midterm exam']


def test_ahead_counts_work(app):
    add_assignment('This week', 0)
    weeks = planner.ahead()
    assert len(weeks) == 4 and weeks[0]['work_hours'] == 2.0 and weeks[0]['due'][0]['title'] == 'This week'


def test_transcript(app):
    courses.upsert('TX00EX11', 'Programming 1', 'you')
    r = transcript.apply('Opintosuoritusote\nProgramming 1 5 cr 4 12.12.2025\nTX00EX20-3001 Web Basics 5 op 3 1.6.2026\nnoise')
    assert r['lines'] == 2 and r['matched'] == ['Programming 1'] and r['added'] == ['Web Basics']
    assert planner.degree()['passed'] == 10


def test_roadmap_assembly(app, monkeypatch):
    answers = iter([
        {'title': 'Databases roadmap', 'description': 'SQL step by step.',
         'waves': [{'title': 'Modelling', 'result': 'an ER diagram'}, {'title': 'SQL', 'result': 'queries'}],
         'topics': [{'title': 'Keys', 'wave': 1}, {'title': 'ER diagrams', 'wave': 1}, {'title': 'keys', 'wave': 1},
                    {'title': 'Joins', 'wave': 2}, {'title': 'Views', 'wave': 9}]},
        {'topics': [{'title': 'Keys', 'outcomes': ['Name a primary key'], 'minutes': 45}, {'title': 'ER diagrams', 'outcomes': []}]},
        {'topics': [{'title': 'Joins', 'outcomes': ['Write an inner join', 'Write a left join'], 'minutes': 'x'}]},
    ])
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: next(answers))
    inp = {'course': 'Databases', 'source': 'Week 1: keys'}
    plan = roadmap.outline(inp)
    assert [t['title'] for t in plan['topics']] == ['Keys', 'ER diagrams', 'Joins', 'Views']   # the duplicate is gone
    assert plan['topics'][-1]['wave'] == 2                                                   # a wave out of range is clamped
    roadmap.details(inp, plan, 1)
    roadmap.details(inp, plan, 2)
    rid = execute("INSERT INTO roadmaps (course_code, created_at) VALUES ('TX00EY22', ?)", (now_iso(),))
    roadmap.save(rid, plan)
    rows = query('SELECT * FROM topics WHERE roadmap_id = ? ORDER BY position', (rid,))
    assert [r['minutes'] for r in rows] == [45, 90, 90, 90]
    assert json.loads(rows[1]['outcomes'])[0]['text'] == 'Explain ER diagrams in your own words'
    assert query('SELECT status FROM roadmaps WHERE id = ?', (rid,), one=True)['status'] == 'ready'


def test_prerequisites_are_checked_by_code():
    topics = [{'title': 'Kotlin basics and syntax', 'wave': 1, 'needs': ['Room database']},   # a later topic: dropped
              {'title': 'Classes', 'wave': 1, 'needs': ['Kotlin basics']},                     # a near miss: found
              {'title': 'Compose layouts', 'wave': 2, 'needs': []},                            # none: a strand of its own
              {'title': 'State', 'wave': 2, 'needs': ['Compose layouts', 'Classes', 'Kotlin basics and syntax']},
              {'title': 'Room database', 'wave': 3, 'needs': ['Room database', 'Nonsense']}]   # itself / unknown: dropped
    roadmap.link_prerequisites(topics)
    assert [t['requires'] for t in topics] == [[], [0], [], [2, 1, 0], []]                  # nothing is made up
    assert all(j < i for i, t in enumerate(topics) for j in t['requires'])                  # never a loop


def _roadmap_with_tree():
    rid = execute("INSERT INTO roadmaps (course_code, title, goal, status, created_at) VALUES "
                  "('TX00EY45', 'Mobile', 'Publish a weather app', 'ready', ?)", (now_iso(),))
    plan = {'title': 'Mobile', 'description': '', 'goal': 'Publish a weather app',
            'waves': [{'title': 'Kotlin'}, {'title': 'Compose'}],
            'topics': roadmap.link_prerequisites([
                {'title': 'Kotlin basics', 'wave': 1, 'needs': []}, {'title': 'Classes', 'wave': 1, 'needs': ['Kotlin basics']},
                {'title': 'Layouts', 'wave': 2, 'needs': ['Kotlin basics']}, {'title': 'State', 'wave': 2, 'needs': ['Classes', 'Layouts']}])}
    for t in plan['topics']:
        t['outcomes'] = ['x']
    roadmap.save(rid, plan)
    return rid


def test_topics_are_locked_until_their_prerequisites_are_done(app, client):
    rid = _roadmap_with_tree()
    t = {r['title']: r for r in query('SELECT * FROM topics WHERE roadmap_id = ?', (rid,))}
    client.post(f"/roadmaps/{rid}/topics/{t['State']['id']}")                  # locked: refused
    assert query('SELECT done FROM topics WHERE id = ?', (t['State']['id'],), one=True)['done'] == 0
    html = client.get(f'/roadmaps/{rid}').get_data(as_text=True)
    assert 'First: Classes, Layouts' in html and 'Publish a weather app' in html
    for name in ('Kotlin basics', 'Classes', 'Layouts'):
        client.post(f"/roadmaps/{rid}/topics/{t[name]['id']}")
    client.post(f"/roadmaps/{rid}/topics/{t['State']['id']}")                  # now open
    assert query('SELECT done FROM topics WHERE id = ?', (t['State']['id'],), one=True)['done'] == 1


def test_the_tree_layout(app):
    rid = _roadmap_with_tree()
    g = roadmap.tree(query('SELECT * FROM topics WHERE roadmap_id = ? ORDER BY position', (rid,)), 'Publish a weather app')
    states = {n['title']: n['state'] for n in g['nodes']}
    assert states == {'Kotlin basics': 'open', 'Classes': 'locked', 'Layouts': 'locked', 'State': 'locked'}
    assert len(g['columns']) == 2 and g['goal']['y'] > max(n['y'] for n in g['nodes'])      # top-down: the goal at the bottom
    assert all(0 <= n['x'] and n['x'] + g['node_w'] <= g['width'] for n in g['nodes'])        # nothing cut off at the side
    # 4 lines between topics (Classes<-Kotlin, Layouts<-Kotlin, State<-Classes, State<-Layouts) and 1 to the goal (State)
    assert len([e for e in g['edges'] if e['state'] != 'goal']) == 4 and len([e for e in g['edges'] if e['state'] == 'goal']) == 1


def test_the_linking_pass_makes_a_tree_not_a_line(monkeypatch):
    topics = [{'title': t, 'wave': w} for t, w in [('Kotlin basics', 1), ('Android Studio setup', 1), ('Classes', 1),
                                                    ('Compose layouts', 2), ('Room database', 3), ('Weather app', 3)]]
    answer = {'links': [{'topic': 2, 'needs': []}, {'topic': 3, 'needs': [1]}, {'topic': 4, 'needs': [2, 3]},
                        {'topic': 5, 'needs': [3, 5, 9, 'x']}, {'topic': 6, 'needs': [4, 5, 1, 2]}, 'junk']}
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: answer)
    roadmap.relink(topics, 'Mobile')
    assert [t['requires'] for t in topics] == [[], [], [0], [1, 2], [2], [3, 4, 0]]
    # two strands start at once (Kotlin, Android Studio); Room builds on Classes, two stages back, not on the topic before it
    assert sum(1 for t in topics if not t['requires']) == 2


def test_study_today_has_the_closest_deadlines_and_one_open_topic(app):
    from metro.ai import tasks
    from metro.cli import seed_demo
    seed_demo()
    rid = execute("INSERT INTO roadmaps (course_code, title, status, created_at) VALUES ('TX00EY45', 'Mobile', 'ready', ?)", (now_iso(),))
    for pos, title, req, done in [(1, 'Kotlin basics', '[]', 1), (2, 'Classes', '[1]', 0), (3, 'Room', '[2]', 0)]:
        execute("INSERT INTO topics (roadmap_id, wave, position, title, minutes, requires, done) VALUES (?, 1, ?, ?, 60, ?, ?)",
                (rid, pos, title, req, done))
    r = tasks.study_today(refresh=True)
    kinds = [it['kind'] for it in r['items']]
    assert kinds == ['deadline', 'deadline', 'roadmap']
    assert r['items'][0]['why'].startswith('Reflection essay, sprint 1') and '(late)' in r['items'][0]['why']   # the closest first
    assert '(in 2 days)' in r['items'][1]['why']                                                            # worked out by code
    assert r['items'][2]['title'] == 'Classes'                                     # the open topic; Room is still locked


def test_programme_import(app):
    from metro import programme
    from metro.cli import seed_demo
    seed_demo()                                  # has TX00EX11 Programming 1 (passed) and Databases
    data = {'title': 'IT', 'credits': 240,
            'groups': [{'key': 'core', 'name': 'Core studies', 'credits': 20}, {'key': 'free', 'name': 'Free choice', 'credits': 10}],
            'courses': [{'code': 'TX00EX11', 'name': 'Programming One', 'credits': 5, 'group': 'core'},     # known by code
                        {'code': 'TX00ZZ01', 'name': 'databases', 'credits': 5, 'group': 'core'},           # known by name
                        {'code': '', 'name': 'Metropolia Minno 1', 'credits': 5, 'group': 'free'},           # no code
                        {'code': 'TX00ZZ02', 'name': 'Algorithms', 'credits': 10, 'group': 'Core studies'}]}  # group by name
    r = programme.apply(data)
    assert r == {'added': 2, 'matched': 2, 'title': 'IT'}
    p1 = query("SELECT * FROM courses WHERE code = 'TX00EX11'", one=True)
    assert p1['status'] == 'passed' and p1['grade'] == '4' and p1['name'] == 'Programming 1'      # kept as it was
    assert query("SELECT status, grp FROM courses WHERE code = 'NC-METROPOLIA-MINNO-1'", one=True)['grp'] == 'Free choice'
    assert programme.apply(data)['added'] == 0                                                   # never duplicated
    core = next(g for g in programme.progress()['groups'] if g['name'] == 'Core studies')
    assert core['credits'] == 20 and core['missing'] >= 0
    import pytest
    with pytest.raises(programme.ProgrammeError):
        programme.apply('not json')


def test_the_real_programme_file_reads(app):
    import json, os
    from metro import programme
    path = os.path.join(os.path.dirname(__file__), '..', 'import', 'metropolia-it-se-ml.programme.json')
    if not os.path.exists(path):        # private, not in the repository
        return
    p = programme.parse(open(path, encoding='utf-8').read())
    assert len(p['courses']) == 38 and len(p['groups']) == 8 and len({c['code'] for c in p['courses']}) == 38


def test_study_suggestions_react_to_a_tick(app, client):
    from metro.ai import tasks
    from metro.cli import seed_demo
    seed_demo()
    rid = execute("INSERT INTO roadmaps (course_code, title, status, created_at) VALUES ('TX00EY45', 'Mobile', 'ready', ?)", (now_iso(),))
    ids = [execute("INSERT INTO topics (roadmap_id, wave, position, title, minutes, requires, done) VALUES (?, 1, ?, ?, 60, ?, 0)",
                   (rid, pos, title, req)) for pos, title, req in [(1, 'Kotlin basics', '[]'), (2, 'Classes', '[1]')]]
    first = tasks.study_today(refresh=True)['items']
    assert [it['kind'] for it in first] == ['deadline', 'deadline', 'roadmap'] and first[2]['title'] == 'Kotlin basics'
    late = first[0]['assignment_id']
    client.post(f'/assignments/{late}/done')                        # the first deadline is handed in
    after = query("SELECT value FROM settings WHERE key = 'study_today'", one=True)
    items = json.loads(after['value'])['items']
    assert first[1]['assignment_id'] == items[0]['assignment_id']   # the other one stays, with its words
    assert items[1].get('next') and items[1]['assignment_id'] not in (late, first[1]['assignment_id'])   # the next closest
    client.post(f'/roadmaps/{rid}/topics/{ids[0]}')                  # the roadmap topic is done
    items = json.loads(query("SELECT value FROM settings WHERE key = 'study_today'", one=True)['value'])['items']
    assert items[-1]['kind'] == 'roadmap' and items[-1]['title'] == 'Classes' and items[-1].get('next')


def test_the_models_dates_and_invented_names_are_taken_out():
    """Measured 2026-12-03: a reminder said "On Tuesday, December 5" for a Saturday; a plan named chapters the course never did."""
    from metro.ai.tasks import invented_names, no_dates
    assert no_dates('On Tuesday, December 5, review your ER diagram.') == 'Review your ER diagram.'
    assert no_dates('On 2026-12-04, make sure all exercises are completed.') == 'Make sure all exercises are completed.'
    assert no_dates('Hand in the report by Friday.') == 'Hand in the report.'
    assert no_dates('Check all content before the deadline.') == 'Check all content before the deadline.'
    d = 'In Moodle, 90 minutes, chapters 1 to 6.'
    assert invented_names('Review chapter 1: Sets and Logic', d) == 'Review chapter 1'
    assert invented_names('Review chapter 3: Matrices', 'Chapter 3: Matrices and determinants') == 'Review chapter 3: Matrices'
