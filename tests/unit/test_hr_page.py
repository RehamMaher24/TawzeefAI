"""Runs the HR Screening page headlessly in practice mode (no backend, no login)."""

import os
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

PAGE = Path(__file__).resolve().parents[2] / "ui" / "pages" / "hr_screening.py"
RESULTS = PAGE.parent.parent / "mock_data" / "screening_results.json"

pytestmark = pytest.mark.skipif(not RESULTS.exists(), reason="run scripts/make_demo_results.py first")


@pytest.fixture(autouse=True)
def practice_mode(monkeypatch):
    monkeypatch.setenv("HR_UI_USE_MOCK", "true")


def run():
    at = AppTest.from_file(str(PAGE), default_timeout=30)
    at.run()
    assert not at.exception
    return at


def by_label(widgets, start):
    return next(w for w in widgets if w.label.startswith(start))


def test_page_loads_and_lists_candidates():
    at = run()
    assert any("candidate(s)" in s.value for s in at.subheader)


def test_overriding_the_ai_without_a_reason_is_refused():
    at = run()
    # pick the weakest candidate and try to shortlist them
    at.sidebar.radio[0].set_value("Score (low to high)").run()
    by_label(at.radio, "Decision").set_value("Shortlist").run()
    by_label(at.button, "Record").click().run()
    assert any("reason is required" in e.value for e in at.error)


def test_practice_decision_with_a_reason_shows_what_would_be_sent():
    at = run()
    at.sidebar.radio[0].set_value("Score (low to high)").run()
    by_label(at.radio, "Decision").set_value("Shortlist").run()
    by_label(at.text_area, "Reason").set_value("Strong portfolio").run()
    by_label(at.button, "Record").click().run()
    assert not at.exception
    assert any("Practice only" in s.value for s in at.success)
