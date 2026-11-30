"""The curated sources: Metropolia's public student-service pages (no crawl of the whole website).

Each source: a start page, the path its pages must stay under, the paths to skip, and how many pages to read at most.
"""

USER_AGENT = 'MetroStudyDesk/0.1 (a student project; reads public pages slowly)'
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
NAMES = {**{s['key']: s['name'] for s in SOURCES}, 'my-data': 'Your study data'}
