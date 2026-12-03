"""THE OWNER: one person's login, which turns the demo off and the real data on.

The demo is the open, default view. The student's own data (their timetable, Moodle, notes) and Metropolia's real public
pages are shown only after logging in. This follows Metropolia Communications' condition for using its public content: the
demo must be access-restricted, at a minimum password-protected.

- The password is never stored in plain text and never in the repository: only its salted hash, in owner.json next to the
  database (instance/, which git ignores). It is set in Settings (or from a terminal: flask --app app set-password).
- Fail-safe: with no password set, nobody can log in, so the real data cannot be opened from the browser by accident.
- Five wrong attempts lock the login for five minutes. A login lasts twelve hours; Log out ends it at once.
- owner.json also keeps the crawler's contact address and whether Metropolia's pages are switched on (both local).
"""
import json
import os
import secrets
from datetime import timedelta

from flask import current_app, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import clock

LOCK_AFTER = 5
LOCK_FOR = timedelta(minutes=5)
SESSION_FOR = timedelta(hours=12)
MIN_LENGTH = 8


def _path():
    return current_app.config['OWNER_FILE']


def load():
    try:
        with open(_path(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(data):
    os.makedirs(os.path.dirname(_path()), exist_ok=True)
    tmp = _path() + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, _path())


def has_password():
    return bool(load().get('password_hash'))


def set_password(password):
    if len(password or '') < MIN_LENGTH:
        raise ValueError(f'The password needs at least {MIN_LENGTH} characters.')
    d = load()
    d.update(password_hash=generate_password_hash(password), failed=0, locked_until='')
    save(d)


def locked_until():
    until = load().get('locked_until')
    return clock.parse(until) if until and clock.parse(until) > clock.now() else None


def check(password):
    """(True, '') when right; (False, why) when wrong, locked or not set. Wrong attempts count towards the lock."""
    d = load()
    if not d.get('password_hash'):
        return False, 'No password is set yet.'
    if locked_until():
        return False, f"Too many wrong attempts: try again after {clock.local(locked_until()).strftime('%H:%M')}."
    if check_password_hash(d['password_hash'], password or ''):
        d.update(failed=0, locked_until='')
        save(d)
        return True, ''
    d['failed'] = d.get('failed', 0) + 1
    if d['failed'] >= LOCK_AFTER:
        d.update(failed=0, locked_until=clock.iso(clock.now() + LOCK_FOR))
    save(d)
    return False, 'Wrong password.'


# ------------------------------------------------------------------ the browser session

def log_in():
    session.clear()
    session.permanent = True
    session['owner_at'] = clock.iso(clock.now())


def log_out():
    session.pop('owner_at', None)


def logged_in():
    at = session.get('owner_at')
    if not at:
        return False
    try:
        return clock.parse(at) > clock.now() - SESSION_FOR and has_password()
    except (TypeError, ValueError):
        return False


def csrf_token():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_urlsafe(24)
    return session['csrf']


def csrf_ok(token):
    return bool(token) and secrets.compare_digest(str(token), str(session.get('csrf', '')))


# ------------------------------------------------------------------ Metropolia's public pages (permission and contact)

def contact():
    """The crawler's contact address (it is sent in every request, as promised to Metropolia)."""
    return load().get('contact', '').strip()


def pages_on():
    return bool(load().get('metropolia_pages'))


def set_pages(on, contact_address=None, granted=None):
    d = load()
    d['metropolia_pages'] = bool(on)
    if contact_address is not None:
        d['contact'] = contact_address.strip()
    if granted is not None:
        d['permission_granted'] = granted
    save(d)


def permission_granted():
    return load().get('permission_granted', '')
