from datetime import timedelta

import pytest

from metro import clock, moodle
from metro.db import query, setting


def fake_ws(due_ts):
    def ws(token, fn, **params):
        if fn == 'core_webservice_get_site_info':
            return {'userid': 7}
        if fn == 'core_enrol_get_users_courses':
            return [{'id': 11, 'shortname': 'TX00EY22-3015', 'idnumber': '', 'fullname': 'Databases', 'summary': '<p>SQL</p>'},
                    {'id': 12, 'shortname': 'SUOMI1', 'idnumber': '', 'fullname': 'Finnish 1', 'summary': ''}]
        if fn == 'core_course_get_contents':
            return [{'name': 'Week 1', 'modules': [{'name': 'Slides', 'modname': 'resource', 'url': 'u'},
                                                   {'name': 'x', 'modname': 'label'}]}]
        if fn == 'mod_assign_get_assignments':
            return {'courses': [{'id': 11, 'assignments': [
                {'id': 1, 'cmid': 101, 'name': 'ER diagram', 'intro': '<b>Draw</b> it', 'duedate': due_ts},
                {'id': 2, 'cmid': 102, 'name': 'Normalisation', 'intro': '', 'duedate': due_ts}]},
                {'id': 12, 'assignments': [{'id': 3, 'cmid': 103, 'name': 'Kotitehtävä 1', 'intro': '', 'duedate': 0}]}]}
        if fn == 'mod_assign_get_submission_status':
            return {'lastattempt': {'submission': {'status': 'submitted' if params['assignid'] == 2 else 'new'}}}
        raise AssertionError(fn)
    return ws


def test_sync_all_courses(app, monkeypatch):
    due = int((clock.now() + timedelta(days=5)).timestamp())
    monkeypatch.setattr(moodle, 'ws', fake_ws(due))
    monkeypatch.setattr(moodle, 'token', lambda: 'x' * 32)
    r = moodle.sync()
    assert r == {'courses': 2, 'added': 3, 'handed_in': 1, 'updated': 0}
    rows = {a['title']: a for a in query('SELECT * FROM assignments')}
    assert rows['ER diagram']['status'] == 'open' and rows['ER diagram']['description'] == 'Draw it'
    assert rows['Normalisation']['status'] == 'submitted' and rows['Normalisation']['found_handed_in'] == 1
    assert rows['Kotitehtävä 1']['due'] is None               # a deadline is never made up
    assert rows['Kotitehtävä 1']['course_code'] == 'SUOMI1'   # every course, not only the coded ones
    assert 'already handed in' in setting('found_note')
    assert [i['name'] for i in query('SELECT * FROM course_items')] == ['Slides', 'Slides']
    r = moodle.sync()                                          # synced again: nothing twice
    assert r['added'] == 0 and r['updated'] == 3
    assert query('SELECT COUNT(*) AS n FROM assignments', one=True)['n'] == 3


def test_bad_token(app):
    with pytest.raises(moodle.MoodleError):
        moodle.save_token('not a token!')


def test_calendar_link_dedupes(app, monkeypatch):
    due = clock.now() + timedelta(days=3)
    monkeypatch.setattr(moodle, 'ws', fake_ws(int(due.timestamp())))
    monkeypatch.setattr(moodle, 'token', lambda: 'x' * 32)
    moodle.sync()
    stamp = due.strftime('%Y%m%dT%H%M%SZ')

    def ev(uid, summary, cat=''):
        c = f'CATEGORIES:{cat}\r\n' if cat else ''
        return f'BEGIN:VEVENT\r\nUID:{uid}\r\nDTSTART:{stamp}\r\nDTEND:{stamp}\r\nSUMMARY:{summary}\r\n{c}END:VEVENT\r\n'

    cal = ('BEGIN:VCALENDAR\r\n' + ev('9@m', 'ER diagram is due', 'TX00EY22-3015') + ev('10@m', 'Quiz 2 closes', 'TX00EY22-3015')
           + ev('11@m', 'Quiz 2 opens') + 'END:VCALENDAR\r\n')
    r = moodle.import_calendar(cal)
    assert r == {'added': 1, 'updated': 1}   # the ER diagram was known; the quiz is new; "opens" is skipped
    assert query("SELECT course_code FROM assignments WHERE title = 'Quiz 2'", one=True)['course_code'] == 'TX00EY22'


def test_token_waits_for_permission(app, monkeypatch):
    monkeypatch.delenv('METRO_MOODLE_TOKEN', raising=False)
    with pytest.raises(moodle.MoodleError, match='off until Metropolia allows it'):
        moodle.save_token('a' * 32)
    from metro.db import set_setting
    from metro.secret import encrypt
    set_setting('moodle_token', encrypt('a' * 32))   # saved before the switch: not used
    assert moodle.token() == ''
