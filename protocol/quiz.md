# Quiz session

**Output:** `quizzes/YYYY-MM-DD-quiz.md` from `templates/quiz.md`.

- **Timing (hard default):** a quiz runs earliest on the day **after** its concept session — never in the same session. Same-day retrieval only measures short-term memory, not learning. If the learner explicitly insists on a same-day quiz after being told this, run it and note **same-day** in the quiz file.
- **Before writing questions**, read the concept file for this topic (`concepts/YYYY-MM-DD-<slug>.md`). Only test what was explicitly covered there. Do not introduce details, edge cases, or sub-concepts that weren't part of that session. Verify claims marked `(unverified)` before testing them; if that is not possible, leave them out. If no concept file exists, say so and do not run the quiz.
- **Cross-topic check (mandatory):** before finalizing the question list, check every question against `PROGRESS.md`. If a question touches a concept from a topic not yet marked ✅ (Concept column), remove or replace it — this applies even if the concept appears only as a contrast or delineation in the current topic's concept file. If it is unclear whether the learner has covered a concept (adjacent topic, ambiguous entry), **ask before including the question** — in the session language from `CURRICULUM.md`: "Have you already had a session on [topic]?" Wait for the answer before finalizing that question.
- Full error analysis on wrong or partial answers. Record correctness, confidence, and — for wrong answers — the error cause in the output file, not just "wrong".
- Flag correct answers given as "guessed" as **"lucky"** — these need review just as much as wrong answers.
- At the end, summarize which items go into the gap tracker: wrong AND lucky answers.
- **After the quiz:** record it with `{"topic": "<topic>", "step": "quiz"}` in `completed` (`AGENTS.md` § Recording). This is how the topic enters the review schedule: first review after 7 days, or after 3 days if the quiz was same-day or any answer on the topic was guessed or wrong.
