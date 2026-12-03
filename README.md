# Metro Study Desk

[![tests](https://github.com/Aakash-Basnet/metro-student-desk/actions/workflows/tests.yml/badge.svg)](https://github.com/Aakash-Basnet/metro-student-desk/actions/workflows/tests.yml)

**A local AI that helps Metropolia students graduate on time.** It advises which courses to sign up for before the signup
closes, so the year stays on pace for 55 credits; it plans each deadline into daily work; and it answers school questions
with sources. **The code checks every answer.**

Built with Flask, it puts the timetable, the deadlines, the study record and the school's services in one place.

![A tour of every page of Metro Study Desk](screenshots/tour.gif)

*Every page, recorded from the real app with the real local AI, on the demo: the open view (see [why demo data](#screenshots)).*

## At a glance

| | |
| --- | --- |
| **The problem** | A student's information is scattered over Lukkarikone, a Moodle page per course, the Student's Guide, the library and IT pages, and OMA, and none of them helps with the decisions: which courses to sign up for before the window closes, whether the year is on pace, what to do this week. So signups are missed, deadlines come as a surprise, and students graduate late. |
| **The AI solution** | One local app that brings it together and acts on it: a plan for every deadline and a warning before a heavy week, what to study today, study roadmaps, a helpdesk that answers from the school's pages with its sources, an assistant that answers and acts, the year checked against 55 credits (the pace that keeps a degree on time), and a registration advisor that picks next semester's courses before the signup closes. |
| **AI** | A local model (Qwen 3 4B through Ollama) with tool calling; hybrid RAG (SQLite FTS5 + bge-m3 vectors in FAISS, reciprocal rank fusion, HyDE). The code checks everything the model returns. Nothing leaves the computer. |
| **Measured** | Helpdesk search: the right page in the top 3 for 28 of 28 demo questions (25–26 of 28 on about 260 real Metropolia pages). Assistant: 34 of 35 test questions, median 2.4 s ([details](#measured-the-assistants-test-set)). 114 automated tests, run on Ubuntu by GitHub Actions after every push. |
| **Permissions** | Metropolia Communications **granted permission** (3 December 2026) to use Metropolia's public pages, on two conditions: a password-protected demo, and content refreshed frequently. Metro meets both ([how](#use-of-metropolias-content)). OMA and the Moodle token still wait for an answer, so they stay mocked. |
| **Built with** | Python, Flask, Jinja, SQLite, FAISS, plain JavaScript; Ollama (qwen3:4b-instruct, bge-m3). |
| **Try it** | [Quick start](#quick-start-the-demo): about five minutes, then the local AI plans the demo semester. |

Developed locally as a prototype; the repository starts at the first complete version. How it was built, the decisions, the
problems found and what was measured are in [DEVELOPMENT.md](DEVELOPMENT.md).

## The problem

**How it was found.** Before choosing what to build, I went through what a Metropolia student uses, logged in
as a student myself: OMA (Peppi), Moodle, Lukkarikone, Tuudo, the Student's Guide, the library guides and the IT Services wiki
(nothing personal was kept, and this repository holds none of Metropolia's text). What I found:
- The information is there, but in many places, each with its own login or link. OMA has no export; every Moodle course page
  keeps its own deadlines; Lukkarikone and Moodle do offer calendar links, which Metro uses.
- OMA, Tuudo and the chatbot already show the information and send notices. None of them helps with the decisions. The study
  plan lists courses, but not all of them are offered each semester; one semester's offering had about 125 implementations;
  and the spring signup is open for two weeks (1–15 December). Choosing is left to the student.
- Nothing puts it together as "this year is heading for 35 of 55 credits, and these signups close on Friday."

So deadlines come as a surprise, signups are missed, and a year ends short of 55 credits before anyone says so. The AI
went where the decisions are (the registration advisor and the 55-credit check), on top of one place for everything.

**The problems it solves, as a student meets them (14).** Nine have the local AI doing the work; the other five are the one
place it works on. 9, 10 and 12 run on a made-up OMA student until Metropolia allows reading OMA.

| # | The student's problem | What Metro does | AI |
| --- | --- | --- | --- |
| 1 | My timetable and my deadlines are in different systems | One place: the Lukkarikone and Moodle calendar links, synced | |
| 2 | Lessons move or are cancelled and I do not notice | Every sync marks a moved or cancelled lesson | |
| 3 | Deadlines are spread over a Moodle page per course | One list of every deadline, by urgency | |
| 4 | Planning the work is left to me | Each deadline split into 2–5 dated steps around my lessons, and the reminders | ✔ |
| 5 | "What should I do now?" | What to study today, within the time the day leaves | ✔ |
| 6 | I see a heavy week too late | The next four weeks and how full each one is | ✔ |
| 7 | The rules and services are hard to find | Metro Helpdesk answers with its sources, and says when it cannot verify | ✔ |
| 8 | A course is hard to turn into a study path | A study roadmap: stages, outcomes, what builds on what | ✔ |
| 9 | I might miss a signup or choose the wrong courses | The registration advisor: every course checked, picks with a reason and a signup deadline | ✔ |
| 10 | I do not know my year is falling behind until it is over | The year against 55 credits, in December while the signup is still open | ✔ |
| 11 | My degree progress is unclear | The credits still missing per module | |
| 12 | My OMA record sits in its own place | The From OMA view: now, next, grades, what is left | |
| 13 | I forget small things from class | Quick notes on a course or a chapter | ✔ |
| 14 | Switching between tools takes time | One assistant that answers and acts across all of it | ✔ |

**Seen from Metropolia's side**, the same work answers three of the school's problems:

| Metropolia's problem | What Metro does about it | Where the AI is |
| --- | --- | --- |
| **Students fall behind and graduate late.** | The year against 55 credits, then the registration advisor to close the gap; every deadline planned into steps; heavy weeks seen early. | The model chooses the courses and explains each choice after the code has checked them against the rules; it turns deadlines into a doable plan. The code checks every date and every pick. |
| **Guidance staff answer the same questions again and again** (enrolment, extensions, exams, the thesis, IT). | Metro Helpdesk answers from the school's own pages, with the source, and says "I could not find it" instead of guessing. | Hybrid RAG with checked citations: the right page in the top 3 for 28 of 28 test questions. |
| **The information is spread over many systems.** | One place for the timetable, the deadlines, the courses, the services and the study record, and an assistant that answers across all of it and acts. | Tool calling over the student's own data, every page of the app and the advisor: 34 of 35 test questions. |

## The AI solution

The app reads the student's own data, with their own access:
- the Lukkarikone iCal link;
- Moodle's calendar export link.

**The demo is the open view; your own data is behind a login.** Without logging in, Metro shows a made-up semester and 22
sample pages. After the owner logs in, the demo is off: the real timetable and Moodle data, and Metropolia's real public pages
for Metro Helpdesk. Metropolia Communications allowed using those pages for exactly this: a password-protected demo that is
refreshed often ([how each condition is met](#use-of-metropolias-content)). OMA and the Moodle token are still waiting for the IT
helpdesk's answer, so they stay mocked and switched off.

From there a local model (Qwen 3 4B through [Ollama](https://ollama.com)) works on it. Nothing leaves the computer.

| What the AI does | How |
| --- | --- |
| **Registration advisor** | Which courses to sign up for next semester. The code checks every course offered against the rules OMA checks (the signup window, prerequisites, seats, clashes with what the student is already in, the teaching language, the study plan, the credit room); the model chooses among the possible ones and gives a reason for each; the code checks the choice again and fills the credit room (swapping a pick out if a smaller course leaves room unused), so the year reaches 55 credits where the credits allow. Above the picks, the year against 55: passed, running and enrolled, then with the picks (the demo student: "20 cr short", then "On track"). It only advises: the student registers in OMA. On the OMA mock until Metropolia allows reading OMA. |
| **Plans every assignment** | After each sync, every new deadline gets 2 to 5 concrete steps on days before it. The model sees each day's lesson hours and the work already planned on it, so it avoids full days. |
| **Writes the reminders** | Two per deadline (3 days and 1 day before). The model writes the second one from what the assignment asks. |
| **What to study today** | The two closest deadlines (with today's step of their plan) and one open topic of a roadmap, chosen by the code; the model only words each one as a concrete action that fits the free time. Dates are worked out by the code. |
| **Study roadmap of a course** | Built from the course's own Moodle page (its sections and activities), a PDF of the course, or a few words. The model works in small steps: first the outline, then the outcomes of one stage at a time. |
| **Assistant** (Ask AI, bottom right) | A chat that answers from the app's data through tools: deadlines, a course's assignments, mark one handed in, a day's classes, what to study, add, tick off, move and delete reminders, notes, roadmaps, and a search of Metro Helpdesk. Clear data questions (the next exam, credits, a course's week, what an assignment asks) go to their tool first, chosen by the code, and their numbers are written by the code. |
| **Metro Helpdesk (hybrid RAG)** | Answers questions about student services (enrolment, wellbeing, exchange, thesis, the library, IT) and about the student's own courses and assignments, only from those sources and with links to them. When the sources do not say, it says so. In the demo it uses 22 sample pages written for this app; logged in, Metropolia's own pages. |

### Metro Helpdesk: hybrid retrieval-augmented generation

```
question ─┬─ keyword search (SQLite FTS5, BM25) ──┐
          └─ vector search (bge-m3, FAISS) ───────┴─ reciprocal rank fusion ─ top 5 passages ─ grounded answer ─ checked citations
```

- **Sources:** 22 demo pages written for this app (`metro/rag/demo_pages.py`: a student guide, the library, IT services; their dates and numbers are made up, and every page says so) plus the student's own data. Metropolia's public pages are used **only behind the owner's login**, with Metropolia's permission (see [Use of Metropolia's content](#use-of-metropolias-content)). It reads slowly and politely: robots.txt and its Crawl-delay, 1.5 s between pages, the sitemap first, conditional requests with ETag / Last-Modified, a hash of the cleaned text so an unchanged page is not indexed again. The repository contains none of Metropolia's text.
- **Cleaning and chunking:** menus, footers, cookie banners and author lists are dropped; headings, paragraphs, lists and tables are kept. Chunks of about 300 words follow the headings, with 50 words of overlap.
- **The vector store: FAISS.** The bge-m3 vectors go into a FAISS index (`IndexFlatIP`: exact inner product, which is the cosine
  for normalised vectors), keyed by chunk id. The index is saved to a file next to the database and reloaded; it is rebuilt
  when the chunks or the embedding model change. The text and the metadata stay in SQLite.
- **Why hybrid:** university questions mix exact terms ("MPA1010", "OMA", "MFA") with meaning ("I can't concentrate"). Keyword search finds the first, vector search the second. Reciprocal rank fusion merges the two lists by rank, because a BM25 score and a cosine similarity are not on the same scale.
- **Grounded answers:** each passage gets an id (S1, S2, …). The model cites ids, never URLs; the code keeps only ids it really gave and makes the links from the stored metadata. Text inside a page is treated as data, not as instructions.
- **Not found is an answer:** with no strong match (no good vector match and the keywords cover too little of the question) the answer says it could not verify it. These are signals, not calibrated probabilities.
- **Without the model:** the search still runs keyword-only and the answer quotes the best passages with their sources ("Rules").
- **Question expansion (HyDE):** the model imagines a short guide passage for the question; it is searched by meaning as a
  third vote in the fusion, only to search (never shown or cited). It bridges a student's words and the guide's. It was
  measured during development on about 260 real Metropolia pages (Recall@3 25 → 26 of 28, MRR 0.79 → 0.87). A reranker was
  measured too and left off (no clear gain with this model).
- **Evaluation:** `metro/rag/eval_set.json` holds 28 labelled questions. `flask --app demo kb eval` (or Run on the Metro Helpdesk page) reports Recall@3 and MRR for keyword-only, vector-only, hybrid, + rerank and + HyDE. On the 22 demo pages: keyword 27, semantic 28, hybrid 28, + HyDE 28 of 28 (MRR 0.96–1.0). A small, clean set is easy; the real pages were harder (hybrid 25 of 28).

### The code checks what the model gives

A small model makes mistakes, so the code checks everything it returns before saving it:
- No step is placed before today or after the deadline.
- Minutes are clamped, and duplicate topics are removed.
- Dates like "Friday" are worked out by the code, not the model.
- A question about deadlines or classes always runs its tool first, so the answer comes from real data.

When Ollama is not running, the same features run on plain rules, and the page says so ("rules" instead of "AI").

### Measured: the assistant's test set

35 fixed questions (`metro/ai/eval_assistant.json`) go through the whole assistant on the demo data: the local model, the
tools and the code's checks. A question passes only if the assistant used the right tool **and** its answer has the right
facts (and cites a source, for school services). A question the sources do not cover passes only if it says so plainly.

| Kind of question | Examples | Passed | Median time |
| --- | --- | --- | --- |
| Your data | next exam, credits still needed, week 3 of a course, what an assignment asks | 9 / 9 | 1.5 s |
| Actions | a reminder at a time, a note, an assignment handed in | 2 / 3 * | 1.3 s |
| Every page | this week's classes, how busy the weeks are, credits per group, notes, roadmaps, connections, the OMA mock | 8 / 8 | 2.1 s |
| Registration advisor | what to sign up for next semester, which courses are not possible and why, on track for 55 credits | 3 / 3 | 3.0 s |
| School services | enrolment, an extension, the Erasmus grant, passwords, the thesis and AI tools | 8 / 8 | 4.2 s |
| Not in the sources | resits, parking, the rector, the wifi password | 4 / 4 | 3.5 s |
| **All** | | **34 / 35** | **2.4 s** |

\* The miss was the test, not the answer: it wanted the word "Reminder", the answer said "Reminded you … at 15:00" and the
reminder was made. The check now accepts both.

qwen3:4b-instruct through Ollama on a regular desktop PC, no GPU server. A small model is not deterministic, so run it
yourself: `flask --app demo ai-eval` (it works on a copy of the demo, so the actions change nothing).

<details>
<summary><b>What the test runs found, and how each was fixed in code (not in the prompt): 17 faults</b></summary>

| Found | Fixed |
| --- | --- |
| "When is my next exam?" searched the guide pages instead of the timetable | Clear data questions go to their own tool first, chosen by the code |
| "How many credits do I still need?" got the sum wrong | The numbers in the answer are written by the code |
| "What does the ER diagram assignment ask?" guessed a course name and found nothing | Courses and assignments are matched by their words |
| "Week 3 of Databases" was missed (the weeks were one search passage) | A tool reads the course's weeks directly |
| "Mark … as handed in" sometimes only talked, without doing it | A clear hand-in is done by the code |
| Parking and the wifi password got unrelated passages after "no information" | An answer that says it does not know stays one sentence, with no sources |
| "How do I apply for a resit?" matched pages about *applying* | A keyword match is not enough when most of the question's words are in no source |
| "Summarise my week" used no tool and made up rooms | Several tools run for one question; the first lines are written by the code |
| "What should I learn next in my roadmap?" started building a new roadmap | A question never changes anything: an action runs only when it was asked for |
| "Is the AI working?" searched the guide pages and invented an answer | Questions about the app itself go to a tool that reads its state |
| "My Databases class on Monday" was looked up on the wrong day | A day named in the question is worked out by the code |
| The advisor left credit room unused, and called a course still running "completed" | The check fills the room (marked "added by the check"); reasons name courses, and a running course is said to be finishing |
| "Remind me on Friday … study room" was answered as a question about Friday's classes | A request to do something is never taken over by a read; the test set now also checks the first line |
| A follow-up ("and next week?") was answered from memory with an invented exam, and a reminder was then set for it | Follow-ups are completed from the earlier question (a chain unwinds to the first); an answer with dates but no tool behind it is replaced |
| A plan named chapters the course never mentioned; a reminder said "On Tuesday, December 5" for a Saturday | Names the assignment does not give are taken out of the steps; dates and weekdays are taken out of reminders |
| The demo answered from Metropolia's own pages left in its store | The search never uses them without the owner's login |
| The advisor's picks left the year 2 credits short (a 3-credit course took room a 5-credit one could fill) | The check tries every set of possible courses and keeps the one that fills the room, with as many of the model's picks as fit |

</details>

## Features

Every kind of thing has one colour, used the same way on every page (its sidebar icon, its card's icon, its tags): classes teal, deadlines amber, exams violet, study and AI yellow, courses and degree green, Metro Helpdesk pink, late red. The busy pages read in an F: a summary across the top, then what to do down the left and when and where on the right.

The pages, as grouped in the sidebar:

- **Overview**
  - **Today:** one sentence and four numbers across the top (late, due in 7 days, classes today, the next exam), then what to study today. Below: deadlines and tasks on the left, the day's classes, exams and timetable changes on the right.
  - **Look ahead:** the next four weeks, how full each is (lesson hours plus the work due, against your waking hours).
- **Coursework**
  - **Assignments:** grouped as late, due in 2 days, this week, later. Each has its AI plan with steps to tick. Exams have their own cards. Assignments a sync found already handed in are noted once and kept under Handed in.
  - **Classes:** the week's grid, each course as a bar from its first to its last lesson, and your own exams and events (a retake, a group meeting), which a timetable sync never removes.
  - **Courses:** every course. Open one for **this week in the course** (its lessons, the homework due, the roadmap's next open topic), its quick notes, its Moodle sections by date, its assignments and lessons.
- **Learning**
  - **Roadmaps:** the model orders a course's topics into stages and says which earlier topics each one builds on. A topic stays **locked** until those are done, and a **tree** shows the path from the first topic to the course's final goal. Ask the assistant ("make me a roadmap for Mobile Application Development") or build one from the Roadmaps page.
  - **Degree:** import your degree programme (a JSON file of its groups and courses) to see the credits still missing in each group; credits passed and running; courses by group (edit them in place); a transcript paste that marks courses passed.
    Its second tab, **From OMA (a mock)**, shows the same study record the way OMA would give it, once Metropolia allows it, with a made-up student: now, next (signups that need you), passed by semester with the grade on the right, teachers and parts, and what is left by module. On the same tab, the **registration advisor**: which courses to sign up for next semester, each with its reason, its checks and its signup deadline, and why the others are not possible.
- **Metropolia**
  - **Metro Helpdesk:** ask the sources (hybrid, keyword-only or semantic-only), see how each answer was found (each passage's keyword rank, semantic rank and fused score), what is indexed, the evaluation, and a diagram of the hybrid system.
- **Ask AI:** the assistant, in the bottom-right corner of every page. Its answers come as organised cards built from the real data, and about Metropolia with links to their sources. It can also act: add, tick off, move and delete reminders, mark an assignment handed in, build a roadmap, save a quick note and find your latest note on a course or chapter. It never says it did something it did not.
- **Quick notes:** a line or three on a course (and a chapter), from the course page, Today or the assistant.
- **Notifications** (off by default): a morning summary, a deadline-day alert, and a reminder at its time (reminders can have a time),
  in the browser while the app is open.
- **Metropolia's pages kept fresh, cheaply:** the crawler asks each site's sitemap which pages changed and reads only those (about a second when nothing changed), daily on its own.
- **Demo data and your data:** the demo is the open view; **Log in** (top right) turns it off and shows your own data; **Log out** brings the demo back.
- **Settings:** connect the timetable and Moodle, the local AI, and preferences.
- **Themes:** a mild light theme by default, and a dark one or the system's when you pick it.

## Screenshots

The screenshots and the tour use the demo data: the open view, with its own database (logging in, top right, shows your own data). Two
different reasons are behind the made-up data:

| What you see | The real version reads | Why the screenshots show made-up data |
| --- | --- | --- |
| Timetable, classes, exams | Lukkarikone (its iCal export) | **Privacy.** It works with real data today; my own timetable does not belong in a public repo. |
| Deadlines, assignments | Moodle (its calendar export) | **Privacy,** as above. |
| Metro Helpdesk answers | Metropolia's public pages | **Permission granted for a password-protected demo only**, so the public screenshots use 22 sample pages written for the app. |
| Degree · From OMA | OMA (credits, the study plan, enrolments) | **Permission pending.** A mock with a made-up student. |
| Handed-in status, a course's weeks | the Moodle token | **Permission pending.** The demo shows what it would add. |

The plans, reminders, the roadmap and the assistant's answers in the demo were really produced by the local model.

**Today**, in the light theme (the default) and the dark one:

| Light | Dark |
| --- | --- |
| ![Today, light](screenshots/01-today-light.png) | ![Today, dark](screenshots/01-today-dark.png) |

**Every other page, in the dark theme:**

| | |
| --- | --- |
| ![Assignments](screenshots/02-assignments-dark.png) | ![Classes](screenshots/03-classes-dark.png) |
| ![Courses](screenshots/04-courses-dark.png) | ![A course: this week, notes, Moodle](screenshots/05-course-dark.png) |
| ![Look ahead](screenshots/06-look-ahead-dark.png) | ![Roadmaps](screenshots/08-roadmaps-dark.png) |
| ![A roadmap: the tree](screenshots/07-roadmap-tree-dark.png) | ![A roadmap: the list](screenshots/07-roadmap-list-dark.png) |
| ![Degree](screenshots/09-degree-dark.png) | ![Settings](screenshots/10-settings-dark.png) |
| ![Degree, the From OMA tab: a mock until Metropolia allows reading OMA](screenshots/18-oma-record-dark.png) | |
| ![Metro Helpdesk](screenshots/13-helpdesk-dark.png) | ![The assistant: a school-service answer with its source (a demo page)](screenshots/11-assistant-dark.png) |
| ![The assistant: suggested questions](screenshots/14-chat-start-dark.png) | ![The assistant: deadlines and classes as cards](screenshots/15-chat-due-dark.png) |
| ![The assistant: what to study](screenshots/16-chat-study-dark.png) | ![The assistant acts: a reminder at a time, a note](screenshots/17-chat-actions-dark.png) |

The app is a desktop web app (there is no phone version).

## Quick start: the demo

Needs Python 3.11 or newer and, for the AI, [Ollama](https://ollama.com).

```bash
git clone https://github.com/Aakash-Basnet/metro-student-desk.git
cd metro-student-desk
python -m venv .venv
.venv\Scripts\activate              # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

ollama pull qwen3:4b-instruct       # the local model
ollama pull bge-m3                  # the embedding model for Metro Helpdesk

flask --app demo seed --reset       # a made-up semester; the local AI plans it (a few minutes)
flask --app demo run                # then open http://127.0.0.1:5000 (port taken? add --port 5001)
```

Without Ollama the app still runs: the same features work on plain rules, and the pages say "rules" instead of "AI".

## Use your own data

```bash
flask --app app set-password      # once: your password (only its hash is kept, in instance/, never in git)
flask --app app run               # http://127.0.0.1:5000: the demo until you press Log in
```

Log in (top right): the demo is off and your own data is shown. Open **Settings** and add:
- **Timetable:** Lukkarikone, your timetable, Export (iCal). One link per timetable (your group, an elective…).
- **Moodle deadlines:** Moodle, Calendar, Export calendar, All events, Get calendar URL. Several links are fine.
- **Moodle token: off until Metropolia allows it.** It would give handed-in status, grades and course pages; the demo shows
  what it adds (`METRO_MOODLE_TOKEN=1` turns it on).

The links are encrypted with a key in `instance/`; the page shows only their site and last characters, and an error never
repeats a link. Log out, and the demo is shown again; the two never mix.

**Metropolia's public pages:** in Settings, logged in, give
the crawler your contact address and switch them on (or `flask --app app metropolia-pages on --contact you@metropolia.fi`), then
press **Read everything** on Metro Helpdesk. They are used only while you are logged in.
If demo rows ever got into your own data: `flask --app app clean-demo` (a backup is made first).

## Tests and evaluations

```bash
python -m pytest                    # 114 tests; no model needed
flask --app demo kb eval            # Helpdesk search: Recall@3 and MRR, keyword vs semantic vs hybrid (+ rerank, + HyDE)
flask --app demo ai-eval            # the assistant's 35 questions (needs Ollama; runs on a copy of the demo)
```

The tests also run on Ubuntu after every push ([GitHub Actions](.github/workflows/tests.yml)); developed on Windows 11.

## How it is built

- **Flask:** an application factory (`create_app`) and one blueprint; pages rendered on the server with Jinja, forms in the
  post/redirect/get pattern, a few JSON endpoints for the assistant, the Helpdesk and background progress; Flask CLI commands
  for the demo, the Helpdesk, the evaluations and the password.
- **Data:** SQLite (with FTS5) in the instance folder, two databases: the demo and your own. The timetable and Moodle links are
  encrypted with Fernet (a key in the instance folder).
- **Background work:** the sync (timetable every 30 minutes, Moodle every 6 hours, then the AI tasks), the roadmap builder
  and the crawler run in threads, so the pages stay responsive.

```
app.py                 entry point (flask --app app run)
metro/
  __init__.py          create_app: config, SQLite, routes, the background sync
  db.py                the SQLite schema and small helpers
  timetable.py         Lukkarikone iCal: lessons, moved and cancelled lessons, course codes
  moodle.py            the Moodle calendar link; the Moodle web service (token) is switched off until allowed
  planner.py           assignments by date, exams, class bars, the four-week look ahead, the degree
  transcript.py        transcript lines -> passed courses
  oma_demo.py          the Degree page's From OMA tab: a mock with made-up data until Metropolia allows reading OMA
  owner.py             the owner's login (a salted hash, a lock after wrong attempts): it turns the demo off
  sync.py              runs every source, then the AI tasks; the background loop
  ai/llm.py            the Ollama client (JSON answers and tool-calling chat)
  ai/tasks.py          AI tasks: assignment plans, reminders, what to study today
  ai/roadmap.py        the roadmap builder (outline, then stage by stage, in a background thread)
  ai/bot.py            the assistant and its tools (search_knowledge is the RAG search)
  ai/advisor.py        the registration advisor: the rules checked by code, the choice by the model, checked again
  ai/evaluate_bot.py   the assistant's test set (eval_assistant.json) and its scoring
  ai/blocks.py         the assistant's answers as organised cards, built from the tools' real results
  rag/sources.py       Metropolia's public sources, the crawl rules and the crawler's identity (used only behind the login)
  rag/demo_pages.py    the demo pages Metro Helpdesk uses meanwhile
  rag/ingest.py        the polite crawler (robots.txt, sitemap, ETag, content hash), in a background thread
  rag/clean.py         HTML to sections of text: page chrome dropped, headings kept
  rag/chunking.py      heading-aware chunks with overlap
  rag/embeddings.py    bge-m3 through Ollama; normalised float32 vectors
  rag/index.py         documents, chunks, the FTS5 index and the vectors in SQLite
  rag/search.py        keyword (BM25), vector (FAISS, saved and reloaded), reciprocal rank fusion, the evidence signals
  rag/answer.py        the grounded answer, checked citations, the not-found fallback
  rag/mydata.py        the student's own courses, assignments, roadmaps and degree as documents
  rag/evaluate.py      Recall@3 and MRR over eval_set.json
  templates/, static/  server-rendered pages; one stylesheet with a dark and a light theme; no framework
tests/                 114 pytest tests: parsing, sync, planning checks, the roadmap, the pages, the assistant's tools, the RAG pipeline, FAISS
```

## Use of Metropolia's content

Metropolia Communications allowed using Metropolia's public web content in this student project (3 December 2026), under the
conditions I described and two of theirs. How each one is met:

| Condition | How Metro meets it |
| --- | --- |
| Only public pages, nothing behind a login | The crawler reads only the Student's Guide, the library guides and the IT Services wiki, by an allow list |
| Follow robots.txt | Every URL is checked against robots.txt; its Crawl-delay is followed |
| Slowly, 1–2 seconds a request | 1.5 s between requests, longer where robots.txt asks |
| A clearly identified crawler with a contact address | The User-Agent names Metro Study Desk and carries the owner's contact address; it will not crawl without one |
| Credit Metropolia; link to the original page | Every answer links to its source page; the Helpdesk names Metropolia as the source |
| No staff names or contact details in bulk | Author lists and staff pages are skipped |
| Non-commercial, a demo, not a public service | It runs on the owner's computer; there is no hosted service |
| **Access-restricted, at least password-protected** (theirs) | Metropolia's pages are used only after the owner logs in. The password is set from a terminal and kept only as a salted hash; five wrong attempts lock the login; it cannot be opened without a password set. The public repository contains none of Metropolia's text, and its screenshots use the sample pages |
| **Refreshed frequently** (theirs) | Every source is checked for changes daily (the sitemap and HTTP caching headers), and this cannot be switched off while the pages are on. A page not refreshed for a week is left out of answers |

## Privacy

- Everything stays on the student's computer: the database, the model, and the encrypted token and links.
- Teachers' names from the timetable are not stored.
- Moodle files are not downloaded.
- OMA (Peppi) is not read and the Moodle token is off: both wait for Metropolia's answer. OMA has no export, so the transcript is pasted by the student; the From OMA tab is a mock with a made-up student.
- The student's own data and Metropolia's pages are shown only after the owner logs in; without a login, Metro shows the demo.
- The crawler reads only public pages and skips author lists and blog posts (no staff names in bulk). The student's own data is indexed and embedded on this computer only.

## Limitations

- A single-user app that runs on the student's computer; there is no hosted or phone version.
- A small local model is private and fast but less accurate than a large one: that is why the code checks what it gives,
  and why a single test run can still miss a question.
- Moodle's calendar export has the deadlines but not whether an assignment is handed in (the Moodle token would add it).
- The registration advisor and the From OMA tab run on a made-up student until Metropolia allows reading OMA.
- The Helpdesk knows only the pages it has read; a question worded very differently from the guide can still be missed.

## What is next

- **OMA (student services):** waiting for Metropolia's answer on whether reading one's own OMA pages is allowed. The Degree page's From OMA tab shows, with made-up data, what it would give: the courses running now, the signups that need the student, the grades by semester with their teachers and parts, and what is left by module.
- **More of Metropolia's pages for Metro Helpdesk:** the main website and Finnish pages, within the same permission. The curricula
  (opinto-opas) stay out: they answer every request with a browser check.
- **A Moodle token** (already in the code, switched off): it would add handed-in status, grades and every course's page, once
  Metropolia allows it. This setup uses the calendar export link, which every student can make.
- **A mobile app:** a phone companion (React Native with Expo, as I built for my own projects) for what a student needs on
  the move: today's classes and deadlines, the reminders as notifications, and a quick note or question to the assistant.
  The assistant and the Helpdesk already answer through a JSON API, so the phone would talk to the same Metro.
- **Lunch on campus:** Sodexo's open weekly menu feed for the Myllypuro and Myyrmäki restaurants (checked: it gives the week's
  dishes in English, their diet codes and student prices). A "Lunch today" card for the campus of the next class, and the
  assistant answering "anything vegan today?".
- **Where is the next class:** a room code already says where it is: MPC5022 is Myllypuro, building C, floor 5, room 022
  (the pattern checked against Metropolia's own room pages; K marks the basement level). A "Next class" card with the room
  spelled out and the teacher.
- **An indoor map:** Metropolia publishes no digital floor plans (they are on the signs on each campus), so a MazeMap-style
  map would need Metropolia's own data.

## License

[MIT](LICENSE), for the code. The repository holds none of Metropolia's content; the demo pages are made up.
