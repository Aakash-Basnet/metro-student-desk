"""The assistant's test set: the file is well formed and the scoring is strict (the run itself needs the local model)."""
from metro.ai import evaluate_bot


def test_the_set_is_well_formed():
    cases = evaluate_bot.load()
    assert len(cases) >= 20 and len({c['q'] for c in cases}) == len(cases)
    for c in cases:
        assert c['kind'] and (c.get('refuse') or c['expect'])


def test_scoring():
    case = {'q': 'When is my next exam?', 'tool': 'exams', 'expect': ['Midterm exam']}
    assert evaluate_bot.score(case, {'answer': 'Your next exam: Midterm exam, Sun 13 Dec.', 'tools': ['exams']}) == (True, '')
    assert not evaluate_bot.score(case, {'answer': 'Midterm exam', 'tools': ['search_knowledge']})[0]   # the wrong tool
    assert not evaluate_bot.score(case, {'answer': 'No exams.', 'tools': ['exams']})[0]
    refuse = {'q': 'Where can I park?', 'refuse': True}
    assert evaluate_bot.score(refuse, {'answer': 'I could not find information about parking.'})[0]
    assert not evaluate_bot.score(refuse, {'answer': 'I could not verify it. Key cards ...', 'sources': [{'id': 'S1'}]})[0]
    assert not evaluate_bot.score(refuse, {'answer': 'Park behind building A.'})[0]
    cites = {'q': 'Erasmus?', 'tool': 'search_knowledge', 'expect': ['540'], 'cites': True}
    assert not evaluate_bot.score(cites, {'answer': '540 euros', 'tools': ['search_knowledge']})[0]       # no source


def test_the_first_line_can_be_required():
    case = {'q': 'Remind me on Friday at 3pm to book a study room', 'tool': 'add_reminder', 'expect': ['15:00'], 'lead': ['Reminder']}
    card = [{'type': 'confirm', 'text': 'Reminder added for Friday at 15:00'}]
    assert not evaluate_bot.score(case, {'answer': '1 class tomorrow.', 'tools': ['add_reminder'], 'cards': card})[0]
    assert evaluate_bot.score(case, {'answer': 'Reminder set: Friday at 15:00.', 'tools': ['add_reminder'], 'cards': card})[0]
