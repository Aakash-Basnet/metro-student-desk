"""The curated sources: Metropolia's public student-service pages (no crawl of the whole website).

Each source: a start page, the path its pages must stay under, the paths to skip, and how many pages to read at most.

Used with Metropolia's permission (asked 30 November, granted 3 December 2026) on its two conditions: only behind the owner's
login, and kept up to date. The owner switches them on in Settings (with the crawler's contact address); the open view and
the demo use the demo pages (demo_pages.py). METRO_REAL_SOURCES=1 turns them on for tests and scripts.
"""
import os

USER_AGENT = 'MetroStudyDesk/0.1 (a student project; reads public pages slowly)'


def user_agent():
    """The crawler's identity, with the contact address from the owner's local settings (promised to Metropolia)."""
    try:
        from ..owner import contact
        c = contact()
    except RuntimeError:              # outside the app
        c = ''
    return f'{USER_AGENT[:-1]}; contact: {c})' if c else USER_AGENT
DELAY_SECONDS = 1.5          # between two requests to the same site

SOURCES = [
    {
        'key': 'student-guide',
        'name': "Student's Guide",
        'start': 'https://opiskelijan.metropolia.fi/en',
        'prefix': 'https://opiskelijan.metropolia.fi/en/',
        'skip': ['/en/events', '/en/news', '/search', '/user', '/admin', '/node/', '?'],
        'max_pages': 230,
    },
    {
        'key': 'library',
        'name': 'Library guides',
        'start': 'https://libguides.metropolia.fi/EN',
        'prefix': 'https://libguides.metropolia.fi/',
        'skip': ['/srch.php', '/az.php', '/sb.php', '/prf.php', '/friendly.php', '/c.php', '/content.php', '/subjects', '?'],
        'max_pages': 40,
    },
    {
        'key': 'it-services',
        'name': 'IT Services wiki',
        'start': 'https://wiki.metropolia.fi/display/itservices',
        'prefix': 'https://wiki.metropolia.fi/',
        'only': ['/display/itservices', '/spaces/itservices'],
        'skip': ['/login', '/users/', '/blog/','/plugins/', '/rest/', '/download/', '/pages/viewpreviousversions', '/pages/diffpages',
                 '/spaces/viewspace', '/collector/', '/label/', '?'],
        'max_pages': 40,
    },
    # The curricula (opinto-opas.metropolia.fi) answer every request with a JavaScript browser check, so they cannot be
    # read by a simple crawler. They are left out rather than worked around.
]

SKIPPED = [
    {'name': 'Curricula (opinto-opas)', 'url': 'https://opinto-opas.metropolia.fi/?lang=en',
     'why': 'The site shows a JavaScript browser check to every request; it is left out rather than worked around.'},
]

BY_KEY = {s['key']: s for s in SOURCES}


def real_on():
    """Metropolia's pages are switched on: by the owner (Settings, or flask metropolia-pages on) or METRO_REAL_SOURCES=1.
    Permission from Metropolia Communications (2026-12-03): for a password-protected demo, refreshed frequently."""
    if os.environ.get('METRO_REAL_SOURCES') == '1':
        return True
    try:
        from ..owner import pages_on
        return pages_on()
    except RuntimeError:              # outside the app
        return False


def in_use():
    """The real pages are used now: switched on, and the view is the real data (after the owner's login)."""
    from ..db import demo_on
    return real_on() and not demo_on()


def shown():
    """The sources the Helpdesk works with now: Metropolia's pages when in use, else the demo pages."""
    from . import demo_pages
    return SOURCES if in_use() else demo_pages.SOURCES


def _names():
    from . import demo_pages
    return {**{s['key']: s['name'] for s in SOURCES}, **demo_pages.NAMES, 'my-data': 'Your study data'}


NAMES = _names()
