"""The pages. Server-rendered; a form posts and the page comes back (POST, redirect, GET)."""
import io
import json
import re
from datetime import datetime, time, timedelta

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for

from . import clock, courses, moodle, planner, sync, timetable, transcript
from .ai import bot, llm, roadmap, tasks
from .db import demo_on, execute, last_sync, now_iso, query, set_demo, set_setting, setting

bp = Blueprint('main', __name__)


@bp.before_app_request
def _demo_filled():
    """With the owner's login, the demo is the open view: a fresh install fills it once (by rules; `seed` makes the AI version)."""
    if current_app.config.get('OWNER_LOGIN') and demo_on() and not current_app.config.get('_demo_checked'):
        current_app.config['_demo_checked'] = True
        if not query('SELECT 1 FROM assignments LIMIT 1'):
            from .cli import quick_demo
            quick_demo()


@bp.app_context_processor
def common():
    late = query("SELECT COUNT(*) AS n FROM assignments WHERE status = 'open' AND due IS NOT NULL AND due < ?",
                 (clock.iso(clock.now()),), one=True)['n']
    from . import owner
    login_on = bool(current_app.config.get('OWNER_LOGIN'))
    return {'ai': llm.status(), 'today': clock.today(), 'nav': request.endpoint, 'late_count': late,
            'is_demo': demo_on(), 'demo_fixed': bool(current_app.config.get('DEMO')),
            'login_on': login_on, 'logged_in': login_on and owner.logged_in(), 'csrf': owner.csrf_token()}


def back(default='main.today'):
    return redirect(request.form.get('next') or request.referrer or url_for(default))


# ------------------------------------------------------------------ today

@bp.get('/')
def today():
    day = clock.today()
    lessons = timetable.on_day(day)
    tomorrow = timetable.on_day(day + timedelta(days=1))
    open_rows = planner.assignment_rows('open')
    soon = [a for a in open_rows if a['days_left'] is not None and a['days_left'] <= 7 and not a['exam']]
    exams = planner.exams()
    return render_template(
        'today.html', lessons=lessons, tomorrow=tomorrow, todo=tasks.tasks_for(day), soon=soon,
        note_courses=[c for c in courses.all_courses() if c['status'] == 'running'],
        exams=[e for e in exams if (e['days_left'] or 0) <= 21], changes=timetable.recent_changes(),
        counts={'late': sum(1 for a in soon if a['days_left'] < 0), 'week': sum(1 for a in soon if a['days_left'] >= 0),
                'classes': len(lessons), 'exam': exams[0] if exams else None},
        steps_state={'timetable': bool(timetable.link() or query('SELECT 1 FROM lessons LIMIT 1')),
                     'moodle': bool(moodle.token() or moodle.calendar_link() or query('SELECT 1 FROM assignments LIMIT 1')),
                     'ai': llm.ready()},
        study=setting('study_today') if (setting('study_today') or {}).get('date') == day.isoformat() else None,
        connected=bool(timetable.link() or moodle.token() or moodle.calendar_link() or query('SELECT 1 FROM lessons LIMIT 1')),
    )


@bp.post('/study')
def study():
    tasks.study_today(refresh=True)
    return redirect(url_for('main.today'))


@bp.post('/tasks/<int:tid>/done')
def task_done(tid):
    execute('UPDATE tasks SET done = 1 - done WHERE id = ?', (tid,))
    tasks.react()                       # a suggestion of today that is done is replaced by the next one
    return back()


@bp.post('/reminders')
def add_reminder():
    text = request.form.get('text', '').strip()[:200]
    try:
        day = clock.as_date(request.form.get('date') or clock.today().isoformat())
    except ValueError:
        day = clock.today()
    if text:
        execute("INSERT INTO tasks (kind, title, on_date, at_time, made_by, created_at) VALUES ('reminder', ?, ?, ?, 'you', ?)",
                (text, day.isoformat(), clock.as_time(request.form.get('time', '')), now_iso()))
    return back()


# ------------------------------------------------------------------ assignments

@bp.get('/assignments')
def assignments():
    plans = {}
    for t in query("SELECT * FROM tasks WHERE assignment_id IS NOT NULL ORDER BY on_date, kind DESC"):
        plans.setdefault(t['assignment_id'], []).append(t)
    return render_template('assignments.html', groups=planner.grouped_open(), exams=planner.exams(),
                           done=planner.assignment_rows('submitted'), plans=plans, found=setting('found_note'))


@bp.post('/assignments/<int:aid>/done')
def assignment_done(aid):
    bot.mark_done(aid)
    tasks.react()
    return back('main.assignments')


@bp.post('/assignments/<int:aid>/open')
def assignment_open(aid):
    execute("UPDATE assignments SET status = 'open', done_by_hand = 0 WHERE id = ?", (aid,))
    return back('main.assignments')


@bp.post('/assignments/<int:aid>/plan')
def assignment_plan(aid):
    a = query('SELECT * FROM assignments WHERE id = ?', (aid,), one=True)
    if a and a['due']:
        made = tasks.plan_assignment(a, llm.ready())
        flash('Planned by AI.' if made == 'ai' else 'Planned by rules (the AI is not available).')
    return back('main.assignments')


@bp.post('/assignments/found/dismiss')
def found_dismiss():
    set_setting('found_note', None)
    return back('main.assignments')


# ------------------------------------------------------------------ classes, courses, the look ahead

@bp.get('/classes')
def classes():
    items = planner.classes()
    day = clock.today()
    week0 = clock.monday_of(day) + timedelta(days=7 if day.weekday() >= 5 else 0)  # at the weekend: the coming week
    week = []
    for i in range(7):
        d = week0 + timedelta(days=i)
        week.append((d, timetable.on_day(d)))
    own = query("SELECT * FROM lessons WHERE uid LIKE 'own:%' AND end > ? ORDER BY start", (clock.iso(clock.now()),))
    return render_template('classes.html', classes=items, span=planner.bar_span(items), week=week, own=own,
                           course_list=[c for c in courses.all_courses() if c['status'] != 'passed'])


@bp.post('/classes/own')
def own_event():
    """An exam or an event of the student's own: kept like a lesson (uid own:<n>), never cancelled by a timetable sync."""
    f = request.form
    title = f.get('title', '').strip()[:100]
    try:
        day = clock.as_date(f.get('date', ''))
        start = datetime.combine(day, time.fromisoformat(f.get('start') or '09:00'), tzinfo=clock.tz())
        end = datetime.combine(day, time.fromisoformat(f.get('end') or '10:00'), tzinfo=clock.tz())
    except ValueError:
        flash('Give a date and the times (HH:MM).')
        return redirect(url_for('main.classes'))
    if not title:
        flash('Give it a name.')
        return redirect(url_for('main.classes'))
    if end <= start:
        end = start + timedelta(hours=1)
    if f.get('kind') == 'exam' and not timetable.is_exam(title):
        title = f'{title} exam'               # so it gets an exam card like the timetable's exams
    code = f.get('course', '').strip()[:40]
    n = (query("SELECT COUNT(*) AS n FROM lessons WHERE uid LIKE 'own:%'", one=True)['n'] or 0) + 1
    uid = f'own:{n}-{now_iso()}'
    execute("INSERT INTO lessons (uid, title, code, location, online, start, end, status, seen_at) VALUES (?, ?, ?, ?, 0, ?, ?, 'active', ?)",
            (uid, title, code, f.get('place', '').strip()[:140], clock.iso(start), clock.iso(end), now_iso()))
    flash(f"Added: {title}, {start.strftime('%a %d %b %H:%M')}.")
    return redirect(url_for('main.classes'))


@bp.post('/notes')
def note_add():
    """A quick note on a course (from the course page or from Today)."""
    from . import notes
    f = request.form
    c = courses.find(f.get('course', '')) or notes.find_course(f.get('course', ''))
    if not c:
        flash('Choose a course for the note.')
    else:
        try:
            day = clock.as_date(f['date']) if f.get('date') else None
            notes.add(c['code'], f.get('text', ''), f.get('chapter', ''), day)
            flash(f"Note saved on {c['name'] or c['code']}.")
        except ValueError as e:
            flash(str(e))
    return back()


@bp.post('/notes/<int:nid>/delete')
def note_delete(nid):
    from . import notes
    notes.delete(nid)
    return back()


@bp.post('/classes/own/delete')
def own_event_delete():
    uid = request.form.get('uid', '')
    if uid.startswith('own:'):
        execute('DELETE FROM lessons WHERE uid = ?', (uid,))
    return redirect(url_for('main.classes'))


@bp.get('/courses/<code>')
def course(code):
    c = courses.find(code)
    if c is None:
        return redirect(url_for('main.courses_list'))
    now = clock.now()
    lessons = query("SELECT * FROM lessons WHERE status = 'active' AND (code = ? OR code LIKE ?) AND end > ? ORDER BY start LIMIT 40",
                    (code, f'{code}-%', clock.iso(now)))
    return render_template(
        'course.html', c=c, lessons=lessons, week=course_week(code), dated=dated_sections(code),
        assignments=query('SELECT * FROM assignments WHERE course_code = ? ORDER BY status, due IS NULL, due', (code,)),
        items=_sections(query('SELECT * FROM course_items WHERE course_code = ? ORDER BY position', (code,))),
        roadmaps=query('SELECT * FROM roadmaps WHERE course_code = ? ORDER BY id DESC', (code,)),
        notes=notes_of(code),
    )


def notes_of(code):
    from . import notes
    return notes.of_course(code)


def course_week(code):
    """This course in the next 7 days: its lessons, the homework due, and the next open topic of its roadmap."""
    now = clock.now()
    end = now + timedelta(days=7)
    lessons = query("SELECT * FROM lessons WHERE status = 'active' AND (code = ? OR code LIKE ?) AND end > ? AND start < ? ORDER BY start",
                    (code, f'{code}-%', clock.iso(now), clock.iso(end)))
    due = query("SELECT * FROM assignments WHERE course_code = ? AND status = 'open' AND due IS NOT NULL AND due < ? ORDER BY due",
                (code, clock.iso(end)))
    topic = None
    for r in query("SELECT id FROM roadmaps WHERE course_code = ? AND status = 'ready' ORDER BY id DESC LIMIT 1", (code,)):
        rows = query('SELECT * FROM topics WHERE roadmap_id = ? ORDER BY position', (r['id'],))
        done = {t['position'] for t in rows if t['done']}
        topic = next((dict(t, roadmap_id=r['id']) for t in rows if not t['done'] and roadmap.unlocked(t, done)), None)
    return {'lessons': lessons, 'due': [dict(a, days_left=clock.days_left(a['due'])) for a in due], 'topic': topic}


SECTION_DATE = re.compile(r'\b(\d{1,2})\.(\d{1,2})\.')


def dated_sections(code):
    """Moodle sections whose name carries a date ("4.11. Oppitunnilla", "Lesson 2: 28.8."), as dated lessons with their
    activities: the course as lessons and homework, for any course whose teacher dates the sections."""
    today = clock.today()
    out = []
    for section, items in _sections(query('SELECT * FROM course_items WHERE course_code = ? ORDER BY position', (code,))):
        m = SECTION_DATE.search(section or '')
        if not m:
            continue
        day, month = int(m.group(1)), int(m.group(2))
        try:
            # the academic year: August to July
            year = today.year if (month >= 8) == (today.month >= 8) else (today.year + 1 if today.month >= 8 else today.year - 1)
            d = clock.as_date(f'{year}-{month:02d}-{day:02d}')
        except ValueError:
            continue
        out.append({'date': d, 'section': section, 'acts': items, 'past': d < today})   # not 'items': a dict method in Jinja
    return sorted(out, key=lambda x: x['date'])


def _sections(items):
    """The course page's activities by section, in the course's own order."""
    out = []
    for it in items:
        if not out or out[-1][0] != it['section']:
            out.append((it['section'], []))
        out[-1][1].append(it)
    return out


@bp.get('/courses')
def courses_list():
    rows = []
    for c in courses.all_courses():
        d = dict(c)
        d['open'] = query("SELECT COUNT(*) AS n FROM assignments WHERE course_code = ? AND status = 'open'", (c['code'],), one=True)['n']
        nxt = query("SELECT * FROM assignments WHERE course_code = ? AND status = 'open' AND due > ? ORDER BY due LIMIT 1",
                    (c['code'], clock.iso(clock.now())), one=True)
        d['next_due'] = dict(nxt) if nxt else None
        d['roadmap'] = query('SELECT id FROM roadmaps WHERE course_code = ? ORDER BY id DESC LIMIT 1', (c['code'],), one=True)
        rows.append(d)
    groups = [(label, [r for r in rows if r['status'] == key]) for key, label in
              (('running', 'Running now'), ('planned', 'Planned'), ('passed', 'Passed'))]
    return render_template('courses.html', groups=groups)


@bp.get('/ahead')
def ahead():
    return render_template('ahead.html', weeks=planner.ahead())


# ------------------------------------------------------------------ the degree

@bp.get('/degree')
def degree():
    """Two views of one study record: the one the student keeps today, and (view=oma) the same record as OMA would give it:
    a mock with made-up data until Metropolia allows reading OMA."""
    from . import oma_demo, programme
    if request.args.get('view') == 'oma':
        from .ai import advisor
        return render_template('study_record.html', r=oma_demo.view(), tab='oma', advice=advisor.latest())
    return render_template('degree.html', d=planner.degree(), running=planner.classes(), prog=programme.progress(),
                           prog_files=programme.files_here(), tab='mine')


@bp.post('/degree/advice')
def degree_advice():
    """The registration advisor, made now (the local model chooses; without it, plain rules)."""
    from .ai import advisor
    r = advisor.advise(use_ai=llm.ready())
    flash(f"The advisor picked {len(r['picks'])} courses ({r['total']} cr)." + ('' if r['made_by'] == 'ai' else ' By rules: the local AI is not running.'))
    return redirect(url_for('main.degree', view='oma') + '#advisor')


@bp.get('/oma')
def study_record():
    """The old address of the OMA mock: now the Degree page's second view."""
    return redirect(url_for('main.degree', view='oma'))


@bp.post('/degree/course')
def degree_course():
    f = request.form
    code = f.get('code', '').strip().upper()[:40]
    if not code:
        flash('A course needs a code.')
        return back('main.degree')
    row = courses.find(code) or courses.upsert(code, f.get('name', '').strip()[:120], 'you')
    try:
        credits = float(f.get('credits')) if f.get('credits') else None
    except ValueError:
        credits = None
    status = f.get('status') if f.get('status') in ('running', 'passed', 'planned') else row['status']
    execute('UPDATE courses SET name = ?, credits = ?, grp = ?, status = ?, grade = ? WHERE id = ?',
            (f.get('name', row['name']).strip()[:120] or row['name'], credits, f.get('grp', '').strip()[:40], status,
             f.get('grade', '').strip()[:6], row['id']))
    return back('main.degree')


@bp.post('/degree/programme')
def degree_programme():
    """Import a degree programme: an uploaded JSON file, or one of the files kept in import/."""
    from . import programme
    try:
        f = request.files.get('file')
        if f and f.filename:
            data = f.read().decode('utf-8', errors='replace')
        else:
            data = programme.read_file(request.form.get('name', ''))
        r = programme.apply(data)
        flash(f"Programme imported: {r['title']}. {r['added']} courses added as planned, {r['matched']} you already had kept as they are.")
    except programme.ProgrammeError as e:
        flash(f'Not imported: {e}')
    return redirect(url_for('main.degree'))


@bp.post('/degree/transcript')
def degree_transcript():
    r = transcript.apply(request.form.get('text', ''))
    if not r['lines']:
        flash('No transcript lines found. Each line looks like: "Databases 5 cr 4 27.10.2025".')
    else:
        flash(f"Transcript: {len(r['matched'])} courses marked passed, {len(r['added'])} added.")
    return redirect(url_for('main.degree'))


# ------------------------------------------------------------------ roadmaps

@bp.get('/roadmaps')
def roadmaps():
    rows = query('SELECT r.*, (SELECT COUNT(*) FROM topics t WHERE t.roadmap_id = r.id) AS n, '
                 '(SELECT COUNT(*) FROM topics t WHERE t.roadmap_id = r.id AND t.done = 1) AS d FROM roadmaps r ORDER BY r.id DESC')
    return render_template('roadmaps.html', roadmaps=rows, courses=courses.all_courses(),
                           pick=request.args.get('course', ''))


@bp.post('/roadmaps')
def roadmap_build():
    f = request.form
    code = f.get('course', '')
    if not courses.find(code):
        flash('Choose a course.')
        return redirect(url_for('main.roadmaps'))
    if not llm.ready():
        flash('The roadmap builder needs the local model: start Ollama (see Settings).')
        return redirect(url_for('main.roadmaps'))
    pdf_text = ''
    file = request.files.get('pdf')
    if file and file.filename:
        try:
            from pypdf import PdfReader
            pdf_text = '\n'.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(file.read())).pages[:30])
        except Exception:  # noqa: BLE001
            flash('That PDF could not be read; the course page is used instead.')
    rid = roadmap.start(current_app._get_current_object(), code, about=f.get('about', '')[:800], pdf_text=pdf_text,
                        level=f.get('level', '')[:300], hours=f.get('hours') or 5)
    return redirect(url_for('main.roadmap_view', rid=rid))


@bp.get('/roadmaps/<int:rid>')
def roadmap_view(rid):
    r = query('SELECT * FROM roadmaps WHERE id = ?', (rid,), one=True)
    if r is None:
        return redirect(url_for('main.roadmaps'))
    rows = query('SELECT * FROM topics WHERE roadmap_id = ? ORDER BY position', (rid,))
    done_pos = {t['position'] for t in rows if t['done']}
    titles = {t['position']: t['title'] for t in rows}
    waves = {}
    for t in rows:
        d = dict(t)
        d['outcomes'] = json.loads(t['outcomes'])
        d['locked'] = not t['done'] and not roadmap.unlocked(t, done_pos)
        d['needs'] = [titles[p] for p in json.loads(t['requires'] or '[]') if p in titles]
        d['missing'] = [titles[p] for p in json.loads(t['requires'] or '[]') if p in titles and p not in done_pos]
        waves.setdefault((t['wave'], t['wave_title']), []).append(d)
    total = len(rows)
    done = len(done_pos)
    left = sum(t['minutes'] for t in rows if not t['done'])
    return render_template('roadmap.html', r=r, waves=waves, total=total, done=done,
                           weeks_left=round(left / 60 / max(1, r['hours_week']), 1),
                           graph=roadmap.tree(rows, r['goal'] or r['description']) if rows else None)


@bp.get('/roadmaps/<int:rid>/status')
def roadmap_status(rid):
    r = query('SELECT status, progress, error FROM roadmaps WHERE id = ?', (rid,), one=True)
    return jsonify(dict(r) if r else {'status': 'missing'})


@bp.post('/roadmaps/<int:rid>/topics/<int:tid>')
def roadmap_topic(rid, tid):
    t = query('SELECT * FROM topics WHERE id = ? AND roadmap_id = ?', (tid, rid), one=True)
    done_pos = {x['position'] for x in query('SELECT position FROM topics WHERE roadmap_id = ? AND done = 1', (rid,))}
    if t and not t['done'] and not roadmap.unlocked(t, done_pos):
        flash('That topic is locked: finish the topics it builds on first.')   # the page shows why
        return redirect(url_for('main.roadmap_view', rid=rid) + f'#t{tid}')
    if t:
        outs = json.loads(t['outcomes'])
        which = request.form.get('outcome')
        if which is not None and which.isdigit() and int(which) < len(outs):
            outs[int(which)]['done'] = not outs[int(which)]['done']
            done = 1 if all(o['done'] for o in outs) else 0  # a topic is done when every outcome is ticked
        else:
            done = 1 - t['done']
            for o in outs:
                o['done'] = bool(done)
        execute('UPDATE topics SET outcomes = ?, done = ? WHERE id = ?', (json.dumps(outs), done, tid))
        tasks.react()                   # the next open topic takes its place (no new question to the model)
    return redirect(url_for('main.roadmap_view', rid=rid) + f'#t{tid}')


@bp.post('/roadmaps/<int:rid>/relink')
def roadmap_relink(rid):
    """The model works out again which topics build on which (for a roadmap made before the links, or to try again)."""
    r = query('SELECT * FROM roadmaps WHERE id = ?', (rid,), one=True)
    rows = [dict(t) for t in query('SELECT * FROM topics WHERE roadmap_id = ? ORDER BY position', (rid,))]
    if not r or not rows:
        return redirect(url_for('main.roadmaps'))
    if not llm.ready():
        flash('Working out the links needs the local AI.')
        return redirect(url_for('main.roadmap_view', rid=rid))
    try:
        roadmap.relink(rows, r['title'] or r['course_code'])
    except llm.AIUnavailable as e:
        flash(f'The links could not be worked out: {e}')
        return redirect(url_for('main.roadmap_view', rid=rid))
    for t in rows:
        execute('UPDATE topics SET requires = ? WHERE id = ?', (json.dumps([j + 1 for j in t['requires']]), t['id']))
    roots = sum(1 for t in rows if not t['requires'])
    flash(f'Links worked out: {roots} topics start a strand of their own, the rest build on earlier ones.')
    return redirect(url_for('main.roadmap_view', rid=rid))


@bp.post('/roadmaps/<int:rid>/delete')
def roadmap_delete(rid):
    execute('DELETE FROM topics WHERE roadmap_id = ?', (rid,))
    execute('DELETE FROM roadmaps WHERE id = ?', (rid,))
    return redirect(url_for('main.roadmaps'))


# ------------------------------------------------------------------ the assistant

@bp.get('/assistant')
def assistant_history():
    rows = query('SELECT role, content, meta FROM chat ORDER BY id DESC LIMIT 40')[::-1]
    return jsonify({'messages': [{'role': r['role'], 'content': r['content'], **(json.loads(r['meta']) if r['meta'] else {})}
                                 for r in rows]})


@bp.post('/assistant')
def assistant_ask():
    text = (request.get_json(silent=True) or {}).get('text', '').strip()[:2000]
    if not text:
        return jsonify({'error': 'Ask something.'}), 400
    if not llm.ready():
        return jsonify(bot.reply_without_ai(text))   # the knowledge search still answers, by rules
    try:
        return jsonify(bot.reply(text))
    except llm.AIUnavailable as e:
        return jsonify({'error': str(e)}), 503


# ------------------------------------------------------------------ the knowledge base (RAG)

@bp.get('/helpdesk')
@bp.get('/knowledge')
def knowledge():
    from .rag import chunking, demo_pages, embeddings, evaluate, index, ingest, search, sources
    try:
        demo_pages.ensure()   # the demo pages are always there while Metropolia's own are off
    except Exception:  # noqa: BLE001 - the page still shows
        pass
    stats = index.stats()
    real = sources.in_use()
    ev = evaluate.last()
    # the questions the method in use did not find (+ HyDE when it ran, else hybrid)
    by = next((m for m in ('hyde', 'hybrid', 'keyword') if ev and (ev['methods'].get(m) or {}).get('recall') is not None), None)
    missed = [r['q'] for r in ev['rows'] if not r.get(by) or r[by] > ev['k']] if by else []
    shown = sources.shown()
    # pages of sources not in use now (the real Metropolia pages, read before the crawler was turned off): shown, with Remove
    keep = {s['key'] for s in shown} | {'my-data'}
    leftover = sum(v['docs'] for k, v in stats.items() if k not in keep)
    return render_template(
        'knowledge.html', stats=stats, sources=shown, skipped=sources.SKIPPED, names=sources.NAMES, real=real, leftover=leftover,
        progress=ingest.progress_state(), ev=ev, missed=missed, missed_by=by, ev_progress=evaluate.progress_state(), ev_names=evaluate.NAMES,
        my_examples=_my_examples(), checked=setting('kb_checked') or {},
        note_courses=[c for c in courses.all_courses() if c['status'] != 'passed'],
        next_checks={s['key']: ingest.next_check(s['key']) for s in shown}, kb_auto=setting('kb_auto', True), embed_ok=embeddings.available(), embed_model=embeddings.model(), real_in_use=sources.in_use(),
        vector_engine=search.engine(), chunk_words=chunking.TARGET_WORDS, overlap_words=chunking.OVERLAP_WORDS, rrf_k=search.RRF_K,
        logs={s['key']: last_sync(f"kb-{s['key']}") for s in shown},
        categories=query('SELECT source, category, COUNT(*) AS n FROM kb_documents GROUP BY source, category ORDER BY source, n DESC'),
    )


@bp.post('/api/ask')
def api_ask():
    """The RAG pipeline alone: {"question", "mode"} -> {"answer", "citations", "insufficient_evidence", "retrieval"}."""
    from .rag import answer, mydata
    body = request.get_json(silent=True) or {}
    q = str(body.get('question') or '').strip()
    if not q:
        return jsonify({'error': 'Ask something.'}), 400
    if len(q) > 1000:
        return jsonify({'error': 'The question is too long (1000 characters at most).'}), 400
    mode = body.get('mode') if body.get('mode') in ('hybrid', 'keyword', 'vector') else 'hybrid'
    try:
        from .rag import demo_pages
        demo_pages.ensure()
        mydata.refresh()
    except Exception:  # noqa: BLE001
        pass
    return jsonify(answer.ask(q, mode=mode))


@bp.post('/knowledge/crawl')
def knowledge_crawl():
    from .rag import ingest
    keys = request.form.getlist('source') or None
    full = request.form.get('full') == '1'
    from .rag.sources import in_use, user_agent
    if not in_use():
        flash("Metropolia's pages are used only behind your login, once switched on in Settings. The demo pages are used now.")
        return redirect(url_for('main.knowledge'))
    if 'contact:' not in user_agent():
        flash("Give the crawler a contact address in Settings first: it is sent with every request.")
        return redirect(url_for('main.settings') + '#data')
    if ingest.start(current_app._get_current_object(), keys, full=full):
        flash('Reading every page again in the background (slow on purpose: 1.5–10 s between pages).' if full else
              'Checking what changed: only new and changed pages are read.')
    else:
        flash('The sources are being read already.')
    return redirect(url_for('main.knowledge'))


@bp.post('/knowledge/auto')
def knowledge_auto():
    on = bool(request.form.get('on'))
    set_setting('kb_auto', on)
    flash('The sources are checked for changes on their own: daily (the wiki weekly).' if on else
          'The sources are read only when you ask.')
    return redirect(url_for('main.knowledge') + '#sources')


@bp.get('/knowledge/progress')
def knowledge_progress():
    from .rag import ingest
    return jsonify(ingest.progress_state())


@bp.post('/knowledge/mydata')
def knowledge_mydata():
    from .rag import mydata
    t = mydata.refresh(force=True)
    flash(f"Your data indexed: {t['new']} new, {t['changed']} changed, {t['same']} unchanged, {t['gone']} removed.")
    return redirect(url_for('main.knowledge'))


@bp.post('/knowledge/demo')
def knowledge_demo():
    from .rag import demo_pages
    t = demo_pages.load()
    flash(f"Demo pages: {t.get('new', 0)} new, {t.get('changed', 0)} changed, {t.get('same', 0)} unchanged.")
    return redirect(url_for('main.knowledge') + '#sources')


@bp.post('/knowledge/forget')
def knowledge_forget():
    """Remove the pages of sources not in use now (the real Metropolia pages read before the crawler was turned off)."""
    from .rag import index, sources
    keep = {s['key'] for s in sources.shown()} | {'my-data'}
    gone = 0
    for r in query('SELECT url, source FROM kb_documents'):
        if r['source'] not in keep:
            index.delete(r['url'])
            gone += 1
    flash(f'{gone} pages removed.')
    return redirect(url_for('main.knowledge') + '#sources')


@bp.get('/helpdesk/demo/<source>/<slug>')
def helpdesk_demo_page(source, slug):
    from .rag import demo_pages
    page = demo_pages.find(source, slug)
    if not page:
        return render_template('demo_page.html', page=None, note=demo_pages.NOTE), 404
    return render_template('demo_page.html', page=page, source_name=demo_pages.NAMES[page[0]], note=demo_pages.NOTE)


@bp.post('/knowledge/embed')
def knowledge_embed():
    from .rag import embeddings, index
    if not embeddings.available():
        flash(f'The embedding model is missing: run "ollama pull {embeddings.model()}".')
    else:
        flash(f'Embedded {index.embed_missing()} chunks.')
    return redirect(url_for('main.knowledge'))


@bp.post('/knowledge/eval')
def knowledge_eval():
    from .rag import evaluate
    if not evaluate.start(current_app._get_current_object()):
        flash('The evaluation is running already.')
    return redirect(url_for('main.knowledge') + '#eval')


@bp.get('/knowledge/eval/progress')
def knowledge_eval_progress():
    from .rag import evaluate
    return jsonify(evaluate.progress_state())


def _my_examples():
    """Example questions about the student's own courses, made from what is in the data now (never a demo course's name)."""
    out = []
    a = query("SELECT title FROM assignments WHERE status = 'open' AND due >= ? ORDER BY due LIMIT 1", (clock.iso(clock.now()),), one=True)
    if a:
        out.append(f'What does "{a["title"]}" ask?')
    c = query("SELECT name, code FROM courses WHERE status = 'running' ORDER BY name LIMIT 1", one=True)
    if c:
        out.append(f'What is due in {c["name"] or c["code"]}?')
    return out


@bp.post('/assistant/clear')
def assistant_clear():
    execute('DELETE FROM chat')
    return jsonify({'ok': True})


# ------------------------------------------------------------------ settings and sync

@bp.get('/settings')
def settings():
    from . import owner
    return render_template(
        'settings.html', owner_pages=owner.pages_on(), owner_contact=owner.contact(), has_password=owner.has_password(), tt_links=timetable.saved(), cal_links=moodle.calendar_links(), has_token=bool(moodle.token()), token_allowed=moodle.token_allowed(),
        moodle_url=moodle.base_url(),
        logs={s: last_sync(s) for s in ('timetable', 'moodle', 'moodle-calendar', 'ai-tasks')},
        s={k: setting(k, d) for k, d in (('waking_hours', 16), ('target_credits', 240), ('timezone', clock.DEFAULT_TZ),
                                         ('ollama_url', 'http://127.0.0.1:11434'), ('ollama_model', llm.DEFAULT_MODEL),
                                         ('embed_model', 'bge-m3'), ('notify_on', False))},
    )


def _sync(name):
    """The whole sync for one source (it reads, then plans what is new); its error is raised to be shown."""
    for n, ok, r in sync.run_all([name]):
        if n == name and not ok:
            raise ValueError(r)


def _save_and_read(save, read, what):
    """Save first; then read. A link that saved but could not be read says so (it is kept, and read again later)."""
    try:
        if save() is False:
            flash(f'That {what} link is saved already.')
            return
    except Exception as e:  # noqa: BLE001 - the reason is shown
        flash(f'Not saved: {e}')
        return
    try:
        read()
        flash(f'{what.capitalize()} link saved and read.')
    except Exception as e:  # noqa: BLE001
        flash(f'{what.capitalize()} link saved, but it could not be read yet: {e}')


@bp.post('/settings/timetable')
def settings_timetable():
    f = request.form
    if f.get('forget'):
        timetable.forget_link(f['forget'])
        flash('Timetable link removed.')
    elif request.files.get('ics') and request.files['ics'].filename:
        text = request.files['ics'].read().decode('utf-8', errors='replace')
        try:
            flash('Timetable file read: ' + timetable.describe(timetable.import_text(text)))
        except Exception as e:  # noqa: BLE001
            flash(f'Not read: {e}')
    else:
        _save_and_read(lambda: timetable.save_link(f.get('link'), f.get('label', '')), lambda: _sync('timetable'), 'timetable')
    return redirect(url_for('main.settings'))


@bp.post('/settings/moodle')
def settings_moodle():
    f = request.form
    if f.get('moodle_url'):
        set_setting('moodle_url', f['moodle_url'].strip().rstrip('/'))
    if f.get('forget'):
        moodle.forget_token()
        flash('Moodle token removed.')
    elif f.get('token'):
        _save_and_read(lambda: moodle.save_token(f['token']), lambda: _sync('moodle'), 'Moodle token')
    return redirect(url_for('main.settings'))


@bp.post('/settings/moodle-calendar')
def settings_moodle_calendar():
    f = request.form
    if f.get('forget'):
        moodle.forget_calendar_link(f['forget'])
        flash('Moodle calendar link removed.')
    else:
        _save_and_read(lambda: moodle.save_calendar_link(f.get('link'), f.get('label', '')), lambda: _sync('moodle-calendar'), 'Moodle calendar')
    return redirect(url_for('main.settings'))


@bp.post('/settings/general')
def settings_general():
    f = request.form
    for key, cast in (('waking_hours', float), ('target_credits', float)):
        try:
            set_setting(key, cast(f.get(key)))
        except (TypeError, ValueError):
            pass
    for key in ('timezone', 'ollama_url', 'ollama_model'):
        if f.get(key, '').strip():
            set_setting(key, f[key].strip())
    set_setting('ai_on', bool(f.get('ai_on')))
    flash('Saved.')
    return redirect(url_for('main.settings'))


@bp.post('/settings/notify')
def settings_notify():
    on = bool(request.form.get('on'))
    set_setting('notify_on', on)
    flash('Notifications on: one summary in the morning and an alert on a deadline day.' if on else 'Notifications off.')
    return redirect(url_for('main.settings') + '#notify')


@bp.get('/notify/today')
def notify_today():
    """What the browser may show today (it remembers what it has shown): the morning summary and the deadline-day alerts."""
    if not setting('notify_on', False):
        return jsonify({'on': False})
    day = clock.today()
    lessons = timetable.on_day(day)
    rows = planner.assignment_rows('open')
    today_due = [a for a in rows if a['days_left'] == 0]
    late = [a for a in rows if a['days_left'] is not None and a['days_left'] < 0]
    parts = [f"{len(lessons)} {'class' if len(lessons) == 1 else 'classes'}"
             + (f", the first at {clock.local(lessons[0]['start']).strftime('%H:%M')}" if lessons else '')]
    parts.append(f"{len(today_due)} due today" if today_due else 'nothing due today')
    if late:
        parts.append(f'{len(late)} late')
    timed = query("SELECT id, title, at_time FROM tasks WHERE kind = 'reminder' AND done = 0 AND on_date = ? AND at_time != ''",
                  (day.isoformat(),))
    return jsonify({'on': True, 'date': day.isoformat(),
                    'timed': [{'id': t['id'], 'title': t['title'], 'at': t['at_time']} for t in timed],
                    'summary': {'title': f"Today, {day.strftime('%a %d %b')}", 'body': ' · '.join(parts)},
                    'deadlines': [{'id': a['id'], 'title': f"Due today: {a['title']}",
                                   'body': f"{a['course_name'] or a['course_code']} · {clock.local(a['due']).strftime('%H:%M')}",
                                   'url': f"/assignments#a-{a['id']}"} for a in today_due]})


def _first_read_of_metropolia():
    """After the owner's login: Metropolia's pages, when switched on in Settings but never read, are read once in
    the background, so the Helpdesk is ready without pressing anything. The daily change check keeps them fresh after."""
    from .rag import ingest
    from .rag.sources import BY_KEY, in_use, user_agent
    if not in_use() or 'contact:' not in user_agent():
        return
    keys = list(BY_KEY)
    if query(f"SELECT 1 FROM kb_documents WHERE source IN ({','.join('?' * len(keys))}) LIMIT 1", keys):
        return
    if ingest.start(current_app._get_current_object()):
        flash("Reading Metropolia's pages for the first time, in the background (about ten minutes).")


@bp.route('/login', methods=['GET', 'POST'])
def login():
    """The owner's login: it turns the demo off and the real data on (and Metropolia's pages, when switched on)."""
    from . import owner
    if request.method == 'POST':
        if not owner.csrf_ok(request.form.get('csrf')):
            flash('The form expired: try again.')
            return redirect(url_for('main.login'))
        ok, why = owner.check(request.form.get('password', ''))
        if ok:
            owner.log_in()
            flash('Logged in: your own data is shown. The demo is off until you log out.')
            _first_read_of_metropolia()
            nxt = request.form.get('next') or ''
            return redirect(nxt if nxt.startswith('/') and not nxt.startswith('//') else url_for('main.today'))
        flash(why)
        return redirect(url_for('main.login'))
    return render_template('login.html', has_password=owner.has_password(), next=request.args.get('next', ''))


@bp.post('/logout')
def logout():
    from . import owner
    if owner.csrf_ok(request.form.get('csrf')):
        owner.log_out()
        flash('Logged out: the demo is shown.')
    return redirect(url_for('main.today'))


@bp.post('/settings/password')
def settings_password():
    """The owner's password from Settings: set the first one (then logged in), or change it when logged in (the current one
    is asked first). Only a salted hash is kept, outside git."""
    from . import owner
    f = request.form
    if not owner.csrf_ok(f.get('csrf')):
        flash('The form expired: try again.')
        return redirect(url_for('main.settings'))
    if f.get('new', '') != f.get('again', ''):
        flash('The two passwords are not the same.')
        return redirect(url_for('main.settings') + '#login')
    if owner.has_password():
        if not owner.logged_in():
            return redirect(url_for('main.login'))
        ok, why = owner.check(f.get('current', ''))
        if not ok:
            flash(why)
            return redirect(url_for('main.settings') + '#login')
    first = not owner.has_password()
    try:
        owner.set_password(f.get('new', ''))
    except ValueError as e:
        flash(str(e))
        return redirect(url_for('main.settings') + '#login')
    if first:
        owner.log_in()
        flash('Password set and logged in: add your links below, once.')
    else:
        flash('Password changed.')
    return redirect(url_for('main.settings') + ('#data' if first else '#login'))


@bp.post('/settings/metropolia')
def settings_metropolia():
    """Metropolia's public pages for Metro Helpdesk: on or off, and the crawler's contact (owner only)."""
    from . import owner
    if demo_on() or not owner.csrf_ok(request.form.get('csrf')):
        flash('Log in first: Metropolia\'s pages are only used behind your password.')
        return redirect(url_for('main.login'))
    on = request.form.get('on') == '1'
    contact = request.form.get('contact', '').strip()
    if on and not (contact or owner.contact()):
        flash("Give the crawler a contact address: it is sent with every request, as promised to Metropolia.")
        return redirect(url_for('main.settings') + '#data')
    owner.set_pages(on, contact or None, granted='2026-12-03' if on else None)
    flash("Metropolia's pages: on. Open Metro Helpdesk and press Read everything." if on else "Metropolia's pages: off.")
    return redirect(url_for('main.settings') + '#data')


@bp.post('/demo')
def demo_toggle():
    """The switch (tests and setups without a login): show the demo, or your own data again. Nothing is deleted."""
    if current_app.config.get('OWNER_LOGIN'):
        return redirect(url_for('main.login'))     # with a login, the login is the switch
    on = not demo_on()
    set_demo(on)
    if on:
        from .db import close_db
        close_db()                    # the next query opens the demo's database
        if not query('SELECT 1 FROM assignments LIMIT 1'):
            from .cli import quick_demo
            quick_demo()
            flash('Demo data filled (planned by rules). For AI-made plans and a roadmap: flask --app app seed --reset')
    return redirect(request.form.get('next') or url_for('main.today'))


@bp.post('/sync')
def sync_now():
    if demo_on():
        flash('Demo data is on: nothing is synced. Turn the demo off to sync your own data.')
        return back('main.settings')
    out = sync.run_all()
    if not out:
        flash('Nothing connected yet: add the timetable or Moodle below.')
    for name, ok, r in out:
        flash(f"{name}: {'ok' if ok else 'failed'}: {r if not ok else _short(r)}")
    return back('main.settings')


def _short(r):
    return ', '.join(f'{k} {v}' for k, v in r.items()) if isinstance(r, dict) else str(r)
