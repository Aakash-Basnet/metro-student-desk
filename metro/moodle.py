"""Moodle, two ways in, both with the student's own access:

1. A Moodle token (Moodle > Preferences > Security keys): ALL enrolled courses, their assignments with deadlines and whether each
   is handed in or graded, and each course's contents (its sections and activities), which the roadmap builder reads.
2. The calendar export link (Moodle > Calendar > Export calendar > Get calendar URL): the deadlines only.

The token and the link are kept encrypted and never sent to the page. No files are downloaded.
"""
import re

import requests

from . import clock, courses, ical, links
from .db import execute, log_sync, now_iso, query, set_setting, setting
from .secret import decrypt, encrypt

TAG_RE = re.compile(r'<[^>]+>')


def base_url():
    return str(setting('moodle_url', 'https://moodle.metropolia.fi')).rstrip('/')


def plain(html, n=2000):
    return re.sub(r'\s+', ' ', TAG_RE.sub(' ', html or '')).strip()[:n]


class MoodleError(Exception):
    pass


def ws(token, fn, **params):
    data = {'wstoken': token, 'wsfunction': fn, 'moodlewsrestformat': 'json'}
    data.update({k: str(v) for k, v in params.items()})
    try:
        res = requests.post(f'{base_url()}/webservice/rest/server.php', data=data, timeout=20)
        body = res.json()
    except (requests.RequestException, ValueError) as e:
        raise MoodleError('Moodle did not answer.') from e
    if isinstance(body, dict) and body.get('exception'):
        if body.get('errorcode') == 'invalidtoken':
            raise MoodleError('The Moodle token is not valid.')
        raise MoodleError(body.get('message') or 'Moodle refused.')
    return body


# ------------------------------------------------------------------ the token

def token_allowed():
    """The token waits for Metropolia's OK (METRO_MOODLE_TOKEN=1); until then the demo shows what it adds."""
    import os
    return os.environ.get('METRO_MOODLE_TOKEN') == '1'


def save_token(token):
    if not token_allowed():
        raise MoodleError('The Moodle token is off until Metropolia allows it. The demo shows what it adds.')
    t = (token or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9]{16,128}', t):
        raise MoodleError('That is not a Moodle token.')
    ws(t, 'core_webservice_get_site_info')  # saved only once Moodle accepts it
    set_setting('moodle_token', encrypt(t))


def token():
    return decrypt(setting('moodle_token', '')) if token_allowed() else ''


def forget_token():
    set_setting('moodle_token', None)


def _course_code(mc):
    return (courses.base_code(mc.get('idnumber', '')) or courses.base_code(mc.get('shortname', ''))
            or courses.base_code(mc.get('fullname', '')) or (mc.get('shortname') or f"moodle-{mc['id']}")[:40])


def sync():
    """Everything the token can read. Returns a tally; also leaves a 'found already handed in' note."""
    t = token()
    if not t:
        return None
    try:
        result = _sync(t)
    except Exception as e:  # noqa: BLE001
        log_sync('moodle', False, e)
        raise
    log_sync('moodle', True, f"{result['courses']} courses, {result['added']} new assignments, {result['updated']} updated")
    note_found('Moodle', result['added'], result['handed_in'])
    return result


def _sync(t):
    me = ws(t, 'core_webservice_get_site_info')
    enrolled = ws(t, 'core_enrol_get_users_courses', userid=me['userid']) or []
    by_id = {}
    for mc in enrolled:
        row = courses.upsert(_course_code(mc), mc.get('fullname', '')[:120], 'moodle', mc['id'], plain(mc.get('summary'), 1500))
        by_id[mc['id']] = row
        _contents(t, mc['id'], row['code'])
    added = handed_in = updated = 0
    if by_id:
        params = {f'courseids[{i}]': cid for i, cid in enumerate(by_id)}
        got = ws(t, 'mod_assign_get_assignments', **params)
        for course in got.get('courses', []):
            c = by_id.get(course['id'])
            if not c:
                continue
            for a in course.get('assignments', []):
                status = _submission(t, a['id'])
                kind = _save_assignment(c, a, status)
                if kind == 'added':
                    added += 1
                    handed_in += status in ('submitted', 'graded')
                else:
                    updated += 1
    set_setting('moodle_synced_at', now_iso())
    return {'courses': len(by_id), 'added': added, 'handed_in': handed_in, 'updated': updated}


def _submission(t, assign_id):
    try:
        st = ws(t, 'mod_assign_get_submission_status', assignid=assign_id)
    except MoodleError:
        return ''
    last = st.get('lastattempt') or {}
    sub = last.get('submission') or last.get('teamsubmission') or {}
    if last.get('gradingstatus') == 'graded' or (st.get('feedback') or {}).get('grade'):
        return 'graded'
    return 'submitted' if sub.get('status') == 'submitted' else 'open'


def _save_assignment(c, a, site):
    ext = f"moodle:cm{a['cmid']}"
    due = clock.iso(_from_ts(a['duedate'])) if a.get('duedate') else None
    old = query('SELECT * FROM assignments WHERE external_id = ?', (ext,), one=True)
    fields = {
        'course_code': c['code'], 'course_name': c['name'], 'title': (a.get('name') or '')[:200],
        'description': plain(a.get('intro')), 'due': due, 'url': f"{base_url()}/mod/assign/view.php?id={a['cmid']}",
        'site_status': site, 'synced_at': now_iso(),
    }
    done_on_site = site in ('submitted', 'graded')
    if old:
        # handed in on Moodle: so it is; otherwise the student's own tick stays
        if done_on_site:
            fields['status'] = 'submitted'
        sets = ', '.join(f'{k} = ?' for k in fields)
        execute(f'UPDATE assignments SET {sets} WHERE id = ?', (*fields.values(), old['id']))
        return 'updated'
    execute(
        'INSERT INTO assignments (external_id, source, course_code, course_name, title, description, due, url, status, '
        'site_status, found_handed_in, synced_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (ext, 'moodle', fields['course_code'], fields['course_name'], fields['title'], fields['description'], due,
         fields['url'], 'submitted' if done_on_site else 'open', site, 1 if done_on_site else 0, now_iso(), now_iso()),
    )
    return 'added'


def _from_ts(ts):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(int(ts), tz=timezone.utc)


def _contents(t, course_id, code):
    """The course page as sections and activities (no files), kept for the course view and the roadmap builder."""
    try:
        sections = ws(t, 'core_course_get_contents', courseid=course_id) or []
    except MoodleError:
        return
    execute('DELETE FROM course_items WHERE course_code = ?', (code,))
    pos = 0
    for s in sections:
        for m in s.get('modules', []):
            if m.get('modname') == 'label' or not m.get('name'):
                continue
            pos += 1
            execute('INSERT INTO course_items (course_code, section, name, kind, url, position) VALUES (?, ?, ?, ?, ?, ?)',
                    (code, plain(s.get('name'), 120), plain(m['name'], 200), m.get('modname', ''), m.get('url', ''), pos))


# ------------------------------------------------------------------ the calendar export link

DUE_RE = re.compile(r'\s*(?:is due|due|closes|määräaika|sulkeutuu|päättyy)\s*$', re.I)
SKIP_RE = re.compile(r'\b(opens|avautuu|alkaa)\s*$', re.I)


CAL_KEY, CAL_OLD_KEY = 'moodle_calendars', 'moodle_calendar'   # several links; the old single one moves into the list


def save_calendar_link(url, label=''):
    """Adds a Moodle calendar export link. Returns False when the same link is saved already."""
    url = (url or '').strip()
    if not re.match(r'^(https?|webcal)://', url) or 'calendar' not in url:
        raise MoodleError('That is not a Moodle calendar link (Calendar > Export calendar > Get calendar URL).')
    return links.add(CAL_KEY, re.sub(r'^webcal://', 'https://', url), label, CAL_OLD_KEY)


def calendar_links():
    return links.all_links(CAL_KEY, CAL_OLD_KEY)


def calendar_link():
    """Is any calendar link saved (the first one, or '')."""
    u = links.urls(CAL_KEY, CAL_OLD_KEY)
    return u[0] if u else ''


def forget_calendar_link(link_id):
    links.remove(CAL_KEY, link_id)


def sync_calendar():
    """Every saved calendar link; a deadline in two of them is kept once (its uid, or its title and time)."""
    urls = links.urls(CAL_KEY, CAL_OLD_KEY)
    if not urls:
        return None
    total = {'added': 0, 'updated': 0}
    failed = []
    for i, url in enumerate(urls, 1):
        try:
            res = requests.get(url, timeout=20)
            if 'BEGIN:VCALENDAR' not in res.text:
                raise MoodleError('The link did not return a calendar.')
            r = import_calendar(res.text)
            total['added'] += r['added']
            total['updated'] += r['updated']
        except Exception as e:  # noqa: BLE001 - the other links still count
            failed.append(f'link {i}: {links.safe_error(e)}')
    if failed and len(failed) == len(urls):
        log_sync('moodle-calendar', False, '; '.join(failed))
        raise MoodleError('; '.join(failed))
    log_sync('moodle-calendar', not failed, f"{total['added']} new deadlines, {total['updated']} updated"
             + (f" ({'; '.join(failed)})" if failed else ''))
    note_found('the Moodle calendar', total['added'], 0)
    return total


def norm(title):
    return re.sub(r'[^a-z0-9äöå]+', ' ', DUE_RE.sub('', title).lower()).strip()


def import_calendar(text):
    added = updated = 0
    for e in ical.parse(text, setting('timezone', clock.DEFAULT_TZ)):
        if e['cancelled'] or SKIP_RE.search(e['summary']) or not DUE_RE.search(e['summary']):
            continue
        title = DUE_RE.sub('', e['summary']).strip()[:200]
        cat = e['categories']
        code = courses.base_code(cat) or courses.base_code(e['summary'])
        if code:
            courses.upsert(code, '', 'moodle')
        due = clock.iso(e['start'])
        ext = f"mcal:{e['uid']}"
        old = query('SELECT * FROM assignments WHERE external_id = ?', (ext,), one=True)
        if old is None:
            # the same deadline already known from the token sync: not twice
            for a in query('SELECT * FROM assignments WHERE due = ?', (due,)):
                if norm(a['title']) == norm(title):
                    old = a
                    break
        if old:
            execute('UPDATE assignments SET due = ?, synced_at = ? WHERE id = ?', (due, now_iso(), old['id']))
            updated += 1
        else:
            execute(
                'INSERT INTO assignments (external_id, source, course_code, course_name, title, description, due, url, '
                "status, synced_at, created_at) VALUES (?, 'moodle-calendar', ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
                (ext, code, courses.name_of(code) if code else cat[:120], title, e['description'][:2000], due,
                 '', now_iso(), now_iso()),
            )
            added += 1
    return {'added': added, 'updated': updated}


# ------------------------------------------------------------------ what a sync found

def note_found(where, added, handed_in):
    """Said once on the Assignments page: 'Found 3 assignments already handed in: kept under Done'."""
    if handed_in:
        set_setting('found_note', f'{where}: found {handed_in} assignment{"s" if handed_in != 1 else ""} '
                                  'already handed in, kept under Done.')
    elif added:
        set_setting('found_note', f'{where}: {added} new assignment{"s" if added != 1 else ""}.')
