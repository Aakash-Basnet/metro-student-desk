"""The assistant's actions on reminders and steps: done by the tools, asked when unclear, never claimed when not done."""
from metro.ai import bot, llm
from metro.cli import seed_demo
from metro.db import execute, now_iso, query
from metro import clock


def _reminder(text, day=None):
    return execute("INSERT INTO tasks (kind, title, on_date, made_by, created_at) VALUES ('reminder', ?, ?, 'you', ?)",
                   (text, (day or clock.today()).isoformat(), now_iso()))


def test_tick_move_and_delete_a_reminder(app):
    rid = _reminder('Book a study room')
    assert bot.run_tool('move_reminder', {'task': 'study room', 'date': 'friday'})['ok']
    assert clock.as_date(query('SELECT on_date FROM tasks WHERE id = ?', (rid,), one=True)['on_date']).weekday() == 4
    assert bot.run_tool('complete_task', {'task': 'book room'})['ok']
    assert query('SELECT done FROM tasks WHERE id = ?', (rid,), one=True)['done'] == 1
    rid2 = _reminder('Call the library')
    assert bot.run_tool('delete_reminder', {'task': 'library'})['ok']
    assert not query('SELECT 1 FROM tasks WHERE id = ?', (rid2,), one=True)
    assert bot.run_tool('move_reminder', {'task': 'nothing like this', 'date': 'friday'})['ok'] is False


def test_unclear_asks_which_and_steps_are_not_deleted(app):
    seed_demo()
    _reminder('Matrices: read chapter 6')
    _reminder('Matrices: ask the teacher')
    r = bot.run_tool('complete_task', {'task': 'matrices'})
    assert r['ok'] is False and len(r['matches']) >= 2 and 'Which one' in r['say']
    aid = query("SELECT id FROM assignments WHERE title LIKE 'ER diagram%'", one=True)['id']
    execute("INSERT INTO tasks (assignment_id, kind, title, on_date, minutes, made_by, created_at) "
            "VALUES (?, 'step', 'Sketch the entities', ?, 60, 'code', ?)", (aid, clock.today().isoformat(), now_iso()))
    r = bot.run_tool('delete_reminder', {'task': 'sketch entities'})
    assert r['ok'] is False and 'ticked off instead' in r['say']


def test_requests_are_recognised():
    assert bot.action_wanted('Mark the reminder about matrices as done') == 'complete_task'
    assert bot.action_wanted('Move my reminder to Friday') == 'move_reminder'
    assert bot.action_wanted('Delete the step about inverse matrices') == 'delete_reminder'
    assert bot.action_wanted('Set a reminder for the ER diagram on Thursday') == 'add_reminder'
    assert bot.action_wanted('I handed in the essay') == 'mark_assignment_done'
    assert bot.action_wanted('What is due this week?') is None


def test_a_false_claim_is_replaced(app, monkeypatch):
    """The model says it set a reminder, twice, without ever calling the tool: the answer must not say it is done."""
    monkeypatch.setattr(llm, 'chat', lambda messages, tools=None, timeout=0: {'content': "I've set a reminder for Thursday."})
    r = bot.reply('Set a reminder for the ER diagram on Thursday')
    assert 'could not do that' in r['answer'] and r['changed'] is False
    assert not query("SELECT 1 FROM tasks WHERE kind = 'reminder'", one=True)


def test_the_model_is_nudged_once_to_use_the_tool(app, monkeypatch):
    calls = []

    def fake(messages, tools=None, timeout=0):
        calls.append(messages[-1]['content'])
        if len(calls) == 1:
            return {'content': 'Sure, I will remember that.'}          # talks instead of doing
        if len(calls) == 2:
            assert 'call the add_reminder tool' in messages[-1]['content']
            return {'tool_calls': [{'function': {'name': 'add_reminder', 'arguments': {'text': 'ER diagram', 'date': 'thursday'}}}]}
        return {'content': 'Done: the reminder is set for Thursday.'}
    monkeypatch.setattr(llm, 'chat', fake)
    r = bot.reply('Set a reminder for the ER diagram on Thursday')
    assert r['changed'] and r['cards'][0]['type'] == 'confirm'
    assert query("SELECT title FROM tasks WHERE kind = 'reminder'", one=True)['title'] == 'ER diagram'


def test_quick_notes(app, client):
    from metro import notes
    from metro.rag import mydata, search
    seed_demo()                                             # has two notes
    assert bot.action_wanted('note for Databases chapter 3: joins are hard') == 'add_note'
    assert bot.action_wanted('What was my last note on Databases chapter 3?') is None          # a question, not an action
    assert bot._forced('What was my last note on Databases chapter 3?') == \
        ('latest_note', {'course': 'Databases', 'chapter': '3'})
    r = bot.run_tool('add_note', {'course': 'Databases', 'chapter': 'Chapter 3', 'text': 'Joins: draw the tables first'})
    assert r['ok'] and r['course'] == 'Databases'
    newest = bot.run_tool('latest_note', {'course': 'databases', 'chapter': '3'})
    assert newest['found'] and newest['text'] == 'Joins: draw the tables first'
    assert bot.run_tool('latest_note', {'course': 'Databases', 'chapter': 'chapter 9'})['found'] is False
    assert bot.run_tool('add_note', {'course': 'Basket weaving', 'text': 'x'})['ok'] is False
    # on the course page, newest first, and found by Metro Helpdesk
    html = client.get('/courses/TX00EY22').get_data(as_text=True)
    assert html.index('Joins: draw the tables first') < html.index('practise 3NF')        # (the placeholder says it too)
    mydata.refresh(force=True)
    assert search.search('normal forms exam note', mode='keyword')['chunks'][0]['url'].startswith('/courses/TX00EY22#note-')
    client.post('/notes', data={'course': 'TX00EY45', 'text': 'From Today', 'next': '/'})
    assert notes.latest('TX00EY45')['text'] == 'From Today'


def test_reminders_with_a_time(app, client):
    from flask import g
    assert [clock.as_time(x) for x in ('15:00', '15.30', '3pm', '3 pm', '9', '12am', 'friday', '')] == \
        ['15:00', '15:30', '15:00', '15:00', '09:00', '00:00', '', '']
    client.post('/reminders', data={'text': 'Call the library', 'date': clock.today().isoformat(), 'time': '16:30'})
    assert query("SELECT at_time FROM tasks WHERE title = 'Call the library'", one=True)['at_time'] == '16:30'
    # the assistant: the model's time, or the one in the sentence when the model forgets it
    g.user_text = 'Remind me on Friday at 3pm to book a study room'
    r = bot.run_tool('add_reminder', {'text': 'book a study room', 'date': 'friday'})
    assert r['ok'] and r['date'].endswith('at 15:00')
    g.user_text = 'Move the study room reminder to Thursday at 10:15'
    r = bot.run_tool('move_reminder', {'task': 'study room', 'date': 'thursday'})
    assert r['ok'] and query("SELECT at_time FROM tasks WHERE title = 'book a study room'", one=True)['at_time'] == '10:15'
    # a timed reminder of today is in the notifications' list
    client.post('/settings/notify', data={'on': '1'})
    timed = client.get('/notify/today').get_json()['timed']
    assert [(t['title'], t['at']) for t in timed] == [('Call the library', '16:30')]
    # and on Today, with its time
    assert '<b class="at-time">16:30</b>' in client.get('/').get_data(as_text=True)
