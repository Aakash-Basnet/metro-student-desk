"""Bring everything in, then let the AI plan what is new. Run by hand (Sync now) and by the background job."""
import threading
import time
from datetime import timedelta

from . import clock, moodle, timetable
from .ai import tasks
from .db import last_sync

TIMETABLE_EVERY = timedelta(minutes=30)
MOODLE_EVERY = timedelta(hours=6)


def run_all(only=None):
    """Every source that is connected; returns one line per source."""
    out = []
    steps = [('timetable', timetable.refresh), ('moodle', moodle.sync), ('moodle-calendar', moodle.sync_calendar)]
    for name, fn in steps:
        if only and name not in only:
            continue
        try:
            r = fn()
            if r is not None:
                out.append((name, True, r))
        except Exception as e:  # noqa: BLE001 - each source fails on its own
            out.append((name, False, str(e)))
    tally = tasks.plan_all()
    if tally['ai'] or tally['code']:
        out.append(('ai-tasks', True, tally))
    try:  # the knowledge base follows the new data (only what changed is indexed again)
        from .rag import mydata
        mydata.refresh(force=True)
    except Exception:  # noqa: BLE001 - the search still works on the last index
        pass
    return out


def _due(source, every):
    row = last_sync(source)
    return row is None or clock.parse(row['at']) < clock.now() - every


def tick():
    try:  # Metro Helpdesk: only what changed, on its rhythm (a sitemap request a day when nothing changed)
        from .rag import ingest
        ingest.auto_check()
    except Exception:  # noqa: BLE001 - logged by the crawl itself; the next tick tries again
        pass
    if timetable.link() and _due('timetable', TIMETABLE_EVERY):
        run_all(['timetable'])
    if (moodle.token() and _due('moodle', MOODLE_EVERY)) or (moodle.calendar_link() and _due('moodle-calendar', MOODLE_EVERY)):
        run_all(['moodle', 'moodle-calendar'])


_started = False


def start_background(app):
    """Once per process: look every minute whether a source is due."""
    global _started
    if _started:
        return
    _started = True

    def loop():
        while True:
            try:
                with app.app_context():
                    from flask import g
                    g.real_only = True        # the demo switch never redirects the sync: it reads into the real data
                    tick()
            except Exception:  # noqa: BLE001 - logged by the sources themselves
                pass
            time.sleep(60)

    threading.Thread(target=loop, daemon=True, name='metro-sync').start()
