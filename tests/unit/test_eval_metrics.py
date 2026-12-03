"""Unit tests for the evaluation helpers in evals/metrics.py."""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # make `evals` importable

from evals.metrics import concordance, digits, pairwise_tier_accuracy, prf, years_from_periods


def test_prf_perfect_and_partial():
    assert prf(["Python", "SQL"], ["sql", "python"])["f1"] == 1.0
    r = prf(["python", "sql", "docker"], ["python", "git"])
    assert r["recall"] == round(1 / 3, 3)
    assert r["precision"] == 0.5
    assert r["missing"] == ["docker", "sql"]
    assert r["extra"] == ["git"]


def test_prf_empty_cases():
    assert prf([], [])["f1"] == 1.0  # nothing expected, nothing found
    assert prf(["python"], [])["recall"] == 0.0


def test_years_from_periods_completed_and_present():
    periods = [{"start": "2020-01", "end": "2022-01"}]
    assert years_from_periods(periods) == 2.0
    open_ended = [{"start": "2024-01", "end": "present"}]
    assert years_from_periods(open_ended, today=date(2025, 1, 15)) == 1.0


def test_pairwise_tier_accuracy():
    ok = [("strong", 90.0), ("possible", 60.0), ("weak", 30.0)]
    assert pairwise_tier_accuracy(ok) == (3, 3)
    bad = [("strong", 50.0), ("weak", 70.0)]
    assert pairwise_tier_accuracy(bad) == (0, 1)
    ties_ignored = [("weak", 10.0), ("weak", 20.0)]
    assert pairwise_tier_accuracy(ties_ignored) == (0, 0)
    equal_scores_fail = [("strong", 50.0), ("weak", 50.0)]
    assert pairwise_tier_accuracy(equal_scores_fail) == (0, 1)


def test_concordance():
    base = {"a": 90, "b": 60, "c": 30}
    assert concordance(base, {"a": 91, "b": 61, "c": 29}) == 1.0
    assert concordance(base, {"a": 10, "b": 20, "c": 30}) == 0.0
    assert concordance({"a": 5, "b": 5}, {"a": 1, "b": 2}) == 1.0  # tied in baseline: nothing to compare


def test_digits():
    assert digits("+20 100 123 4567") == "201001234567"
    assert digits(None) == ""
