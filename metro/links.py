"""Saved links (the Lukkarikone iCal links, the Moodle calendar links): several per source, each encrypted on its own.

Stored as a list in one setting: [{"id": "a1b2c3", "label": "My group", "box": <encrypted url>}].
The page never shows a whole link (it is a key to the student's data): only its site and its last characters.
"""
import secrets
from urllib.parse import urlparse

from .db import set_setting, setting
from .secret import decrypt, encrypt


def _migrate(key, old_key):
    """The old single link (before several were allowed) moves into the list once."""
    old = setting(old_key) if old_key else None
    if old:
        items = setting(key) or []
        items.append({'id': secrets.token_hex(3), 'label': '', 'box': old})
        set_setting(key, items)
        set_setting(old_key, None)


def all_links(key, old_key=None):
    """[{'id', 'label', 'url', 'shown'}], in the order they were added."""
    _migrate(key, old_key)
    out = []
    for i, it in enumerate(setting(key) or [], 1):
        url = decrypt(it.get('box', ''))
        if url:
            out.append({'id': it['id'], 'label': it.get('label') or f'Link {i}', 'url': url, 'shown': shown(url)})
    return out


def urls(key, old_key=None):
    return [x['url'] for x in all_links(key, old_key)]


def add(key, url, label='', old_key=None):
    """Adds the link unless the same one is saved already. Returns False for a duplicate."""
    _migrate(key, old_key)
    if url in urls(key):
        return False
    items = setting(key) or []
    items.append({'id': secrets.token_hex(3), 'label': (label or '').strip()[:40], 'box': encrypt(url)})
    set_setting(key, items)
    return True


def remove(key, link_id):
    set_setting(key, [it for it in (setting(key) or []) if it.get('id') != link_id] or None)


def safe_error(e):
    """An error to show or log WITHOUT the link in it (a requests error repeats the whole address, key included)."""
    import requests
    if isinstance(e, requests.Timeout):
        return 'the site did not answer in time'
    if isinstance(e, requests.ConnectionError):
        return 'the site could not be reached'
    if isinstance(e, requests.RequestException):
        return 'the request failed'
    text = str(e)
    return 'the request failed' if '://' in text or '?' in text else text[:160]


def shown(url):
    """lukkarit.metropolia.fi · …a9f3 (enough to tell two links apart, not enough to use one)."""
    host = urlparse(url).hostname or 'link'
    return f'{host} · …{url[-4:]}'
