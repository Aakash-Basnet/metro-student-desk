# Metro Study Desk

[![tests](https://github.com/Aakash-Basnet/metro-student-desk/actions/workflows/tests.yml/badge.svg)](https://github.com/Aakash-Basnet/metro-student-desk/actions/workflows/tests.yml)

**A local AI that helps Metropolia students graduate on time.** It advises which courses to sign up for before the signup
closes, so the year stays on pace for 55 credits; it plans each deadline into daily work; and it answers school questions
with sources. **The code checks every answer.**

Built with Flask, it puts the timetable, the deadlines, the study record and the school's services in one place.

![A tour of Metro Study Desk](screenshots/tour.gif)

*Recorded from the real app with the real local AI, on demo data ([why](#screenshots)).*

## At a glance

| | |
| --- | --- |
| **The problem** | Students graduate late, and the decisions behind it are left to them: which courses to take, when to do the work, where a rule is written. The information for each is spread over separate systems. |
| **What the AI does** | Advises next semester's courses and checks the year against 55 credits; plans every deadline into steps and says what to study today; answers school questions from the school's pages, with sources; an assistant that answers and acts across all of it. |
| **Why it can be trusted** | The code checks everything the model returns: the rules, the dates, the course picks, the citations. A wrong answer falls back to plain rules. |
| **Measured** | Helpdesk: on about 260 real Metropolia pages, the right page in the top 3 for 27 of 28 questions, 30 of 30 more, and 21 of 24 kept untouched for the final check. Assistant: 34 of 35 test questions, median 2.4 s. 129 automated tests, run on Ubuntu after every push. |
| **Permission** | Metropolia's public pages are used with Metropolia's permission, behind a login ([details](#use-of-metropolias-content)). |
| **Built with** | Python, Flask, SQLite, FAISS, Jinja, JavaScript; a local model through Ollama (qwen3:4b-instruct, bge-m3). Nothing leaves the computer. |
| **Try it** | [Quick start](#quick-start): about five minutes. |

## The problem

**Students graduate late, and the decisions that cause it are left to them.** Before building anything I went through what a
Metropolia student uses, logged in as one: OMA (Peppi), Moodle, Lukkarikone, Tuudo, the Student's Guide, the library guides and
the IT wiki. Each shows its own part, and none helps with the decisions. Three stood out:

1. **Choosing courses.** The study plan lists courses, but not all of them are offered each semester. One semester had about
   125 implementations, and the spring signup is open for two weeks (1–15 December). A missed signup or a poor choice costs a
   semester, and nothing says the year is heading for 35 of 55 credits until it is over.
   → **The registration advisor and the 55-credit check.**
2. **Planning the work.** Deadlines sit on a separate Moodle page per course, and turning them into a plan is left to the
   student, so a heavy week is seen too late.
   → **A plan for every deadline, a four-week look ahead and what to study today.**
3. **Finding the rules.** The answers are spread over the guide, the library and the IT pages, and staff answer the same
   questions again and again.
   → **Metro Helpdesk: answers from the school's own pages, with the source, or "I could not find it".**

Under all three, the information is in many places. Metro brings the timetable, the deadlines, the courses, the study record
and the school's pages into one place, and the AI works on that.

<details>
<summary><b>All 14 problems it solves, as a student meets them</b></summary>

Eight have the AI doing the work (✔); the other six are the one place it works on. 9, 10 and 12 run on a made-up OMA student
until Metropolia allows reading OMA.

| # | The student's problem | What Metro does | AI |
| --- | --- | --- | --- |
| 1 | My timetable and my deadlines are in different systems | One place: the Lukkarikone and Moodle calendar links, synced | |
| 2 | Lessons move or are cancelled and I do not notice | Every sync marks a moved or cancelled lesson | |
| 3 | Deadlines are spread over a Moodle page per course | One list of every deadline, by urgency | |
| 4 | Planning the work is left to me | Each deadline split into 2–5 dated steps around my lessons, and the reminders | ✔ |
| 5 | "What should I do now?" | What to study today, within the time the day leaves | ✔ |
| 6 | I see a heavy week too late | The next four weeks and how full each one is, from the AI plans' time estimates | ✔ |
| 7 | The rules and services are hard to find | Metro Helpdesk answers with its sources, and says when it cannot verify | ✔ |
| 8 | A course is hard to turn into a study path | A study roadmap: stages, outcomes, what builds on what | ✔ |
| 9 | I might miss a signup or choose the wrong courses | The registration advisor: every course checked, picks with a reason and a signup deadline | ✔ |
| 10 | I do not know my year is falling behind until it is over | The year against 55 credits, in December while the signup is still open | ✔ |
| 11 | My degree progress is unclear | The credits still missing per module | |
| 12 | My OMA record sits in its own place | The From OMA view: now, next, grades, what is left | |
| 13 | I forget small things from class | Quick notes on a course or a chapter (the assistant and the Helpdesk can read them) | |
| 14 | Switching between tools takes time | One assistant that answers and acts across all of it | ✔ |

</details>

## What the AI does

A local model (Qwen 3 4B through [Ollama](https://ollama.com)) works on the student's own data: the Lukkarikone and Moodle
calendar links. **The code decides what must be exact** (rules, dates, picks, sources); **the model chooses, plans and
writes**; then the code checks the result.

| Feature | What it does |
| --- | --- |
| **Registration advisor** | Which courses to sign up for next semester. The code checks every course offered against the rules OMA checks (signup window, prerequisites, seats, clashes, language, study plan, credit room). The model picks among the possible ones and gives a reason for each. The code checks the picks again and fills the credit room, so the year reaches 55 credits where it can. Above the picks: the year against 55 ("20 cr short", then "On track"). It only advises; the student registers in OMA. |
| **Plans every deadline** | After each sync, every new deadline gets 2–5 concrete steps on the days before it, around the lessons and the work already planned. Two reminders per deadline. |
| **What to study today** | The code picks the two closest deadlines and one open roadmap topic; the model words each as an action that fits the free time. |
| **Study roadmaps** | A course's topics in stages, from its Moodle page, a PDF or a few words, with what each topic builds on. |
| **Metro Helpdesk** | Answers about student services and the student's own courses from the sources only, with links. When the sources do not say, it says so. Hybrid search: keyword (FTS5), vectors (bge-m3, FAISS) and page cards, merged page by page by reciprocal rank fusion, plus HyDE. |
| **Assistant** (Ask AI) | Answers from the app's data through tools, and acts: reminders, notes, a hand-in, a roadmap. Its numbers and dates are written by the code, and it never says it did something it did not. |

Without Ollama the same features run on plain rules, and the page says "rules" instead of "AI".

## Measured

**The assistant:** 35 fixed questions run through the whole assistant on the demo data. A question passes only if the right
tool was used **and** the answer has the right facts.

| Kind of question | Examples | Passed | Median |
| --- | --- | --- | --- |
| Your data | next exam, credits still needed, week 3 of a course | 9 / 9 | 1.5 s |
| Actions | a reminder at a time, a note, a hand-in | 2 / 3 * | 1.3 s |
| Every page | this week's classes, busy weeks, notes, roadmaps, the OMA mock | 8 / 8 | 2.1 s |
| Registration advisor | what to sign up for, what is not possible, on track for 55 | 3 / 3 | 3.0 s |
| School services | enrolment, an extension, the Erasmus grant, the thesis | 8 / 8 | 4.2 s |
| Not in the sources | resits, parking, the wifi password | 4 / 4 | 3.5 s |
| **All** | | **34 / 35** | **2.4 s** |

\* The test's wording check missed a correct answer ("Reminded you" instead of "Reminder"); the reminder was made.

**Metro Helpdesk:** Recall@3 (the right page in the top 3) and MRR on about 260 real Metropolia pages, for the search
the answers use (hybrid + HyDE). Three labelled sets: 28 questions, 30 more, and 24 kept untouched until the search
settings were chosen.

| Question set | Before | After |
| --- | --- | --- |
| 28 questions | 24 (MRR 0.83) | **27** (MRR 0.89) |
| 30 more | 29 (MRR 0.85) | **30** (MRR 0.89) |
| 24 untouched | 21 (MRR 0.75) | 21 (MRR **0.82**) |

The gain came from fusing the searches by page, not by passage, and from a page card (its title and headings) for each
page. Every miss left is traced: overview pages (one mostly phone numbers, one a list of links to wiki pages not read) and
one question the small embedding model does not link to its page. On the 22 demo pages: 27–28 of 28. A reranker was
measured too and left off.

**What testing caught.** Testing and using the app found 25 faults. Six of them:

| Found | Now |
| --- | --- |
| "When is my next exam?" searched the guide pages instead of the timetable | Clear data questions go to their own tool first |
| "How many credits do I still need?" got the sum wrong | The numbers in an answer are written by the code |
| The assistant said it had moved a reminder when it had not | A claimed action without a successful tool call is replaced |
| A follow-up ("and next week?") invented an exam, and a reminder was set for it | Follow-ups are completed from the earlier question; dates with no tool behind them are replaced |
| "What should I learn next?" started building a new roadmap | A question never changes anything; actions run only when asked for |
| The advisor's picks left the year 2 credits short | The check tries every set of courses that fits and fills the room |

All of them, and the decisions behind the build: [DEVELOPMENT.md](DEVELOPMENT.md).

## Screenshots

The screenshots use the demo data, for two reasons: **privacy** (my own timetable and deadlines do not belong in a public
repository) and **permission** (Metropolia's pages are allowed only behind a login, so the public views use 22 sample pages,
and OMA is a mock until Metropolia allows reading it). The plans, reminders, roadmap and answers were made by the local model.

**Today**, light and dark:

| Light | Dark |
| --- | --- |
| ![Today, light](screenshots/01-today-light.png) | ![Today, dark](screenshots/01-today-dark.png) |

**The other pages:**

| | |
| --- | --- |
| ![Assignments](screenshots/02-assignments-dark.png) | ![Classes](screenshots/03-classes-dark.png) |
| ![Courses](screenshots/04-courses-dark.png) | ![A course: this week, notes, Moodle](screenshots/05-course-dark.png) |
| ![Look ahead](screenshots/06-look-ahead-dark.png) | ![Roadmaps](screenshots/08-roadmaps-dark.png) |
| ![A roadmap: the tree](screenshots/07-roadmap-tree-dark.png) | ![A roadmap: the list](screenshots/07-roadmap-list-dark.png) |
| ![Degree](screenshots/09-degree-dark.png) | ![Degree, From OMA: the registration advisor (a mock)](screenshots/18-oma-record-dark.png) |
| ![Metro Helpdesk](screenshots/13-helpdesk-dark.png) | ![The assistant: a school answer with its source](screenshots/11-assistant-dark.png) |
| ![The assistant: suggested questions](screenshots/14-chat-start-dark.png) | ![The assistant: deadlines and classes as cards](screenshots/15-chat-due-dark.png) |
| ![The assistant: what to study](screenshots/16-chat-study-dark.png) | ![The assistant acts: a reminder, a note](screenshots/17-chat-actions-dark.png) |
| ![Settings](screenshots/10-settings-dark.png) | |

## Quick start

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
flask --app demo run                # then open http://127.0.0.1:5000
```

The app starts Ollama by itself when it is installed but not running, and closes it again when the app stops.

<details>
<summary><b>Use your own data</b></summary>

```bash
flask --app app run               # the demo until you log in
```

Open **Settings**: set a password (only its hash is kept, outside git), and you are logged in. Paste your two links once:
the Lukkarikone timetable (Export iCal) and the Moodle calendar (Calendar, Export calendar, Get calendar URL), and give a
contact address to switch Metropolia's pages on. The links are stored encrypted and never shown again. From then on,
logging in is all it takes: the demo goes off and your own data is shown. Log out, and the demo is back; the two never mix.

If Metropolia offered a sign-in for apps like this (OMA, Moodle, the timetable), the links would not be needed at all.

</details>

## Tests

```bash
python -m pytest                    # 129 tests; no model needed
flask --app demo kb eval            # Helpdesk search on the demo pages: Recall@3 and MRR per method
flask --app app kb eval --set test  # on Metropolia's pages once read (--set main | more | test: the three question sets)
flask --app demo ai-eval            # the assistant's 35 questions (needs Ollama; runs on a copy of the demo)
```

The tests run on Ubuntu after every push ([GitHub Actions](.github/workflows/tests.yml)); developed on Windows 11.

## How it is built

- **Flask:** an application factory (`create_app`) and one blueprint; server-rendered Jinja pages (post/redirect/get), JSON
  endpoints for the assistant and the Helpdesk, and CLI commands for the demo, the evaluations and the password.
- **Data:** SQLite (with FTS5), two databases: the demo and your own. The calendar links are encrypted with Fernet.
- **Background work:** the sync (timetable every 30 minutes, Moodle every 6 hours, then the AI tasks), the roadmap builder and
  the crawler run in threads, so the pages stay responsive.

<details>
<summary><b>The files</b></summary>

```
app.py, demo.py        entry points: your data, or the demo only
metro/
  __init__.py          create_app: config, the databases, routes, the background sync
  views.py             every page and the JSON endpoints
  db.py                SQLite, and the demo-or-real switch
  owner.py             the owner's login (a salted hash, a lock after wrong attempts)
  sync.py              runs every source, then the AI tasks
  timetable.py, ical.py   Lukkarikone: lessons, moved and cancelled lessons
  moodle.py            the Moodle calendar link (the token is off until allowed)
  oma_demo.py          the From OMA mock and the 55-credit pace
  ai/llm.py            the Ollama client
  ai/tasks.py          deadline plans, reminders, what to study today
  ai/advisor.py        the registration advisor: rules in code, choice by the model, checked again
  ai/bot.py            the assistant and its tools
  ai/blocks.py         the assistant's answer cards, built from the tools' real results
  ai/roadmap.py        the roadmap builder
  rag/                 Metro Helpdesk: ingest, clean, chunk, embed, index, search, answer, evaluate
  templates/, static/  the pages and one stylesheet (light and dark)
tests/                 129 pytest tests
```

</details>

<details>
<summary><b>Metro Helpdesk in detail</b></summary>

```
question ─┬─ keyword search (SQLite FTS5, BM25) ──┐
          ├─ vector search (bge-m3, FAISS) ───────┤
          ├─ page cards (title + headings) ───────┼─ rank fusion, page by page ─ top 5 passages ─ grounded answer ─ checked citations
          └─ HyDE (an imagined passage) ──────────┘
```

- **Sources:** 22 demo pages written for the app, plus the student's own data; Metropolia's public pages only behind the
  owner's login. The crawler follows robots.txt and its Crawl-delay, waits 1.5 s between pages, reads the sitemap first and
  re-reads only changed pages (ETag, Last-Modified, a hash of the cleaned text).
- **Chunks:** menus, footers and author lists dropped; about 300 words following the headings, with 50 words of overlap.
- **Why hybrid:** questions mix exact terms ("MPA1010", "OMA") with meaning ("I can't concentrate"). Keyword search finds the
  first, vectors the second; reciprocal rank fusion merges them by rank, since their scores are not on the same scale.
- **Page by page:** each search's list counts a page once, at its best passage; otherwise one long page fills the top
  places. A page card (the title and headings in one vector) finds overview pages whose passages are lists.
- **HyDE:** the model writes a short imagined guide passage for the question, searched by meaning as one more vote.
- **Grounded answers:** each passage gets an id (S1, S2…); the model cites ids, the code keeps only real ones and makes the
  links. With no strong match, the answer says it could not verify it.

</details>

## Use of Metropolia's content

I asked Metropolia Communications for permission on 30 November 2026, describing how the pages would be read: public pages
only, robots.txt followed, slowly, by an identified crawler, with credit and a link to each source, for a non-commercial demo.
Permission was granted on 3 December 2026 on two conditions: the demo must be password-protected, and the content refreshed
frequently. Both are met: Metropolia's pages are used only behind the owner's login, every source is checked for changes
daily, and a page not refreshed for a week is left out of answers. This repository contains none of Metropolia's content.

So there are two views. **Behind my login**, Metro reads Metropolia's pages and my own timetable and deadlines, for my
personal use. **The open view is the demo**, for showing the app: made-up data and sample pages.

Reading OMA and the Moodle token are still waiting for an answer, so both are mocked and switched off.

## Privacy

Everything stays on the student's computer: the data, the model and the encrypted links. Teachers' names from the timetable are not stored, and
Moodle files are not downloaded. Without a login, Metro shows only the demo.

## Limitations

- A single-user app on the student's computer; no hosted or phone version.
- A small local model is private and fast but less accurate than a large one: that is why the code checks it, and why a
  single test run can still miss a question.
- The calendar export has the deadlines but not whether an assignment is handed in (the Moodle token would add it).
- The advisor and the From OMA tab run on a made-up student until Metropolia allows reading OMA.

## What is next

- **OMA:** with Metropolia's permission, the advisor and the study record would run on the student's real study plan and
  offering.
- **More of Metropolia's pages** for the Helpdesk: the rest of the IT wiki, the main website and the Finnish pages.
- **A mobile app:** a phone companion (React Native with Expo, as I built for my own projects): today's classes and deadlines,
  reminders as notifications, a quick note or question. The assistant already answers through a JSON API.
- **On campus:** lunch at the campus of the next class (Sodexo's open menu feed), and the room code spelled out (MPC5022 is
  Myllypuro, building C, floor 5).

## License

[MIT](LICENSE), for the code. The repository holds none of Metropolia's content; the demo pages are made up.
