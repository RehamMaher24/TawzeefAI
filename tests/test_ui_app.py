from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from ui.api_client import AuthenticatedUser
from ui.session import set_authenticated_session
from ui.streamlit_app import _clear_session


def test_main_page_displays_sign_up_option():
    page = Path(__file__).resolve().parents[1] / "ui" / "streamlit_app.py"
    app = AppTest.from_file(str(page)).run()

    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["Sign in", "Sign up"]
    assert any(item.label == "Full name" for item in app.text_input)
    assert any(item.label == "Confirm password" for item in app.text_input)
    assert any(item.label == "Create account" for item in app.button)


def test_clear_session_removes_credentials_and_history(monkeypatch):
    class SessionState(dict):
        pass

    state = SessionState(
        access_token="token",
        token_type="bearer",
        user="user",
        user_email="employee@example.com",
        role="employee",
        messages=[{"role": "user", "content": "private question"}],
        hr_token="old-hr-token",
    )
    monkeypatch.setattr("streamlit.session_state", state)
    _clear_session()
    assert state == {}


def test_session_is_stored_in_shared_keys_and_clears_legacy_tokens(monkeypatch):
    state = {}
    monkeypatch.setattr("streamlit.session_state", state)
    state["hr_token"] = "legacy-token"
    user = AuthenticatedUser(id="u1", email="hr@example.com", role="hr_manager")
    set_authenticated_session("shared-token", "bearer", user)
    assert state["access_token"] == "shared-token"
    assert state["user_email"] == user.email
    assert state["role"] == "hr_manager"
    assert state["user"] == user


def _hr_screening_app(
    monkeypatch,
    jobs,
    applications_by_job,
    slots=None,
    screening_available=True,
):
    screening = {
        "score": 0.865,
        "breakdown": {
            "matched_skills": ["Python"],
            "missing_skills": ["SQL"],
            "evidence": [{"criterion": "skill: Python", "cv_snippet": "Built Python services."}],
        },
        "explanation": "Strong backend experience.",
    } if screening_available else None

    class RecruitmentClient:
        def __init__(self, token):
            assert token == "hr-token"

        def get(self, path):
            if path == "/jobs":
                return jobs
            if path.startswith("/applications?job_id="):
                job_id = path.split("=", 1)[1]
                return applications_by_job.get(job_id, [])
            if path.startswith("/metrics?job_id="):
                return {"pipeline": {"applied": 1}}
            if path == "/applications/app-1/resumes":
                return [{"id": "resume-1"}]
            if path == "/applications/app-1/screening":
                return screening
            if path == "/scheduling/offers":
                return []
            if path == "/scheduling/availability?internal=true":
                return slots or []
            raise AssertionError(f"Unexpected GET path: {path}")

    monkeypatch.setattr("ui.recruitment_client.RecruitmentClient", RecruitmentClient)
    page = Path(__file__).resolve().parents[1] / "ui" / "pages" / "3_HR_Screening.py"
    app = AppTest.from_file(str(page)).run()
    app.session_state["access_token"] = "hr-token"
    app.session_state["user"] = AuthenticatedUser(
        id="hr-1",
        email="hr@example.test",
        role="hr_manager",
    )
    return app.run(timeout=10)


def test_candidate_login_routes_to_candidate_workspace(monkeypatch):
    class RecruitmentClient:
        def __init__(self, token):
            assert token == "candidate-token"

        def get(self, path):
            if path == "/jobs?open_only=true":
                return [{"id": "job-1", "title": "Engineer", "required_skills": ["Python"]}]
            if path == "/applications":
                return []
            if path == "/scheduling/offers":
                return []
            raise AssertionError(f"Unexpected GET path: {path}")

    monkeypatch.setattr("ui.recruitment_client.RecruitmentClient", RecruitmentClient)
    page = Path(__file__).resolve().parents[1] / "ui" / "streamlit_app.py"
    app = AppTest.from_file(str(page)).run(timeout=10)
    app.session_state["access_token"] = "candidate-token"
    app.session_state["user"] = AuthenticatedUser(
        id="candidate-1",
        email="candidate@example.test",
        role="candidate",
    )

    app.run(timeout=10)

    assert not app.exception
    assert [tab.label for tab in app.tabs] == [
        "Find jobs",
        "My applications",
        "Interview offers",
    ]
    assert not any(tab.label in {"Sign in", "Sign up"} for tab in app.tabs)
    assert app.selectbox[0].label == "Open role"


def test_candidate_portal_shows_interview_details_and_pending_actions(monkeypatch):
    class RecruitmentClient:
        def __init__(self, token):
            assert token == "candidate-token"

        def get(self, path):
            if path == "/jobs?open_only=true":
                return [{"id": "job-1", "title": "Engineer"}]
            if path == "/applications":
                return []
            if path == "/scheduling/offers":
                return [
                    {
                        "id": "confirmed-offer",
                        "application_id": "app-1",
                        "job_title": "Backend Engineer",
                        "starts_at": "2026-12-09T14:00:00+00:00",
                        "ends_at": "2026-12-09T15:00:00+00:00",
                        "status": "confirmed",
                        "offered_at": "2026-12-01T10:00:00+00:00",
                        "responded_at": "2026-12-02T10:00:00+00:00",
                    },
                    {
                        "id": "pending-offer",
                        "application_id": "app-2",
                        "job_title": "Data Analyst",
                        "starts_at": "2026-12-10T09:00:00+00:00",
                        "ends_at": "2026-12-10T10:00:00+00:00",
                        "status": "offered",
                        "offered_at": "2026-12-01T10:00:00+00:00",
                        "responded_at": None,
                    },
                ]
            raise AssertionError(f"Unexpected GET path: {path}")

    monkeypatch.setattr("ui.recruitment_client.RecruitmentClient", RecruitmentClient)
    page = Path(__file__).resolve().parents[1] / "ui" / "pages" / "2_Candidate_Portal.py"
    app = AppTest.from_file(str(page)).run(timeout=10)
    app.session_state["access_token"] = "candidate-token"
    app.session_state["user"] = AuthenticatedUser(
        id="candidate-1",
        email="candidate@example.test",
        role="candidate",
    )

    app.run(timeout=10)

    assert not app.exception
    assert any(item.value == "Interview confirmed" for item in app.success)
    assert any("Response needed" in item.value for item in app.warning)
    assert any("Backend Engineer" in item.value for item in app.markdown)
    assert any("Wednesday, December 9, 2026" in item.value for item in app.markdown)
    assert any(item.label == "Confirm interview" for item in app.button)
    assert any(item.label == "Request a different time" for item in app.button)


def test_employee_login_opens_policy_chat_only():
    page = Path(__file__).resolve().parents[1] / "ui" / "streamlit_app.py"
    app = AppTest.from_file(str(page)).run(timeout=10)
    app.session_state["access_token"] = "employee-token"
    app.session_state["user"] = AuthenticatedUser(
        id="employee-1",
        email="employee@example.test",
        role="employee",
    )

    app.run(timeout=10)

    assert not app.exception
    assert any(item.value == "Employee policy chat" for item in app.title)
    assert not any(item.value == "HR screening" for item in app.title)
    assert not app.tabs


def test_admin_login_does_not_show_unavailable_hr_tools():
    page = Path(__file__).resolve().parents[1] / "ui" / "streamlit_app.py"
    app = AppTest.from_file(str(page)).run(timeout=10)
    app.session_state["access_token"] = "admin-token"
    app.session_state["user"] = AuthenticatedUser(
        id="admin-1",
        email="admin@example.test",
        role="admin",
    )

    app.run(timeout=10)

    assert not app.exception
    assert any(item.value == "There are no workspace options configured for this account role." for item in app.info)
    assert not app.tabs
    assert not app.selectbox


def test_hr_manager_login_opens_hr_screening(monkeypatch):
    class RecruitmentClient:
        def __init__(self, token):
            assert token == "hr-token"

        def get(self, path):
            if path == "/scheduling/availability?internal=true":
                return []
            if path == "/jobs":
                return []
            raise AssertionError(f"Unexpected GET path: {path}")

    monkeypatch.setattr("ui.recruitment_client.RecruitmentClient", RecruitmentClient)
    page = Path(__file__).resolve().parents[1] / "ui" / "streamlit_app.py"
    app = AppTest.from_file(str(page)).run(timeout=10)
    app.session_state["access_token"] = "hr-token"
    app.session_state["user"] = AuthenticatedUser(
        id="hr-1",
        email="hr@example.test",
        role="hr_manager",
    )

    app.run(timeout=10)

    assert not app.exception
    assert any(item.value == "HR screening" for item in app.title)


def test_hr_screening_defaults_to_first_role_with_applicants_and_shows_review_tabs(monkeypatch):
    jobs = [
        {"id": "empty-role", "title": "Empty role"},
        {"id": "role-with-applicants", "title": "Backend Developer"},
    ]
    applications_by_job = {
        "role-with-applicants": [
            {
                "id": "app-1",
                "candidate_id": "candidate-1",
                "candidate_email": "candidate@example.test",
                "candidate_name": "Ada Lovelace",
                "status": "applied",
                "created_at": "2026-12-01T10:00:00+00:00",
            }
        ]
    }

    app = _hr_screening_app(monkeypatch, jobs, applications_by_job)

    assert not app.exception
    assert app.selectbox[0].label == "Role"
    assert app.selectbox[0].value["id"] == "role-with-applicants"
    assert [tab.label for tab in app.tabs] == ["Applicants Overview", "Review & Decision"]
    metrics = list(app.metric)
    assert [metric.label for metric in metrics[:4]] == [
        "Total Applicants",
        "Shortlisted",
        "Pending / Applied",
        "Average Match Score",
    ]
    assert [metric.value for metric in metrics[:4]] == ["1", "0", "1", "86.5%"]
    assert any("Filter by status" == item.label for item in app.multiselect)
    candidate_selector = next(item for item in app.selectbox if item.label == "Candidate")
    assert candidate_selector.options == [
        "Ada Lovelace (candidate@example.test) · 86% · Applied"
    ]
    applicant_table = app.dataframe[0].value
    assert applicant_table.iloc[0]["Name"] == "Ada Lovelace"
    assert applicant_table.iloc[0]["Email"] == "candidate@example.test"
    sort_control = next(item for item in app.selectbox if item.label == "Sort applicants")
    assert sort_control.value == "Match score (high to low)"
    assert any(item.label == "Update status" for item in app.selectbox)
    assert app.text_area[0].label == "HR notes"
    assert any("HR Decision" == item.value for item in app.subheader)
    assert any("Interview Offer" == item.value for item in app.subheader)


def test_hr_screening_defaults_to_first_role_when_no_applicants_exist(monkeypatch):
    jobs = [
        {"id": "first-role", "title": "First role"},
        {"id": "second-role", "title": "Second role"},
    ]

    app = _hr_screening_app(monkeypatch, jobs, {})

    assert not app.exception
    assert app.selectbox[0].value["id"] == "first-role"
    assert any("There are no applicants to review" in item.value for item in app.info)


def test_hr_screening_offers_run_action_when_resume_has_no_screening(monkeypatch):
    job = {"id": "role-with-applicants", "title": "Backend Developer"}
    applications = {
        "role-with-applicants": [
            {
                "id": "app-1",
                "candidate_id": "candidate-1",
                "candidate_email": "candidate@example.test",
                "status": "applied",
                "created_at": "2026-12-01T10:00:00+00:00",
            }
        ]
    }

    app = _hr_screening_app(
        monkeypatch,
        [job],
        applications,
        screening_available=False,
    )

    assert not app.exception
    assert any("Run CV screening" == item.label for item in app.button)
    assert any(
        "screening has not been run" in item.value
        for item in app.info
    )
    assert not any("No resume is available" in item.value for item in app.info)


def test_hr_screening_offers_slots_to_shortlisted_candidates(monkeypatch):
    job = {"id": "role-with-applicants", "title": "Backend Developer"}
    applications = {
        "role-with-applicants": [
            {
                "id": "app-1",
                "candidate_id": "candidate-1",
                "candidate_email": "candidate@example.test",
                "status": "shortlisted",
                "created_at": "2026-12-01T10:00:00+00:00",
            }
        ]
    }
    slots = [
        {
            "id": "slot-1",
            "starts_at": "2027-01-01T10:00:00+00:00",
            "ends_at": "2027-01-01T11:00:00+00:00",
            "status": "available",
        }
    ]

    app = _hr_screening_app(monkeypatch, [job], applications, slots=slots)

    assert not app.exception
    assert any(item.label == "Available interview slot" for item in app.selectbox)
    assert any(item.label == "Send interview offer" for item in app.button)


def test_hr_can_add_future_interview_availability_from_dashboard(monkeypatch):
    created_slots = []
    submitted_payloads = []

    class RecruitmentClient:
        def __init__(self, token):
            assert token == "hr-token"

        def get(self, path):
            if path == "/scheduling/availability?internal=true":
                return created_slots
            if path == "/jobs":
                return []
            raise AssertionError(f"Unexpected GET path: {path}")

        def post(self, path, payload):
            assert path == "/scheduling/availability"
            submitted_payloads.append(payload)
            created_slots.append(
                {
                    "id": "slot-1",
                    "starts_at": payload["starts_at"],
                    "ends_at": payload["ends_at"],
                    "status": "available",
                }
            )
            return created_slots[-1]

    monkeypatch.setattr("ui.recruitment_client.RecruitmentClient", RecruitmentClient)
    page = Path(__file__).resolve().parents[1] / "ui" / "pages" / "3_HR_Screening.py"
    app = AppTest.from_file(str(page)).run(timeout=10)
    app.session_state["access_token"] = "hr-token"
    app.session_state["user"] = AuthenticatedUser(
        id="hr-1",
        email="hr@example.test",
        role="hr_manager",
    )

    app.run(timeout=10)
    assert any(item.label == "Interview date (UTC)" for item in app.date_input)
    assert any(item.label == "Start time (UTC)" for item in app.time_input)
    assert any(item.label == "End time (UTC)" for item in app.time_input)

    next(item for item in app.button if item.label == "Add availability slot").click()
    app.run(timeout=10)

    assert not app.exception
    assert len(submitted_payloads) == 1
    assert submitted_payloads[0]["timezone"] == "UTC"
    assert submitted_payloads[0]["starts_at"].endswith("+00:00")
    assert submitted_payloads[0]["ends_at"].endswith("+00:00")
    assert app.dataframe[0].value.iloc[0]["Status"] == "Available"


def test_hr_screening_candidate_selector_falls_back_to_email_without_name(monkeypatch):
    job = {"id": "role-with-applicants", "title": "Backend Developer"}
    applications = {
        "role-with-applicants": [
            {
                "id": "app-1",
                "candidate_id": "candidate-1",
                "candidate_email": "candidate@example.test",
                "candidate_name": None,
                "status": "applied",
                "created_at": "2026-12-01T10:00:00+00:00",
            }
        ]
    }

    app = _hr_screening_app(monkeypatch, [job], applications)

    candidate_selector = next(item for item in app.selectbox if item.label == "Candidate")
    assert candidate_selector.options == ["candidate@example.test · 86% · Applied"]
