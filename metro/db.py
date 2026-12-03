"""SQLite storage: one file in instance/, one connection per app context."""
import json
import sqlite3
from datetime import datetime, timezone

from flask import current_app, g, has_request_context

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS courses (
  id INTEGER PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,          -- the course code without its group (TX00EY22-3015 -> TX00EY22)
  name TEXT NOT NULL DEFAULT '',
  moodle_id INTEGER,
  credits REAL,
  grp TEXT NOT NULL DEFAULT '',       -- a group of the degree (Core, Elective, ...), from the programme file
  status TEXT NOT NULL DEFAULT 'running',   -- running | passed | planned
  grade TEXT NOT NULL DEFAULT '',
  passed_on TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',   -- the course description from Moodle
  source TEXT NOT NULL DEFAULT '',    -- timetable | moodle | transcript | you
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lessons (
  uid TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  code TEXT NOT NULL DEFAULT '',
  location TEXT NOT NULL DEFAULT '',
  online INTEGER NOT NULL DEFAULT 0,
  start TEXT NOT NULL,                -- UTC, ISO 8601
  end TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',   -- active | removed
  note TEXT NOT NULL DEFAULT '',      -- "moved from ..." | "cancelled"
  note_at TEXT,
  seen_at TEXT
);
CREATE TABLE IF NOT EXISTS assignments (
  id INTEGER PRIMARY KEY,
  external_id TEXT NOT NULL UNIQUE,   -- moodle:cm<cmid> | mcal:<uid> | demo:<n>
  source TEXT NOT NULL,               -- moodle | moodle-calendar | demo
  course_code TEXT NOT NULL DEFAULT '',
  course_name TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  due TEXT,                           -- UTC ISO, or NULL: a deadline is never made up
  url TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'open',   -- open | submitted
  done_by_hand INTEGER NOT NULL DEFAULT 0,
  site_status TEXT NOT NULL DEFAULT '',  -- what Moodle says: open | submitted | graded
  grade TEXT NOT NULL DEFAULT '',
  found_handed_in INTEGER NOT NULL DEFAULT 0,
  planned_for TEXT,                   -- the deadline its plan was made for (a moved deadline is planned again)
  synced_at TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS course_items (
  id INTEGER PRIMARY KEY,
  course_code TEXT NOT NULL,
  section TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT '',      -- Moodle's module type: assign, quiz, resource, page, url, ...
  url TEXT NOT NULL DEFAULT '',
  position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY,
  assignment_id INTEGER,
  kind TEXT NOT NULL,                 -- step | reminder
  title TEXT NOT NULL,
  on_date TEXT NOT NULL,              -- YYYY-MM-DD, local
  minutes INTEGER NOT NULL DEFAULT 0,
  done INTEGER NOT NULL DEFAULT 0,
  made_by TEXT NOT NULL DEFAULT 'code',   -- ai | code | you
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS roadmaps (
  id INTEGER PRIMARY KEY,
  course_code TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'building',   -- building | ready | failed
  progress TEXT NOT NULL DEFAULT '',
  error TEXT NOT NULL DEFAULT '',
  hours_week INTEGER NOT NULL DEFAULT 5,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS topics (
  id INTEGER PRIMARY KEY,
  roadmap_id INTEGER NOT NULL,
  wave INTEGER NOT NULL,
  wave_title TEXT NOT NULL DEFAULT '',
  position INTEGER NOT NULL,
  title TEXT NOT NULL,
  outcomes TEXT NOT NULL DEFAULT '[]',   -- JSON: [{"text": ..., "done": false}]
  minutes INTEGER NOT NULL DEFAULT 60,
  done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS chat (
  id INTEGER PRIMARY KEY,
  role TEXT NOT NULL,                 -- user | assistant
  content TEXT NOT NULL,
  created_at TEXT NOT NULL
);
-- quick notes: a line or three on a course, maybe a chapter or topic, with a day (not a notebook)
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY,
  course_code TEXT NOT NULL,
  chapter TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL,
  on_date TEXT NOT NULL,              -- YYYY-MM-DD, local
  created_at TEXT NOT NULL
);
-- THE KNOWLEDGE BASE (RAG): documents, their chunks, a keyword index and one vector per chunk
CREATE TABLE IF NOT EXISTS kb_documents (
  id INTEGER PRIMARY KEY,
  url TEXT NOT NULL UNIQUE,           -- the page's address, or app:... for the student's own data
  title TEXT NOT NULL,
  source TEXT NOT NULL,               -- student-guide | library | it-services | my-data
  category TEXT NOT NULL DEFAULT '',  -- e.g. during-studies, guidance-and-support, assignments, courses
  lang TEXT NOT NULL DEFAULT 'en',
  content TEXT NOT NULL,              -- the cleaned text
  content_hash TEXT NOT NULL,
  etag TEXT NOT NULL DEFAULT '',
  last_modified TEXT NOT NULL DEFAULT '',
  fetched_at TEXT NOT NULL,
  card BLOB,                          -- the page card: one vector of the title and section headings (what the page is about)
  card_model TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS kb_chunks (
  id INTEGER PRIMARY KEY,
  document_id INTEGER NOT NULL REFERENCES kb_documents(id) ON DELETE CASCADE,
  chunk_index INTEGER NOT NULL,
  heading TEXT NOT NULL DEFAULT '',   -- the section it comes from
  text TEXT NOT NULL,
  embedding BLOB,                     -- float32, normalised (cosine = dot product); NULL until embedded
  embed_model TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS kb_chunks_doc ON kb_chunks(document_id);
CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5(title, heading, text, tokenize = 'porter unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS sync_log (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL,               -- timetable | moodle | moodle-calendar | ai-tasks
  at TEXT NOT NULL,
  ok INTEGER NOT NULL,
  message TEXT NOT NULL DEFAULT ''
);
"""


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def connect(path):
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=ON')
    return conn


# ------------------------------------------------------------------ which database: the real data, or the demo

def demo_on():
    """True when the pages show the demo: the demo app itself, a command that fills the demo, or the switch in the sidebar.
    The background sync always works on the real data (g.real_only)."""
    if current_app.config.get('DEMO') or g.get('force_demo'):
        return True
    if g.get('real_only') or not has_request_context():
        return False                  # commands and background threads use the real data unless told otherwise
    if current_app.config.get('OWNER_LOGIN'):
        from .owner import logged_in
        return not logged_in()        # the demo is the open view; the real data only after the owner logs in
    try:
        with open(current_app.config['MODE_FILE'], encoding='utf-8') as f:
            return f.read().strip() == 'demo'
    except OSError:
        return False


def set_demo(on):
    with open(current_app.config['MODE_FILE'], 'w', encoding='utf-8') as f:
        f.write('demo' if on else 'real')


def db_path():
    return current_app.config['DEMO_DATABASE'] if demo_on() else current_app.config['DATABASE']


_ready = set()   # the database files whose tables were checked in this process


def get_db():
    if 'db' not in g:
        path = db_path()
        g.db = connect(path)
        if path not in _ready:
            _ready.add(path)
            _init(g.db)
    return g.db


def close_db(_exc=None):
    conn = g.pop('db', None)
    if conn is not None:
        conn.close()


def init_db():
    _init(get_db())


def _init(conn):
    conn.executescript(SCHEMA)
    # added later: the sources an assistant answer cites (JSON), kept with the answer
    if 'meta' not in [r['name'] for r in conn.execute('PRAGMA table_info(chat)')]:
        conn.execute("ALTER TABLE chat ADD COLUMN meta TEXT NOT NULL DEFAULT ''")
    # added later: a roadmap's final goal, and each topic's prerequisites (positions of earlier topics, JSON)
    if 'goal' not in [r['name'] for r in conn.execute('PRAGMA table_info(roadmaps)')]:
        conn.execute("ALTER TABLE roadmaps ADD COLUMN goal TEXT NOT NULL DEFAULT ''")
    if 'requires' not in [r['name'] for r in conn.execute('PRAGMA table_info(topics)')]:
        conn.execute("ALTER TABLE topics ADD COLUMN requires TEXT NOT NULL DEFAULT '[]'")
    # added later: a reminder's time of day (HH:MM, or '' for the whole day)
    if 'at_time' not in [r['name'] for r in conn.execute('PRAGMA table_info(tasks)')]:
        conn.execute("ALTER TABLE tasks ADD COLUMN at_time TEXT NOT NULL DEFAULT ''")
    # added later: the page card, a vector of a page's title and headings (search.cards)
    if 'card' not in [r['name'] for r in conn.execute('PRAGMA table_info(kb_documents)')]:
        conn.execute('ALTER TABLE kb_documents ADD COLUMN card BLOB')
        conn.execute("ALTER TABLE kb_documents ADD COLUMN card_model TEXT NOT NULL DEFAULT ''")
    # (a roadmap built before prerequisites existed gets its links from "Work out the links" on its page: the model)
    conn.execute("UPDATE roadmaps SET goal = description WHERE goal = '' AND description != ''")
    # an older failed sync could log the whole link (a requests error repeats it): such lines are removed
    conn.execute("DELETE FROM sync_log WHERE message LIKE '%://%'")
    conn.commit()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    conn = get_db()
    cur = conn.execute(sql, args)
    conn.commit()
    return cur.lastrowid


def setting(key, default=None):
    row = query('SELECT value FROM settings WHERE key = ?', (key,), one=True)
    return json.loads(row['value']) if row else default


def set_setting(key, value):
    if value is None:
        execute('DELETE FROM settings WHERE key = ?', (key,))
    else:
        execute(
            'INSERT INTO settings (key, value) VALUES (?, ?) '
            'ON CONFLICT(key) DO UPDATE SET value = excluded.value',
            (key, json.dumps(value)),
        )


def log_sync(source, ok, message):
    execute(
        'INSERT INTO sync_log (source, at, ok, message) VALUES (?, ?, ?, ?)',
        (source, now_iso(), 1 if ok else 0, str(message)[:500]),
    )


def last_sync(source):
    return query(
        'SELECT * FROM sync_log WHERE source = ? ORDER BY id DESC LIMIT 1', (source,), one=True
    )
