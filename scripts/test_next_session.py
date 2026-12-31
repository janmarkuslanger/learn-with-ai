import contextlib
import datetime
import io
import json
import tempfile
import unittest
from pathlib import Path

from check_progress import check
from next_session import main, next_session

TODAY = datetime.date(2026, 10, 20)
MARKS = {"o": "⬜", "x": "✅", "-": "—"}


def ago(days):
    return TODAY - datetime.timedelta(days=days)


def progress(tracker, due=(), log=((1, "drill", "—"),), paused="_None._", past="", exit_mark="⬜"):
    """Build a valid PROGRESS.md.

    tracker: {topic: marks}, marks being concept/quiz/kata/deep-dive as o (open), x (done), - (unscheduled)
    due: {topic: days overdue}; log: rows of (days ago, type, topics); past: finished topics of phase 1
    """

    def table(topics):
        rows = [f"| {i} | {name} | {' | '.join(MARKS[m] for m in marks)} |" for i, (name, marks) in enumerate(topics, 1)]
        return "\n".join(["| # | Topic | Concept | Quiz | Kata | Deep Dive |", "|---|---|---|---|---|---|", *rows])

    phase = 2 if past else 1
    past_tracker = f"## Phase 1 tracker\n\n{table([(t, 'xx--') for t in past])}\n\n**Phase exit review:** ✅\n" if past else ""
    schedule = {name: -30 for name in [*past, *(t for t, marks in tracker.items() if marks[1] == "x")]}
    schedule.update(due)
    reviews = "\n".join(f"| {t} | {ago(n + 7)} | 7 | {ago(n)} | |" for t, n in schedule.items())
    newest = max(((ago(n), kind) for n, kind, _ in log), default=None)
    rows = "\n".join(f"| {ago(n)} | {kind} | {topics} | |" for n, kind, topics in log)
    return f"""# Progress

## Current status

- **Phase:** {phase}
- **Last session:** {f"{newest[0]} ({newest[1]})" if newest else "— none yet —"}
- **Next session:** whatever
- **Consecutive reviews:** 0

## Paused session

{paused}

---

{past_tracker}
## Phase {phase} tracker

{table(tracker.items())}

**Phase exit review:** {exit_mark}

## Review schedule

| Topic | Last reviewed | Interval (days) | Next review | Notes |
|---|---|---|---|---|
{reviews or "| — | — | — | — | — |"}

## Gap tracker

## Strengths

_None yet._

## Session log

| Date | Type | Topic | Notes |
|---|---|---|---|
{rows or "| — | — | — | — |"}
"""


# Same state as the shipped PROGRESS.md. That file itself holds the learner's progress, so tests must not rely on it.
TEMPLATE = progress({"_(topic)_": "oooo", "_(another topic)_": "oooo"}, log=())


class SelectionTest(unittest.TestCase):
    def select(self, budget, *args, **kwargs):
        text = progress(*args, **kwargs)
        self.assertEqual(check(text), [], "fixture must be valid")
        return next_session(text, budget, TODAY)

    def assertSelects(self, mode, topic, session):
        self.assertEqual((session["mode"], session["topic"]), (mode, topic), session["reason"])


class RotationTest(SelectionTest):
    def test_concept_then_quiz_then_kata_then_next_concept(self):
        for marks, mode, topic in [
            ("oooo", "concept", "A"), ("xooo", "quiz", "A"), ("xxoo", "kata", "A"), ("xxxo", "concept", "B"),
        ]:
            for budget in "ML":
                with self.subTest(marks=marks, budget=budget):
                    self.assertSelects(mode, topic, self.select(budget, {"A": marks, "B": "oooo"}))

    def test_unscheduled_steps_are_skipped(self):
        self.assertSelects("concept", "B", self.select("L", {"A": "xx--", "B": "oo--"}))

    def test_deep_dive_waits_for_next_concept_and_precedes_its_quiz(self):
        self.assertSelects("concept", "B", self.select("L", {"A": "xx-o", "B": "ooo-"}))
        self.assertSelects("deep-dive", "A", self.select("L", {"A": "xx-o", "B": "xoo-"}))
        self.assertSelects("quiz", "B", self.select("L", {"A": "xx-x", "B": "xoo-"}))

    def test_deep_dive_needs_its_own_concept(self):
        self.assertSelects("concept", "A", self.select("L", {"A": "oo-o", "B": "xx--"}))

    def test_deep_dive_of_last_topic_runs_when_only_it_is_left(self):
        self.assertSelects("kata", "B", self.select("L", {"A": "xx--", "B": "xxoo"}))
        self.assertSelects("deep-dive", "B", self.select("L", {"A": "xx--", "B": "xx-o"}))

    def test_deep_dive_before_unscheduled_concept_is_still_reached(self):
        self.assertSelects("deep-dive", "A", self.select("L", {"A": "xx-o", "B": "----"}))

    def test_phase_exit_when_everything_is_done(self):
        session = self.select("L", {"A": "xxxx", "B": "xx--"}, due={"A": 1})
        self.assertSelects("phase-exit", None, session)
        self.assertEqual(session["warmup"], [])

    def test_only_kata_and_deep_dive_on_m_are_split(self):
        for marks, split in [("xxo-", True), ("xx-o", True), ("oooo", False), ("xooo", False)]:
            with self.subTest(marks=marks):
                self.assertIs(self.select("M", {"A": marks})["split"], split)
                self.assertIs(self.select("L", {"A": marks})["split"], False)

    def test_current_phase_is_the_highest_numbered_one(self):
        text = progress({"New": "oo--"}, past="A").replace("## Phase 1 ", "## Phase 9 ").replace("## Phase 2 ", "## Phase 10 ")
        self.assertSelects("concept", "New", next_session(text, "L", TODAY))


class CompletedPhaseTest(SelectionTest):
    def select_completed(self, budget, **kwargs):
        return self.select(budget, {"A": "xx--"}, exit_mark="✅", **kwargs)

    def test_one_due_topic_is_enough_even_right_after_a_review(self):
        for budget, mode in [("S", "drill"), ("M", "review"), ("L", "review")]:
            with self.subTest(budget=budget):
                session = self.select_completed(budget, due={"A": 0}, log=[(0, "review", "A")])
                self.assertSelects(mode, None, session)
                self.assertEqual((session["due"], session["warmup"]), (["A"], []))

    def test_nothing_due_means_drill_and_reason_names_the_next_phase(self):
        for budget in "SML":
            with self.subTest(budget=budget):
                session = self.select_completed(budget)
                self.assertSelects("drill", None, session)
                self.assertIn("Phase 1 is completed", session["reason"])
                self.assertIn("## Phase 2 tracker", session["reason"])

    def test_paused_session_resumes_first_except_on_s(self):
        for budget, mode, topic in [("S", "drill", None), ("M", "resume", "A"), ("L", "resume", "A")]:
            with self.subTest(budget=budget):
                self.assertSelects(mode, topic, self.select_completed(budget, due={"A": 1}, paused=f"{ago(1)} A"))

    def test_break_action_still_follows_the_days(self):
        self.assertEqual(self.select_completed("L", log=[(85, "drill", "A")])["break_action"], "phase-exit")


class ConceptDayTest(SelectionTest):
    def test_quiz_waits_until_the_day_after_the_concept(self):
        tracker = {"A": "xoo-"}
        for budget, days, mode, topic in [
            ("L", 0, "kata", "A"), ("M", 0, "drill", None), ("S", 0, "drill", None),
            ("L", 1, "quiz", "A"), ("M", 1, "quiz", "A"), ("S", 1, "quiz", "A"),
        ]:
            with self.subTest(budget=budget, days=days):
                self.assertSelects(mode, topic, self.select(budget, tracker, log=[(days, "concept", "A")]))

    def test_no_kata_left_on_concept_day_means_drill(self):
        for marks in ("xo--", "xox-"):
            with self.subTest(marks=marks):
                self.assertSelects("drill", None, self.select("L", {"A": marks}, log=[(0, "concept", "A")]))

    def test_topic_is_found_in_a_list_and_with_commas_in_its_name(self):
        for name, cell in [("B", "A, B"), ("Queues, Topics", "Queues, Topics"), ("C++ (basics)", "A,C++ (basics)")]:
            with self.subTest(cell=cell):
                self.assertSelects("drill", None, self.select("L", {name: "xo--"}, log=[(0, "concept", cell)]))

    def test_other_topics_and_types_do_not_block_the_quiz(self):
        for row in [(0, "concept", "Event Sourcing"), (0, "drill", "Event")]:
            with self.subTest(row=row):
                self.assertSelects("quiz", "Event", self.select("L", {"Event": "xo--"}, log=[row]))

    def test_legacy_mixed_session_counts_as_concept(self):
        self.assertSelects("drill", None, self.select("S", {"A": "xo--"}, log=[(0, "Mixed", "Old, A")]))


class ShortBudgetTest(SelectionTest):
    def test_due_topic_beats_quiz_and_first_concept(self):
        for marks in ("xo--", "oo--"):
            with self.subTest(marks=marks):
                session = self.select("S", {"A": marks}, past="P", due={"P": 0})
                self.assertSelects("drill", None, session)
                self.assertEqual(session["due"], ["P"])

    def test_no_new_material_once_a_concept_is_completed(self):
        self.assertSelects("drill", None, self.select("S", {"A": "xxoo", "B": "oooo"}))
        self.assertSelects("drill", None, self.select("S", {"B": "oooo"}, past="P"))

    def test_first_concept_names_the_larger_budget(self):
        session = self.select("S", {"A": "oooo"}, log=())
        self.assertSelects("concept", "A", session)
        self.assertIn("M or L", session["reason"])


class DueTest(SelectionTest):
    PAST = "PQRS"

    def test_review_needs_four_due_topics(self):
        for count, mode in [(3, "concept"), (4, "review")]:
            due = {name: 1 for name in self.PAST[:count]}
            with self.subTest(count=count):
                self.assertEqual(self.select("M", {"A": "oo--"}, past=self.PAST, due=due)["mode"], mode)

    def test_no_review_directly_after_a_review(self):
        due = {name: 1 for name in self.PAST}
        for log, mode in [
            ([(1, "review", "P")], "concept"),
            ([(1, "review", "P"), (0, "drill", "P")], "review"),
            ([(0, "drill", "P"), (0, "review", "P")], "concept"),
            ([(0, "review", "P"), (0, "drill", "P")], "review"),
            ([(0, "review", "P"), (3, "drill", "P")], "concept"),
        ]:
            with self.subTest(log=log):
                self.assertEqual(self.select("L", {"A": "oo--"}, past=self.PAST, due=due, log=log)["mode"], mode)

    def test_due_is_oldest_first_and_includes_today_only_until_today(self):
        session = self.select("L", {"A": "oo--"}, past=self.PAST, due={"P": 0, "Q": 5, "R": -1, "S": 2})
        self.assertEqual(session["due"], ["Q", "S", "P"])
        self.assertEqual(session["warmup"], ["Q", "S", "P"])

    def test_warmup_has_at_most_three_topics_and_is_empty_for_retrieval_sessions(self):
        due = {"P": 4, "Q": 3, "R": 2, "S": 1}
        after_review = self.select("L", {"A": "oo--"}, past=self.PAST, due=due, log=[(1, "review", "P")])
        self.assertEqual(after_review["warmup"], ["P", "Q", "R"])
        for budget in "SL":
            self.assertEqual(self.select(budget, {"A": "oo--"}, past=self.PAST, due=due)["warmup"], [])

    def test_quiz_topic_is_never_in_its_own_warmup(self):
        session = self.select("L", {"A": "xo--"}, past="P", due={"A": 9, "P": 1})
        self.assertSelects("quiz", "A", session)
        self.assertEqual((session["due"], session["warmup"]), (["A", "P"], ["P"]))


class PauseTest(SelectionTest):
    TRACKER = {"CQRS": "xxo-", "Event": "oo--", "Event Sourcing": "oo--"}

    def test_pause_beats_review_on_m_and_l_but_not_on_s(self):
        paused = f"- {ago(7)} · katas/{ago(7)}-cqrs.md · next: reflection"
        for budget, mode, topic in [("S", "drill", None), ("M", "resume", "CQRS"), ("L", "resume", "CQRS")]:
            with self.subTest(budget=budget):
                session = self.select(budget, self.TRACKER, past="PQRS", due={n: 1 for n in "PQRS"}, paused=paused)
                self.assertSelects(mode, topic, session)
                self.assertNotIn("restart", session["reason"])

    def test_pause_older_than_seven_days_is_restarted(self):
        session = self.select("L", self.TRACKER, paused=f"{ago(8)}: concept of Event Sourcing")
        self.assertSelects("resume", "Event Sourcing", session)
        self.assertIn("restart", session["reason"])

    def test_pause_without_date_is_resumed_and_said_so(self):
        session = self.select("L", self.TRACKER, paused="Kata half done")
        self.assertSelects("resume", None, session)
        self.assertIn("no date", session["reason"])

    def test_output_file_decides_the_topic_and_the_entry_date_the_age(self):
        paused = f"File katas/{ago(20)}-cqrs.md, paused {ago(1)}, next: contrast with Event Sourcing"
        session = self.select("L", self.TRACKER, paused=paused)
        self.assertSelects("resume", "CQRS", session)
        self.assertIn(str(ago(1)), session["reason"])
        self.assertIsNone(self.select("L", self.TRACKER, paused=paused.replace("cqrs", "other"))["topic"])

    def test_similar_symbol_names_are_not_confused(self):
        session = self.select("L", {"C#": "oo--", "C++": "oo--"}, paused=f"{ago(1)} C++ concept")
        self.assertSelects("resume", "C++", session)

    def test_reworded_empty_entry_is_not_a_pause(self):
        self.assertSelects("concept", "A", self.select("L", {"A": "oo--"}, paused="_None at the moment._"))

    def test_first_concept_on_s_mentions_the_pause(self):
        self.assertIn("paused", self.select("S", {"A": "oo--"}, paused=f"{ago(1)} A")["reason"])


class BreakActionTest(SelectionTest):
    def test_boundaries(self):
        for days, action in [
            (0, "none"), (13, "none"), (14, "diagnostic"), (28, "diagnostic"),
            (29, "review-last-3"), (84, "review-last-3"), (85, "phase-exit"),
        ]:
            with self.subTest(days=days):
                session = self.select("L", {"A": "oo--"}, log=[(days, "drill", "—")])
                self.assertEqual(session["break_action"], action)

    def test_newer_log_row_beats_stale_status(self):
        text = progress({"A": "oo--"}).replace(f"{ago(1)} (drill)", f"{ago(30)} (drill)")
        self.assertEqual(next_session(text, "L", TODAY)["break_action"], "none")

    def test_no_session_yet_is_no_break(self):
        self.assertEqual(self.select("L", {"A": "oo--"}, log=())["break_action"], "none")


class NoDeadlockTest(SelectionTest):
    def test_daily_l_sessions_complete_the_phase_even_with_a_permanent_backlog(self):
        columns = ["concept", "quiz", "kata", "deep-dive"]
        tracker = {"A": "oooo", "B": "oo-o", "C": "ooo-", "D": "oooo"}
        log, modes = [], []
        for day in range(60, 0, -1):
            text = progress(tracker, past="PQRS", due={n: 99 for n in "PQRS"}, log=log)
            session = next_session(text, "L", ago(day))
            modes.append(session["mode"])
            if session["mode"] == "phase-exit":
                break
            if session["mode"] in columns:
                marks, column = tracker[session["topic"]], columns.index(session["mode"])
                self.assertEqual(marks[column], "o", "a finished or unscheduled step was selected")
                tracker[session["topic"]] = marks[:column] + "x" + marks[column + 1:]
            log.append((day, session["mode"], session["topic"] or "P"))
        self.assertEqual(modes[-1], "phase-exit")
        self.assertNotIn("o", "".join(tracker.values()))
        self.assertNotIn(("review", "review"), zip(modes, modes[1:]))


class CommandLineTest(unittest.TestCase):
    def run_main(self, text, *args):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "PROGRESS.md"
            if text is not None:
                path.write_text(text, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["next_session.py", "--file", str(path), "--today", str(TODAY), *args])
            if text is not None:
                self.assertEqual(path.read_text(encoding="utf-8"), text)
        return code, out.getvalue(), err.getvalue()

    def test_template_starts_with_the_first_curriculum_topic(self):
        for budget in "SML":
            with self.subTest(budget=budget):
                code, out, err = self.run_main(TEMPLATE, "--budget", budget)
                session = json.loads(out)
                self.assertEqual((code, err, session["mode"], session["topic"]), (0, "", "concept", None))
                self.assertIn("topic 1 of phase 1 in CURRICULUM.md", session["reason"])
                self.assertEqual(session["break_action"], "none")

    def test_output_has_exactly_the_agreed_keys(self):
        _code, out, _err = self.run_main(progress({"A": "oooo"}), "--budget", "L")
        self.assertEqual(set(json.loads(out)), {"mode", "topic", "reason", "warmup", "due", "split", "break_action"})

    def test_problems_go_to_stderr_with_exit_code_1(self):
        for text, message in [
            (progress({"A": "oooo"}).replace("⬜ |", "maybe |"), "invalid mark 'maybe'"),
            (None, "cannot read"),
        ]:
            with self.subTest(message=message):
                code, out, err = self.run_main(text, "--budget", "L")
                self.assertEqual((code, out), (1, ""))
                self.assertIn(message, err)

    def test_invalid_arguments_are_rejected(self):
        for args in [("--budget", "XL"), (), ("--budget", "L", "--today", "2026-02-30")]:
            with self.subTest(args=args), self.assertRaises(SystemExit) as raised:
                self.run_main(TEMPLATE, *args)
            self.assertNotEqual(raised.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
