# Development log

How Metro Study Desk was built, what was decided along the way, and what went wrong and got fixed. The repository starts at the first complete version: the app was developed locally as a prototype between 29 November and 1 December 2026.

## The idea and the scope

From a student's perspective, Metropolia has almost everything a student needs; the problem is that it is scattered. The timetable is in Lukkarikone, the deadlines are on a separate Moodle page per course, and the rules and services are in the Student's Guide, the library guides and the IT wiki. Nothing puts these together.

I was already working on a larger personal project with a study and planning part. For this assignment I rebuilt only the university part, as a new, standalone and general system: the information, and tasks an AI performs with it. The rest of that project is left out on purpose.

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
- **Calendar links rather than the Moodle token.** Every student can create a calendar link; a token depends on Moodle settings. The token code stays in the app as an optional extension.
- **Encrypted links.** The links work like passwords, so they are encrypted at rest and the pages show only their site and last characters.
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

## What was measured

The Helpdesk has an evaluation set of 28 labelled questions. Recall@3 is how often the right page is among the first three results; MRR rewards finding it first.

| Method | Recall@3 | MRR |
| --- | --- | --- |
| Keyword only | 21 / 28 | 0.685 |
| Semantic only | 24 / 28 | 0.864 |
| Hybrid | 25 / 28 | 0.793 |
| Hybrid + HyDE (used) | 26 / 28 | 0.868 |

- **HyDE:** the model writes a short imagined guide passage for the question, and that passage is searched by meaning. It closed part of the gap between a student's words and the guide's words.
- **Change checks:** checking the sources for changes takes about a second when nothing changed (the sitemap says which pages changed), against about ten minutes for a full read.

## Tried and dropped

- **A reranker.** The model re-ordered the top results. As the final order, it found one more right page in the top three but pushed many first-place answers down (MRR 0.79 → 0.74). As an extra vote in the fusion, the gain was too small for the extra time. It is off.
- **A roadmap tree that only repeated the topic order.** The first version linked each topic to the one before it, which made the tree pointless. A separate pass now asks the model which earlier topics each one really builds on, giving real branches and merges.

## Testing

- 72 automated tests (pytest) cover:
  - parsing the calendars, the Moodle sync and the duplicate checks;
  - the date checks on AI plans (with a fake model);
  - the roadmap assembly;
  - the Helpdesk pipeline (cleaning, chunking, fusion, citation checks, crawl rules against a fake site);
  - the assistant's tools;
  - the pages.
- Every page was also checked by hand in both themes, with the real model running and without it.

## Still open

- OMA, depending on Metropolia's answer.
- More Helpdesk sources once allowed (the main website, Finnish pages, earlier theses).
- Feedback from other students.
