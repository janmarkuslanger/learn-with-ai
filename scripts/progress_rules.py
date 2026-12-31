"""Pure rules for recording a session: input validation, SRS intervals, gap counters.

Nothing in here reads or writes files or knows about Markdown layout; see record_session.py for that.
"""

import json
import re

TYPES = ("concept", "quiz", "kata", "deep-dive", "drill", "review", "phase-exit")
REVIEW_TYPES = ("review", "phase-exit")
STEPS = ("concept", "quiz", "kata", "deep-dive")
RESULTS = ("knew", "unsure", "guessed", "wrong")  # best to worst
FAILED = ("guessed", "wrong")
CONFIDENT_MARK = " (confident error)"
RESET_INTERVAL = 3
START_INTERVAL = 7
MASTERY_INTERVAL = 28


def one_line(value):
    """Collapse whitespace and defuse comment openers, which would hide the rest of the file."""
    return " ".join(value.split()).replace("<!--", "&lt;!--")


def cell(value):
    """Make value safe for a table cell. '|' becomes '¦' because check_progress.py knows no escaped pipes."""
    return re.sub(r"\\?\|", "¦", one_line(value))


def base_gap(gap):
    """Gap text without a trailing '(confident error)'."""
    return re.sub(r"(\s*\(confident error\))+$", "", gap)


def worst(results):
    return max(results, key=RESULTS.index)


def log_topics(text, known):
    """Known topics named in a log cell. Longest match first, so a comma inside a topic name is no separator."""
    found = set()
    while text:
        matches = [t for t in known if re.match(re.escape(t) + r"\s*(,|$)", text)]
        topic = max(matches, key=len, default=None)
        if topic:
            found.add(topic)
        rest = text[len(topic) :] if topic else text
        text = rest.partition(",")[2].strip()
    return found


# --- SRS and gap transitions ---


def first_interval(result, concept_today):
    """Interval of a topic entering the schedule; result is None when its quiz had no recorded answers."""
    return RESET_INTERVAL if concept_today or result in FAILED else START_INTERVAL


def next_interval(interval, due, result):
    """Interval counted from today, or None if the schedule row stays as it is."""
    if result in FAILED:
        return RESET_INTERVAL
    if not due:
        return None
    return max(interval * 2, START_INTERVAL) if result == "knew" else interval


def next_consecutive(consecutive, result, topic_logged_today):
    """'Consecutive correct' after an answer; at most one increment per topic and day. 2 means delete the row."""
    if result != "knew":
        return 0
    return consecutive if topic_logged_today else consecutive + 1


# --- Input validation ---


def _unique_keys(pairs):
    keys = [key for key, _ in pairs]
    repeated = sorted({key for key in keys if keys.count(key) > 1})
    if repeated:
        raise ValueError(f"repeated key(s) {', '.join(repeated)}")
    return dict(pairs)


def _fields(where, value, required, optional, errors):
    """Return the well-typed fields of an object; report unknown, missing and mistyped ones."""
    if not isinstance(value, dict):
        errors.append(f"{where}: must be an object")
        return {}
    types = {**required, **optional}
    errors += [f"{where}: unknown key '{key}'" for key in value if key not in types]
    errors += [f"{where}: missing key '{key}'" for key in required if key not in value]
    names = {str: "a string", list: "a list", bool: "true or false"}
    errors += [
        f"{where}: '{key}' must be {names[types[key]]}"
        for key in value
        if key in types and not isinstance(value[key], types[key])
    ]
    return {key: value[key] for key in value if key in types and isinstance(value[key], types[key])}


def _choice(where, fields, key, allowed, errors):
    value = fields.get(key)
    if value is not None and value not in allowed:
        errors.append(f"{where}: invalid {key} '{value}' (allowed: {', '.join(allowed)})")
        return None
    return value


def _text(where, fields, key, clean, errors):
    value = fields.get(key)
    if value is None:
        return None
    value = clean(value)
    if not value:
        errors.append(f"{where}: '{key}' must not be empty")
    return value or None


def _parse_topics(values, errors):
    if any(not isinstance(value, str) or not value.strip() for value in values):
        errors.append("input: 'topics' must contain only non-empty strings")
        return None
    topics = [cell(value) for value in values]
    if not topics:
        errors.append("input: 'topics' must not be empty")
    errors += [f"input: duplicate topic '{topic}'" for topic in dict.fromkeys(topics) if topics.count(topic) > 1]
    return topics


def _parse_answer(where, value, errors):
    fields = _fields(where, value, {"topic": str, "result": str}, {"confident": bool, "gap": str}, errors)
    result = _choice(where, fields, "result", RESULTS, errors)
    confident = fields.get("confident", False)
    if confident and result not in (None, "wrong"):
        errors.append(f"{where}: 'confident' is only allowed with result 'wrong'")
    gap = base_gap(cell(fields.get("gap", "")))
    if result in FAILED and not gap and ("gap" not in value or "gap" in fields):
        errors.append(f"{where}: 'gap' is required for result '{result}'")
    return {
        "where": where,
        "topic": _text(where, fields, "topic", cell, errors),
        "result": result,
        "confident": confident,
        "gap": gap,
    }


def _parse_completed(where, value, errors):
    fields = _fields(where, value, {"topic": str, "step": str}, {}, errors)
    step = _choice(where, fields, "step", STEPS, errors)
    return {"where": where, "topic": _text(where, fields, "topic", cell, errors), "step": step}


def parse_session(raw, errors):
    """Parse the JSON input. Broken values are reported and become None so that validation can go on."""
    try:
        data = json.loads(raw, object_pairs_hook=_unique_keys)
    except ValueError as exc:
        errors.append(f"input: invalid JSON: {exc}")
        return None
    required = {"type": str, "topics": list, "next": str}
    fields = _fields("input", data, required, {"answers": list, "completed": list, "notes": str}, errors)
    session = {
        "type": _choice("input", fields, "type", TYPES, errors),
        "topics": _parse_topics(fields["topics"], errors) if "topics" in fields else None,
        "answers": [_parse_answer(f"answers[{i}]", a, errors) for i, a in enumerate(fields.get("answers", []))],
        "completed": [_parse_completed(f"completed[{i}]", c, errors) for i, c in enumerate(fields.get("completed", []))],
        "notes": cell(fields.get("notes", "")),
        "next": _text("input", fields, "next", one_line, errors),
    }
    if session["type"] == "phase-exit" and session["completed"]:
        errors.append("input: 'completed' must be empty for type 'phase-exit' (phase transitions are manual)")
    return session


def validate_session(session, marks, gaps, errors):
    """Check a parsed session against the current state.

    marks: topic -> list of {step: mark}, one entry per tracker row with that name.
    gaps: set of (topic, gap text without the confident mark).
    """
    topics, answers, completed = session["topics"], session["answers"], session["completed"]
    mentioned = dict.fromkeys((topics or []) + [entry["topic"] for entry in answers + completed if entry["topic"]])
    for topic in mentioned:
        if topic not in marks:
            errors.append(f"input: unknown topic '{topic}' (not in any phase tracker)")
        elif len(marks[topic]) > 1:
            errors.append(f"input: topic '{topic}' has {len(marks[topic])} tracker rows; make the names unique first")
        if topics is not None and topic not in topics:
            errors.append(f"input: topic '{topic}' is used but missing from 'topics'")

    named = gaps | {(a["topic"], a["gap"]) for a in answers if a["result"] in FAILED}
    errors += [
        f"{a['where']}: '{a['topic']}' has no gap '{a['gap']}' (only guessed/wrong answers open a new one)"
        for a in answers
        if a["gap"] and a["result"] and a["topic"] in marks and (a["topic"], a["gap"]) not in named
    ]

    steps = [(c["topic"], c["step"]) for c in completed]
    for i, (topic, step) in enumerate(steps):
        if step is None or len(marks.get(topic, [])) != 1:
            continue
        where, row = completed[i]["where"], marks[topic][0]
        if steps.index((topic, step)) != i:
            errors.append(f"{where}: duplicate entry for '{topic}' {step}")
        elif row[step] == "—":
            errors.append(f"{where}: '{topic}' {step} is not scheduled (—); change the tracker first")
        elif step == "quiz" and row["concept"] == "⬜" and (topic, "concept") not in steps:
            errors.append(f"{where}: '{topic}' quiz cannot be completed before its concept")
