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
