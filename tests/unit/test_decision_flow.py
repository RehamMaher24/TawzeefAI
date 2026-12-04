"""Tests for ui/decision_flow.py: payload conversion, status paths and the call sequence."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # make `ui` importable

from ui.api_client import ApiError
from ui.decision_flow import (
    ALLOWED_TRANSITIONS,
    DecisionError,
    friendly_message,
    disagrees_with_ai,
    execute_decision,
    plan_decision,
    status_path,
    to_screening_payload,
)

RESULT = {
    "job_id": "job_01", "score": 86.5, "recommendation": "strong",
    "reasons": ["Matches 4 of 4 required skills.", "Education meets the requirement."],
    "evidence": [], "matched_skills": ["python"], "missing_skills": [],
    "sub_scores": {"skills": 1.0, "experience": 0.8},
}
WEAK = {**RESULT, "score": 41.2, "recommendation": "weak", "missing_skills": ["docker"]}


def test_payload_scales_score_and_keeps_explanation():
    p = to_screening_payload(RESULT)
    assert p["score"] == 0.865
    assert p["recommendation"] == "strong"
    assert p["explanation"] == "Matches 4 of 4 required skills. Education meets the requirement."
    assert p["breakdown"]["sub_scores"] == {"skills": 1.0, "experience": 0.8}
    assert p["override_decision"] is None and p["override_reason"] is None


def test_payload_clamps_score_to_0_1():
    assert to_screening_payload({**RESULT, "score": 100.0})["score"] == 1.0
    assert to_screening_payload({**RESULT, "score": 0.0})["score"] == 0.0


def test_disagreement_rules():
    assert disagrees_with_ai("weak", "shortlist")
    assert disagrees_with_ai("strong", "reject")
    assert not disagrees_with_ai("strong", "shortlist")
    assert not disagrees_with_ai("weak", "reject")
    assert not disagrees_with_ai("possible", "shortlist")
    assert not disagrees_with_ai("possible", "reject")


@pytest.mark.parametrize("current,target,expected", [
    ("applied", "shortlisted", ["screened", "shortlisted"]),
    ("applied", "rejected", ["screened", "rejected"]),
    ("screened", "shortlisted", ["shortlisted"]),
    ("screened", "rejected", ["rejected"]),
    ("shortlisted", "rejected", ["rejected"]),
    ("shortlisted", "shortlisted", []),
    ("awaiting_candidate_response", "rejected", ["shortlisted", "rejected"]),
    ("hired", "rejected", None),
    ("rejected", "shortlisted", None),
    ("withdrawn", "shortlisted", None),
])
def test_status_path(current, target, expected):
    assert status_path(current, target) == expected


def test_plan_requires_reason_for_override():
    with pytest.raises(ValueError, match="reason is required"):
        plan_decision(WEAK, "shortlist", "  ", "screened")
    plan = plan_decision(WEAK, "shortlist", "Strong portfolio", "screened")
    assert plan.is_override
    assert plan.screening["override_decision"] == "shortlist"
    assert plan.screening["override_reason"] == "Strong portfolio"


def test_plan_without_override_sends_no_override_fields():
    plan = plan_decision(RESULT, "shortlist", None, "applied")
    assert not plan.is_override
    assert plan.screening["override_decision"] is None
    assert plan.status_steps == [("screened", "Screening recorded"), ("shortlisted", None)]


def test_plan_rejects_impossible_move():
    with pytest.raises(ValueError, match="cannot be moved"):
        plan_decision(RESULT, "reject", "x", "hired")


def test_plan_rejects_unknown_decision():
    with pytest.raises(ValueError):
        plan_decision(RESULT, "hire", None, "applied")


class FakeClient:
    def __init__(self, status="applied", fail_on_status=None):
        self.status, self.fail_on_status, self.calls = status, fail_on_status, []

    def get_application(self, token, application_id):
        self.calls.append(("get", application_id))
        return {"id": application_id, "status": self.status}

    def record_screening(self, token, application_id, payload):
        self.calls.append(("screening", payload["score"]))
        return {"id": "scr_1"}

    def change_status(self, token, application_id, status, note=None):
        if status == self.fail_on_status:
            raise ApiError("Status transition is not allowed", status_code=409)
        self.calls.append(("status", status, note))
        return {"id": application_id, "status": status}


def test_execute_runs_screening_before_status_changes():
    client = FakeClient("applied")
    out = execute_decision(client, "tok", "app1", RESULT, "shortlist", "ok")
    assert [c[0] for c in client.calls] == ["get", "screening", "status", "status"]
    assert out["final_status"] == "shortlisted" and out["previous_status"] == "applied"
    assert out["screening_id"] == "scr_1"


def test_execute_sends_nothing_when_move_not_allowed():
    client = FakeClient("hired")
    with pytest.raises(DecisionError) as err:
        execute_decision(client, "tok", "app1", RESULT, "reject", "x")
    assert not err.value.screening_saved
    assert [c[0] for c in client.calls] == ["get"]


def test_execute_reports_partial_success():
    client = FakeClient("applied", fail_on_status="shortlisted")
    with pytest.raises(DecisionError) as err:
        execute_decision(client, "tok", "app1", RESULT, "shortlist", None)
    assert err.value.screening_saved
    assert "screening was saved" in err.value.message


def test_status_table_matches_backend_when_available():
    pytest.importorskip("sqlalchemy")
    try:
        from app.services.applications import ALLOWED_TRANSITIONS as backend
    except ImportError:
        pytest.skip("backend code is not importable in this environment")
    assert {k: set(v) for k, v in ALLOWED_TRANSITIONS.items()} == {k: set(v) for k, v in backend.items()}


def test_friendly_messages_replace_the_policy_chat_wording():
    assert "not allowed from" in friendly_message(ApiError("x", status_code=409))
    assert "record screening decisions" in friendly_message(ApiError("x", status_code=403))
    assert friendly_message(ApiError("Application not found", status_code=404)) == "Application not found"
    assert "policy" not in friendly_message(ApiError("The policy service could not be reached.")).lower()


def test_execute_turns_lookup_errors_into_decision_errors():
    class Missing(FakeClient):
        def get_application(self, token, application_id):
            raise ApiError("Application not found", status_code=404)

    with pytest.raises(DecisionError, match="Application not found"):
        execute_decision(Missing(), "tok", "nope", RESULT, "shortlist", None)
