# Development log

How Metro Study Desk was built: the decisions, how it was tested, what testing found and what was measured. Developed
locally from 29 November 2026; the repository starts at the first complete version.

## The problem and the solution

I started from the student's side: logged in as a Metropolia student, I went through OMA (Peppi), Moodle, Lukkarikone,
Tuudo, the Student's Guide, the library guides and the IT wiki. What a student needs exists, but it is spread over these
systems and the emails, and it is the same for every student. Connecting it to one's own timetable, deadlines and study
path is left to the student.

1. **Planning the work.** Deadlines sit on a separate Moodle page per course; nothing turns them into a plan around the
   student's lessons.
   → **A plan for every deadline:** 2–5 dated steps around the lessons, reminders, a four-week look ahead and what to
   study today.
2. **Finding answers.** The rules and services are spread over the Student's Guide, the library and the IT pages.
   → **Metro Helpdesk:** the answer from the school's own page with the link, or "I could not find it".
3. **Making it personal.** OMA lists what to enroll in and the credits so far, the same way for every student.
   → **The registration advisor:** picks with a reason for this student, and the year against 55 credits with the chosen
   courses (on a mock of OMA until reading it is allowed).

## The order it was built in

1. **Data in:** Lukkarikone through its iCal link (my own reader, with time zones, and moved or cancelled lessons found by
   comparing syncs); Moodle through its calendar export link.
2. **The planner:** assignments by urgency, exams, the classes over the semester, the four-week look ahead.
3. **The AI tasks** on a local model (qwen3:4b-instruct through Ollama): a plan per deadline, reminders, what to study
   today, study roadmaps.
4. **The assistant:** answers from the app's data through tools, then also acts (reminders, notes, roadmaps).
5. **Metro Helpdesk:** hybrid retrieval-augmented generation over student-service pages, with an evaluation set.
6. **The rest:** the degree programme, quick notes, timed reminders, the demo in its own database.
7. **The OMA mock:** reading OMA waits for Metropolia's permission, so the Degree page shows a made-up student's record.
8. **The registration advisor and the 55-credit check:** the AI on the student's own study record.

## Decisions

- **Permission first.** Asked Metropolia Communications on 30 November 2026 about using its public pages; allowed on
  3 December for a password-protected demo, refreshed frequently. Built to it:
  - Metropolia's pages only behind the owner's login; the open view is a demo with made-up pages.
  - Every source checked for changes daily; a page not refreshed for a week is left out of answers.
  - OMA and the Moodle token wait for an answer: mocked and off.
  - The curricula site answers automated readers with a browser check: left out, not worked around.
- **A local model, not a cloud API.** The data is personal, so nothing leaves the computer. The cost: a smaller, less
  accurate model.
- **Ollama runs only with the app.** It starts with the app and closes on exit with its model runners, so no memory is
  left held.
- **The code decides, the model words.** Rules, dates, picks and sources are code; the model plans, chooses among what is
  possible and writes. Every AI output is checked before it is saved; every feature has a plain-rules fallback.
- **Hybrid search.** Questions mix exact terms ("MFA", "OMA") with meaning ("I can't concentrate"): keyword search (SQLite FTS5)
  for the first, vectors (bge-m3, FAISS) for the second, merged by reciprocal rank fusion. A test checks FAISS against
  plain cosine.
- **Measure on questions the tuning never saw.** Settings chosen on 58 labelled questions, then checked once on 24 written
  afterwards. Tuning until the first 28 all pass would only fit the test.
- **Calendar links, not the Moodle token:** every student can make one. The token code stays, switched off.
- **Encrypted links:** they work like passwords. Encrypted with a key made on the student's own computer, kept out of git,
  never shown or logged in full.

## How it was tested

1. **Automated tests:** 130 pytest tests with a fake model, so every run is the same: the calendars and the sync, the
   date checks on AI plans, the roadmap, the Helpdesk pipeline, the advisor, the assistant's tools, the login and the
   pages. Run on Ubuntu by GitHub Actions after every push. Every page also checked by hand in both themes, with and
   without the model.
2. **The assistant:** 35 fixed questions through the whole assistant. A pass needs the right tool **and** the right facts.
3. **The Helpdesk:** three labelled question sets; each search method scored alone and combined (Recall@3, MRR). For each
   miss: where the right page ranked in each search, and why.
4. **Real use:** my own timetable and deadlines every day, on a copy of my data, in the demo and the logged-in view.
5. **The rule:** a failure is fixed in the code, never by changing or removing the question; a miss left is reported.

## What testing found

**The AI plans**
- One day got about 11 hours of work: plans now see each day's lessons and the other plans.
- "Friday" became a past date: weekdays and relative dates are worked out by the code.
- A reminder said Tuesday for a Saturday: the model's dates and weekdays are taken out; the code writes them.
- An exam plan invented chapter names: names the assignment does not give are removed.

**The search**
- One long page filled 7 of the top 10 places and pushed out the answer ("I feel overwhelmed, who can I talk to?"): each
  search counts a page once, and a page card (title and headings) finds overview pages.

**Real use**
- Old plan steps stayed on Today after the deadline: late steps show only while the assignment is still due.
- A renumbered lesson showed as cancelled: the same course at the same time is the same lesson.
- A calendar link leaked into an error message: errors are reduced to the reason.

**The assistant** (the 35-question test set and questions in a student's own words)
- "When is my next exam?" searched the guide pages: clear data questions go to their own tool first.
- "How many credits do I still need?" got the sum wrong: numbers in answers are written by the code.
- It said it had moved a reminder when it had not: a claimed action without a successful tool call is replaced.
- "Summarise my week" made up rooms: the first lines come from the data.
- "What should I learn next?" started building a roadmap: a question never changes anything.
- A follow-up ("and next week?") invented an exam, and a reminder was set for it: follow-ups are completed from the earlier
  question, and dates with no tool behind them are replaced.
- "Remind me on Friday … study room" was read as a question about Friday's classes: a request to act is never taken over by a read.
- "How do I apply for a resit?" matched pages about *applying*: a keyword match is not enough when most of the question's
  words are in no source.

**The advisor**
- The model left credits unused and once called a running course "completed": the check fills the credit room, and a running
  course is said to be finishing.
- A 3-credit pick left the year 2 credits short: the check tries every set of courses that fits and keeps the fullest, with as
  many of the model's picks as fit. Four runs with the real model: 55 of 55.

## What was measured

**Metro Helpdesk**, about 260 real Metropolia pages, Recall@3 (the right page in the top 3) and MRR. The first 28 questions:

| Method | Before | After |
| --- | --- | --- |
| Keyword only | 24 / 28 (0.735) | 24 / 28 (0.735) |
| Semantic only | 24 / 28 (0.864) | 24 / 28 (0.864) |
| Hybrid | 25 / 28 (0.836) | 26 / 28 (0.858) |
| Hybrid + HyDE (used) | 24 / 28 (0.829) | **27 / 28 (0.888)** |

| Set (Hybrid + HyDE) | Before | After |
| --- | --- | --- |
| 30 more | 29 (0.85) | **30** (0.89) |
| 24 untouched | 21 (0.75) | 21 (**0.82**) |

- Same copy of the pages (read 3 December) for before and after.
- The gain: fusing by page, and a page card per page. The fusion settings (pool 60, keyword at half a vote, k = 10)
  moved only ±1 question alone.
- The sets are small: one question is about 4 points.
- Misses left, each traced: a page mostly phone numbers; a page of links to wiki pages not read (the crawler stops at 40);
  OMA's page of ten services; "who can I talk to" for a page that says "someone to listen".
- On the 22 demo pages: 27–28 of 28. A small, clean set shows the pipeline works, not that it is better.

**The assistant:** 34 of 35, median 2.4 s; the miss was the test's own wording check. A small model varies, so a single
run can miss one.

**Change checks:** about 1 s when nothing changed (the sitemap says which pages did), against about 10 minutes for a full
read.

## Tried and dropped

- **Reranking by the local model** (it orders the top 15 passages): one more right page in the top 3, but the best page
  moved down more often (MRR 0.79 → 0.74), and one more model call per question. Off.
- **A roadmap tree that only repeated the topic order:** a separate pass now asks which earlier topics each one builds on.

## What is next: the backlog

By priority (value to the student):

| Priority | Item | Why | Depends on |
| --- | --- | --- | --- |
| 1 | The real OMA record for the advisor and the 55-credit check; the Moodle token for hand-in status | The advisor runs on a mock; the calendar link cannot say an assignment was handed in | Metropolia's answer |
| 2 | Intensive courses matched to the student's interests and study path | The course lists and emails are the same for every student | The OMA record |
| 3 | More of Metropolia's pages: the rest of the IT wiki, the main website, the Finnish pages | The misses left include pages not read | — |
| 4 | Feedback from other students | Tested by one student so far | — |
| 5 | A phone companion: today's classes and deadlines, reminders as notifications | Reminders reach the student away from the computer | — |

Planned in two-week sprints, in the order that is possible now:

| Sprint | Items (priority) | How |
| --- | --- | --- |
| 1 | Student feedback (4) and more pages (3) | Measured on the same question sets |
| 2 | Intensive courses matched to interests and study path (2) | First on the mock |
| 3 | The real OMA record (1), then the phone companion (5) | Once Metropolia allows reading OMA |
