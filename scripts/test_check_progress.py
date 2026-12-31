import unittest
from pathlib import Path

from check_progress import check

TEMPLATE = (Path(__file__).resolve().parent.parent / "PROGRESS.md").read_text(encoding="utf-8")

FILLED = """# Progress

## Current status

- **Phase:** 1
- **Last session:** 2026-10-20 (drill)
- **Next session:** Quiz: Event Sourcing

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


LOG_ROW = "| 2026-10-20 | drill | CQRS | |"
SCHEDULE_ROW = "| CQRS | 2026-10-20 | 14 | 2026-11-03 | |"


def with_consecutive_reviews(value):
    next_session = "- **Next session:** Quiz: Event Sourcing\n"
    return FILLED.replace(next_session, f"{next_session}- **Consecutive reviews:** {value}\n")


class CheckProgressTest(unittest.TestCase):
    def test_shipped_template_is_valid(self):
        self.assertEqual(check(TEMPLATE), [])

    def test_filled_progress_is_valid(self):
        self.assertEqual(check(FILLED), [])

    def test_missing_section_is_reported(self):
        errors = check(FILLED.replace("## Strengths", "## Strong points"))
        self.assertIn("missing section '## Strengths'", errors)

    def test_missing_phase_tracker_is_reported(self):
        errors = check(FILLED.replace("## Phase 1 tracker", "## Tracker"))
        self.assertIn("missing section '## Phase N tracker'", errors)

    def test_missing_status_field_is_reported(self):
        errors = check(FILLED.replace("- **Last session:** 2026-10-20 (drill)\n", ""))
        self.assertIn("Current status: missing field 'Last session'", errors)

    def test_empty_status_field_does_not_swallow_the_next_one(self):
        errors = check(FILLED.replace("**Last session:** 2026-10-20 (drill)", "**Last session:**"))
        self.assertEqual(errors, ["Current status: 'Last session' must start with a valid YYYY-MM-DD date, got ''"])

    def test_legacy_consecutive_reviews_field_stays_valid(self):
        self.assertEqual(check(with_consecutive_reviews("1")), [])

    def test_non_numeric_consecutive_reviews_is_reported(self):
        errors = check(with_consecutive_reviews("two"))
        self.assertEqual(len(errors), 1)
        self.assertIn("Consecutive reviews", errors[0])

    def test_invalid_tracker_mark_is_reported(self):
        errors = check(FILLED.replace("| 1 | CQRS | ✅ | ✅ | ✅ | — |", "| 1 | CQRS | ✅ | done | ✅ | — |"))
        self.assertEqual(len(errors), 1)
        self.assertIn("invalid mark 'done'", errors[0])

    def test_missing_phase_exit_line_is_reported(self):
        errors = check(FILLED.replace("**Phase exit review:** ⬜\n", ""))
        self.assertIn("Phase 1 tracker: missing '**Phase exit review:**' line", errors)

    def test_next_review_must_match_interval(self):
        errors = check(FILLED.replace("| 14 | 2026-11-03 |", "| 14 | 2026-11-04 |"))
        self.assertEqual(len(errors), 1)
        self.assertIn("2026-11-03", errors[0])

    def test_interval_below_three_days_is_reported(self):
        errors = check(FILLED.replace("| 14 | 2026-11-03 |", "| 1 | 2026-10-21 |"))
        self.assertEqual(len(errors), 1)
        self.assertIn("interval must be an integer ≥ 3", errors[0])

    def test_impossible_date_is_reported(self):
        errors = check(FILLED.replace("| 2026-10-20 | 14 |", "| 2026-02-30 | 14 |"))
        self.assertTrue(any("invalid Last reviewed '2026-02-30'" in e for e in errors))

    def test_gap_with_two_consecutive_correct_must_be_deleted(self):
        errors = check(FILLED.replace("| 2026-10-13 | 1 | 0 |", "| 2026-10-13 | 2 | 0 |"))
        self.assertEqual(len(errors), 1)
        self.assertIn("rows reaching 2 are deleted", errors[0])

    def test_session_log_date_format_is_checked(self):
        errors = check(FILLED.replace("| 2026-10-20 | drill |", "| 20.10.2026 | drill |"))
        self.assertEqual(errors, ["Session log: invalid date '20.10.2026' (want YYYY-MM-DD)"])

    def test_row_with_wrong_column_count_is_reported(self):
        errors = check(FILLED.replace("| 2026-10-20 | drill | CQRS | |", "| 2026-10-20 | drill |"))
        self.assertEqual(errors, ["Session log: row ['2026-10-20', 'drill'] must have 4 columns"])

    def test_irregular_spacing_in_topic_names_still_matches(self):
        spaced = FILLED.replace("| 1 | CQRS |", "| 1 | CQRS  Basics |").replace("| CQRS | 2026", "| CQRS Basics | 2026")
        self.assertNotEqual(spaced, FILLED)
        self.assertEqual(check(spaced), [])

    def test_tables_inside_comments_are_ignored(self):
        commented = FILLED.replace("## Strengths\n", "## Strengths\n<!-- | a | b |\n|---|---|\n| x | y | -->\n")
        self.assertEqual(check(commented), [])

    def test_last_session_must_start_with_a_valid_date(self):
        for value in ("yesterday", "2026-02-30 (drill)", "2026-10-200", "drill 2026-10-20"):
            with self.subTest(value=value):
                errors = check(FILLED.replace("2026-10-20 (drill)", value))
                self.assertEqual(
                    errors, [f"Current status: 'Last session' must start with a valid YYYY-MM-DD date, got '{value}'"]
                )

    def test_last_session_must_match_newest_log_row(self):
        errors = check(FILLED.replace("2026-10-20 (drill)", "2026-10-19 (drill)"))
        self.assertEqual(
            errors, ["Current status: 'Last session' is 2026-10-19 but the newest session log row is 2026-10-20"]
        )

    def test_newest_log_row_is_found_in_any_order(self):
        older = "| 2026-10-13 | quiz | CQRS | |"
        for rows in (f"{older}\n{LOG_ROW}", f"{LOG_ROW}\n{older}"):
            with self.subTest(rows=rows):
                self.assertEqual(check(FILLED.replace(LOG_ROW, rows)), [])

    def test_last_session_placeholder_requires_an_empty_log(self):
        started = FILLED.replace("2026-10-20 (drill)", "— none yet —")
        self.assertEqual(
            check(started), ["Current status: 'Last session' is empty but the newest session log row is 2026-10-20"]
        )
        self.assertEqual(check(started.replace(LOG_ROW, "| — | — | — | — |")), [])

    def test_last_session_date_requires_a_log_row(self):
        errors = check(FILLED.replace(LOG_ROW, "| — | — | — | — |"))
        self.assertEqual(errors, ["Current status: 'Last session' is 2026-10-20 but the session log is empty"])

    def test_scheduled_topic_must_be_in_a_tracker(self):
        errors = check(FILLED.replace(SCHEDULE_ROW, f"{SCHEDULE_ROW}\n{SCHEDULE_ROW.replace('CQRS', 'Sagas')}"))
        self.assertEqual(errors, ["Review schedule: topic 'Sagas' is not in any phase tracker"])

    def test_quizzed_topic_must_be_scheduled(self):
        errors = check(FILLED.replace(SCHEDULE_ROW, "| — | — | — | — | — |"))
        self.assertEqual(errors, ["Phase 1 tracker: topic 'CQRS' has Quiz ✅ but no review schedule row"])

    def test_scheduled_topic_may_come_from_an_earlier_phase(self):
        phase_2 = """## Phase 2 tracker

| # | Topic | Concept | Quiz | Kata | Deep Dive |
|---|---|---|---|---|---|
| 1 | Sagas | ⬜ | ⬜ | ⬜ | ⬜ |

**Phase exit review:** ⬜

## Review schedule"""
        self.assertEqual(check(FILLED.replace("## Review schedule", phase_2)), [])

    def test_malformed_tracker_row_is_reported_once(self):
        errors = check(FILLED.replace("| 1 | CQRS | ✅ | ✅ | ✅ | — |", "| 1 | CQRS | ✅ | ✅ |"))
        self.assertEqual(errors, ["Phase 1 tracker: row ['1', 'CQRS', '✅', '✅'] must have 6 columns"])

    def test_malformed_schedule_row_is_reported_once(self):
        errors = check(FILLED.replace(SCHEDULE_ROW, "| CQRS | 2026-10-20 |"))
        self.assertEqual(errors, ["Review schedule: row ['CQRS', '2026-10-20'] must have 5 columns"])

    def test_missing_sections_do_not_trigger_cross_checks(self):
        for name in ("Review schedule", "Session log", "Current status"):
            with self.subTest(name=name):
                errors = check(FILLED.replace(f"## {name}", "## Renamed"))
                self.assertEqual(errors, [f"missing section '## {name}'"])
        self.assertEqual(check(FILLED.replace("## Phase 1 tracker", "## Renamed")), ["missing section '## Phase N tracker'"])


if __name__ == "__main__":
    unittest.main()
