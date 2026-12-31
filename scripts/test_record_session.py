import datetime
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from check_progress import check
from record_session import main

SCRIPT = Path(__file__).resolve().parent / "record_session.py"
FILLED = """# Progress

## Current status

- **Phase:** 1
- **Last session:** 2026-10-20 (drill)
- **Next session:** Quiz: Event Sourcing
- **Consecutive reviews:** 1

## Paused session

_None._

## Phase 1 tracker

| # | Topic | Concept | Quiz | Kata | Deep Dive |
|---|---|---|---|---|---|
| 1 | CQRS | ✅ | ✅ | ✅ | — |
| 2 | Event Sourcing | ✅ | ⬜ | — | ⬜ |

**Phase exit review:** ⬜

## Review schedule

| Topic | Last reviewed | Interval (days) | Next review | Notes |
|---|---|---|---|---|
| CQRS | 2026-10-20 | 14 | 2026-11-03 | |

## Gap tracker

| Topic | Gap | First seen | Consecutive correct | Reviews since last seen |
|---|---|---|---|---|
| CQRS | read model sync (confident error) | 2026-10-13 | 1 | 0 |

## Strengths

_None yet._

## Session log

| Date | Type | Topic | Notes |
|---|---|---|---|
| 2026-10-20 | drill | CQRS | |
"""

GAP_ROW = "| CQRS | read model sync (confident error) | 2026-10-13 | 1 | 0 |"
PLACEHOLDER = "| — | — | — | 0 | 0 |"
SCHEDULED_ES = "| Event Sourcing | 2026-10-20 | 7 | 2026-10-27 | |\n"


def session(**overrides):
    return {"type": "drill", "topics": ["CQRS"], "next": "Quiz: Event Sourcing", **overrides}


def answer(result, topic="CQRS", **extra):
    return {"topic": topic, "result": result, **extra}


def done(topic, step):
    return {"topic": topic, "step": step}


class RecordSessionTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "PROGRESS.md"

    def run_main(self, payload, today="2026-11-03", text=FILLED):
        self.path.write_bytes(text.encode("utf-8"))
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["record_session.py", "--file", str(self.path), "--today", today], io.StringIO(raw))
        return code, out.getvalue(), err.getvalue()

    def recorded(self, payload, today="2026-11-03", text=FILLED):
        code, self.output, err = self.run_main(payload, today, text)
        self.assertEqual((code, err), (0, ""))
        result = self.path.read_bytes().decode("utf-8")
        self.assertEqual(check(result.replace("\r\n", "\n")), [])
        return result

    def rejected(self, payload, today="2026-11-03", text=FILLED):
        code, out, err = self.run_main(payload, today, text)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(self.path.read_bytes(), text.encode("utf-8"))
        self.assertEqual(os.listdir(self.path.parent), ["PROGRESS.md"])
        return err

    # --- review schedule ---

    def test_due_topic_follows_the_srs_table(self):
        for result, interval, due in [
            ("knew", 28, "2026-12-01"),
            ("unsure", 14, "2026-11-17"),
            ("guessed", 3, "2026-11-06"),
            ("wrong", 3, "2026-11-06"),
        ]:
            with self.subTest(result):
                extra = {"gap": "new gap"} if interval == 3 else {}
                text = self.recorded(session(answers=[answer(result, **extra)]))
                self.assertIn(f"| CQRS | 2026-11-03 | {interval} | {due} | |", text)

    def test_topic_that_is_not_due_only_changes_on_failure(self):
        row = "| CQRS | 2026-10-20 | 14 | 2026-11-03 | |"
        for result in ("knew", "unsure"):
            self.assertIn(row, self.recorded(session(answers=[answer(result)]), today="2026-11-02"))
            self.assertIn("not due until 2026-11-03", self.output)
        text = self.recorded(session(answers=[answer("wrong", gap="x")]), today="2026-11-02")
        self.assertIn("| CQRS | 2026-11-02 | 3 | 2026-11-05 | |", text)

    def test_known_short_interval_grows_to_at_least_seven_days(self):
        text = FILLED.replace("| 14 | 2026-11-03 |", "| 3 | 2026-10-23 |")
        self.assertIn("| CQRS | 2026-11-03 | 7 | 2026-11-10 |", self.recorded(session(answers=[answer("knew")]), text=text))

    def test_worst_answer_per_topic_counts(self):
        answers = [answer("knew"), answer("unsure"), answer("knew")]
        self.assertIn("| CQRS | 2026-11-03 | 14 | 2026-11-17 | |", self.recorded(session(answers=answers)))

    def quiz(self, *answers, **extra):
        return session(type="quiz", topics=["Event Sourcing"], answers=answers, completed=[done("Event Sourcing", "quiz")], **extra)

    def test_completed_quiz_adds_topic_to_schedule(self):
        for answers, interval, due in [
            ([], 7, "2026-11-10"),
            ([answer("unsure", "Event Sourcing")], 7, "2026-11-10"),
            ([answer("guessed", "Event Sourcing", gap="snapshots")], 3, "2026-11-06"),
        ]:
            with self.subTest(answers):
                text = self.recorded(self.quiz(*answers))
                self.assertIn(f"| Event Sourcing | 2026-11-03 | {interval} | {due} | |", text)
                self.assertIn("| 2 | Event Sourcing | ✅ | ✅ | — | ⬜ |", text)

    def test_quiz_on_the_day_of_the_concept_starts_at_three_days(self):
        logged = FILLED + "| 2026-11-03 | concept | CQRS, Event Sourcing | |\n"
        logged = logged.replace("2026-10-20 (drill)", "2026-11-03 (concept)")
        self.assertIn("| Event Sourcing | 2026-11-03 | 3 | 2026-11-06 | |", self.recorded(self.quiz(), text=logged))
        both = self.quiz()
        both["completed"].insert(0, done("Event Sourcing", "concept"))
        text = FILLED.replace("Event Sourcing | ✅", "Event Sourcing | ⬜")
        self.assertIn("| Event Sourcing | 2026-11-03 | 3 | 2026-11-06 | |", self.recorded(both, text=text))

    def test_warm_up_in_a_later_concept_session_does_not_count_as_concept_day(self):
        rows = "| 2026-11-02 | concept | Event Sourcing | |\n| 2026-11-03 | concept | CQRS, Event Sourcing | |\n"
        text = FILLED.replace("2026-10-20 (drill)", "2026-11-03 (concept)") + rows
        self.assertIn("| Event Sourcing | 2026-11-03 | 7 | 2026-11-10 | |", self.recorded(self.quiz(), text=text))

    def test_irregular_spacing_in_cells_still_matches(self):
        text = FILLED.replace("Event Sourcing", "Event  Sourcing").replace("read model sync", "read  model sync")
        self.assertIn("| Event Sourcing | 2026-11-03 | 7 |", self.recorded(self.quiz(), text=text))
        payload = session(answers=[answer("knew", gap="read  model sync")])
        self.assertIn(PLACEHOLDER, self.recorded(payload, text=text))

    def test_scheduled_topic_is_not_entered_again(self):
        text = FILLED.replace("\n## Gap tracker", SCHEDULED_ES + "\n## Gap tracker", 1).replace("| |\n\n| Event", "| |\n| Event")
        self.assertEqual(self.recorded(self.quiz(), text=text).count("| Event Sourcing | 2026-10-20 | 7 |"), 1)

    def test_answers_on_unscheduled_topic_only_touch_gaps(self):
        payload = session(topics=["Event Sourcing"], answers=[answer("wrong", "Event Sourcing", gap="snapshots")])
        text = self.recorded(payload)
        self.assertIn("| Event Sourcing | snapshots | 2026-11-03 | 0 | 0 |", text)
        self.assertNotIn("| Event Sourcing | 2026-11-03 | 3 |", text)
        self.assertIn("Event Sourcing: not in review schedule", self.output)

    # --- gaps ---

    def test_second_known_answer_closes_gap_and_restores_placeholder(self):
        text = self.recorded(session(answers=[answer("knew", gap="read model sync")]))
        self.assertNotIn("read model sync", text)
        self.assertIn(PLACEHOLDER, text)
        self.assertIn("gap closed: read model sync", self.output)

    def test_gap_counts_at_most_once_per_session(self):
        answers = [answer("knew", gap="read model sync")] * 2
        text = self.recorded(session(answers=answers), text=FILLED.replace("| 1 | 0 |", "| 0 | 2 |"))
        self.assertIn("(confident error) | 2026-10-13 | 1 | 0 |", text)

    def test_gap_count_is_frozen_if_topic_was_logged_today(self):
        payload = session(answers=[answer("knew", gap="read model sync")])
        self.assertIn(GAP_ROW, self.recorded(payload, today="2026-10-20"))

    def test_worst_answer_resets_gap(self):
        for result in ("unsure", "guessed", "wrong"):
            answers = [answer("knew", gap="read model sync"), answer(result, gap="read model sync (confident error)")]
            text = self.recorded(session(answers=answers))
            self.assertIn(GAP_ROW.replace("| 1 |", "| 0 |"), text)

    def test_confident_error_marks_new_and_existing_gaps(self):
        text = FILLED.replace(" (confident error)", "")
        answers = [answer("wrong", confident=True, gap=gap) for gap in ("read model sync", "projections")]
        result = self.recorded(session(answers=answers), text=text)
        self.assertIn("| CQRS | read model sync (confident error) | 2026-10-13 | 0 | 0 |", result)
        self.assertIn("| CQRS | projections (confident error) | 2026-11-03 | 0 | 0 |", result)

    def test_only_reviews_age_untouched_gaps(self):
        for kind, since in [("drill", 0), ("quiz", 0), ("review", 1), ("phase-exit", 1)]:
            payload = session(type=kind, answers=[answer("wrong", gap="projections")])
            text = self.recorded(payload)
            self.assertIn(GAP_ROW[:-4] + f" {since} |", text)
            self.assertIn("| CQRS | projections | 2026-11-03 | 0 | 0 |", text)

    # --- tracker, strengths, log, status ---

    def test_mastery_needs_long_interval_and_complete_cycle(self):
        payload = session(answers=[answer("knew")])
        text = self.recorded(payload)
        self.assertIn("## Strengths\n\n- CQRS (2026-11-03)\n\n## Session log", text)
        self.assertNotIn("- CQRS (", self.recorded(session(answers=[answer("unsure")])))
        self.assertNotIn("- CQRS (", self.recorded(payload, text=FILLED.replace("| ✅ | — |", "| ⬜ | — |")))

    def test_strengths_are_appended_once(self):
        listed = FILLED.replace("_None yet._", "- Kafka (2026-01-01)\n  detail")
        text = self.recorded(session(answers=[answer("knew")]), text=listed)
        self.assertIn("- Kafka (2026-01-01)\n  detail\n- CQRS (2026-11-03)\n", text)
        listed = FILLED.replace("_None yet._", "- **CQRS** — 2026-01-01")
        self.assertEqual(self.recorded(session(answers=[answer("knew")]), text=listed).count("- CQRS ("), 0)

    def test_log_and_status_are_updated_and_the_rest_is_untouched(self):
        text = self.recorded(session(type="kata", topics=["CQRS", "Event Sourcing"], notes="a|b\nc <!-- d"))
        expected = FILLED.replace("2026-10-20 (drill)", "2026-11-03 (kata)")
        self.assertEqual(text, expected + "| 2026-11-03 | kata | CQRS, Event Sourcing | a¦b c &lt;!-- d |\n")

    def test_comma_in_topic_name_is_matched_in_log(self):
        text = FILLED.replace("CQRS", "Sagas, CQRS").replace("| 2 | Event Sourcing", "| 2 | Sagas").replace("| 1 | 0 |", "| 0 | 0 |")
        payload = session(topics=["Sagas, CQRS"], answers=[answer("knew", "Sagas, CQRS", gap="read model sync")])
        self.assertIn("2026-10-13 | 0 | 0 |", self.recorded(payload, today="2026-10-20", text=text))
        other = text.replace("| Sagas, CQRS | read model sync (confident error)", "| Sagas | outbox")
        payload = session(topics=["Sagas"], answers=[answer("knew", "Sagas", gap="outbox")])
        self.assertIn("| Sagas | outbox | 2026-10-13 | 1 | 0 |", self.recorded(payload, today="2026-10-20", text=other))

    def test_empty_progress_goes_to_first_quiz(self):
        text = FILLED.replace("2026-10-20 (drill)", "— none yet —").replace("| ✅ | ✅ | ✅ | — |", "| ⬜ | ⬜ | ⬜ | ⬜ |")
        text = text.replace("| CQRS | 2026-10-20 | 14 | 2026-11-03 | |", "| — | — | — | — | — |")
        text = text.replace(GAP_ROW, PLACEHOLDER).replace("| 2026-10-20 | drill | CQRS | |", "| — | — | — | — |")
        concept = session(type="concept", completed=[done("CQRS", "concept")])
        text = self.recorded(concept, text=text)
        self.assertIn("|---|---|---|---|\n| 2026-11-03 | concept | CQRS | |\n", text)
        quiz = session(type="quiz", completed=[done("CQRS", "quiz")], answers=[answer("wrong", gap="x")])
        text = self.recorded(quiz, today="2026-11-04", text=text)
        self.assertIn("|---|---|---|---|---|\n| CQRS | 2026-11-04 | 3 | 2026-11-07 | |\n", text)
        self.assertIn("|---|---|---|---|---|\n| CQRS | x | 2026-11-04 | 0 | 0 |\n", text)
        self.assertNotIn("| — | — |", text)

    # --- file preservation ---

    def test_comments_line_endings_and_mode_are_preserved(self):
        fake = "<!-- ## Session log\n| x | y |\n-->"
        text = FILLED.replace("## Gap tracker\n", f"## Gap tracker\n{fake}\n")
        text = text.replace(GAP_ROW, GAP_ROW + f" {fake}").replace("2026-10-20 (drill)", "2026-10-20 (drill) <!-- s -->")
        text = text.replace("| 14 |", "| 14 <!-- was 7 --> |").replace("\n", "\r\n")
        result = self.recorded(session(answers=[answer("knew", gap="read model sync")]), text=text)
        self.assertEqual(result.count(fake.replace("\n", "\r\n")), 2)
        self.assertIn("2026-11-03 (drill) <!-- s -->\r\n", result)
        self.assertIn("| 28 <!-- was 7 --> |", result)
        self.assertEqual(result.count("\n"), result.count("\r\n"))

    def test_row_is_not_inserted_into_a_comment_behind_the_table(self):
        text = FILLED.rstrip("\n") + " <!-- keep\n| a | b |\n-->"
        self.assertTrue(self.recorded(session(), text=text).endswith("-->\n| 2026-11-03 | drill | CQRS | |"))

    def test_file_mode_and_symlink_survive(self):
        self.path.write_text(FILLED, encoding="utf-8")
        self.path.chmod(0o640)
        link = self.path.with_name("link.md")
        link.symlink_to(self.path)
        with redirect_stdout(io.StringIO()):
            code = main(["x", "--file", str(link), "--today", "2026-11-03"], io.StringIO(json.dumps(session())))
        self.assertEqual((code, link.is_symlink(), self.path.stat().st_mode & 0o777), (0, True, 0o640))
        self.assertIn("2026-11-03 (drill)", self.path.read_text(encoding="utf-8"))

    # --- rejected input ---

    def test_invalid_sessions_are_rejected(self):
        es = "Event Sourcing"
        no_concept = FILLED.replace("Event Sourcing | ✅", "Event Sourcing | ⬜")
        for payload, message in [
            ("{", "invalid JSON"),
            ("[]", "must be an object"),
            ('{"type": "drill", "type": "quiz"}', "repeated key(s) type"),
            (session(extra=1), "unknown key 'extra'"),
            (session(next=" "), "'next' must not be empty"),
            (session(type="mixed"), "invalid type 'mixed'"),
            (session(topics="CQRS"), "'topics' must be a list"),
            (session(topics=[]), "'topics' must not be empty"),
            (session(topics=["CQRS", "CQRS "]), "duplicate topic 'CQRS'"),
            (session(topics=["Kafka"]), "unknown topic 'Kafka'"),
            (session(answers=[answer("knew", es)]), "missing from 'topics'"),
            (session(answers=[answer("maybe")]), "invalid result 'maybe'"),
            (session(answers=[answer("wrong")]), "'gap' is required"),
            (session(answers=[answer("guessed", gap=" ")]), "'gap' is required"),
            (session(answers=[answer("knew", confident=True)]), "'confident' is only allowed"),
            (session(answers=[answer("wrong", confident=1, gap="x")]), "'confident' must be true or false"),
            (session(answers=[answer("knew", gap="nope")]), "has no gap 'nope'"),
            (session(completed=[done("CQRS", "deep-dive")]), "not scheduled"),
            (session(completed=[done("CQRS", "review")]), "invalid step 'review'"),
            (session(topics=[es], completed=[done(es, "quiz")] * 2), "duplicate entry"),
            (session(type="phase-exit", completed=[done("CQRS", "kata")]), "must be empty for type 'phase-exit'"),
        ]:
            with self.subTest(message):
                self.assertIn(message, self.rejected(payload))
        self.assertIn("before its concept", self.rejected(self.quiz(), text=no_concept))

    def test_all_errors_are_reported_at_once(self):
        errors = self.rejected(session(topics=["Kafka"], answers=[answer("wrong")], extra=1), today="2026-10-19")
        for message in ("unknown key 'extra'", "unknown topic 'Kafka'", "'gap' is required", "earlier than the last"):
            self.assertIn(message, errors)

    def test_invalid_state_and_date_are_rejected(self):
        self.assertIn("invalid mark 'done'", self.rejected(session(), text=FILLED.replace("| ✅ | — |", "| done | — |")))
        self.assertIn("no table", self.rejected(session(), text=FILLED.replace(GAP_ROW, "").replace("| Topic | Gap |", "")))
        self.assertIn("2 tracker rows", self.rejected(session(), text=FILLED.replace("2 | Event Sourcing", "2 | CQRS")))
        self.assertIn("invalid date '2026-02-30'", self.rejected(session(), today="2026-02-30"))
        self.assertIn("cannot record session", self.rejected(session(next="\ud800")))

    def test_command_line_reads_stdin_and_defaults_to_the_current_date(self):
        self.path.write_text(FILLED.replace("2026-10-20", "2020-01-01").replace("2026-11-03", "2020-01-15"), encoding="utf-8")
        command = [sys.executable, str(SCRIPT), "--file", str(self.path)]
        done_process = subprocess.run(command, input=json.dumps(session()).encode(), capture_output=True)
        self.assertEqual((done_process.returncode, done_process.stderr), (0, b""))
        self.assertIn(f"({datetime.date.today()})"[1:-1] + " (drill)", self.path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
