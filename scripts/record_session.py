#!/usr/bin/env python3
"""Record one finished session in PROGRESS.md.

Usage: python3 scripts/record_session.py [--today YYYY-MM-DD] [--file path/to/PROGRESS.md] < session.json

Input: {"type": "drill", "topics": ["CQRS"],
        "answers": [{"topic": "CQRS", "result": "wrong", "confident": true, "gap": "read model sync"}],
        "completed": [{"topic": "CQRS", "step": "quiz"}],
        "notes": "", "next": "Quiz: Event Sourcing"}

Prints what changed. On any problem it prints every error to stderr, exits 1 and leaves the file untouched.
"""

import argparse
import datetime
import os
import re
import shutil
import sys
import tempfile
from collections import namedtuple
from pathlib import Path

import progress_rules as rules
from check_progress import check, parse_date, split_sections, table_rows

COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
SCHEDULE, GAPS, STRENGTHS, LOG = "Review schedule", "Gap tracker", "Strengths", "Session log"
TABLE_COLUMNS = {SCHEDULE: 5, GAPS: 5, LOG: 4}
GAP_PLACEHOLDER = ["—", "—", "—", "0", "0"]

Row = namedtuple("Row", "start end cells spans")  # offsets into the text; spans: (start, end) of each cell


class Document:
    """The text of PROGRESS.md with targeted edits. Everything outside an edited value keeps its bytes."""

    def __init__(self, text):
        self.text = text
        self.eol = "\r\n" if "\r\n" in text else "\n"
        self.trackers = [name for name in split_sections(text) if re.fullmatch(r"Phase \d+ tracker", name)]

    def _masked(self):
        """The text with comments blanked out, so offsets stay valid but their content is never matched."""
        return COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), self.text)

    def _body(self, section, masked):
        matches = re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", masked, flags=re.MULTILINE | re.DOTALL)
        spans = [m.span(2) for m in matches if m.group(1).strip() == section]
        if not spans:
            raise ValueError(f"cannot locate section '## {section}'")
        return spans[-1]  # split_sections also lets the last one win

    def _table(self, section):
        masked = self._masked()
        rows = []
        for line in re.compile(r"^[^\S\n]*(\|[^\n]*)", re.MULTILINE).finditer(masked, *self._body(section, masked)):
            content = line.group(1).rstrip()
            start = line.start(1)
            position = start + len(content) - len(content.lstrip("|"))
            spans = []
            for part in content.strip("|").split("|"):
                spans.append((position, position + len(part)))
                position += len(part) + 1
            cells = [" ".join(COMMENT.sub("", self.text[a:b]).split()) for a, b in spans]
            rows.append(Row(start, start + len(content), cells, spans))
        return rows

    def rows(self, section):
        """(index, cells) of every real data row; the index addresses the row in set_cell and delete."""
        rows = enumerate(self._table(section))
        return [(i, row.cells) for i, row in rows if i >= 2 and not set(row.cells) <= {"—", "0"}]

    def problems(self):
        """Report tables that would be edited differently from how check_progress.py reads them."""
        errors = []
        sections = split_sections(self.text)
        for section, columns in {**dict.fromkeys(self.trackers, 6), **TABLE_COLUMNS}.items():
            table = self._table(section)
            if len(table) < 2 or not all(re.fullmatch(r":?-+:?", c) for c in table[1].cells):
                errors.append(f"{section}: no table with header and separator row")
                continue
            expected = [[" ".join(c.split()) for c in row] for row in table_rows(section, sections[section], columns, [])]
            if [cells for _, cells in self.rows(section)] != expected:
                errors.append(f"{section}: cannot edit the table safely, move HTML comments out of it")
        return errors

    def _replace(self, start, end, value):
        """Replace a span; comments inside it are moved behind the new value instead of being lost."""
        kept = "".join(f" {comment}" for comment in COMMENT.findall(self.text[start:end]))
        self.text = self.text[:start] + value + kept + self.text[end:]

    def _insert_below(self, position, line):
        """Insert a line below the one containing position, never inside a comment that starts there."""
        newline = self.text.find("\n", position)
        for comment in COMMENT.finditer(self.text):
            if comment.start() < newline < comment.end():
                newline = self.text.find("\n", comment.end())
        if newline == -1:
            self.text += self.eol + line
        else:
            self.text = self.text[: newline + 1] + line + self.eol + self.text[newline + 1 :]

    def set_cell(self, section, index, column, value):
        start, end = self._table(section)[index].spans[column]
        visible = self._masked()[start:end]
        start += len(visible) - len(visible.lstrip())
        self._replace(start, start + len(visible.strip()), value)

    def delete(self, section, index):
        row = self._table(section)[index]
        self._replace(row.start, row.end, "")
        start = self.text.rfind("\n", 0, row.start) + 1
        end = self.text.find("\n", row.start) + 1 or len(self.text)
        if not self.text[start:end].strip():
            self.text = self.text[:start] + self.text[end:]

    def append(self, section, cells):
        """Add a row at the bottom of the table, dropping empty-table placeholder rows."""
        real = {index for index, _ in self.rows(section)}
        for index in reversed(range(2, len(self._table(section)))):
            if index not in real:
                self.delete(section, index)
        line = "|" + "".join(f" {value} |" if value else " |" for value in cells)
        self._insert_below(self._table(section)[-1].end, line)

    def _status_span(self, field):
        masked = self._masked()
        pattern = re.compile(rf"^- \*\*{re.escape(field)}:\*\*([^\n]*)", re.MULTILINE)
        matches = list(pattern.finditer(masked, *self._body("Current status", masked)))
        if not matches:
            raise ValueError(f"cannot locate status field '{field}'")
        return matches[-1].start(1), matches[-1].start(1) + len(matches[-1].group(1).rstrip())

    def status(self, field):
        start, end = self._status_span(field)
        return COMMENT.sub("", self.text[start:end]).strip()

    def set_status(self, field, value):
        self._replace(*self._status_span(field), f" {value}")

    def _strength_items(self):
        masked = self._masked()
        pattern = re.compile(r"^[ \t]*[-*+] [^\n]*(?:\n[ \t]+[^\s][^\n]*)*", re.MULTILINE)
        return list(pattern.finditer(masked, *self._body(STRENGTHS, masked)))

    def strengths(self, known):
        """Topics already listed; tolerates hand-written entries such as '- **CQRS** — 2026-10-20'."""
        found = set()
        for item in self._strength_items():
            text = re.sub(r"[*_`]", "", item.group().strip()[2:]).strip()
            matches = [t for t in known if re.match(re.escape(re.sub(r"[*_`]", "", t)) + r"\s*($|[(\[,;:—–-])", text)]
            if matches:
                found.add(max(matches, key=len))
        return found

    def add_strength(self, entry):
        masked = self._masked()
        start, end = self._body(STRENGTHS, masked)
        placeholder = re.compile(r"^_None( yet)?\._", re.MULTILINE).search(masked, start, end)
        items = self._strength_items()
        if placeholder:
            self._replace(*placeholder.span(), entry)
        elif items:
            self._insert_below(items[-1].end(), entry)
        else:
            self._insert_below(start - 1, self.eol + entry)


def update_schedule(doc, session, topic, today, concept_today):
    results = [a["result"] for a in session["answers"] if a["topic"] == topic]
    result = rules.worst(results) if results else None
    row = next(((i, cells) for i, cells in doc.rows(SCHEDULE) if cells[0] == topic), None)
    if row is None:
        if not any(c["topic"] == topic and c["step"] == "quiz" for c in session["completed"]):
            return [f"{topic}: not in review schedule (quiz not completed), answers only affect gaps"] if results else []
        interval = rules.first_interval(result, concept_today)
        due = today + datetime.timedelta(days=interval)
        doc.append(SCHEDULE, [topic, str(today), str(interval), str(due), ""])
        return [f"{topic}: added to review schedule, interval {interval} days, next review {due}"]
    if result is None:
        return []
    index, (_, _, old, due, _) = row
    interval = rules.next_interval(int(old), parse_date(due) <= today, result)
    if interval is None:
        return [f"{topic}: not due until {due}, schedule unchanged"]
    due = today + datetime.timedelta(days=interval)
    for column, value in enumerate((today, interval, due), start=1):
        doc.set_cell(SCHEDULE, index, column, str(value))
    return [f"{topic}: interval {old} → {interval} days, next review {due}"]


def update_gaps(doc, session, today, logged_today):
    summary, answered, matched = [], {}, set()
    for answer in session["answers"]:
        if answer["gap"]:
            answered.setdefault((answer["topic"], answer["gap"]), []).append(answer)
    for index, (topic, text, _, consecutive, since) in reversed(doc.rows(GAPS)):  # bottom up: deletions shift rows
        key = (topic, rules.base_gap(text))
        if key not in answered:
            if session["type"] in rules.REVIEW_TYPES:
                doc.set_cell(GAPS, index, 4, str(int(since) + 1))
            continue
        matched.add(key)
        count = rules.next_consecutive(
            int(consecutive), rules.worst([a["result"] for a in answered[key]]), topic in logged_today
        )
        if count >= 2:
            doc.delete(GAPS, index)
            summary.append(f"{topic}: gap closed: {key[1]}")
            continue
        if any(a["confident"] for a in answered[key]) and key[1] == text:
            doc.set_cell(GAPS, index, 1, text + rules.CONFIDENT_MARK)
        doc.set_cell(GAPS, index, 3, str(count))
        doc.set_cell(GAPS, index, 4, "0")
        summary.append(f"{topic}: gap addressed, consecutive correct {count}: {key[1]}")
    for (topic, gap), answers in answered.items():
        if (topic, gap) not in matched:
            text = gap + (rules.CONFIDENT_MARK if any(a["confident"] for a in answers) else "")
            doc.append(GAPS, [topic, text, str(today), "0", "0"])
            summary.append(f"{topic}: gap added: {text}")
    if not doc.rows(GAPS):
        doc.append(GAPS, GAP_PLACEHOLDER)
    return summary


def apply_session(doc, session, today):
    """Apply a validated session to doc and return the summary lines."""
    tracker = {cells[1]: (name, i) for name in doc.trackers for i, cells in doc.rows(name)}
    log = [(cells[0], cells[1], rules.log_topics(cells[2], tracker)) for _, cells in doc.rows(LOG)]
    logged_today = {topic for day, _, topics in log if day == str(today) for topic in topics}
    # Later concept rows may name a topic only because it was a warm-up, so its first concept row counts.
    concept_day = {c["topic"]: str(today) for c in session["completed"] if c["step"] == "concept"}
    for day, kind, topics in log:
        if kind.lower().startswith("concept"):
            for topic in topics:
                concept_day[topic] = min(day, concept_day.get(topic, day))

    topics = ", ".join(session["topics"])
    summary = [f"Recorded {session['type']} on {today}: {topics}"]
    for entry in session["completed"]:
        doc.set_cell(*tracker[entry["topic"]], 2 + rules.STEPS.index(entry["step"]), "✅")
        summary.append(f"{entry['topic']}: {entry['step']} ✅")
    for topic in session["topics"]:
        summary += update_schedule(doc, session, topic, today, concept_day.get(topic) == str(today))
    summary += update_gaps(doc, session, today, logged_today)

    intervals = {cells[0]: int(cells[2]) for _, cells in doc.rows(SCHEDULE)}
    marks = {cells[1]: cells[2:] for name in doc.trackers for _, cells in doc.rows(name)}
    for topic in session["topics"]:
        mastered = "⬜" not in marks[topic] and intervals.get(topic, 0) >= rules.MASTERY_INTERVAL
        if mastered and topic not in doc.strengths(tracker):
            doc.add_strength(f"- {topic} ({today})")
            summary.append(f"{topic}: mastered, added to Strengths")

    doc.append(LOG, [str(today), session["type"], topics, session["notes"]])
    doc.set_status("Last session", f"{today} ({session['type']})")
    doc.set_status("Next session", session["next"])
    return summary


def validate_state(doc, session, today, errors):
    """Check the session and date against the current content of doc."""
    marks = {}
    for name in doc.trackers:
        for _, cells in doc.rows(name):
            marks.setdefault(cells[1], []).append(dict(zip(rules.STEPS, cells[2:])))
    if session:
        gaps = {(cells[0], rules.base_gap(cells[1])) for _, cells in doc.rows(GAPS)}
        rules.validate_session(session, marks, gaps, errors)
        scheduled = [cells[0] for _, cells in doc.rows(SCHEDULE)]
        errors += [
            f"Review schedule: '{topic}' has more than one row"
            for topic in session["topics"] or []
            if scheduled.count(topic) > 1
        ]
    dates = [parse_date(cells[0]) for _, cells in doc.rows(LOG)] + [parse_date(doc.status("Last session")[:10])]
    newest = max((date for date in dates if date), default=None)
    if today and newest and today < newest:
        errors.append(f"--today {today} is earlier than the last recorded session ({newest})")


def write_atomically(path, data):
    """Replace path in one step so an interruption never leaves a half-written file; keeps the file mode."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def check_text(text):
    return check(text.replace("\r\n", "\n"))


def record(path, raw, today_value):
    """Record the session in path. Returns (summary, errors); the file only changes if errors is empty."""
    errors = []
    today = datetime.date.today() if today_value is None else parse_date(today_value)
    if today is None:
        errors.append(f"--today: invalid date '{today_value}' (want YYYY-MM-DD)")
    session = rules.parse_session(raw, errors)
    text = path.read_bytes().decode("utf-8")
    state_errors = [f"{path.name}: {error}" for error in check_text(text)]
    doc = Document(text)
    if not state_errors:
        state_errors = [f"{path.name}: {error}" for error in doc.problems()]
    errors += state_errors
    if not state_errors:
        validate_state(doc, session, today, errors)
    if errors:
        return [], errors
    summary = apply_session(doc, session, today)
    errors = [f"refusing to write an invalid file: {error}" for error in check_text(doc.text) + doc.problems()]
    if not errors:
        write_atomically(path, doc.text.encode("utf-8"))
    return summary, errors


def main(argv, stdin):
    parser = argparse.ArgumentParser(description="Record one finished session (JSON on stdin) in PROGRESS.md.")
    parser.add_argument("--today", metavar="YYYY-MM-DD", help="date of the session (default: current date)")
    parser.add_argument("--file", type=Path, default=Path(__file__).resolve().parent.parent / "PROGRESS.md")
    args = parser.parse_args(argv[1:])
    try:
        summary, errors = record(args.file.resolve(), stdin.read(), args.today)
    except (OSError, ValueError) as exc:
        summary, errors = [], [f"cannot record session in {args.file}: {exc}"]
    print("\n".join(errors or summary), file=sys.stderr if errors else sys.stdout)
    return 1 if errors else 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv, sys.stdin))
