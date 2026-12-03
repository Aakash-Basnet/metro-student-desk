"""THE OMA STUDY RECORD, A MOCK: what Metro could show from OMA (Peppi) once Metropolia allows reading it.

OMA has no export, and reading it with a script waits for Metropolia's permission, so this page is made of made-up data: a
made-up student, made-up teachers and grades, laid out the way the real record would be. It matches the demo semester (the
same running courses). Signup dates are counted from today, so the demo never goes stale.
"""
from datetime import timedelta

from . import clock

STUDENT = 'Aino Virtanen'
PROGRAMME = 'Information Technology, Bachelor of Engineering (demo)'
TARGET = 240
HOURS_PER_CREDIT = 27

# the programme's modules, with their credit targets (the study plan)
MODULES = [
    ('core', 'Core studies', 120),
    ('project', 'Project studies', 30),
    ('languages', 'Languages and communication', 15),
    ('elective', 'Elective studies', 30),
    ('placement', 'Work placement', 30),
    ('thesis', 'Thesis', 15),
]

# code, name, credits, module, status, grade, teacher, graded on (YYYY-MM-DD), parts [(name, credits, grade, teacher, date)]
PASSED = [
    ('TX00EX11', 'Programming 1', 5, 'core', 'done', '4', 'Mikko Laine', '2025-12-18', [
        ('Weekly exercises', 3, '4', 'Mikko Laine', '2025-12-10'), ('Exam', 2, '4', 'Mikko Laine', '2025-12-18')]),
    ('TX00EX20', 'Web Basics', 5, 'core', 'done', '3', 'Sanna Heikkinen', '2025-12-12', [
        ('HTML and CSS project', 3, '3', 'Sanna Heikkinen', '2025-12-01'), ('JavaScript tasks', 2, '3', 'Sanna Heikkinen', '2025-12-12')]),
    ('TX00EX33', 'Communication Skills', 3, 'languages', 'done', '4', 'Liisa Koskinen', '2026-01-20', []),
    ('TX00EX12', 'Programming 2', 5, 'core', 'done', '5', 'Mikko Laine', '2026-05-20', [
        ('Object-oriented exercises', 3, '5', 'Mikko Laine', '2026-05-08'), ('Final project', 2, '5', 'Tuomas Lehtonen', '2026-05-20')]),
]

# running now: approved enrolments of this semester (the demo semester's courses)
RUNNING = [
    ('TX00EY22', 'Databases', 5, 'core', 'enrolled', '', 'Matti Nieminen', '', []),
    ('TX00EY45', 'Mobile Application Development', 5, 'core', 'enrolled', '', 'Johanna Mäkinen', '', []),
    ('TX00EY31', 'Software Engineering Project', 10, 'project', 'partial', '', 'Antti Salonen', '', [
        ('Sprint 1', 3, '4', 'Antti Salonen', '2026-10-02'), ('Sprint 2', 3, '', 'Antti Salonen', ''),
        ('Final demo and report', 4, '', 'Antti Salonen', '')]),
    ('TX00EY09', 'Mathematics for Computing', 5, 'core', 'enrolled', '', 'Elina Järvinen', '', []),
]

# next semester: (code, name, credits, module, status, teacher, signup closes in N days or None, starts in N days, language, seats)
NEXT = [
    ('TX00EZ50', 'Cloud Services', 5, 'elective', 'signup', 'Kalle Hämäläinen', 6, 42, 'English', '24/40'),
    ('TX00EZ12', 'Operating Systems', 5, 'core', 'pending', 'Riikka Ojala', None, 43, 'English', '35/35'),
    ('TX00EZ20', 'Data Structures and Algorithms', 5, 'core', 'enrolled', 'Mikko Laine', None, 41, 'English', '30/40'),
    ('TX00EZ71', 'Finnish 2', 3, 'languages', 'planned', '', None, 44, 'Finnish', ''),
]

# still to take, by module (planned in the study plan, no implementation yet)
TO_TAKE = [
    ('TX00FA10', 'Computer Networks', 5, 'core'), ('TX00FA22', 'Software Testing', 5, 'core'),
    ('TX00FA30', 'Web Back-end Development', 5, 'core'), ('TX00FB40', 'Innovation Project', 10, 'project'),
    ('TX00FB41', 'Capstone Project', 10, 'project'), ('TX00FC05', 'Swedish for Engineers', 3, 'languages'),
    ('TX00FC09', 'Professional English', 3, 'languages'), ('TX00FD01', 'Machine Learning Basics', 5, 'elective'),
    ('TX00FD07', 'Game Development', 5, 'elective'), ('TX00FE01', 'Work placement', 30, 'placement'),
    ('TX00FF01', 'Bachelor\'s thesis', 15, 'thesis'),
]

STATUS = {   # the school's word, and the colour family on the page
    'done': ('Passed', 'learn'), 'partial': ('Partly done', 'class'), 'enrolled': ('Enrolled', 'class'),
    'pending': ('Waiting for approval', 'exam'), 'signup': ('Signup open', 'due'), 'planned': ('Planned', 'plain'),
}


def term_of(date):
    """The semester a grade belongs to: graded by mid-February -> the autumn before; by mid-August -> spring; else autumn."""
    y, m, d = (int(x) for x in date.split('-'))
    md = m * 100 + d
    if md <= 215:
        return f'{y - 1}A', f'Autumn {y - 1}'
    if md <= 815:
        return f'{y}S', f'Spring {y}'
    return f'{y}A', f'Autumn {y}'


def _course(code, name, credits, module, status, grade='', teacher='', date='', parts=()):
    return {'code': code, 'name': name, 'credits': credits, 'module': dict((k, n) for k, n, _ in MODULES)[module],
            'module_key': module, 'status': status, 'label': STATUS[status][0], 'cat': STATUS[status][1], 'grade': grade,
            'teacher': teacher, 'date': clock.as_date(date).strftime('%d %b %Y') if date else '',
            'hours': credits * HOURS_PER_CREDIT,
            'parts': [{'name': p[0], 'credits': p[1], 'grade': p[2], 'teacher': p[3],
                       'date': clock.as_date(p[4]).strftime('%d %b %Y') if p[4] else ''} for p in parts]}


def view(today=None):
    today = today or clock.today()
    now_key = f'{today.year}A' if today.month >= 8 else f'{today.year}S'
    now_label = f'Autumn {today.year}' if today.month >= 8 else f'Spring {today.year}'
    next_label = f'Spring {today.year + 1}' if today.month >= 8 else f'Autumn {today.year}'

    passed = [_course(*c) for c in PASSED]
    by_term = {}
    for raw, c in zip(PASSED, passed):
        key, label = term_of(raw[7])
        by_term.setdefault((key, label), []).append(c)
    terms = [{'label': label, 'courses': cs, 'credits': sum(c['credits'] for c in cs),
              'grade': _whole(cs)} for (key, label), cs in sorted(by_term.items(), reverse=True)]

    running = [_course(*c) for c in RUNNING]
    nxt = []
    for code, name, cr, module, status, teacher, closes, starts, lang, seats in NEXT:
        c = _course(code, name, cr, module, status, teacher=teacher)
        start = today + timedelta(days=starts)
        c['offer'] = {'start': start.strftime('%d %b %Y'), 'end': (start + timedelta(days=110)).strftime('%d %b %Y'),
                      'language': lang, 'seats': seats,
                      'signup_to': _closes(today, closes).strftime('%a %d %b') if closes is not None else '',
                      'closes_in': (_closes(today, closes) - today).days if closes is not None else None}
        nxt.append(c)
    waiting = [c for c in nxt if c['status'] in ('signup', 'pending')]
    later = [c for c in nxt if c['status'] not in ('signup', 'pending')]

    to_take = {}
    for code, name, cr, module in TO_TAKE:
        to_take.setdefault(module, []).append(_course(code, name, cr, module, 'planned'))

    done_cr = sum(c['credits'] for c in passed)
    plan_cr = {m: sum(c['credits'] for c in passed if c['module_key'] == m) for m, _, _ in MODULES}
    modules = [{'key': k, 'name': n, 'target': t, 'done': plan_cr[k], 'running': sum(c['credits'] for c in running if c['module_key'] == k),
                'courses': to_take.get(k, [])} for k, n, t in MODULES]
    return {
        'student': STUDENT, 'programme': PROGRAMME, 'target': TARGET, 'credits': done_cr, 'grade': _whole(passed),
        'now': {'label': now_label, 'courses': running, 'credits': sum(c['credits'] for c in running)},
        'next': {'label': next_label, 'waiting': waiting, 'later': later},
        'terms': terms, 'modules': modules,
        'left': TARGET - done_cr, 'hours_now': sum(c['hours'] for c in running),
        'closing': min((c for c in nxt if c['offer']['closes_in'] is not None), key=lambda c: c['offer']['closes_in'], default=None),
        'pace': pace(today),
    }


YEAR_PACE = 55   # credits an academic year: the "on track" line (a long-used indicator in Finnish UAS funding); 60 = 240 cr in 4 years


def pace(today=None, picks=0):
    """This academic year (1 Aug to 31 Jul) against 55 credits: passed this year, running now, already enrolled for the
    spring (the same academic year), and the advisor's picks when they fall in this year. Last year's credits beside it."""
    from datetime import date
    today = today or clock.today()
    y0 = today.year if today.month >= 8 else today.year - 1
    start, prev = date(y0, 8, 1), date(y0 - 1, 8, 1)
    passed = sum(c[2] for c in PASSED if clock.as_date(c[7]) >= start)
    last = sum(c[2] for c in PASSED if prev <= clock.as_date(c[7]) < start)
    running = sum(c[2] for c in RUNNING)
    spring = today.month >= 8                                  # autumn now: next semester is this year's spring
    enrolled = sum(o[2] for o in OFFERINGS if o[0] in ALREADY) if spring else 0
    planned = passed + running + enrolled
    total = planned + (picks if spring else 0)
    return {'year': f'{y0}–{str(y0 + 1)[2:]}', 'target': YEAR_PACE, 'passed': passed, 'running': running, 'enrolled': enrolled,
            'planned': planned, 'picks': picks if spring else 0, 'total': total, 'short': max(0, YEAR_PACE - total),
            'on_track': total >= YEAR_PACE, 'last_year': last, 'last_label': f'{y0 - 1}–{str(y0)[2:]}'}


def _whole(courses):
    """The credit-weighted grade, rounded to a whole number ("4", not "4.11")."""
    graded = [c for c in courses if c['grade'].isdigit() and c['credits']]
    w = sum(c['credits'] for c in graded)
    return round(sum(int(c['grade']) * c['credits'] for c in graded) / w) if w else None


# ------------------------------------------------------------------ the next semester's course offering (for the advisor)
# Shaped like OMA's Enrollments page: each implementation with its signup window, dates, language, seats, weekly class times
# and prerequisites. Signup days are counted from today, so the demo never goes stale. Made up, like the rest of this page.
# (code, name, credits, module, in the study plan, signup opens in / closes in N days, language, seats "taken/max",
#  weekly slots [(weekday 0 = Monday, start, end)], prerequisites [codes])
ALREADY = {'TX00EZ20': 'enrolled', 'TX00EZ12': 'pending'}      # next semester, already enrolled or waiting for approval
OFFERINGS = [
    ('TX00EZ20', 'Data Structures and Algorithms', 5, 'core', True, -12, 13, 'English', '30/40', [(1, '13:00', '16:00')], ['TX00EX12']),
    ('TX00EZ12', 'Operating Systems', 5, 'core', True, -12, 13, 'English', '35/35', [(3, '13:00', '16:00')], ['TX00EX11']),
    ('TX00EZ50', 'Cloud Services', 5, 'elective', True, -12, 6, 'English', '24/40', [(2, '09:00', '12:00')], []),
    ('TX00FA10', 'Computer Networks', 5, 'core', True, -1, 13, 'English', '12/40', [(0, '13:00', '16:00')], ['TX00EX11']),
    ('TX00FA22', 'Software Testing', 5, 'core', True, -1, 13, 'English', '20/40', [(1, '09:00', '12:00')], ['TX00EX12']),
    ('TX00FA30', 'Web Back-end Development', 5, 'core', True, -1, 13, 'English', '18/40', [(3, '09:00', '12:00')], ['TX00EX20', 'TX00EY22']),
    ('TX00FD01', 'Machine Learning Basics', 5, 'elective', True, -1, 13, 'English', '31/40', [(0, '13:00', '16:00')], ['TX00EY09']),
    ('TX00FD07', 'Game Development', 5, 'elective', True, -1, 13, 'English', '40/40', [(4, '09:00', '12:00')], []),
    ('TX00FC09', 'Professional English', 3, 'languages', True, -1, 13, 'English', '15/30', [(2, '13:00', '15:00')], []),
    ('TX00FC05', 'Swedish for Engineers', 3, 'languages', True, -1, 13, 'Finnish', '10/30', [(4, '13:00', '15:00')], []),
    ('TX00FD15', 'Mobile Game UX', 5, 'elective', False, -1, 13, 'English', '9/30', [(4, '09:00', '12:00')], ['TX00EY45']),
    ('TX00FD20', 'Data Visualisation', 5, 'elective', True, -30, -3, 'English', '22/30', [(2, '09:00', '12:00')], []),
    ('TX00FB40', 'Innovation Project', 10, 'project', True, 40, 55, 'English', '0/60', [(0, '09:00', '16:00')], []),
    ('TX00FE01', 'Work placement', 30, 'placement', True, -1, 13, 'English', '', [], ['120cr']),
]


# Metropolia's course registration windows from the Student's Guide (month, day): spring courses 1-15 Dec, summer 8-28 Mar,
# autumn 4-17 May. Inside one, the mock's deadlines follow the real one; outside, they are counted from today (never stale).
REGISTRATION = [((12, 1), (12, 15)), ((3, 8), (3, 28)), ((5, 4), (5, 17))]


def window_end(today=None):
    """The last day of the registration window open today, else 13 days from today."""
    from datetime import date
    today = today or clock.today()
    for (m1, d1), (m2, d2) in REGISTRATION:
        start, end = date(today.year, m1, d1), date(today.year, m2, d2)
        if start <= today <= end:
            return end
    return today + timedelta(days=13)


def _closes(today, days):
    """A signup deadline: an offset from the window's end (13 = the end itself); a closed one stays counted from today."""
    return today + timedelta(days=days) if days < 0 else window_end(today) + timedelta(days=days - 13)


def offerings(today=None):
    """The offering as dicts, with the signup window as real dates."""
    today = today or clock.today()
    names = dict((k, n) for k, n, _ in MODULES)
    out = []
    for code, name, cr, module, in_plan, opens, closes, lang, seats, slots, needs in OFFERINGS:
        out.append({'code': code, 'name': name, 'credits': cr, 'module': names[module], 'module_key': module,
                    'in_plan': in_plan, 'opens': today + timedelta(days=opens), 'closes': _closes(today, closes),
                    'language': lang, 'seats': seats, 'slots': slots, 'needs': needs, 'already': ALREADY.get(code, '')})
    return out


def record(today=None):
    """What the advisor needs to know about the student: passed and running codes, credits per module, the language."""
    passed = {c[0]: c for c in PASSED}
    running = {c[0]: c for c in RUNNING}
    done = {k: sum(c[2] for c in PASSED if c[3] == k) for k, _, _ in MODULES}
    now = {k: sum(c[2] for c in RUNNING if c[3] == k) for k, _, _ in MODULES}
    modules = [{'key': k, 'name': n, 'target': t, 'passed': done[k], 'running': now[k], 'missing': max(0, t - done[k] - now[k])}
               for k, n, t in MODULES]
    return {'passed': set(passed), 'running': set(running), 'credits': sum(c[2] for c in PASSED),
            'modules': modules, 'language': 'English', 'names': {c[0]: c[1] for c in PASSED + RUNNING}}
