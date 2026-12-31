# Progress

<!-- The status and the tables below are maintained by scripts/record_session.py — do not edit them by hand.
     The agent edits only: topic names, scope (—), the paused session, and phase changes.
     scripts/check_progress.py validates this file. -->

## Current status

- **Phase:** 1 — _(see CURRICULUM.md)_
- **Last session:** — none yet —
- **Next session:** Concept: _(first topic from your CURRICULUM.md)_

---

## Paused session

<!-- Set by the agent when an M/L session is split across days (date, file, what is done, next step). Cleared when resumed and finished.
     Entries older than 7 days are restarted from the top, not resumed. -->

_None._

---

## Phase 1 tracker

<!-- ⬜ open · ✅ done · — not scheduled (scope decided by the agent, see AGENTS.md § Topic scope — say the word to change it)
     The agent adds a "Phase N tracker" section with the same shape when a phase starts (AGENTS.md § Phase exit gate). -->

| # | Topic | Concept | Quiz | Kata | Deep Dive |
|---|---|---|---|---|---|
| 1 | _(topic)_ | ⬜ | ⬜ | ⬜ | ⬜ |
| 2 | _(topic)_ | ⬜ | ⬜ | ⬜ | ⬜ |
| 3 | _(topic)_ | ⬜ | ⬜ | ⬜ | ⬜ |
| 4 | _(topic)_ | ⬜ | ⬜ | ⬜ | ⬜ |

**Phase exit review:** ⬜

---

## Review schedule

<!-- Topics enter this table after their quiz: 7 days, or 3 if an answer was guessed/wrong or the concept ran the same day.
     Topics with "Next review" ≤ today are due. The worst result per topic and session counts:
     - due: knew it → interval ×2 (min 7d) | unsure → same interval, from today | guessed or wrong → 3d
     - not due yet: guessed or wrong → 3d | otherwise the row stays unchanged -->

| Topic | Last reviewed | Interval (days) | Next review | Notes |
|---|---|---|---|---|
| — | — | — | — | — |

---

## Gap tracker

<!-- Gaps come from guessed or wrong answers and weak Feynman checks; confidently wrong ones are marked "(confident error)" in the Gap column.
     - Consecutive correct: +1 for "knew it", at most once per session and only in the topic's first session of the day;
       any other result resets it to 0. At 2 the row is deleted.
     - Reviews since last seen: 0 whenever the gap is addressed; only reviews raise it, for gaps they did not touch.
       At 2 the gap must appear in the next review. -->

| Topic | Gap | First seen | Consecutive correct | Reviews since last seen |
|---|---|---|---|---|
| — | — | — | 0 | 0 |

---

## Strengths

<!-- Mastered topics: initial cycle complete (no ⬜ left in the tracker row) and review interval ≥ 28 days. -->

_None yet._

---

## Session log

<!-- One row per session, every type including drills. "Last session" above mirrors the newest row. -->

| Date | Type | Topic | Notes |
|---|---|---|---|
| — | — | — | — |
