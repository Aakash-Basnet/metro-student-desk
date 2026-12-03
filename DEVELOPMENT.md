# Development log

How Metro Study Desk was built, what was decided, and what testing found. It was developed locally as a prototype from
29 November 2026; the repository starts at the first complete version.

## The idea

I was already building a larger personal project with a study-planning part. For this assignment I rebuilt only the
university part as a new, standalone app for any Metropolia student. I plan to propose a thesis based on the larger project.

The starting point was the student's side: the information exists but is scattered, and the decisions (which courses, when
to work, where a rule is written) are left to the student. The AI went where those decisions are.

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
8. **The registration advisor and the 55-credit check:** after going through Metropolia's pages and my own OMA, the clearest
   place for AI to do the core work.

## Decisions

- **A local model, not a cloud API.** The data is personal, so nothing goes to an outside service. The cost is a smaller,
  less accurate model, which led to the next decision.
- **The code decides, the model words.** Dates, rules, picks and citable sources are code; the model plans, chooses among
  what is possible and writes. Every AI output is checked before it is saved, and each feature has a plain-rules fallback.
- **Hybrid search.** Student questions mix exact terms ("MFA", "OMA") with meaning ("I can't concentrate"): keyword search
  for the first, vectors for the second, merged by reciprocal rank fusion.
- **Measure on questions the tuning never saw.** The search settings were chosen on 58 labelled questions and then checked
  on 24 more, written afterwards and kept untouched until then. Tuning until the first 28 all pass would only fit the test.
- **Only official exports and public pages.** Personal data comes from the calendar links. The curricula site answers
  automated readers with a browser check, so it is left out rather than worked around.
- **Permission first.** I asked Metropolia Communications on 30 November 2026 about using its public pages; it allowed them on
  3 December for a password-protected demo, refreshed frequently. So the demo became the open view and the real data moved
  behind a login, the daily change check cannot be switched off, and a page not refreshed for a week is left out of answers.
  Reading OMA and the Moodle token are still waiting for an answer, so they are mocked and off.
- **Calendar links rather than the Moodle token:** every student can make a calendar link. The token code stays, switched off.
- **Set up once, then just log in.** The password is set in Settings, and each link is pasted once (then only its state is
  shown). After that, logging in shows everything. With a Metropolia sign-in for apps, the links would not be needed at all.
- **Ollama starts with the app and closes with it.** The app starts Ollama when it is installed but not running, and closes
  it on exit together with its model runners (on Windows through a job object, so even a closed window leaves nothing
  running). Found the hard way: runners left behind by earlier runs once held about 30 GB of memory.
- **Encrypted links:** they work like passwords, so they are encrypted at rest and never shown or logged in full.
- **The advisor advises; the code decides what is possible.** The rules are code because they must be exact; the model chooses
  and explains; a wrong answer falls back to plain rules. The student registers in OMA.

## What testing found

Each was found by testing or by using the app, and fixed.

**The app**
- No lessons were found: one SQL query had its parameters in the wrong order.
- The AI overloaded one day (about 11 hours on a Monday): plans now see each day's lessons and the other plans.
- "Friday" became a past date: weekdays and relative dates are worked out by the code.
- A calendar link leaked into an error message: errors are reduced to the reason.
- An early demo filled the real database: the demo got its own database, and a cleanup command removes strays.
- The vector store had fallen back to a plain scan: FAISS is now always used, and a test checks it against plain cosine.
- Using it with my own data: old plan steps stayed on Today long after their deadline (the calendar export cannot say an
  assignment was handed in): late steps now show only while the assignment is still due.
- A lesson the timetable renumbered showed as cancelled while it was still on the week: the same course at the same time
  is now the same lesson, and two links carrying it show it once.
- A first read of Metropolia's pages cut off by a restart showed "5 of 23" forever and never went on: the page now says
  it was interrupted, and the background check reads the rest by itself.
- Behind the login the Helpdesk evaluation still used the demo's answer key, so it scored real pages against demo pages
  (7 of 28): each data set now has its own key.
- The demo's own database still held Metropolia's pages and chat answers quoting them, from an early version: they were never
  searched, but the open view listed them. The demo now removes them by itself.
- Searching passage by passage, one long page could fill seven of the top ten places, and the page that answered was
  pushed out ("I feel overwhelmed, who can I talk to?"). The searches now count each page once, at its best passage, and a
  page card (title and headings) finds overview pages whose passages are lists of services or links.
- The evaluation ran inside the page request: with the local AI, minutes of a waiting browser. It now runs in the background
  with its progress, and a question whose page is not read yet is listed apart instead of counted as a miss.

**The assistant** (the 35-question test set and questions in a student's own words)
- "When is my next exam?" searched the guide pages: clear data questions go to their own tool first.
- "How many credits do I still need?" got the sum wrong: numbers in answers are written by the code.
- It said it had moved a reminder when it had not: a claimed action without a successful tool call is replaced.
- "Summarise my week" made up rooms: several tools can run for one question, and the first lines come from the data.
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

**The demo**
- It answered from Metropolia's pages left in its store: the search never uses them without the owner's login.
- The other way round: behind the login, demo pages left in my own database were still searched, so the evaluation
  scored them (27 of 28 for every method). Behind the login only Metropolia's real pages and my own data are used.

## What was measured

**Metro Helpdesk**, about 260 real Metropolia pages, Recall@3 (the right page in the top 3) and MRR. The first 28 questions:

| Method | Before | After |
| --- | --- | --- |
| Keyword only | 24 / 28 (0.735) | 24 / 28 (0.735) |
| Semantic only | 24 / 28 (0.864) | 24 / 28 (0.864) |
| Hybrid | 25 / 28 (0.836) | 26 / 28 (0.858) |
| Hybrid + HyDE (used) | 24 / 28 (0.829) | **27 / 28 (0.888)** |

Hybrid + HyDE on the other two sets: 30 more questions 29 → 30 (MRR 0.85 → 0.89); 24 untouched questions 21 → 21 (MRR 0.75
→ 0.82). Before and after were measured on the same copy of the pages (read on 3 December). "After" is pages fused once
each, a page card per page, a larger pool (60 passages a search), keyword search at half a vote and k = 10 in the fusion.
Every miss left is traced: an overview page that is mostly phone numbers, a page of links to wiki pages not read (the
crawler stops at 40 wiki pages), OMA's page of ten services, and "who can I talk to" for a page that says "someone to
listen" (the small embedding model does not link them).

On the 22 demo pages all methods reach 27–28 of 28: a small, clean set shows the pipeline works, not that it is better.

**The assistant:** the test set grew with the app, from 24 questions to 35; the latest run passed 34 of 35 (the miss was the
test's own wording check), median 2.4 s. A small model does not answer the same way every time, so a single run can miss one.

**Change checks:** about a second when nothing changed (the sitemap says which pages did), against about ten minutes for a full read.

## Tried and dropped

- **A reranker:** one more right page in the top 3, but many first answers pushed down (MRR 0.79 → 0.74). Off.
- **Fusion settings alone** (pool, k, the keyword's vote): ±1 question on each set, not the cause. Fusing by page and the
  page card were.
- **A roadmap tree that only repeated the topic order:** a separate pass now asks which earlier topics each one builds on.

## Testing

129 pytest tests, run on Ubuntu by GitHub Actions after every push: the calendars and the sync, the date checks on AI plans
(with a fake model), the roadmap, the Helpdesk pipeline, the advisor, the assistant's tools, the login and the pages. Every
page was also checked by hand in both themes, with and without the model.

## Still open

- OMA and the Moodle token, depending on Metropolia's answer.
- More of Metropolia's pages for the Helpdesk: the main website and the Finnish pages.
- Feedback from other students.
