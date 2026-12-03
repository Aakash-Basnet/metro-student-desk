"""Commands: `flask --app app demo` fills a made-up semester (for trying the app without accounts, and for the screenshots);
`flask --app app sync` runs every connected source once and plans what is new."""
from datetime import datetime, time, timedelta

import click

from . import clock, courses
from .ai import tasks
from .db import execute, get_db, init_db, now_iso, query

DEMO_COURSES = [
    # code, name, credits, group, status, grade
    ('TX00EY22', 'Databases', 5, 'Core', 'running', ''),
    ('TX00EY45', 'Mobile Application Development', 5, 'Core', 'running', ''),
    ('TX00EY31', 'Software Engineering Project', 10, 'Project', 'running', ''),
    ('TX00EY09', 'Mathematics for Computing', 5, 'Core', 'running', ''),
    ('TX00EX11', 'Programming 1', 5, 'Core', 'passed', '4'),
    ('TX00EX12', 'Programming 2', 5, 'Core', 'passed', '5'),
    ('TX00EX20', 'Web Basics', 5, 'Core', 'passed', '3'),
    ('TX00EX33', 'Communication Skills', 3, 'Languages', 'passed', '4'),
    ('TX00EZ50', 'Cloud Services', 5, 'Elective', 'planned', ''),
    # next semester, as the OMA mock shows them (oma_demo.NEXT): the two views of the demo record agree
    ('TX00EZ20', 'Data Structures and Algorithms', 5, 'Core', 'planned', ''),
    ('TX00EZ12', 'Operating Systems', 5, 'Core', 'planned', ''),
    ('TX00EZ71', 'Finnish 2', 3, 'Languages', 'planned', ''),
]

# weekday (0 = Monday), start, end, course code, title, room
DEMO_WEEK = [
    (0, '09:00', '12:00', 'TX00EY22-3015', 'Databases', 'MPC5022'),
    (0, '13:00', '16:00', 'TX00EY45-3002', 'Mobile Application Development', 'MPA2015'),
    (1, '09:00', '11:00', 'TX00EY09-3011', 'Mathematics for Computing', 'MPD3009'),
    (1, '12:00', '16:00', 'TX00EY31-3004', 'Software Engineering Project', 'MPC4031'),
    (2, '10:00', '13:00', 'TX00EY22-3015', 'Databases', 'MPC5022'),
    (3, '09:00', '12:00', 'TX00EY45-3002', 'Mobile Application Development', 'Teams'),
    (3, '13:00', '15:00', 'TX00EY09-3011', 'Mathematics for Computing', 'MPD3009'),
    (4, '09:00', '12:00', 'TX00EY31-3004', 'Software Engineering Project', 'MPC4031'),
]

# course, title, days from today, hour, handed in already, what it asks
DEMO_ASSIGNMENTS = [
    ('TX00EY31', 'Reflection essay, sprint 1', -2, 23, False, 'A one-page reflection on what went well and badly in sprint 1.'),
    ('TX00EY31', 'Sprint 2 review report', 2, 12, False, 'Report of sprint 2: done stories, burndown chart, the demo video link, and the plan for sprint 3.'),
    ('TX00EY09', 'Exercise set 6: matrices', 3, 23, False, 'Ten exercises on matrix multiplication, determinants and inverse matrices. Hand in a PDF.'),
    ('TX00EY22', 'ER diagram for the library system', 4, 23, False, 'Design an ER diagram for a library: books, copies, members, loans, reservations. Explain each relationship.'),
    ('TX00EY45', 'Weather app prototype', 8, 23, False, 'A Kotlin + Jetpack Compose app showing the weather of a chosen city from a public API. Push to GitHub.'),
    ('TX00EY22', 'SQL queries, part 2', 11, 23, False, 'Twenty queries over the library database: joins, grouping, subqueries and views.'),
    ('TX00EY09', 'Midterm exam', 13, 10, False, 'In Moodle, 90 minutes, chapters 1 to 6.'),
    ('TX00EY31', 'Final project report', 24, 23, False, 'The project report: requirements, architecture, testing, and each member\'s part.'),
    ('TX00EY45', 'Lab 4: Room database', -5, 23, True, 'Store notes in a Room database.'),
    ('TX00EY31', 'Project plan', -12, 23, True, 'The team\'s project plan.'),
    ('TX00EY22', 'Normalisation exercises', -7, 23, True, 'Bring five tables to the third normal form.'),
]

DEMO_ITEMS = {
    'TX00EY22': [
        ('Week 1: The relational model', ['Lecture slides: tables, keys and relations', 'Reading: Chapter 2', 'Quiz: keys']),
        ('Week 2: ER modelling', ['Lecture: entities, relationships, cardinality', 'Video: drawing ER diagrams', 'ER diagram for the library system']),
        ('Week 3: Normalisation', ['Lecture: 1NF, 2NF, 3NF', 'Normalisation exercises']),
        ('Week 4: SQL basics', ['Lecture: SELECT, WHERE, ORDER BY', 'SQL queries, part 1']),
        ('Week 5: Joins and grouping', ['Lecture: JOIN, GROUP BY, HAVING', 'SQL queries, part 2']),
        ('Week 6: Transactions and indexes', ['Lecture: ACID, isolation levels', 'Lecture: indexes and query plans']),
        ('Exam', ['Exam information', 'Old exam questions']),
    ],
    'TX00EY45': [
        ('Week 1: Kotlin basics', ['Lecture: variables, functions, null safety', 'Kotlin Koans, part 1', 'Quiz: Kotlin syntax']),
        ('Week 2: Classes and collections', ['Lecture: classes, data classes, lists and maps', 'Lambdas and higher-order functions']),
        ('Week 3: Android Studio and the first app', ['Video: setting up Android Studio and the emulator', 'Activities and the app lifecycle']),
        ('Week 4: Jetpack Compose', ['Lecture: composables, modifiers, layouts', 'State and recomposition', 'Lists with LazyColumn']),
        ('Week 5: Navigation and architecture', ['Navigation between screens', 'ViewModel and MVVM']),
        ('Week 6: Data', ['Coroutines and suspend functions', 'Retrofit: calling a REST API', 'Weather app prototype']),
        ('Week 7: Storage', ['Room database', 'Lab 4: Room database']),
        ('Final project', ['Project requirements', 'Publishing an app: signing and release builds']),
    ],
}


def _at(day, hhmm):
    h, m = map(int, hhmm.split(':'))
    return clock.iso(datetime.combine(day, time(h, m), tzinfo=clock.tz()))


def seed_demo():
    today = clock.today()
    for code, name, cr, grp, status, grade in DEMO_COURSES:
        courses.upsert(code, name, 'demo')
        execute('UPDATE courses SET credits = ?, grp = ?, status = ?, grade = ?, passed_on = ? WHERE code = ?',
                (cr, grp, status, grade, '2026-05-20' if status == 'passed' else '', code))
    execute("UPDATE courses SET summary = ? WHERE code = 'TX00EY45'",
            ('Native Android development in Kotlin: the language, Jetpack Compose user interfaces, navigation, the MVVM '
             'architecture, coroutines, calling REST APIs and storing data with Room. It ends with a final app project.',))
    execute("UPDATE courses SET summary = ? WHERE code = 'TX00EY22'",
            ('The course teaches relational databases: modelling data with ER diagrams, normalisation, SQL from simple queries to '
             'joins and views, transactions and indexes. It ends with an exam and a small database project.',))
    monday = clock.monday_of(today)
    for w in range(6):
        for wd, s, e, code, title, room in DEMO_WEEK:
            day = monday + timedelta(days=w * 7 + wd)
            execute('INSERT OR IGNORE INTO lessons (uid, title, code, location, online, start, end, status, seen_at) '
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                    (f'demo-{code}-{day}-{s}', title, code, room, 1 if room == 'Teams' else 0, _at(day, s), _at(day, e), now_iso()))
    exam_day = monday + timedelta(days=16)
    execute('INSERT OR IGNORE INTO lessons (uid, title, code, location, start, end, status, seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            ('demo-exam-db', 'Databases exam', 'TX00EY22-3015', 'MPA1001 exam hall', _at(exam_day, '09:00'), _at(exam_day, '12:00'),
             'active', now_iso()))
    moved = monday + timedelta(days=9)
    execute("UPDATE lessons SET start = ?, end = ?, note = ?, note_at = ? WHERE uid = ?",
            (_at(moved, '12:00'), _at(moved, '15:00'), f"moved from {(moved).strftime('%a %d %b')} 10:00", now_iso(),
             f'demo-TX00EY22-3015-{moved}-10:00'))
    for n, (code, title, days, hour, handed_in, desc) in enumerate(DEMO_ASSIGNMENTS, 1):
        due = _at(today + timedelta(days=days), f'{hour:02d}:59' if hour == 23 else f'{hour:02d}:00')
        execute('INSERT OR IGNORE INTO assignments (external_id, source, course_code, course_name, title, description, due, url, '
                'status, site_status, found_handed_in, synced_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (f'demo:{n}', 'demo', code, courses.name_of(code), title, desc, due, '', 'submitted' if handed_in else 'open',
                 'submitted' if handed_in else 'open', 1 if handed_in else 0, now_iso(), now_iso()))
    pos = 0
    for code, sections in DEMO_ITEMS.items():
        for section, names in sections:
            for name in names:
                pos += 1
                kind = 'assign' if name in [a[1] for a in DEMO_ASSIGNMENTS] else 'quiz' if name.startswith('Quiz') else 'resource'
                execute('INSERT INTO course_items (course_code, section, name, kind, position) VALUES (?, ?, ?, ?, ?)',
                        (code, section, name, kind, pos))
    from .db import set_setting
    set_setting('found_note', 'Moodle: found 3 assignments already handed in, kept under Done.')
    # two quick notes, so the course page, Metro Helpdesk and the assistant have one to find
    execute("INSERT INTO notes (course_code, chapter, text, on_date, created_at) VALUES ('TX00EY22', 'Chapter 3', "
            "'Normal forms are on the exam: practise 3NF on the library tables.', ?, ?)", ((today - timedelta(days=4)).isoformat(), now_iso()))
    execute("INSERT INTO notes (course_code, chapter, text, on_date, created_at) VALUES ('TX00EY45', 'Week 6', "
            "'Retrofit needs the INTERNET permission in the manifest.', ?, ?)", ((today - timedelta(days=1)).isoformat(), now_iso()))
    # a made-up degree programme, so the Degree page shows the credits still missing per group
    set_setting('programme', {'title': 'Information Technology (demo programme)', 'credits': 240, 'groups': [
        {'key': 'core', 'name': 'Core', 'credits': 120}, {'key': 'project', 'name': 'Project', 'credits': 30},
        {'key': 'languages', 'name': 'Languages', 'credits': 15}, {'key': 'elective', 'name': 'Elective', 'credits': 30},
        {'key': 'placement', 'name': 'Work placement', 'credits': 30}, {'key': 'thesis', 'name': 'Thesis', 'credits': 15}]})


def backup(path):
    """A copy of the database before anything is deleted (instance/backups/, kept on this computer)."""
    import os
    import sqlite3
    folder = os.path.join(os.path.dirname(path), 'backups')
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, f"{os.path.splitext(os.path.basename(path))[0]}-{datetime.now():%Y%m%d-%H%M%S}.db")
    src, dst = sqlite3.connect(path), sqlite3.connect(target)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    return target


def clean_demo():
    """Removes the demo semester from a database that also has real data. Only rows the demo made are touched:
    lessons demo-*, assignments demo:* with their steps and reminders, the demo's courses (unless real data uses the code),
    their Moodle items and roadmaps, the chat (it talked about the demo) and the cached 'what to study'. Returns counts."""
    db = get_db()
    n = {}
    demo_ids = [r['id'] for r in query("SELECT id FROM assignments WHERE external_id LIKE 'demo:%' OR source = 'demo'")]
    marks = ','.join('?' * len(demo_ids))
    n['steps and reminders'] = db.execute(f'DELETE FROM tasks WHERE assignment_id IN ({marks})', demo_ids).rowcount if demo_ids else 0
    n['assignments'] = db.execute("DELETE FROM assignments WHERE external_id LIKE 'demo:%' OR source = 'demo'").rowcount
    n['lessons'] = db.execute("DELETE FROM lessons WHERE uid LIKE 'demo-%'").rowcount
    codes = [r['code'] for r in query(
        "SELECT code FROM courses c WHERE source = 'demo' "
        "AND NOT EXISTS (SELECT 1 FROM lessons l WHERE l.code = c.code OR l.code LIKE c.code || '-%') "
        "AND NOT EXISTS (SELECT 1 FROM assignments a WHERE a.course_code = c.code)")]
    marks = ','.join('?' * len(codes))
    if codes:
        n['course page items'] = db.execute(f'DELETE FROM course_items WHERE course_code IN ({marks})', codes).rowcount
        rids = [r['id'] for r in db.execute(f'SELECT id FROM roadmaps WHERE course_code IN ({marks})', codes).fetchall()]
        if rids:
            db.execute(f"DELETE FROM topics WHERE roadmap_id IN ({','.join('?' * len(rids))})", rids)
        n['roadmaps'] = len(rids)
        db.execute(f"DELETE FROM roadmaps WHERE course_code IN ({marks})", codes)
        n['courses'] = db.execute(f'DELETE FROM courses WHERE code IN ({marks})', codes).rowcount
    # a demo course whose code real data also uses: the course is real, but its name, credits, group and description came
    # from the demo, and so did its made-up Moodle page. Those go; the name comes from the real timetable.
    demo_items = {name for sections in DEMO_ITEMS.values() for _, names in sections for name in names}
    fixed = 0
    for c in query("SELECT code FROM courses WHERE source = 'demo'"):
        lesson = query('SELECT title FROM lessons WHERE code = ? OR code LIKE ? LIMIT 1', (c['code'], c['code'] + '-%'), one=True)
        items = [r['id'] for r in query('SELECT id, name FROM course_items WHERE course_code = ?', (c['code'],)) if r['name'] in demo_items]
        if items:
            n['course page items'] = n.get('course page items', 0) + db.execute(
                f"DELETE FROM course_items WHERE id IN ({','.join('?' * len(items))})", items).rowcount
        db.execute("UPDATE courses SET name = ?, source = ?, credits = NULL, grp = '', grade = '', passed_on = '', summary = '', "
                   "status = 'running' WHERE code = ?", ((lesson['title'] if lesson else ''), 'timetable' if lesson else 'moodle', c['code']))
        fixed += 1
    n['real courses given their own name back'] = fixed
    n['chat messages'] = db.execute('DELETE FROM chat').rowcount
    db.execute("DELETE FROM settings WHERE key IN ('found_note', 'study_today')")
    db.commit()
    return n


def quick_demo():
    """Fill an empty demo at once (the switch in the sidebar): the semester, planned by rules; the AI version is `seed`."""
    init_db()
    seed_demo()
    for a in query("SELECT * FROM assignments WHERE status = 'open' AND due IS NOT NULL AND due > ?", (clock.iso(clock.now()),)):
        tasks.plan_assignment(a, False)


def register(app):
    @app.cli.command('seed')
    @click.option('--reset', is_flag=True, help='Delete everything in the demo first.')
    def seed(reset):
        """Fill the DEMO database with a made-up semester (the AI plans it and builds a roadmap when Ollama runs).
        Always the demo's own database (instance/demo.db), never your data."""
        from flask import g
        g.force_demo = True
        _seed(reset)

    @app.cli.command('demo')
    @click.option('--reset', is_flag=True, help='Delete everything in the demo first.')
    def demo(reset):
        """The same as seed (the old name)."""
        from flask import g
        g.force_demo = True
        _seed(reset)

    @app.cli.command('clean-demo')
    def clean_demo_cmd():
        """Remove demo rows that got into your real data (a backup is made first). Counts only are printed."""
        if app.config.get('DEMO'):
            raise click.ClickException('This is the demo itself: use "flask --app demo seed --reset" to start it again.')
        from flask import g
        g.real_only = True
        click.echo(f"Backup: {backup(app.config['DATABASE'])}")
        for what, count in clean_demo().items():
            click.echo(f'  {what}: {count}')
        from .rag import mydata
        mydata.refresh(force=True)
        click.echo('Your study data in the knowledge base is indexed again.')

    def _seed(reset):
        if reset:
            for t in ('lessons', 'assignments', 'courses', 'course_items', 'tasks', 'roadmaps', 'topics', 'chat', 'sync_log', 'notes'):
                get_db().execute(f'DELETE FROM {t}')
            get_db().execute("DELETE FROM settings WHERE key IN ('found_note', 'study_today')")
            get_db().commit()
        elif query('SELECT 1 FROM assignments LIMIT 1'):
            raise click.ClickException('There is data already. Use --reset to replace it with the demo.')
        init_db()
        seed_demo()
        click.echo('Demo semester added. Planning the assignments...')
        click.echo(f'Planned: {tasks.plan_all()}')
        from .ai import llm, roadmap
        if llm.ready():
            # the demo's roadmap is really built by the model, from the course page above (a few minutes)
            click.echo('Building the roadmap of Mobile Application Development with the local AI...')
            rid = execute("INSERT INTO roadmaps (course_code, title, status, progress, hours_week, created_at) "
                          "VALUES ('TX00EY45', 'Mobile Application Development', 'building', '', 6, ?)", (now_iso(),))
            ok = roadmap.build(rid, {'course': 'Mobile Application Development', 'source': roadmap.course_source('TX00EY45'),
                                     'level': 'Programming 1 and 2 passed (Java); no Kotlin or Android yet', 'hours': 6})
            click.echo('Roadmap ready.' if ok else 'The roadmap could not be built; try again from the Roadmaps page.')
        else:
            click.echo('No roadmap: the local AI is not running (start Ollama and seed again).')
        from .rag import demo_pages, mydata, sources
        if reset and not sources.in_use():   # the demo never keeps pages of sources not in use (e.g. a copy of the real pages)
            keep = {s['key'] for s in sources.shown()} | {'my-data'}
            from .rag import index
            for r in query('SELECT url, source FROM kb_documents'):
                if r['source'] not in keep:
                    index.delete(r['url'])
        click.echo(f'Knowledge base, the demo pages: {demo_pages.load()}')
        click.echo(f'Knowledge base, your data: {mydata.refresh(force=True)}')

    @app.cli.group('kb')
    def kb():
        """The knowledge base (RAG): read the sources, embed, evaluate, ask."""

    @kb.command('crawl')
    @click.option('--source', 'keys', multiple=True, help='student-guide, library or it-services (default: all).')
    @click.option('--max-pages', type=int, default=None, help='At most this many pages a source.')
    def kb_crawl(keys, max_pages):
        """Read the public Metropolia pages (slowly), then embed the new chunks. Only with METRO_REAL_SOURCES=1 (permission)."""
        from .rag import index, ingest
        from .rag.sources import real_on
        from flask import g
        g.real_only = True
        if not real_on():
            raise click.ClickException("Metropolia's pages are switched off: flask --app app metropolia-pages on --contact you@... "
                                       "(only behind your password). Use 'flask kb demo' for the demo pages.")

        def show(name, done, total, url):
            click.echo(f'  {name} {done}/{total} {url}')
        for key, t in ingest.crawl(list(keys) or None, max_pages, show).items():
            click.echo(f'{key}: {t}')
        click.echo(f'Embedded: {index.embed_missing()} chunks')

    @kb.command('demo')
    def kb_demo():
        """Load the demo pages (written for this app, not Metropolia's text) into the knowledge base, then embed them."""
        from .rag import demo_pages
        click.echo(f'Demo pages: {demo_pages.load()}')

    @kb.command('forget')
    def kb_forget():
        """Remove the pages of sources not in use now (e.g. Metropolia's pages read before the crawler was turned off)."""
        from .rag import index, sources
        keep = {s['key'] for s in sources.shown()} | {'my-data'}
        gone = [r['url'] for r in query('SELECT url, source FROM kb_documents') if r['source'] not in keep]
        for url in gone:
            index.delete(url)
        click.echo(f'{len(gone)} pages removed.')

    @kb.command('embed')
    def kb_embed():
        """Embed every chunk with no vector (or one of another model)."""
        from .rag import embeddings, index
        if not embeddings.available():
            raise click.ClickException(f'Needs Ollama with the embedding model: ollama pull {embeddings.model()}')
        click.echo(f'Embedded: {index.embed_missing(progress=lambda d, t: click.echo(f"  {d}/{t}"))} chunks')

    @kb.command('mydata')
    def kb_mydata():
        """Index your own courses, assignments, roadmaps and degree."""
        from .rag import mydata
        click.echo(mydata.refresh(force=True))

    @kb.command('status')
    def kb_status():
        """What is indexed."""
        from .rag import index
        for source, s in index.stats().items():
            click.echo(f"{source}: {s['docs']} pages, {s['chunks']} chunks, {s['embedded']} embedded, last read {s['fetched']}")

    @kb.command('eval')
    @click.option('--set', 'which', default='main', type=click.Choice(['main', 'more', 'test']),
                  help="main: the 28 questions (also on the page); more: 30 more; test: 24 kept untouched while the search was tuned.")
    def kb_eval(which):
        """Recall@3 and MRR of keyword-only, vector-only and hybrid retrieval on the labelled questions."""
        from .rag import evaluate, sources
        if which != 'main' and not sources.in_use():
            raise click.ClickException("The 'more' and 'test' sets are labelled on Metropolia's pages: use --app app once they are read.")
        r = evaluate.run(evaluate.load(evaluate.SETS[which]) if which != 'main' else None, save=which == 'main')
        click.echo(f"{r['questions']} questions, {r['config']}")
        for mode, m in r['methods'].items():
            click.echo(f"  {mode:8} " + (m['skipped'] if 'skipped' in m else
                                         f"Recall@{r['k']} {m['recall']}/{r['questions']} ({m['recall_pct']}%)  MRR {m['mrr']}  (ran as {m['ran_as']})"))
        for row in r['rows']:
            click.echo(f"  {row.get('keyword')!s:>4} {row.get('vector')!s:>4} {row.get('hybrid')!s:>4}  {row['q']}")

    @kb.command('ask')
    @click.argument('question')
    @click.option('--mode', default='hybrid', type=click.Choice(['hybrid', 'keyword', 'vector']))
    def kb_ask(question, mode):
        """Ask the knowledge base one question and show the evidence."""
        from .rag import answer
        r = answer.ask(question, mode=mode)
        click.echo(r['answer'])
        for c in r['citations']:
            click.echo(f"  [{c['id']}] {c['title']} {c['url']}")
        click.echo(f"retrieval: {r['retrieval']['mode']} {r['retrieval']['signals']}")
        for c in r['retrieval']['chunks']:
            click.echo(f"  {c['id']} kw={c['keyword_rank']} vec={c['vector_rank']} cos={c['cosine']} rrf={c['rrf']}  {c['title']}")

    @app.cli.command('set-password')
    def set_password_cmd():
        """Set the owner's password (asked twice, never shown). Logging in turns the demo off and your real data on."""
        from . import owner
        pw = click.prompt('New password', hide_input=True, confirmation_prompt=True)
        try:
            owner.set_password(pw)
        except ValueError as e:
            raise click.ClickException(str(e))
        click.echo('Password set (only its hash is kept, in instance/owner.json).')

    @app.cli.command('setup')
    def setup_cmd():
        """Once: the password, the timetable and Moodle calendar links, and the crawler's contact address. After this,
        logging in shows everything; nothing is pasted in the browser. The links are typed hidden and stored encrypted."""
        from flask import g
        from . import moodle, owner, timetable
        from .db import init_db
        g.real_only = True                         # always your own data, never the demo
        init_db()
        if not owner.has_password() or click.confirm('A password is set. Change it?', default=False):
            pw = click.prompt('Password', hide_input=True, confirmation_prompt=True)
            try:
                owner.set_password(pw)
            except ValueError as e:
                raise click.ClickException(str(e))
        for name, save in (('Lukkarikone timetable link (Export iCal)', timetable.save_link),
                           ('Moodle calendar link (Calendar > Export calendar > Get calendar URL)', moodle.save_calendar_link)):
            while True:
                url = click.prompt(f'{name}, or Enter to skip', default='', show_default=False, hide_input=True)
                if not url.strip():
                    break
                try:
                    click.echo('  saved' if save(url) else '  already saved')
                except Exception as e:  # noqa: BLE001 - the reason only, never the link
                    click.echo(f'  not saved: {e}')
                if not click.confirm('  Another one?', default=False):
                    break
        contact = click.prompt("Your contact address for reading Metropolia's pages (sent with every request)",
                               default=owner.contact() or '', show_default=bool(owner.contact()))
        if contact.strip():
            owner.set_pages(True, contact, granted='2026-12-03')
        from .sync import run_all
        click.echo('Reading your data once...')
        for name, ok, _ in run_all():
            click.echo(f"  {name}: {'ok' if ok else 'failed'}")
        click.echo("Ready. Run the app and log in: your data and Metropolia's pages are shown.")

    @app.cli.command('metropolia-pages')
    @click.argument('state', type=click.Choice(['on', 'off']))
    @click.option('--contact', default=None, help="The crawler's contact address, sent with every request.")
    def metropolia_pages_cmd(state, contact):
        """Switch Metropolia's public pages on or off for Metro Helpdesk (used only behind the owner's login)."""
        from . import owner
        if state == 'on' and not (contact or owner.contact()):
            raise click.ClickException('Give the crawler a contact address: --contact you@metropolia.fi')
        if state == 'on' and not owner.has_password():
            raise click.ClickException('Set a password first (flask --app app set-password): the pages may only be shown behind it.')
        owner.set_pages(state == 'on', contact, granted='2026-12-03' if state == 'on' else None)
        click.echo(f"Metropolia's pages: {state}." + (' Log in, then press "Read everything" on Metro Helpdesk.' if state == 'on' else ''))

    @app.cli.command('ai-eval')
    def ai_eval():
        """The assistant's test set (metro/ai/eval_assistant.json) through the local model, on a copy of the demo database."""
        import os
        import shutil
        import tempfile
        from flask import current_app
        from . import create_app
        from .ai import evaluate_bot, llm
        src = current_app.config['DEMO_DATABASE']
        if not os.path.exists(src):
            raise click.ClickException('No demo yet: run "flask --app demo seed --reset" first.')
        folder = tempfile.mkdtemp(prefix='metro-eval-')
        try:
            copy = os.path.join(folder, 'demo.db')
            shutil.copyfile(src, copy)
            test_app = create_app({'DATABASE': copy, 'BACKGROUND_SYNC': False}, demo=True)
            with test_app.app_context():
                if not llm.ready():
                    raise click.ClickException('The local model is not running (start Ollama).')

                def show(r):
                    click.echo(f"  {'ok  ' if r['ok'] else 'FAIL'} {r['seconds']:5.1f} s  {r['q']}" + (f"  ({r['why']})" if r['why'] else ''))
                    if not r['ok']:
                        click.echo(f"         answer: {r['answer'][:200]!r}")     # what to look at
                res = evaluate_bot.run(progress=show)
            click.echo('')
            for kind, k in res['kinds'].items():
                click.echo(f"{kind:20} {k['passed']}/{k['total']}   median {k['median_seconds']} s")
            click.echo(f"{'all':20} {res['passed']}/{res['total']}   median {res['median_seconds']} s")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    @app.cli.command('sync')
    def sync_cmd():
        """Run every connected source once and plan what is new."""
        from .sync import run_all
        for name, ok, r in run_all():
            click.echo(f"{name}: {'ok' if ok else 'FAILED'} {r}")
