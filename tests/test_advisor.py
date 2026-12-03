"""The registration advisor: the code checks every course against the rules, the model chooses, and the code checks the
model's choice (a wrong answer never reaches the student). Runs on the OMA mock; the model is faked here."""
from datetime import date

from metro.ai import advisor, bot, llm

TODAY = date(2026, 12, 2)


def test_every_rule_gives_its_reason(app):
    c = advisor.check(TODAY)
    why = {p['name']: p['why'] for p in c['not_possible']}
    assert any('full' in w for w in why['Game Development'])
    assert any('taught in Finnish only' in w for w in why['Swedish for Engineers'])
    assert any('signup closed' in w for w in why['Data Visualisation'])
    assert any('signup opens' in w for w in why['Innovation Project'])
    assert any('needs 120 credits' in w for w in why['Work placement'])
    possible = {p['name']: p for p in c['possible']}
    assert possible['Computer Networks']['clashes_with'] == ['TX00FD01']           # the same Monday afternoon
    assert any('finish this semester' in n for n in possible['Web Back-end Development']['notes'])
    assert any('not in your study plan' in n for n in possible['Mobile Game UX']['notes'])
    assert c['room'] == 20                                                         # 30 minus the 10 already in


def test_the_code_checks_the_models_choice(app):
    c = advisor.check(TODAY)
    wrong = [{'code': 'TX99ZZ99', 'reason': 'made up'},                           # not a course
             {'code': 'TX00FD07', 'reason': 'full'},                              # not possible
             {'code': 'TX00FA10', 'reason': 'ok'}, {'code': 'TX00FD01', 'reason': 'clashes with the one above'},
             {'code': 'TX00FA22', 'reason': 'ok'}, {'code': 'TX00FA30', 'reason': 'ok'},
             {'code': 'TX00EZ50', 'reason': 'ok'}, {'code': 'TX00FC09', 'reason': 'over the room'}]
    picks = advisor.validate(wrong, c)
    assert [p['code'] for p in picks] == ['TX00FA10', 'TX00FA22', 'TX00FA30', 'TX00EZ50']
    assert sum(p['credits'] for p in picks) <= c['room']


def test_a_wrong_answer_falls_back_and_a_short_one_is_completed(app, monkeypatch):
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: {'picks': [{'code': 'TX99ZZ99', 'reason': 'x'}]})
    r = advisor.advise(use_ai=True, today=TODAY)
    assert r['made_by'] == 'code' and r['total'] == 20                             # nothing usable: the rules choose
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: {'picks': [{'code': 'TX00EZ50', 'reason': 'Cloud closes first'}]})
    r = advisor.advise(use_ai=True, today=TODAY)
    assert r['made_by'] == 'ai' and r['picks'][0]['code'] == 'TX00EZ50'
    assert any(p['added'] for p in r['picks']) and r['total'] > 5                  # the check filled the room, and says so

    def down(*a, **k):
        raise llm.AIUnavailable('off')
    monkeypatch.setattr(llm, 'ask_json', down)
    assert advisor.advise(use_ai=True, today=TODAY)['made_by'] == 'code'


def test_reasons_use_names_and_never_call_a_running_course_completed(app):
    c = advisor.check(TODAY)
    out = advisor._names('builds on a completed prerequisite (Databases), same window as TX00FA10', c)
    assert out == 'builds on Databases (finishing this semester), same window as Computer Networks'


def test_the_page_and_the_assistant(app, client):
    from metro.db import set_setting
    set_setting('ai_on', False)
    html = client.get('/degree?view=oma').data.decode()
    assert 'Registration advisor' in html and 'Ask the advisor' in html
    client.post('/degree/advice')
    html = client.get('/degree?view=oma').data.decode()
    assert 'sign up by' in html and 'Not possible' in html and 'you register in OMA yourself' in html
    assert bot._data_first('What should I sign up for next semester?') == ('registration_advice', {})
    assert bot._data_first('Which courses should I take next spring?') == ('registration_advice', {})
    assert bot._data_first('How do I enrol for the academic year?') is None


def test_found_in_the_full_check(app):
    """2026-12-03: a reminder request was taken over by the classes route; "can't I register" listed the picks; the mock's
    deadline drifted a day from Metropolia's real registration window."""
    assert bot._data_first('Remind me on Friday at 3pm to book a study room') is None       # an action, not a read
    assert bot._data_first('What room is my databases class in on Monday?') == ('classes', {'date': 'monday'})
    assert bot._data_first("Which courses can't I register for next spring, and why?") == ('registration_advice', {'focus': 'not'})
    from metro import oma_demo
    assert oma_demo.window_end(date(2026, 12, 3)) == date(2026, 12, 15)      # inside the real window: its real end
    assert oma_demo.window_end(date(2027, 1, 10)) == date(2027, 1, 23)       # outside: counted from today
    c = advisor.check(date(2026, 12, 3))
    assert {p['closes'] for p in c['possible'] if p['name'] != 'Cloud Services'} == {date(2026, 12, 15)}


def test_the_pace_counts_this_academic_year_against_55(app):
    from datetime import date
    from metro import oma_demo
    p = oma_demo.pace(date(2026, 12, 3))
    # the made-up student: nothing passed yet this year, 25 running, 10 enrolled for spring; last year only 18
    assert (p['year'], p['passed'], p['running'], p['enrolled'], p['planned']) == ('2026–27', 0, 25, 10, 35)
    assert p['short'] == 20 and not p['on_track'] and p['last_year'] == 18
    assert oma_demo.pace(date(2026, 12, 3), picks=20)['on_track']                 # the advisor's picks close it
    assert oma_demo.pace(date(2027, 3, 1), picks=20)['picks'] == 0                # in spring, next semester is next year


def test_the_advice_says_where_the_year_lands(app, monkeypatch):
    from datetime import date
    from metro.ai import advisor, blocks
    monkeypatch.setattr(advisor.clock, 'today', lambda: date(2026, 12, 3))
    a = advisor.advise(use_ai=False, today=date(2026, 12, 3))
    assert a['pace']['picks'] == a['total'] and a['pace']['total'] == 35 + a['total']
    lead = blocks.code_lead([blocks.build('registration_advice', {}, a)])
    assert f"{35 + a['total']} of 55 credits in 2026–27" in lead


def test_on_track_is_answered_by_the_code(app, monkeypatch):
    from datetime import date
    from metro.ai import blocks, bot
    monkeypatch.setattr(bot.clock, 'today', lambda: date(2026, 12, 3))
    name, args = bot._data_first('Am I on track for 55 credits this year?')
    assert (name, args) == ('oma_record', {'focus': 'pace'})
    lead = blocks.code_lead([blocks.build(name, args, bot.run_tool(name, args))])
    assert lead.startswith('20 credits short: 35 of 55 credits in 2026–27') and 'Ask the advisor' in lead


def test_the_check_prefers_picks_that_reach_55(app, monkeypatch):
    """Measured 2026-12-03: the model chose Web Back-end, Cloud Services and Professional English (13 cr; topped up to 18 of
    20) and the year ended 2 credits short. The check now finds the set that fills the room, keeping the model's picks it can."""
    from datetime import date
    from metro.ai import advisor, llm
    monkeypatch.setattr(advisor.clock, 'today', lambda: date(2026, 12, 3))
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: {'picks': [
        {'code': 'TX00FA30', 'reason': 'Fills Core.'}, {'code': 'TX00EZ50', 'reason': 'Closes first.'},
        {'code': 'TX00FC09', 'reason': 'Languages.'}], 'summary': 'Selected three courses including Professional English.'})
    a = advisor.advise(use_ai=True, today=date(2026, 12, 3))
    codes = [p['code'] for p in a['picks']]
    assert a['total'] == a['room'] == 20 and a['pace']['on_track'] and a['pace']['total'] == 55
    assert codes[:2] == ['TX00FA30', 'TX00EZ50'] and 'TX00FC09' not in codes      # the model's picks kept where they fit
    assert a['made_by'] == 'ai' and a['summary'] == 'The check swapped out Professional English for courses that fill the credit room.'
    assert any(s['code'] == 'TX00FC09' and 'swapped out' in s['why'] for s in a['skipped'])
    assert all(p['added'] for p in a['picks'] if p['code'] not in ('TX00FA30', 'TX00EZ50'))


def test_a_choice_that_fills_the_room_is_left_alone(app, monkeypatch):
    from datetime import date
    from metro.ai import advisor, llm
    monkeypatch.setattr(llm, 'ask_json', lambda *a, **k: {'picks': [{'code': c, 'reason': 'ok'} for c in
                                                                    ('TX00FA30', 'TX00EZ50', 'TX00FA10', 'TX00FA22')], 'summary': 'Four.'})
    a = advisor.advise(use_ai=True, today=date(2026, 12, 3))
    assert [p['code'] for p in a['picks']] == ['TX00FA30', 'TX00EZ50', 'TX00FA10', 'TX00FA22']
    assert a['summary'] == 'Four.' and not any(p['added'] for p in a['picks'])
