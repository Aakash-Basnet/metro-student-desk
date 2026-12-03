"""INGESTION: read the curated public pages slowly and politely, clean them and index them.

- Pages come from the site's sitemap when it has one, else by following links that stay under the source's path.
- robots.txt is followed, with its Crawl-delay when it asks for a longer wait than ours.
- A page read before is asked for with its ETag / Last-Modified (a 304 costs nothing); its cleaned text is hashed, so an
  unchanged page is not chunked or embedded again.
- A page that is gone (404 / 410) is removed with its chunks.
"""
import re
import threading
import time
import traceback
from urllib import robotparser
from urllib.parse import urlparse

import requests

from datetime import timedelta

from .. import clock
from ..db import execute, log_sync, now_iso, query, set_setting, setting
from . import clean, index
from .sources import BY_KEY, DELAY_SECONDS, SOURCES, user_agent

MIN_WORDS = 25           # a page with less own text than this is a menu page: not indexed


def _allowed(src, url):
    if not url.startswith(src['prefix']) and url.rstrip('/') != src['start'].rstrip('/'):
        return False
    path = url[len(urlparse(url).scheme) + 3:]
    if any(s in path for s in src.get('skip', [])):
        return False
    if src.get('only') and not any(o in path for o in src['only']):
        return False
    return not re.search(r'\.(pdf|jpe?g|png|gif|svg|zip|docx?|xlsx?|pptx?|mp4)$', url, re.I)


def _robots(session, src):
    root = '{0.scheme}://{0.netloc}'.format(urlparse(src['start']))
    rp = robotparser.RobotFileParser()
    try:
        res = session.get(f'{root}/robots.txt', timeout=20)
        rp.parse(res.text.splitlines() if res.status_code == 200 else [])
    except requests.RequestException:
        rp.parse([])
    return rp


def _sitemap(session, src):
    """[(url, lastmod or '')] from the site's sitemap; [] when it has none."""
    root = '{0.scheme}://{0.netloc}'.format(urlparse(src['start']))
    try:
        res = session.get(f'{root}/sitemap.xml', timeout=30)
    except requests.RequestException:
        return []
    if res.status_code != 200 or '<urlset' not in res.text:
        return []
    out = []
    for block in re.findall(r'<url>(.*?)</url>', res.text, re.S):
        loc = re.search(r'<loc>\s*([^<]+?)\s*</loc>', block)
        mod = re.search(r'<lastmod>\s*([^<]+?)\s*</lastmod>', block)
        if loc:
            out.append((loc.group(1).strip(), mod.group(1).strip() if mod else ''))
    return out


def keys_are_tests(keys):
    """The tests crawl a fake site with a patched source list; they need no contact address."""
    return bool(SOURCES) and all(s['start'].startswith(('https://g.test', 'https://guide.test')) for s in SOURCES)


def unchanged(lastmod, fetched_at):
    """The sitemap says the page last changed before we last read it: no need to ask for it again."""
    if not lastmod or not fetched_at:
        return False
    try:
        changed = clock.parse(lastmod if 'T' in lastmod else lastmod + 'T23:59:59+00:00')
        return changed <= clock.parse(fetched_at)
    except (TypeError, ValueError):
        return False


def category_of(src, url):
    """The first part of the path under the source (during-studies, guidance-and-support, ...)."""
    rest = url[len(src['prefix']):] if url.startswith(src['prefix']) else ''
    parts = [p for p in rest.split('/') if p]
    if src['key'] == 'it-services':
        return 'it-services'
    return parts[0] if parts and src['key'] == 'student-guide' else src['key']


WIKI_EVERY_DAYS = 1     # a source with no sitemap cannot say what changed: read again daily (conditional requests keep it cheap)


def crawl(keys=None, max_pages=None, progress=None, full=False):
    """Read the sources (all, or the keys given). Returns {key: {'new', 'changed', 'same', 'gone', 'skipped', 'failed'}}.

    full=False ("read changes"): a page whose sitemap lastmod is older than our last read is skipped WITHOUT a request, new
    pages are read, pages gone from the sitemap are removed; a source with no sitemap is read only once a week.
    full=True ("read everything again"): every page is asked for (with ETag / Last-Modified when we have them)."""
    session = requests.Session()
    agent = user_agent()
    if 'contact:' not in agent and SOURCES and not keys_are_tests(keys):
        raise RuntimeError('Set the crawler\'s contact address first (Settings, or flask --app app metropolia-pages on --contact you@...).')
    session.headers['User-Agent'] = agent
    out = {}
    for src in SOURCES:
        if keys and src['key'] not in keys:
            continue
        tally = dict(new=0, changed=0, same=0, gone=0, skipped=0, failed=0)
        out[src['key']] = tally
        rp = _robots(session, src)
        delay = max(DELAY_SECONDS, float(rp.crawl_delay(agent) or 0))
        limit = max_pages or src['max_pages']
        listed = [(u.rstrip('/'), m) for u, m in _sitemap(session, src) if _allowed(src, u)]
        follow = not listed                    # no sitemap: follow the links instead
        checked = setting('kb_checked') or {}
        if follow and not full:
            last = (checked.get(src['key']) or {}).get('full_at')
            if last and clock.parse(last) > clock.now() - timedelta(days=WIKI_EVERY_DAYS):
                tally['skipped'] = query('SELECT COUNT(*) AS n FROM kb_documents WHERE source = ?', (src['key'],), one=True)['n']
                checked[src['key']] = {**checked.get(src['key'], {}), 'at': now_iso(), 'changed': 0, 'mode': 'weekly'}
                set_setting('kb_checked', checked)
                continue                       # read on its weekly rhythm only
        queue = [src['start']] if follow else []
        if not follow:
            stored = {r['url']: r['fetched_at'] for r in query('SELECT url, fetched_at FROM kb_documents WHERE source = ?', (src['key'],))}
            thin = setting('kb_thin') or {}    # pages read before but too short to index (menus): when they were seen
            for url, mod in listed:
                seen_at = stored.get(url) or thin.get(url)
                if not full and seen_at and unchanged(mod, seen_at):
                    tally['same'] += 1         # the sitemap says: not changed since we read it
                    if url in stored:          # checked today: it counts as refreshed (Metropolia's condition)
                        execute('UPDATE kb_documents SET fetched_at = ? WHERE url = ?', (now_iso(), url))
                else:
                    queue.append(url)
            if not max_pages:                  # the whole sitemap was seen: a page no longer in it is gone
                in_map = {u for u, _ in listed}
                for url in stored:
                    if url not in in_map:
                        index.delete(url)
                        tally['gone'] += 1
        seen, done = set(), 0
        while queue and done < limit:
            url = queue.pop(0).rstrip('/')
            if url in seen:
                continue
            seen.add(url)
            if not rp.can_fetch(agent, url):
                tally['skipped'] += 1
                continue
            done += 1
            if progress:
                progress(src['name'], done, min(limit, len(queue) + done), url)
            old = query('SELECT etag, last_modified FROM kb_documents WHERE url = ?', (url,), one=True)
            headers = {}
            if old and old['etag']:
                headers['If-None-Match'] = old['etag']
            if old and old['last_modified']:
                headers['If-Modified-Since'] = old['last_modified']
            try:
                res = session.get(url, headers=headers, timeout=30)
            except requests.RequestException:
                tally['failed'] += 1
                time.sleep(delay)
                continue
            time.sleep(delay)
            if res.status_code == 304:
                execute('UPDATE kb_documents SET fetched_at = ? WHERE url = ?', (now_iso(), url))
                tally['same'] += 1
                continue
            if res.status_code in (404, 410):
                index.delete(url)
                tally['gone'] += 1
                continue
            if res.status_code != 200 or 'html' not in res.headers.get('Content-Type', ''):
                tally['failed'] += 1
                continue
            res.encoding = res.encoding if res.encoding and res.encoding.lower() != 'iso-8859-1' else 'utf-8'
            page = clean.parse(res.text, res.url)
            if follow:
                queue.extend(u.rstrip('/') for u in page['links'] if _allowed(src, u) and u.rstrip('/') not in seen)
            if len(page['text'].split()) < MIN_WORDS:
                tally['skipped'] += 1
                thin = setting('kb_thin') or {}
                thin[url] = now_iso()
                set_setting('kb_thin', thin)
                continue
            r = index.upsert(url, page['title'], src['key'], category_of(src, url), page['sections'], lang=page['lang'],
                             etag=res.headers.get('ETag', ''), last_modified=res.headers.get('Last-Modified', ''))
            tally[r] += 1
        log_sync(f"kb-{src['key']}", tally['failed'] == 0 or (tally['new'] + tally['changed'] + tally['same']) > 0,
                 ', '.join(f'{k} {v}' for k, v in tally.items() if v))
        checked = setting('kb_checked') or {}
        entry = {**checked.get(src['key'], {}), 'at': now_iso(), 'changed': tally['new'] + tally['changed'] + tally['gone'],
                 'mode': 'all' if (full or follow) else 'changes', 'requests': done}
        if full or follow:
            entry['full_at'] = now_iso()
        checked[src['key']] = entry
        set_setting('kb_checked', checked)
    return out


# ------------------------------------------------------------------ on a timer (the background sync, real data only)

AUTO_EVERY = {'student-guide': timedelta(days=1), 'library': timedelta(days=1), 'it-services': timedelta(days=WIKI_EVERY_DAYS)}


def due_sources():
    """The sources whose next check is due: read once before (the first full read is the student's choice), auto on."""
    from .sources import real_on
    if not setting('kb_auto', True) and not real_on():
        return []                      # with Metropolia's pages on, the daily check cannot be switched off (their condition)
    checked = setting('kb_checked') or {}
    have = {r['source'] for r in query("SELECT DISTINCT source FROM kb_documents WHERE source != 'my-data'")}
    due = []
    for key, every in AUTO_EVERY.items():
        last = (checked.get(key) or {}).get('at')
        # with Metropolia's pages on, a source never finished (a read cut off by a restart) is due too, so it resumes alone
        if (key in have or real_on()) and (not last or clock.parse(last) <= clock.now() - every):
            due.append(key)
    return due


def next_check(key):
    """When the timer will look at a source next (None when the timer is off or the source was never read)."""
    last = ((setting('kb_checked') or {}).get(key) or {}).get('at')
    if not setting('kb_auto', True) or not last:
        return None
    return clock.parse(last) + AUTO_EVERY.get(key, timedelta(days=1))


def auto_check():
    """Called by sync.tick: read what changed in the due sources, then embed the new chunks. Never two crawls at once."""
    from .sources import in_use
    if not in_use():
        return None          # Metropolia's pages are switched off, or the view is the demo
    keys = due_sources()
    if not keys:
        _embed_what_is_missing()        # e.g. the page cards of pages read before they existed
        return None
    if not _running.acquire(blocking=False):
        return None
    try:
        def crawled(name, done, total, url):          # the page shows this reading too
            set_setting('kb_progress', {'running': True, 'step': f'Reading {name}', 'done': done, 'total': total, 'url': url})
        tally = crawl(keys, progress=crawled)
        n = index.embed_missing()
        set_setting('kb_progress', {'running': False, 'step': 'Done', 'result': tally, 'embedded': n})
        return tally
    except Exception:
        set_setting('kb_progress', {'running': False, 'step': 'Failed', 'error': traceback.format_exc(limit=2)[-400:]})
        raise
    finally:
        _running.release()


def _embed_what_is_missing():
    """Passages or page cards with no vector of the current model get one, between crawls (never during one)."""
    from . import embeddings
    m = embeddings.model()
    if not query('SELECT 1 FROM kb_documents WHERE card IS NULL OR card_model != ? LIMIT 1', (m,), one=True) and             not query('SELECT 1 FROM kb_chunks WHERE embedding IS NULL OR embed_model != ? LIMIT 1', (m,), one=True):
        return 0
    if not embeddings.available() or not _running.acquire(blocking=False):
        return 0
    try:
        return index.embed_missing()
    finally:
        _running.release()


# ------------------------------------------------------------------ in the background, started from the Sources page

_running = threading.Lock()


def progress_state():
    """The reading's state. A "running" saved by an app that has since stopped is not running: it says interrupted (the
    background check picks the unread pages up by itself)."""
    p = setting('kb_progress') or {'running': False}
    if p.get('running') and not _running.locked():
        return {**p, 'running': False, 'step': 'Interrupted: the app was restarted. The rest is read in the background.'}
    return p


def start(app, keys=None, max_pages=None, full=False):
    """Crawl, then embed, in a thread; the page follows it through the kb_progress setting. False when one already runs."""
    from .sources import in_use
    if not in_use() or not _running.acquire(blocking=False):
        return False

    from flask import g

    def run():
        try:
            with app.app_context():
                g.real_only = True    # Metropolia's pages only ever go into the real data
                set_setting('kb_progress', {'running': True, 'step': 'Starting', 'done': 0, 'total': 0})

                def crawled(name, done, total, url):
                    set_setting('kb_progress', {'running': True, 'step': f'Reading {name}', 'done': done, 'total': total, 'url': url})

                tally = crawl(keys, max_pages, crawled, full=full)

                def embedded(done, total):
                    set_setting('kb_progress', {'running': True, 'step': 'Embedding the chunks', 'done': done, 'total': total})

                n = index.embed_missing(progress=embedded)
                set_setting('kb_progress', {'running': False, 'step': 'Done', 'result': tally, 'embedded': n})
        except Exception:  # noqa: BLE001 - shown on the page
            with app.app_context():
                set_setting('kb_progress', {'running': False, 'step': 'Failed', 'error': traceback.format_exc(limit=2)[-400:]})
        finally:
            _running.release()

    threading.Thread(target=run, daemon=True, name='metro-kb').start()
    return True


def source_names():
    return {k: v['name'] for k, v in BY_KEY.items()}
