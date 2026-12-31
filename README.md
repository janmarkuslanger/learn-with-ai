# learn-with-ai

A personal daily learning system powered by AI agents.
10–60 minutes a day — short days consolidate, long days extend. Real progress either way.

Works for any topic — software architecture, distributed systems, product management, languages, anything.

---

## Setup

You need Python 3 (standard library only, nothing to install) and an AI agent that can run commands.

1. **Clone this repo** — a git clone lets `/update` show and apply upstream changes cleanly
2. **Open `CURRICULUM.md`** — fill in your background, goal, real projects, and what you want to learn
3. **Open this repo in your AI agent** (e.g. Claude Code, Cursor, or any agent that reads `AGENTS.md`)
4. **Start your first session** by typing `learn`

The agent reads your curriculum and progress and guides everything from there.

---

## How to use

```
learn        → auto-select the next session — asks how much time you have: S (~10) / M (~25) / L (45+ min)
learn 15     → auto-select with a fixed time budget (also: learn s / m / l)
drill        → ~10 min pure retrieval across due topics (the daily anchor)
quiz         → quiz on the last concept (earliest the day after)
concept      → new concept session  (~20–30 min)
kata         → focused design or coding task  (45+ min, splittable)
deep dive    → trade-off discussion  (45+ min, splittable)
review       → spaced repetition over past concepts  (~20–30 min)
```

In Claude Code, `/learn 15`, `/drill` and `/review` work as slash commands — same behavior, guaranteed trigger.
`/update` pulls framework improvements via git; `CURRICULUM.md` and `PROGRESS.md` are never touched.

---

## Structure

```
CURRICULUM.md   ← Your personal file: background, projects, curriculum  ← EDIT THIS
PROGRESS.md     ← Current status, gaps, session log (agent and scripts maintain this)
AGENTS.md       ← Agent instructions: coaching rules, session flow, tracking
/protocol       ← Step-by-step spec per session type
/templates      ← Markdown templates for each session output
/scripts        ← Session selection, bookkeeping and validation

/concepts  /quizzes  /katas  /deep-dives  /review   ← your session notes
```

The scripts do the arithmetic, so the agent never computes a date or interval itself:

- `next_session.py` — picks the next session from `PROGRESS.md` (read-only)
- `record_session.py` — updates tracker, review schedule, gaps and log after each session
- `check_progress.py` — reports broken tables and wrong review dates

Run their tests with `python3 -m unittest discover -s scripts`.

---

## Tips

- **Short days count.** New material enters on M/L days; S days strengthen what's there. A daily 10-minute drill beats a weekly 60-minute marathon for retention.
- **The quiz comes the day after the concept.** It tests what you kept, not what you just heard.
- **Due topics never block new ones.** They come up in warm-ups and drills; a full review runs only when several have piled up.
- **Be honest about confidence.** A confident wrong answer is the most valuable thing the agent can find.
- **Topics are right-sized automatically.** Default: concept + quiz + one application session. The agent expands load-bearing topics and trims small ones — one word from you overrides it.
- **Breaks are handled.** After 2+ weeks away, the agent checks what stuck before moving on.
- **Real projects make it stick.** Add your actual projects to `CURRICULUM.md`.

To change your learning path, edit `CURRICULUM.md`. `AGENTS.md`, `protocol/` and the templates only need changes if you want sessions to work differently.
