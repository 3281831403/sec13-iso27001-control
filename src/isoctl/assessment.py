"""ISO 27001 control implementation review.

An assessment names one Annex A control, the maturity level reached, the date the
evidence was collected, the owner and a note.  Levels run from nought, not
implemented, to five, fully embedded; the review compares each level with the
target, classifies the shortfall as major or minor, and sets a corrective due date
of thirty days for a major finding and ninety for a minor one.  Evidence must fall
inside the twelve months before the audit and must not be dated after it, while a
level of nought may carry no evidence at all.  Themes roll up to their weakest
control and the walk is parse, evidence, classify, corrective and report.
"""

from __future__ import annotations

import datetime
import re

ERROR = "invalid control assessment"
STAGES = ("parse", "evidence", "classify", "corrective", "report")
THEMES = {
    "5": "organizational",
    "6": "people",
    "7": "physical",
    "8": "technological",
}
MAX_LEVEL = 5
MIN_LEVEL = 0
WINDOW_DAYS = 365
MAJOR_DAYS = 30
MINOR_DAYS = 90
MAX_ASSESSMENTS = 24
NONCONFORMITIES = ("major", "minor", "conforming")
OWNER_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{1,15}")
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


def _text(value, limit):
    try:
        text = str(value).encode("ascii").decode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError(ERROR) from exc
    if not 1 <= len(text) <= limit:
        raise ValueError(ERROR)
    return text


def _date(value):
    text = _text(value, 10)
    if not DATE_PATTERN.fullmatch(text):
        raise ValueError(ERROR)
    try:
        return datetime.date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(ERROR) from exc


def _level(value):
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(ERROR)
    if not MIN_LEVEL <= value <= MAX_LEVEL:
        raise ValueError(ERROR)
    return value


def profile():
    """Report the maturity scale, the themes and the deadlines."""
    return {
        "stages": list(STAGES),
        "themes": dict(THEMES),
        "max_level": MAX_LEVEL,
        "window_days": WINDOW_DAYS,
        "major_days": MAJOR_DAYS,
        "minor_days": MINOR_DAYS,
        "max_assessments": MAX_ASSESSMENTS,
    }


def normalize_control(text):
    """Fold one Annex A reference into its dotted form."""
    body = _text(text, 16).strip().lower()
    parts = [part for part in re.split(r"[.\s_-]+", body) if part]
    if len(parts) == 3 and parts[0] == "a":
        parts = parts[1:]
    if len(parts) != 2:
        raise ValueError(ERROR)
    chapter, number = parts
    if not chapter.isdigit() or not number.isdigit():
        raise ValueError(ERROR)
    if not 5 <= int(chapter) <= 8:
        raise ValueError(ERROR)
    return "a.%d.%d" % (int(chapter), int(number))


def parse_assessment(text):
    """Read one control assessment."""
    parts = _text(text, 400).split("|")
    if len(parts) != 5:
        raise ValueError(ERROR)
    control, level, evidence, owner, note = parts
    control = normalize_control(control)
    if not level.isdigit():
        raise ValueError(ERROR)
    value = int(level)
    if not MIN_LEVEL <= value <= MAX_LEVEL:
        raise ValueError(ERROR)
    if not OWNER_PATTERN.fullmatch(owner):
        raise ValueError(ERROR)
    if len(note) > 160:
        raise ValueError(ERROR)
    collected = _date(evidence) if evidence else None
    return {
        "control": control,
        "level": value,
        "evidence": collected,
        "owner": owner,
        "note": note.strip(),
    }


def check_evidence(level, evidence_date, audit_date):
    """Check that the evidence behind one level is current."""
    result = {"state": "ok", "reason": "", "days": 0}
    _level(level)
    audit = _date(audit_date)
    if not evidence_date:
        if level == 0:
            return result
        result.update(state="rejected", reason="missing_evidence")
        return result
    moment = _date(evidence_date)
    days = (audit - moment).days
    if days < 0:
        result.update(state="rejected", reason="evidence_in_future")
        return result
    if days > WINDOW_DAYS:
        result.update(state="rejected", reason="evidence_stale")
        return result
    result.update(days=days)
    return result


def classify(level, target):
    """Classify one maturity level against its target."""
    _level(level)
    _level(target)
    gap = target - level
    if gap >= 2:
        return {"state": "ok", "nc": "major", "gap": gap}
    if gap == 1:
        return {"state": "ok", "nc": "minor", "gap": gap}
    return {"state": "ok", "nc": "conforming", "gap": 0}


def corrective_due(nc, audit_date):
    """Set the corrective due date for one finding."""
    if nc not in NONCONFORMITIES:
        raise ValueError(ERROR)
    audit = _date(audit_date)
    days = MAJOR_DAYS if nc == "major" else MINOR_DAYS
    if nc == "conforming":
        return {"state": "ok", "due": "", "days": 0}
    return {
        "state": "ok",
        "due": (audit + datetime.timedelta(days=days)).isoformat(),
        "days": days,
    }


def rollup(assessments):
    """Roll control levels up to their themes by the weakest control."""
    if not isinstance(assessments, (list, tuple)) or not assessments:
        raise ValueError(ERROR)
    buckets = {}
    for item in assessments:
        if not isinstance(item, dict):
            raise ValueError(ERROR)
        control = item.get("control")
        if not isinstance(control, str):
            raise ValueError(ERROR)
        level = item.get("level")
        _level(level)
        chapter = normalize_control(control).split(".")[1]
        if chapter not in THEMES:
            raise ValueError(ERROR)
        buckets.setdefault(THEMES[chapter], []).append(level)
    themes = {}
    for name in sorted(buckets):
        levels = buckets[name]
        themes[name] = min(levels)
    overall = min(themes.values())
    return {"state": "ok", "themes": themes, "overall": overall}


def _reject(result, stage, reason):
    result["state"] = "rejected"
    result["stage"] = stage
    result["reason"] = reason
    result["stages"] = list(STAGES[: STAGES.index(stage) + 1])
    result["themes"] = {}
    result["findings"] = {}
    result["due"] = {}
    result["verdict"] = ""
    return result


def run_control_review(document):
    """Walk parse, evidence, classify, corrective and report for one review."""
    result = {
        "state": "rejected",
        "stage": "parse",
        "reason": "",
        "stages": [],
        "themes": {},
        "findings": {},
        "due": {},
        "verdict": "",
    }
    if not isinstance(document, dict) or set(document) != {
        "assessments",
        "target",
        "audit_date",
    }:
        return _reject(result, "parse", "malformed_document")
    records = document["assessments"]
    if not isinstance(records, (list, tuple)) or not 1 <= len(records) <= MAX_ASSESSMENTS:
        return _reject(result, "parse", "malformed_assessment")
    parsed = []
    seen = []
    for item in records:
        try:
            record = parse_assessment(item)
        except (TypeError, ValueError):
            return _reject(result, "parse", "malformed_assessment")
        if record["control"] in seen:
            return _reject(result, "parse", "repeated_control")
        seen.append(record["control"])
        parsed.append(record)
    for record in parsed:
        try:
            verdict = check_evidence(
                record["level"],
                record["evidence"].isoformat() if record["evidence"] else "",
                document["audit_date"],
            )
        except (TypeError, ValueError):
            return _reject(result, "evidence", "malformed_evidence")
        if verdict["state"] != "ok":
            return _reject(result, "evidence", verdict["reason"])
    findings = {}
    due = {}
    try:
        target = _level(document["target"])
        for record in parsed:
            outcome = classify(record["level"], target)
            findings[record["control"]] = outcome["nc"]
            schedule = corrective_due(outcome["nc"], document["audit_date"])
            if schedule["due"]:
                due[record["control"]] = schedule["due"]
    except (TypeError, ValueError):
        return _reject(result, "classify", "malformed_target")
    rolled = rollup(parsed)
    severities = list(findings.values())
    if "major" in severities:
        verdict = "fail"
    elif "minor" in severities:
        verdict = "conditional"
    else:
        verdict = "pass"
    result.update(
        state="accepted",
        stage="report",
        stages=list(STAGES),
        themes=dict(rolled["themes"]),
        overall=rolled["overall"],
        findings=findings,
        due=due,
        verdict=verdict,
    )
    return result
