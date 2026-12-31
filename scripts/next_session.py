#!/usr/bin/env python3
"""Select the next learning session from PROGRESS.md.

Usage: python3 scripts/next_session.py --budget S|M|L [--today YYYY-MM-DD] [--file PATH]

Read-only. Prints one JSON object: mode, topic, reason, warmup, due, split, break_action.
Problems go to stderr with exit code 1. Standard library only.
"""

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple, Optional

from check_progress import check, parse_date, split_sections, table_rows

OPEN, DONE = "⬜", "✅"
REVIEW_THRESHOLD = 4
MAX_WARMUP = 3
PAUSE_EXPIRY_DAYS = 7


class Topic(NamedTuple):
    number: str
    name: str
    concept: str
    quiz: str
    kata: str
    deep_dive: str

    @property
    def is_placeholder(self):
        return self.name in ("", "—") or re.fullmatch(r"_\(.*\)_", self.name) is not None


class LogRow(NamedTuple):
    date: datetime.date
    type: str
    topics: str


class Progress(NamedTuple):
    phase: int
    phase_completed: bool  # exit review passed, next phase not started
    topics: list  # of the current phase, in curriculum order
    any_concept_done: bool  # in any phase
    due: list  # topic names, oldest first
    paused: str  # empty if nothing is paused
    log: list
    last_session: Optional[datetime.date]


def first_date(text):
    """Return the first valid YYYY-MM-DD date in text, or None."""
    candidates = map(parse_date, re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", text))
    return next((date for date in candidates if date), None)


def parse_progress(text, today):
    """Read the selection-relevant state from text that already passed check()."""
    sections = split_sections(text)
    errors = []

    trackers = {}
    for name, body in sections.items():
        match = re.fullmatch(r"Phase (\d+) tracker", name)
        if match:
            rows = table_rows(name, body, 6, errors, skip_placeholder=False)
            trackers[int(match.group(1))] = [Topic(*row) for row in rows]
    phase = max(trackers)
    exit_passed = re.search(
        rf"^\*\*Phase exit review:\*\*\s*{DONE}", sections[f"Phase {phase} tracker"], flags=re.MULTILINE
    )

    schedule = [(parse_date(row[3]), row[0]) for row in table_rows("Review schedule", sections["Review schedule"], 5, errors)]
    overdue = sorted((entry for entry in schedule if entry[0] <= today), key=lambda entry: entry[0])

    log = [
        LogRow(parse_date(date), re.sub(r"[\s_-]+", "-", kind.lower()), topics)
        for date, kind, topics, _notes in table_rows("Session log", sections["Session log"], 4, errors)
    ]
    if errors:
        raise ValueError("\n".join(errors))

    paused = re.sub(r"^\s*-{3,}\s*$", "", sections["Paused session"], flags=re.MULTILINE).strip()
    if re.match(r"(none\b|$)", paused.strip("_*.—- "), flags=re.IGNORECASE):
        paused = ""

    status = re.search(r"^- \*\*Last session:\*\*(.*)$", sections["Current status"], flags=re.MULTILINE)
    session_dates = [row.date for row in log]
    if status and first_date(status.group(1)):
        session_dates.append(first_date(status.group(1)))
    return Progress(
        phase=phase,
        phase_completed=exit_passed is not None,
        topics=trackers[phase],
        any_concept_done=any(topic.concept == DONE for topics in trackers.values() for topic in topics),
        due=list(dict.fromkeys(topic for _date, topic in overdue)),
        paused=paused,
        log=log,
        last_session=max(session_dates, default=None),
    )


def concept_ran_on(progress, topic, day):
    """True if the session log has a concept for topic on day ('mixed' sessions of old logs included one)."""
    return any(
        row.date == day
        and row.type in ("concept", "mixed")
        # Compare against the whole cell, because topic names may contain commas themselves.
        and re.search(rf"(?:^|,)\s*{re.escape(topic.name)}\s*(?:,|$)", row.topics, flags=re.IGNORECASE)
        for row in progress.log
    )


def last_was_review(log):
    # Of several rows with the greatest date, the last one is the newest.
    newest = max(enumerate(log), key=lambda item: (item[1].date, item[0]), default=None)
    return newest is not None and newest[1].type == "review"


def paused_topic(progress):
    """Return the one topic the paused entry is about, or None if unclear.

    The output file's slug decides if there is one, because the rest may mention other topics too.
    """

    def words(value):
        return " " + " ".join(re.findall(r"[\w#+]+", value.casefold())) + " "

    slugs = re.findall(r"\d{4}-\d{2}-\d{2}-([\w-]+)", progress.paused)
    text = words(" ".join(slugs) or progress.paused)
    names = [t.name for t in progress.topics if not t.is_placeholder and words(t.name).strip() and words(t.name) in text]
    # 'Event Sourcing' also mentions a topic called 'Event': keep only the most specific names.
    names = [n for n in names if not any(words(n) != words(m) and words(n) in words(m) for m in names)]
    return names[0] if len(names) == 1 else None


def resume_reason(paused, today):
    # A date that starts a file name is when the file was created, so prefer a date of its own.
    started = first_date(re.sub(r"\d{4}-\d{2}-\d{2}-", "", paused)) or first_date(paused)
    if started is None:
        return "A session is paused, but its entry has no date: resume it and check how old it is."
    if (today - started).days > PAUSE_EXPIRY_DAYS:
        return f"The session paused on {started} is older than {PAUSE_EXPIRY_DAYS} days: restart it from the top."
    return f"Resume the session paused on {started} before anything new."


def step(progress, mode, topic, why):
    """Build the choice for one tracker step, pointing to CURRICULUM.md while topics are unnamed."""
    if topic.is_placeholder:
        where = f"topic {topic.number} of phase {progress.phase} in CURRICULUM.md"
        return mode, None, f"{why} The tracker has no topic name yet: use {where}."
    return mode, topic.name, why


def select_retention(progress, budget):
    """Keep finished phases alive. Reviews may repeat here, because there is no new material to block."""
    mode = "review" if progress.due and budget != "S" else "drill"
    return mode, None, (
        f"Phase {progress.phase} is completed; {len(progress.due)} topic(s) due. If CURRICULUM.md has a further phase, "
        f"add '## Phase {progress.phase + 1} tracker' to PROGRESS.md before continuing with new material."
    )


def select_short(progress, today):
    if progress.due:
        return "drill", None, f"{len(progress.due)} topic(s) due for retrieval."
    for topic in progress.topics:
        if topic.concept != OPEN and topic.quiz == OPEN and not concept_ran_on(progress, topic, today):
            return step(progress, "quiz", topic, "The quiz is open and its concept did not run today.")
    next_concept = next((topic for topic in progress.topics if topic.concept == OPEN), None)
    if not progress.any_concept_done and next_concept:
        why = "No concept is completed yet; a concept needs an M or L budget."
        if progress.paused:
            why += " A session is paused: resume it then instead of starting over."
        return step(progress, "concept", next_concept, why)
    return "drill", None, "Nothing is due and no quiz is ready: interleave recent topics."


def select_long(progress, budget, today):
    if len(progress.due) >= REVIEW_THRESHOLD and not last_was_review(progress.log):
        return "review", None, f"{len(progress.due)} topics are due and the last session was not a review."

    topics = progress.topics
    for topic, following in zip(topics, topics[1:]):
        if topic.deep_dive == OPEN and topic.concept != OPEN and following.concept == DONE:
            return step(progress, "deep-dive", topic, "The next topic's concept is completed, so this deep-dive is due.")

    for topic in topics:
        if topic.concept == OPEN:
            return step(progress, "concept", topic, "Next topic without a completed concept.")
        if OPEN not in (topic.quiz, topic.kata):
            continue
        if concept_ran_on(progress, topic, today):
            if budget == "L" and topic.kata == OPEN:
                return step(progress, "kata", topic, "The concept ran today; the quiz has to wait, the kata does not.")
            return "drill", None, f"The concept of '{topic.name}' ran today: consolidate, its next step follows on a later day."
        if topic.quiz == OPEN:
            return step(progress, "quiz", topic, "The quiz is open and its concept did not run today.")
        return step(progress, "kata", topic, "Concept and quiz are settled; the kata is the next open step.")

    # Normally only the last topic's deep-dive is left here. Taking any open one keeps a deep-dive
    # reachable whose following concept is not scheduled.
    for topic in topics:
        if topic.deep_dive == OPEN:
            return step(progress, "deep-dive", topic, "Only deep-dives are left in this phase.")
    return "phase-exit", None, f"All scheduled steps of phase {progress.phase} are completed."


def break_action(last_session, today):
    days = (today - last_session).days if last_session else 0
    if days < 14:
        return "none"
    if days <= 28:
        return "diagnostic"
    return "review-last-3" if days <= 84 else "phase-exit"


def next_session(text, budget, today):
    """Return the selected session as a JSON-serialisable dict. Expects text that passes check()."""
    progress = parse_progress(text, today)
    if progress.paused and budget != "S":
        mode, topic, reason = "resume", paused_topic(progress), resume_reason(progress.paused, today)
    elif progress.phase_completed:
        mode, topic, reason = select_retention(progress, budget)
    elif budget == "S":
        mode, topic, reason = select_short(progress, today)
    else:
        mode, topic, reason = select_long(progress, budget, today)

    warmup = []
    if mode not in ("drill", "review", "phase-exit"):  # these are retrieval sessions already
        warmup = [name for name in progress.due if mode != "quiz" or name != topic][:MAX_WARMUP]
    return {
        "mode": mode,
        "topic": topic,
        "reason": reason,
        "warmup": warmup,
        "due": progress.due,
        "split": budget == "M" and mode in ("kata", "deep-dive"),
        "break_action": break_action(progress.last_session, today),
    }


def date_argument(value):
    date = parse_date(value)
    if date is None:
        raise argparse.ArgumentTypeError(f"invalid date '{value}' (want YYYY-MM-DD)")
    return date


def main(argv):
    parser = argparse.ArgumentParser(description="Select the next learning session from PROGRESS.md.")
    parser.add_argument("--budget", required=True, choices=["S", "M", "L"])
    parser.add_argument("--today", type=date_argument, default=datetime.date.today(), metavar="YYYY-MM-DD")
    parser.add_argument("--file", type=Path, default=Path(__file__).resolve().parent.parent / "PROGRESS.md")
    args = parser.parse_args(argv[1:])

    try:
        text = args.file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"cannot read {args.file}: {exc}", file=sys.stderr)
        return 1
    errors = check(text)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(json.dumps(next_session(text, args.budget, args.today), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
