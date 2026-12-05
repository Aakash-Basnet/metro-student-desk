from datetime import timedelta

import pytest

from metro import clock, filters, ical, timetable
from metro.db import query


def ics(events):
    body = ''.join(
        f"BEGIN:VEVENT\r\nUID:{uid}\r\nDTSTART;TZID=Europe/Helsinki:{s}\r\nDTEND;TZID=Europe/Helsinki:{e}\r\n"
        f"SUMMARY:{summary}\r\nLOCATION:{loc}\r\nEND:VEVENT\r\n" for uid, s, e, summary, loc in events)
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{body}END:VCALENDAR\r\n"


def stamp(day, hhmm):
    return day.strftime('%Y%m%d') + 'T' + hhmm.replace(':', '') + '00'


def test_split_title():
    assert timetable.split_title('Databases TX00EY22-3015') == ('Databases', 'TX00EY22-3015')
    assert timetable.split_title('Info session') == ('Info session', '')


def test_import_moves_and_cancels(app):
    d = clock.today() + timedelta(days=2)
    first = ics([('a1', stamp(d, '09:00'), stamp(d, '12:00'), 'Databases TX00EY22-3015', 'MPC5022'),
                 ('a2', stamp(d, '13:00'), stamp(d, '15:00'), 'Mathematics TX00EY09-3011', 'Teams')])
    r = timetable.import_text(first)
    assert r == {'added': 2, 'moved': 0, 'removed': 0, 'total': 2}
    lesson = query("SELECT * FROM lessons WHERE uid = 'a1'", one=True)
    assert clock.local(lesson['start']).hour == 9          # read in Helsinki time
    assert query("SELECT online FROM lessons WHERE uid = 'a2'", one=True)['online'] == 1
    assert {c['code'] for c in query('SELECT code FROM courses')} == {'TX00EY22', 'TX00EY09'}

    second = ics([('a1', stamp(d, '10:00'), stamp(d, '13:00'), 'Databases TX00EY22-3015', 'MPC5022')])
    assert timetable.import_text(second)['removed'] == 0      # an uploaded file never cancels (it may be part of the week)
    query("UPDATE lessons SET start = ?, end = ? WHERE uid = 'a1'", (clock.iso(clock.now()), clock.iso(clock.now())))
    from metro.db import get_db
    get_db().commit()
    r = timetable.apply(ical.parse(second, 'Europe/Helsinki'))   # the links' path: what left the feed is cancelled
    assert r['moved'] == 1 and r['removed'] == 1
    assert query("SELECT note FROM lessons WHERE uid = 'a1'", one=True)['note'].startswith('moved from')
    assert query("SELECT status FROM lessons WHERE uid = 'a2'", one=True)['status'] == 'removed'

    # on the pages, a lesson moved within the same day names only the old time
    start = query("SELECT start FROM lessons WHERE uid = 'a1'", one=True)['start']
    same_day = 'moved from ' + clock.local(start).strftime('%a %d %b') + ' 09:00'
    assert filters.lesson_note(same_day, start) == 'moved from 09:00'
    assert filters.lesson_note('moved from Mon 01 Jan 09:00', start) == 'moved from Mon 01 Jan 09:00'
    assert filters.lesson_note('cancelled', start) == 'cancelled'


def test_not_a_calendar(app):
    with pytest.raises(ValueError):
        timetable.import_text('<html>login</html>')


def fake_links(monkeypatch, feeds):
    """feeds: {url: ics text, or an Exception to raise}."""
    def fetch(url):
        f = feeds[url]
        if isinstance(f, Exception):
            raise f
        return ical.parse(f, 'Europe/Helsinki')
    monkeypatch.setattr(timetable, '_fetch', fetch)


def test_several_links_are_saved_encrypted_and_shown_short(app):
    from metro.db import setting
    assert timetable.save_link('https://lukkarit.example/ical/aaa111', 'My group') is True
    assert timetable.save_link('webcal://lukkarit.example/ical/bbb222') is True
    assert timetable.save_link('https://lukkarit.example/ical/aaa111') is False          # the same link: not twice
    saved = timetable.saved()
    assert [l['label'] for l in saved] == ['My group', 'Link 2']
    assert saved[1]['url'] == 'https://lukkarit.example/ical/bbb222'
    assert 'aaa111' not in str(setting('timetable_links'))                               # stored encrypted
    assert saved[0]['shown'] == 'lukkarit.example · …a111'
    timetable.forget_link(saved[0]['id'])
    assert [l['label'] for l in timetable.saved()] == ['Link 1']


def test_the_old_single_link_moves_into_the_list(app):
    from metro.db import set_setting
    from metro.secret import encrypt
    set_setting('timetable_link', encrypt('https://lukkarit.example/ical/old'))
    assert [l['url'] for l in timetable.saved()] == ['https://lukkarit.example/ical/old']
    assert timetable.link() == 'https://lukkarit.example/ical/old'


def test_links_never_cancel_each_others_lessons(app, monkeypatch):
    d = clock.today() + timedelta(days=2)
    group = ics([('g1', stamp(d, '09:00'), stamp(d, '12:00'), 'Databases TX00EY22-3015', 'MPC5022')])
    elective = ics([('e1', stamp(d, '13:00'), stamp(d, '15:00'), 'Cloud Services TX00EZ50-3001', 'MPA2015')])
    timetable.save_link('https://l.example/a')
    timetable.save_link('https://l.example/b')
    fake_links(monkeypatch, {'https://l.example/a': group, 'https://l.example/b': elective})
    r = timetable.refresh()
    assert r['added'] == 2 and r['removed'] == 0
    r = timetable.refresh()                     # read again: both stay
    assert r['removed'] == 0
    assert query("SELECT COUNT(*) AS n FROM lessons WHERE status = 'active'", one=True)['n'] == 2


def test_a_failed_link_cancels_nothing(app, monkeypatch):
    d = clock.today() + timedelta(days=2)
    group = ics([('g1', stamp(d, '09:00'), stamp(d, '12:00'), 'Databases TX00EY22-3015', 'MPC5022')])
    elective = ics([('e1', stamp(d, '13:00'), stamp(d, '15:00'), 'Cloud Services TX00EZ50-3001', 'MPA2015')])
    timetable.save_link('https://l.example/a')
    timetable.save_link('https://l.example/b')
    fake_links(monkeypatch, {'https://l.example/a': group, 'https://l.example/b': elective})
    timetable.refresh()
    fake_links(monkeypatch, {'https://l.example/a': group, 'https://l.example/b': ValueError('HTTP 503')})
    r = timetable.refresh()
    assert r['removed'] == 0
    assert query("SELECT status FROM lessons WHERE uid = 'e1'", one=True)['status'] == 'active'
    fake_links(monkeypatch, {'https://l.example/a': ValueError('down'), 'https://l.example/b': ValueError('down')})
    with pytest.raises(ValueError):
        timetable.refresh()


def test_settings_show_the_state_never_the_link(app, client, monkeypatch):
    import requests

    def unreachable(url):       # a requests error repeats the whole link: it must never reach the page or the log
        raise requests.ConnectionError(f"HTTPSConnectionPool: Max retries exceeded with url: {url}")
    monkeypatch.setattr(timetable, '_fetch', unreachable)
    page = client.get('/settings').get_data(as_text=True)
    assert 'Not set up' in page and 'Lukkarikone: your timetable' in page   # nothing saved: one box to paste it once
    client.post('/settings/timetable', data={'link': 'https://lukkarit.example/ical/secret999', 'label': 'My group'})
    page = client.get('/settings').get_data(as_text=True)
    assert 'failed' in page and 'Lukkarikone: your timetable' not in page     # saved: the state, and the box is gone
    assert 'secret999' not in page                                            # never the whole link
    assert 'secret999' not in str([dict(r) for r in query('SELECT * FROM sync_log')])
    assert 'could not be reached' in client.post('/settings/timetable', data={'link': 'https://lukkarit.example/ical/x2'},
                                                 follow_redirects=True).get_data(as_text=True)


def test_own_exams_and_events(app, client):
    from metro import planner
    d = clock.today() + timedelta(days=3)
    client.post('/classes/own', data={'title': 'Databases retake', 'kind': 'exam', 'date': d.isoformat(), 'start': '09:00',
                                      'end': '12:00', 'place': 'MPA1001', 'course': 'TX00EY22'})
    client.post('/classes/own', data={'title': 'Group meeting', 'kind': 'event', 'date': d.isoformat(), 'start': '13:00', 'end': '14:00'})
    rows = query("SELECT * FROM lessons WHERE uid LIKE 'own:%' ORDER BY start")
    assert [r['title'] for r in rows] == ['Databases retake exam', 'Group meeting']
    assert clock.local(rows[0]['start']).hour == 9
    assert [e['title'] for e in planner.exams()] == ['Databases retake exam']            # an exam card
    assert len(timetable.on_day(d)) == 2                                                   # in the week grid
    # a timetable sync never cancels them
    feed = ics([('x1', stamp(d, '15:00'), stamp(d, '16:00'), 'Mathematics TX00EY09-3011', 'MPD3009')])
    assert timetable.apply(ical.parse(feed, 'Europe/Helsinki'))['removed'] == 0
    assert query("SELECT COUNT(*) AS n FROM lessons WHERE uid LIKE 'own:%' AND status = 'active'", one=True)['n'] == 2
    assert b'Databases retake exam' in client.get('/classes').data
    client.post('/classes/own/delete', data={'uid': rows[1]['uid']})
    assert query("SELECT COUNT(*) AS n FROM lessons WHERE uid LIKE 'own:%'", one=True)['n'] == 1


def test_a_lesson_with_a_new_id_is_not_cancelled(app):
    """The feed renumbers a lesson (or two links carry it): same course, same start and end is the same lesson. It is
    neither cancelled nor shown twice, and an old false "cancelled" is cleaned up."""
    d = clock.today() + timedelta(days=2)
    timetable.apply(ical.parse(ics([('old1', stamp(d, '09:00'), stamp(d, '12:00'), 'Databases TX00EY22-3015', 'MPC5022')]),
                               'Europe/Helsinki'))
    renumbered = ics([('new1', stamp(d, '09:00'), stamp(d, '12:00'), 'Databases TX00EY22-3015', 'MPC5022'),
                      ('new2', stamp(d, '09:00'), stamp(d, '12:00'), 'Databases TX00EY22-3015', 'MPC5022')])
    r = timetable.apply(ical.parse(renumbered, 'Europe/Helsinki'))
    assert r['removed'] == 0
    rows = query('SELECT * FROM lessons')
    assert len(rows) == 1 and rows[0]['status'] == 'active' and rows[0]['note'] in (None, '')
    assert timetable.recent_changes() == []


def test_old_steps_leave_today_once_the_deadline_passed(app):
    from metro.ai import tasks
    from metro.db import execute
    now, today = clock.now(), clock.today()
    execute("INSERT INTO assignments (id, external_id, source, title, course_code, due, status, created_at) VALUES (1, 't:1', 'demo', 'Old essay', 'TX1', ?, 'open', '2026-01-01')",
            (clock.iso(now - timedelta(days=10)),))
    execute("INSERT INTO assignments (id, external_id, source, title, course_code, due, status, created_at) VALUES (2, 't:2', 'demo', 'Report', 'TX2', ?, 'open', '2026-01-01')",
            (clock.iso(now + timedelta(days=3)),))
    for aid, title in ((1, 'Outline the essay'), (2, 'Draft the report')):
        execute("INSERT INTO tasks (assignment_id, kind, title, on_date, done, created_at) VALUES (?, 'step', ?, ?, 0, '2026-01-01')",
                (aid, title, (today - timedelta(days=2)).isoformat()))
    shown = [t['title'] for t in tasks.tasks_for(today)]
    assert shown == ['Draft the report']                     # still due: its late step shows; the old one does not
