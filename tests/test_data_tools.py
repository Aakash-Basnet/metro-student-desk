"""The assistant's data questions are answered from the data by code (measured with the local model: it sent "When is my next
exam?" to the guide pages, guessed a course name, and got the credit sum wrong)."""
from metro.ai import blocks, bot
from metro.cli import seed_demo


def test_data_questions_go_to_their_tool_first(app):
    seed_demo()
    assert bot._data_first('When is my next exam?')[0] == 'exams'
    assert bot._data_first('How many credits do I still need?')[0] == 'credits'
    assert bot._data_first('What is in week 3 of Databases?') == ('course_content', {'course': 'Databases', 'week': 3})
    assert bot._data_first('What does the ER diagram assignment ask?')[0] == 'assignment_details'
    assert bot._data_first("I'm stressed about the databases exam, who can I talk to?") is None   # a support question


def test_the_tools_answer_from_the_data(app):
    seed_demo()
    exams = bot.run_tool('exams', {})
    assert any(e['title'] == 'Databases exam' and e['course'] == 'TX00EY22' for e in exams)
    c = bot.run_tool('credits', {})
    assert c['still_needed'] == c['target'] - c['passed']
    lead = blocks.code_lead([blocks.build('credits', {}, c)])
    assert f"{c['still_needed']:g} still needed" in lead
    w = bot.run_tool('course_content', {'course': 'Databases', 'week': 3})
    assert w['sections'] == [{'section': 'Week 3: Normalisation', 'items': ['Lecture: 1NF, 2NF, 3NF', 'Normalisation exercises']}]
    a = bot.run_tool('assignment_details', {'title': 'the ER diagram one'})
    assert a['title'] == 'ER diagram for the library system' and 'library' in a['asks']
    assert bot.run_tool('assignments', {'course': 'Database Systems'})      # a guessed name still finds Databases


def test_a_clear_hand_in_is_done_by_the_code(app):
    seed_demo()
    assert bot._data_first('Mark the weather app prototype as handed in') == \
        ('mark_assignment_done', {'assignment': 'Weather app prototype'})


def test_the_ways_the_model_says_it_does_not_know():
    for said in ['I could not find information about parking.', 'I cannot provide the Wi-Fi password as it is not included.',
                 'The wifi password is not included in the available information.',
                 'There is no information about parking on campus in the provided passages.',
                 'Parking details are not mentioned in any of the passages.']:
        assert bot.NOT_VERIFIED.search(said), said
    assert not bot.NOT_VERIFIED.search('You enrol in the student information system [S1].')


def test_every_page_has_a_tool(app):
    """Week classes, look ahead, degree groups, notes, roadmaps, connections and the OMA mock: routed and answered by code."""
    seed_demo()
    from metro.ai import blocks
    cases = {'What classes do I have this week?': 'week_classes', 'How busy are the next four weeks?': 'look_ahead',
             'How many core credits am I missing?': 'degree_groups', 'Show my notes': 'notes_list',
             'Which roadmaps do I have?': 'roadmaps_list', 'When did the timetable last sync?': 'sync_status',
             'What are my grades in OMA?': 'oma_record'}
    for q, tool in cases.items():
        name, args = bot._data_first(q)
        assert name == tool, q
        lead = blocks.code_lead([blocks.build(name, args, bot.run_tool(name, args))])
        assert lead, q
    assert 'Core: ' in blocks.code_lead([blocks.build('degree_groups', {'group': 'core'}, bot.run_tool('degree_groups', {'group': 'core'}))])
    assert 'mock' in blocks.code_lead([blocks.build('oma_record', {}, bot.run_tool('oma_record', {}))])
    status = bot.run_tool('sync_status', {})
    assert 'http' not in str(status)                                    # counts and times only, never a link
    # the routes do not steal other questions
    assert bot._data_first('How many credits do I still need?')[0] == 'credits'
    assert bot._data_first('How do I enrol for the academic year?') is None
    assert bot._data_first('Make me a roadmap for Databases') is None


def test_questions_never_change_anything_and_routes_stay_narrow(app):
    seed_demo()
    assert not bot._action_asked('build_roadmap', 'What should I learn next in my roadmap?')
    assert bot._action_asked('build_roadmap', 'Make me a roadmap for Databases')
    assert bot._action_asked('add_reminder', 'Remind me on Friday at 3pm to book a study room')
    assert bot._data_first('Can I sign up for an exchange?') is None or bot._data_first('Can I sign up for an exchange?')[0] != 'oma_record'
    assert bot._data_first('summarise my week')[0][0] == 'week_classes'          # several tools for one question
    assert bot._data_first('is the AI working right now?')[0] == 'sync_status'
    assert bot._data_first('what room is my databases class in on Monday?') == ('classes', {'date': 'monday'})
