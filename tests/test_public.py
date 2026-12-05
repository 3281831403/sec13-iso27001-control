"""Public smoke tests for the ISO 27001 control review."""

from __future__ import annotations

import pytest

from isoctl import (
    MAJOR_DAYS,
    MAX_LEVEL,
    MINOR_DAYS,
    THEMES,
    WINDOW_DAYS,
    STAGES,
    check_evidence,
    classify,
    corrective_due,
    normalize_control,
    parse_assessment,
    profile,
    rollup,
    run_control_review,
)

AUDIT = "2026-06-01"
ASSESSMENTS = [
    "A.8.16|4|2026-01-15|ops-team|monitoring in place",
    "A.8.8|2|2026-03-01|ops-team|backup review",
    "A.5.7|3|2026-02-01|sec-team|threat intel feed",
    "A.7.4|1|2026-01-20|fac-team|perimeter review",
]


def _doc(**over):
    base = {"assessments": list(ASSESSMENTS), "target": 3, "audit_date": AUDIT}
    base.update(over)
    return base


def test_profile_and_reference_matrix():
    front = profile()
    assert front["stages"] == list(STAGES)
    assert front["themes"] == THEMES
    assert front["max_level"] == MAX_LEVEL
    assert front["window_days"] == WINDOW_DAYS
    assert front["major_days"] == MAJOR_DAYS
    assert front["minor_days"] == MINOR_DAYS
    assert normalize_control("A.8.16") == "a.8.16"
    assert normalize_control("8.16") == "a.8.16"
    assert normalize_control("A 8 16") == "a.8.16"
    assert normalize_control("a-8-16") == "a.8.16"
    assert normalize_control(" 5_7 ") == "a.5.7"
    with pytest.raises(ValueError):
        normalize_control("9.1")
    with pytest.raises(ValueError):
        normalize_control("A.4.1")
    with pytest.raises(ValueError):
        normalize_control("8.16.1")
    with pytest.raises(ValueError):
        normalize_control("8")
    with pytest.raises(ValueError):
        normalize_control("A.b.16")


def test_assessment_shape():
    record = parse_assessment("A.8.16|4|2026-01-15|ops-team|monitoring in place")
    assert record["control"] == "a.8.16"
    assert record["level"] == 4
    assert record["evidence"].isoformat() == "2026-01-15"
    assert record["owner"] == "ops-team"
    assert record["note"] == "monitoring in place"
    assert parse_assessment("A.8.16|0||ops-team|")["evidence"] is None
    with pytest.raises(ValueError):
        parse_assessment("A.8.16|6|2026-01-15|ops-team|")
    with pytest.raises(ValueError):
        parse_assessment("A.8.16|x|2026-01-15|ops-team|")
    with pytest.raises(ValueError):
        parse_assessment("A.8.16|4|2026-01-15|Ops Team|")
    with pytest.raises(ValueError):
        parse_assessment("A.8.16|4|2026-01-15|ops-team")
    with pytest.raises(ValueError):
        parse_assessment("A.8.16|4|2026-13-15|ops-team|")


def test_evidence_window_and_level_zero():
    assert check_evidence(0, "", AUDIT)["state"] == "ok"
    assert check_evidence(2, "", AUDIT)["reason"] == "missing_evidence"
    assert check_evidence(2, "2026-01-15", AUDIT)["state"] == "ok"
    assert check_evidence(2, "2026-01-15", AUDIT)["days"] == 137
    assert check_evidence(2, "2025-06-01", AUDIT)["state"] == "ok"
    assert check_evidence(2, "2025-05-31", AUDIT)["reason"] == "evidence_stale"
    assert check_evidence(2, "2026-07-01", AUDIT)["reason"] == "evidence_in_future"
    with pytest.raises(ValueError):
        check_evidence(6, "2026-01-15", AUDIT)


def test_classification_and_corrective_dates():
    assert classify(1, 3)["nc"] == "major"
    assert classify(0, 3)["nc"] == "major"
    assert classify(2, 3)["nc"] == "minor"
    assert classify(3, 3)["nc"] == "conforming"
    assert classify(4, 3)["nc"] == "conforming"
    assert classify(1, 3)["gap"] == 2
    assert classify(2, 3)["gap"] == 1
    assert corrective_due("major", AUDIT)["days"] == MAJOR_DAYS
    assert corrective_due("major", AUDIT)["due"] == "2026-07-01"
    assert corrective_due("minor", AUDIT)["days"] == MINOR_DAYS
    assert corrective_due("minor", AUDIT)["due"] == "2026-08-30"
    assert corrective_due("conforming", AUDIT)["due"] == ""
    with pytest.raises(ValueError):
        classify(6, 3)
    with pytest.raises(ValueError):
        corrective_due("none", AUDIT)


def test_rollup_and_review_walk():
    records = [
        {"control": "a.8.16", "level": 4},
        {"control": "a.8.8", "level": 2},
        {"control": "a.5.7", "level": 3},
        {"control": "a.7.4", "level": 1},
    ]
    rolled = rollup(records)
    assert rolled["themes"] == {"organizational": 3, "physical": 1, "technological": 2}
    assert rolled["overall"] == 1
    accepted = run_control_review(_doc())
    assert accepted["state"] == "accepted"
    assert accepted["stage"] == "report"
    assert accepted["stages"] == list(STAGES)
    assert accepted["themes"] == {"organizational": 3, "physical": 1, "technological": 2}
    assert accepted["overall"] == 1
    assert accepted["findings"]["a.7.4"] == "major"
    assert accepted["findings"]["a.8.8"] == "minor"
    assert accepted["findings"]["a.5.7"] == "conforming"
    assert accepted["due"] == {"a.8.8": "2026-08-30", "a.7.4": "2026-07-01"}
    assert accepted["verdict"] == "fail"
    mild = run_control_review(_doc(assessments=["A.8.8|2|2026-03-01|ops-team|"]))
    assert mild["verdict"] == "conditional"
    assert mild["findings"] == {"a.8.8": "minor"}
    clean = run_control_review(_doc(assessments=["A.8.16|4|2026-01-15|ops-team|"]))
    assert clean["verdict"] == "pass"
    assert clean["due"] == {}
    stale = run_control_review(_doc(assessments=["A.8.8|2|2025-01-01|ops-team|"]))
    assert stale["state"] == "rejected"
    assert stale["stage"] == "evidence"
    assert stale["stages"] == ["parse", "evidence"]
    assert stale["reason"] == "evidence_stale"
    assert stale["themes"] == {}
    assert stale["findings"] == {}
    assert run_control_review(_doc()) == accepted