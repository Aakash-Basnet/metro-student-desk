"""THE DEMO PAGES: a small set of student-service pages written for this demo, used by Metro Helpdesk instead of Metropolia's own.

Reading Metropolia's public pages waits for Metropolia's permission (asked from Metropolia's communications), so the real crawler
(ingest.py) is off by default. These pages cover the same kinds of questions (enrolment, wellbeing, exchange, thesis, the
library, IT), so the search, the answers with sources and the evaluation work the same way. They are NOT Metropolia's text:
the dates, numbers and names in them are made up, and every page says so.
"""

SOURCES = [
    {'key': 'demo-guide', 'name': "Student's guide (demo pages)", 'start': '/helpdesk/demo'},
    {'key': 'demo-library', 'name': 'Library (demo pages)', 'start': '/helpdesk/demo'},
    {'key': 'demo-it', 'name': 'IT services (demo pages)', 'start': '/helpdesk/demo'},
]
NAMES = {s['key']: s['name'] for s in SOURCES}
NOTE = 'A demo page written for Metro Study Desk. It is not Metropolia\'s text: its dates, numbers and names are made up.'

# (source, slug, category, title, [(heading, [paragraphs])])
PAGES = [
    ('demo-guide', 'enrolment-for-the-academic-year', 'during-studies', 'Enrolling for the academic year', [
        ('Enrol every year', [
            'Every degree student enrols for the coming academic year as attending or non-attending. You do it yourself in the '
            'student information system, under My studies, during the enrolment period in the spring. In this demo the period runs '
            'from 1 May to 31 August.',
            'Attending means you take courses, do your thesis or your work placement that year. Non-attending means a break; you '
            'cannot take courses or exams while you are non-attending.']),
        ('If you forget to enrol', [
            'A student who does not enrol by the deadline loses the right to study. To continue, you apply for the right to study '
            'again and pay a small re-registration fee. Enrol on time and check the confirmation shown after you enrol.']),
    ]),
    ('demo-guide', 'right-to-study', 'during-studies', 'Right to study and extra time', [
        ('How long you may study', [
            'A bachelor\'s degree of 240 credits is planned for four years. The right to study lasts the planned time plus one '
            'extra year. Years enrolled as non-attending are not counted, within the limits of the degree regulations.']),
        ('Applying for more time', [
            'If you cannot finish within your right to study, you can apply for a discretionary extension. Apply before your right '
            'ends, with a study plan that shows how you will finish the missing credits and a short reason. Your study counsellor '
            'helps you make the plan, and the decision is sent to you by email.']),
    ]),
    ('demo-guide', 'wellbeing-and-health', 'support', 'Support for wellbeing and health care', [
        ('Talk to someone', [
            'If you feel stressed, overwhelmed or lonely, you do not have to cope alone. Student counsellors and the study '
            'psychologist offer confidential talks; book a time through the student information system or drop in on campus.',
            'Your study counsellor helps when the studies themselves feel too heavy: a lighter plan, a different order of courses, '
            'or a break.']),
        ('Health care', [
            'Students receive health care from the national student health service. You can see a nurse or a doctor there, as well '
            'as get mental health and dental care. Book an appointment by phone or online. In an emergency, call the emergency '
            'number 112.']),
    ]),
    ('demo-guide', 'student-exchange', 'international', 'Student exchange: applying and grants', [
        ('How to apply', [
            'You can spend one or two semesters studying abroad at a partner school. Apply in the exchange application system '
            'during the application period, normally one year before the exchange. Choose up to three partner schools, write a '
            'short motivation letter and attach your transcript of records. The international coordinator of your programme '
            'checks the application.']),
        ('Grants and costs', [
            'Exchange students in the Erasmus programme receive a monthly grant. In this demo it is 540 euros a month for the most '
            'expensive countries and 490 euros for the others, with a travel grant on top. You keep your student financial aid '
            'during the exchange, and you pay no tuition fee to the partner school.']),
    ]),
    ('demo-guide', 'recognition-of-prior-learning', 'during-studies', 'Recognition of prior learning', [
        ('Earlier studies and work', [
            'Courses you completed at another university, and skills you learned at work or in hobbies, can be recognised as part '
            'of your degree. Apply in the student information system with your transcript, the course descriptions, or a work '
            'certificate that describes your tasks.',
            'The teacher of the matching course decides. You may be asked to show your skills in a short test or interview. '
            'Recognised studies keep their own grade, or are marked as passed.']),
    ]),
    ('demo-guide', 'thesis', 'thesis', 'The thesis: process, assessment and AI tools', [
        ('The process', [
            'The bachelor\'s thesis is worth 15 credits. You choose a topic, often with a company, write a thesis plan, agree on a '
            'supervisor, write the thesis, present it in a seminar and write the maturity test.']),
        ('How the thesis is assessed', [
            'The thesis is graded from 1 to 5 against published assessment criteria: the topic and its framing, the use of '
            'sources and methods, the result and its usefulness, and the writing. The supervisor proposes the grade and a second '
            'reader checks it.']),
        ('Using AI tools such as ChatGPT', [
            'You may use AI tools for ideas, language checking and searching, if you tell how you used them in the thesis. You may '
            'not present text written by an AI tool as your own. Follow the guidelines on research ethics, and ask your supervisor '
            'when you are unsure.']),
    ]),
    ('demo-guide', 'certificates-and-transcripts', 'during-studies', 'Ordering certificates and transcripts', [
        ('Transcript of records', [
            'You can print an official transcript of records yourself in the student information system. It lists your '
            'completed courses, credits and grades and has an electronic signature.',
            'A certificate of attendance, for example for a landlord or an employer, is ordered from the student services desk or '
            'with the online form.']),
    ]),
    ('demo-guide', 'assessment-and-appeals', 'during-studies', 'Assessment and appealing a grade', [
        ('How courses are assessed', [
            'Courses are graded from 0 to 5 or as pass or fail. The teacher tells the assessment criteria at the start of the '
            'course, and grades are published within three weeks of the exam or the last assignment.']),
        ('Appealing a grade', [
            'If you think your grade is wrong, first ask the teacher to explain it. You can then ask for a correction in writing '
            'within 14 days of hearing the grade. If you are still not satisfied, you can appeal to the examination board.']),
    ]),
    ('demo-guide', 'safety-and-emergencies', 'campus', 'Safety and emergencies on campus', [
        ('In an emergency', [
            'In a fire, leave the building by the nearest emergency exit, do not use the lifts, and go to the assembly point '
            'outside. Call 112 for fire, ambulance or police. Tell the lobby staff what happened.',
            'Learn where the exits, the fire extinguishers and the first aid kits are on your campus. Follow the instructions of '
            'the staff during drills.']),
    ]),
    ('demo-guide', 'campus-key-cards-and-rooms', 'campus', 'Key cards and booking rooms', [
        ('Key cards', [
            'Your student card works as a key card for the campus doors in the evenings and at weekends. Activate it at the '
            'lobby desk. A lost card is closed at once; a new one costs 10 euros in this demo.']),
        ('Booking a group study room', [
            'Group study rooms can be booked for up to three hours at a time in the room booking system. Sign in, choose the '
            'campus and the time, and cancel the booking if you do not need it, so that others can use the room.']),
    ]),
    ('demo-guide', 'exam-room', 'campus', 'Taking an exam in the electronic exam room', [
        ('The exam room', [
            'Many exams are taken on a computer in the electronic exam room, at a time you choose. Book your time in the exam '
            'booking system after the teacher has opened the exam. Come ten minutes early with an identity card; bags and phones '
            'stay in the lockers. The room is camera monitored.']),
    ]),
    ('demo-guide', 'tuition-fees', 'international', 'Tuition fees', [
        ('Who pays', [
            'Students from outside the EU and EEA who study in an English degree programme pay a tuition fee. Students from EU '
            'and EEA countries do not. In this demo the fee is 11 000 euros a year, and a scholarship can cover part of it in the '
            'first year.']),
    ]),
    ('demo-guide', 'student-union', 'support', 'The student union', [
        ('What the student union does', [
            'The student union looks after students\' interests: it has student representatives in the school\'s working groups, '
            'helps with problems in studies, and organises events, sports and clubs. Membership gives you the student card '
            'with discounts on meals and travel.']),
    ]),
    ('demo-guide', 'changing-programme-and-other-studies', 'during-studies', 'Changing programme and studying elsewhere', [
        ('Changing your degree programme', [
            'You can move to another degree programme through the transfer application, which is open twice a year. You need '
            'enough credits from your current programme, and there must be free places.']),
        ('Courses at another university', [
            'With cross-institutional studies you can take courses at other universities free of charge and include them in your '
            'degree. Agree on it in your study plan first, then apply through the other university\'s open course offering.']),
    ]),
    ('demo-library', 'e-resources', 'library', 'Finding e-books and databases', [
        ('E-books and databases', [
            'The library\'s search finds printed books, e-books, articles and databases in one place. Sign in with your school '
            'user account to read e-resources at home as well. The subject guides list the best databases for each field, such '
            'as IEEE Xplore and ACM for IT.']),
    ]),
    ('demo-library', 'opening-hours', 'library', 'Library opening hours', [
        ('When the library is open', [
            'In this demo the campus libraries are open on weekdays from 8 to 18 during the terms, and from 9 to 15 in the summer. '
            'The study spaces can be used with your key card until 21. Opening hours change on holidays; check the calendar '
            'before you go.']),
    ]),
    ('demo-library', 'copyright-and-citing', 'library', 'Citing sources and copyright', [
        ('Citing sources', [
            'Mark every source you use, both in the text and in the reference list, so that a reader can find it. Use the citation '
            'style your programme asks for, and the reference tool the library supports.']),
        ('Copyright', [
            'Pictures, texts and videos found online are protected by copyright. You may quote them in your thesis with a '
            'reference, but you may not copy them as your own. Prefer material with an open licence.']),
    ]),
    ('demo-it', 'username-and-password', 'it', 'User account: username and password', [
        ('If you forgot your username', [
            'Your username is in the letter or email you received when your studies began. If you cannot find it, contact the IT '
            'helpdesk with an identity document, or visit the service desk on campus.']),
        ('Changing your password', [
            'Change your password in the password service: sign in, choose "Change password" and follow the rules shown there '
            '(at least 12 characters in this demo). Passwords expire once a year, and you get a reminder by email.']),
    ]),
    ('demo-it', 'multi-factor-authentication', 'it', 'Multi-factor authentication', [
        ('Setting it up', [
            'Multi-factor authentication protects your account with a second step after the password. Install an authenticator '
            'app on your phone, sign in to the account settings, choose "Add sign-in method" and scan the code with the app. '
            'Keep a second method, such as a phone number, in case you lose the phone.']),
    ]),
    ('demo-it', 'microsoft-office', 'it', 'Installing Microsoft Office', [
        ('On your own laptop', [
            'Students can install Microsoft Office on up to five of their own devices free of charge during their studies. Sign in '
            'to the Office portal with your school account and choose "Install apps". The licence ends when your studies end.']),
    ]),
    ('demo-it', 'printing', 'it', 'Printing from your own device', [
        ('Printing', [
            'Send your print job to the print queue from your own laptop or phone through the web print service, then release '
            'it at any campus printer with your key card. Add money to your print account online; black and white is cheaper '
            'than colour.']),
    ]),
    ('demo-it', 'email-recovery', 'it', 'Recovering a deleted email', [
        ('Getting an email back', [
            'A deleted email first goes to the Deleted Items folder. If you emptied that folder, open it, choose "Recover items '
            'deleted from this folder" and restore the message. Emails can be recovered for 30 days after they were deleted.']),
    ]),
]


def url_of(source, slug):
    return f'/helpdesk/demo/{source}/{slug}'


def find(source, slug):
    return next((p for p in PAGES if p[0] == source and p[1] == slug), None)


def ensure():
    """While Metropolia's own pages are off: make sure every demo page is in the index (a removed or new page is loaded again)."""
    from . import sources
    from ..db import demo_on, query
    if sources.in_use():
        return None
    if demo_on():
        clean_demo()
    have = query("SELECT COUNT(*) AS n FROM kb_documents WHERE url LIKE '/helpdesk/demo/%'", one=True)['n']
    return load() if have < len(PAGES) else None


def clean_demo():
    """The demo never holds Metropolia's pages (its condition: only behind the owner's login): pages read into it by an earlier
    version are removed, with the chat answers that quoted them. -> the number of pages removed."""
    from . import index, sources
    from ..db import execute, query
    gone = 0
    for r in query('SELECT url, source FROM kb_documents'):
        if r['source'] in sources.BY_KEY:
            index.delete(r['url'])
            gone += 1
    for r in query("SELECT id FROM chat WHERE role = 'assistant' AND (meta LIKE '%metropolia.fi%' OR content LIKE '%metropolia.fi%')"):
        execute("DELETE FROM chat WHERE id = ? OR id = (SELECT MAX(id) FROM chat WHERE id < ? AND role = 'user')", (r['id'], r['id']))
    return gone


def load():
    """Index every demo page (unchanged pages are skipped by their hash); then embed what is new. -> {'new': n, 'changed': n, ...}"""
    from . import index
    tally = {}
    for source, slug, category, title, sections in PAGES:
        r = index.upsert(url_of(source, slug), title, source, category, sections)
        tally[r] = tally.get(r, 0) + 1
    try:
        tally['embedded'] = index.embed_missing()
    except Exception:  # noqa: BLE001 - keyword search works without the embedding model
        tally['embedded'] = 0
    return tally
