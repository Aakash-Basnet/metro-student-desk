# Development log

How Metro Study Desk was built, what was decided along the way, and what went wrong and got fixed. The repository starts at the first complete version: the app was developed locally as a prototype between 29 November and 1 December 2026.

## The idea and the scope

From a student's perspective, Metropolia has almost everything a student needs; the problem is that it is scattered. The timetable is in Lukkarikone, the deadlines are on a separate Moodle page per course, and the rules and services are in the Student's Guide, the library guides and the IT wiki. Nothing puts these together.

I was already working on a larger personal project with a study and planning part. For this assignment I rebuilt only the university part, as a new, standalone and general system: the information, and tasks an AI performs with it. The rest of that project is left out on purpose. I plan to propose a thesis based on that larger project.

## The order it was built in

1. **Data in.**
   - Lukkarikone: an iCal reader of my own, with time zones and course codes taken from the lesson titles; moved and cancelled lessons are detected by comparing each sync with the stored lessons.
   - Moodle: the calendar export link, and an optional web-service token.
2. **The planner.** Assignments by urgency, exams on their own cards, the classes as bars over the semester, and the four-week look ahead.
3. **The AI tasks** with a local model (qwen3:4b-instruct through Ollama): a plan of steps per assignment, reminders, "what to study today", and study roadmaps for a course.
4. **The assistant:** a chat that answers from the app's own data through tools, and later also acts (adds, moves, ticks off and deletes reminders; saves notes; builds roadmaps).
5. **Metro Helpdesk:** hybrid retrieval-augmented generation over the public student-service pages, with an evaluation set.
6. **The interface:** grouped navigation, one colour per kind of information, light and dark themes, the assistant in the bottom-right corner.
7. **The rest:** importing a degree programme, your own exams and events, a course's week, quick notes, timed reminders and notifications, a demo-data switch, and change-only re-reading of the Helpdesk sources.
8. **An OMA record mock:** reading OMA waits for Metropolia's permission, so the Degree page's second tab shows, with a made-up student, what the real
   record would look like: now, next (signups that need the student), passed by semester with grades, teachers and parts, and what is left by module.
9. **The registration advisor:** after looking through Metropolia's pages and my own OMA, the clearest place for AI to do the
   core work: choosing next semester's courses before the signup closes. The study plan lists courses, but not all are offered,
   and the choice is left to the student. The code checks every course against the rules OMA checks; the model chooses and
   explains; the code checks the choice. Above the picks, the academic year against 55 credits (passed, running, enrolled,
   then with the picks): the pace that keeps a degree on time. On the OMA mock
   until Metropolia allows reading OMA.

## Decisions and why

- **A local model, not a cloud API.** The timetable, the deadlines and the notes are personal, so nothing is sent to an outside AI service. The cost is a smaller, less accurate model, which led to the next decision.
- **The code decides, the model words.** Everything that must be correct is done by code:
  - dates, deadlines and "in 3 days";
  - which items are suggested;
  - which sources may be cited.

  The model writes text and picks tools. Every AI output is checked before it is saved, and each AI feature has a plain-rules fallback when the model is not running.
- **Hybrid search for the Helpdesk.** Student questions mix exact terms (room codes, "MFA", "OMA") with meaning ("I can't concentrate"). Keyword search (SQLite FTS5, BM25) finds the first kind and vector search (bge-m3) the second, so they are merged with reciprocal rank fusion.
- **Only official exports and public pages.**
  - Personal data comes only from the Lukkarikone and Moodle calendar links.
  - OMA has no export, so it is not read until Metropolia answers whether that is allowed.
  - The curricula site answers automated readers with a browser check, so it is left out rather than worked around.
  - Public pages are read slowly and follow robots.txt.
- **Permission, then built to its conditions.** Metropolia Communications allowed using Metropolia's public pages (3 December
  2026) for a password-protected demo, refreshed frequently. So the demo became the open view and the real data moved behind
  a login: a salted password hash kept outside git, a lock after wrong attempts, no way in without a password set. The daily
  change check cannot be switched off while the pages are on, a page not refreshed for a week is left out of answers, and the
  crawler sends the owner's contact address and refuses to run without one. The README lists every condition next to how
  it is met.
- **Nothing that needs permission ran before Metropolia allowed it.** I asked Metropolia (IT helpdesk and communications) about
  reading its pages and OMA. Both requests were received (the helpdesk ticket is open, and communications forwarded it to the
  web communications team) but not answered before submitting, so the crawler and the Moodle token are switched off and the
  Helpdesk answers from 22 demo pages written for the app. The crawler stays in the code; one setting turns it on once allowed.
  The repository contains none of Metropolia's text.
- **Calendar links rather than the Moodle token.** Every student can create a calendar link; a token depends on Moodle settings. The token code stays in the app as an optional extension.
- **Encrypted links.** The links work like passwords, so they are encrypted at rest and the pages show only their site and last characters.
- **The advisor advises, the code decides what is possible.** The rules (signup window, prerequisites, seats, clashes, language,
  credit room) are code, because they must be exact; the model only chooses among the possible courses and explains why.
  Its answer is checked again, and a wrong one falls back to a plain-rules choice. It never registers: the student does, in OMA.
- **The demo in its own database.** A switch shows a made-up semester, so the app can be tried without any accounts, and demo data can never mix with real data.

## Problems found and how they were solved

- **No lessons were found:** the parameters of one SQL query were in the wrong order. Fixed, and covered by a page test.
- **The Assignments page showed "no open assignments":** a template variable of the navigation overwrote the page's own variable of the same name. Renamed.
- **The AI overloaded one day:** each assignment was planned on its own, so Monday got about 11 hours of steps. Each plan now sees the other plans' minutes and each day's lessons, and the code moves a step to the next day with room.
- **Wrong dates from the model:** "Friday" became a past date. Weekdays and relative dates are now worked out by code.
- **The assistant claimed actions it never did** ("I've moved the reminder"). The code now replaces such a claim with an honest "I could not" when no action succeeded, and nudges the model once to call the tool.
- **A link leaked into error messages:** a network error repeats the whole URL, including its secret part. Errors are now reduced to the reason, and old log lines with a URL are removed.
- **Demo data in real data:** an early version filled the real database with the demo. A cleanup command (with a backup first) removed it, and the demo got its own database.
- **Library pages vanished from the index:** their content sits inside an element whose class looked like page chrome. The cleaning rule was fixed.
- **Every page was slow when the model was off:** each request asked Ollama for its status and waited two seconds. The status is now cached briefly and skipped when the AI is switched off.
- **Two notes replaced each other in the search index:** they shared one address. Each note is now its own document.
- **The small model picked the wrong tool for data questions.** I asked it a batch of real questions on the demo: "When is my
  next exam?" went to the guide pages instead of the timetable, a guessed course name ("Database Systems") found no
  assignments, "How many credits do I still need?" got the sum wrong, and "week 3 of Databases" was missed because the
  search merges weeks into one passage. Clear data questions now go to their own tool first, chosen by the code (exams,
  credits, a course's week, an assignment's details), courses and assignments are matched by their words, and the numbers in
  the first line are written by the code. The Helpdesk questions were all answered right; out-of-scope ones ("resits",
  parking, the rector) are refused instead of guessed.
- **The vector store had quietly fallen back to a plain scan.** Checking the build against the RAG architecture guide
  showed that FAISS, the guide's vector store, was only used when installed, and it never had been. FAISS is now always the vector store, as the guide sets out:
  the index is saved next to the database, reloaded, and rebuilt when the chunks or the model change. A test checks that it
  finds exactly what a plain cosine computation finds, and both evaluations were run again on it.
- **Two more, found by the assistant's test set:** "Mark ... as handed in" sometimes only talked without doing it (a clear
  hand-in is now done by the code), and an answer that began "there is no information" still listed unrelated passages (it
  now stays one sentence with no sources; the model's ways of saying it does not know are matched in one place).
- **Questions about other pages, asked in new words:** 26 unseen questions found the gaps: the assistant could not see
  Look ahead, a week of classes, the degree groups, the notes, the roadmaps, the connections or the OMA mock. It now has a
  tool for each. The same round found that "Summarise my week" used no tool and made up rooms, that "What should I learn
  next in my roadmap?" started building a new roadmap, and that a day named in a question could be looked up wrong. Now
  several tools can run for one question, an action runs only when it was asked for, and named days are worked out by code.
- **The advisor's first runs:** the model left 7 of 20 credits unused while the module missing the most went short, and once
  called a course still running "completed". The check now fills the room with the next best course that fits (and marks it
  "added by the check"), course codes in a reason become names, and a running course is said to be finishing this semester.
- **A final full check from a fresh clone** found two more: "Remind me on Friday at 3pm to book a study room" was read as a
  question about Friday's classes ("room"), and "Which courses can't I register for?" listed the picks. The test set had missed
  both, because the right words were in the cards; it now also checks the first line of the answer.
- **A quality check of the content, not only the tools** (2026-12-03): the advisor was stable and every number in its reasons
  right in five runs, but a reminder said "On Tuesday, December 5" for a Saturday, an exam plan named chapters the course never
  mentioned (the prompt forbids it, the model did it anyway), and a follow-up ("and next week?") was answered from memory with
  an invented exam, for which a reminder was then set. Fixed in code: dates are taken out of reminders, names the assignment
  does not give are taken out of steps, follow-ups are completed from the earlier question, and an answer about data with dates
  but no tool behind it is replaced.
- **The demo answered from Metropolia's own pages** (2026-12-03): pages read during development were still in the demo's
  store, and the search only left out pages older than a week. The search now never uses Metropolia's pages without the
  owner's login, whatever is stored; a test checks it.
- **The advisor left the year 2 credits short** (2026-12-03): the model picked a 3-credit course, so its picks filled 18 of
  20 credits and no 5-credit course fitted the rest. The check now tries every set of possible courses without a clash and
  keeps the one with the most credits within the room, keeping as many of the model's picks as fit; a pick swapped out says
  so. Four runs with the real model: 55 of 55 every time.
- **A keyword match on one common word counted as an answer:** "How do I apply for a resit?" matched pages about *applying*.
  A keyword-only match is now not enough when half or more of the question's words appear nowhere in the sources.

## What was measured

The Helpdesk has an evaluation set of 28 labelled questions. Recall@3 is how often the right page is among the first three results; MRR rewards finding it first. These numbers were measured during development on about 260 real Metropolia pages, before the crawler was switched off:

| Method | Recall@3 | MRR |
| --- | --- | --- |
| Keyword only | 21 / 28 | 0.685 |
| Semantic only | 24 / 28 | 0.864 |
| Hybrid | 25 / 28 | 0.793 |
| Hybrid + HyDE (used) | 26 / 28 | 0.868 |

- **HyDE:** the model writes a short imagined guide passage for the question, and that passage is searched by meaning. It closed part of the gap between a student's words and the guide's words.
- **On the demo pages** (the same 28 questions, rewritten to point at the 22 demo pages): keyword 27, semantic 28, hybrid 28, + HyDE 28. A small, clean set is much easier than the real site, so these numbers say the pipeline works, not that it is better.
- **The assistant:** a test set of 35 questions (`flask --app demo ai-eval`) runs through the whole assistant: your data,
  actions, school services, and questions the sources do not cover. The first runs found seven faults (see above); after
  the fixes, 24 of 24; with tools for every page of the app and 8 more questions, 32 of 32; with the advisor's questions, 34 of 34; with the 55-credit question, 35, and in the latest runs every answer the model gave
  was right (one miss was the test's own wording check, since fixed; two were Ollama server errors), median under 3 s. A single run can still miss one or two
  (a reminder worded differently, a refusal phrased in a new way): the local model does not answer the same way every time.
  One miss was a real fault: the demo answered from Metropolia's own pages left in its store; the search now never uses them
  without the owner's login.
- **Change checks:** checking the sources for changes takes about a second when nothing changed (the sitemap says which pages changed), against about ten minutes for a full read.

## Tried and dropped

- **A reranker.** The model re-ordered the top results. As the final order, it found one more right page in the top three but pushed many first-place answers down (MRR 0.79 → 0.74). As an extra vote in the fusion, the gain was too small for the extra time. It is off.
- **A roadmap tree that only repeated the topic order.** The first version linked each topic to the one before it, which made the tree pointless. A separate pass now asks the model which earlier topics each one really builds on, giving real branches and merges.

## Testing

- 114 automated tests (pytest) cover:
  - parsing the calendars, the Moodle sync and the duplicate checks;
  - the date checks on AI plans (with a fake model);
  - the roadmap assembly;
  - the Helpdesk pipeline (cleaning, chunking, fusion, citation checks, crawl rules against a fake site, the crawler and the Moodle token staying off until allowed, the demo pages);
  - the assistant's tools;
  - the pages.
- Every page was also checked by hand in both themes, with the real model running and without it.

## Still open

- OMA, depending on Metropolia's answer. The Degree page's From OMA tab already shows, with made-up data, what it would give (first a page of its own, then
  merged into Degree: two pages for one study record felt redundant).
- More of Metropolia's pages for the Helpdesk (allowed 2026-12-03 for a password-protected demo): the main website, Finnish pages, earlier theses. The Moodle token waits for Metropolia's answer.
- Feedback from other students.
