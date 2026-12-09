"""HR backend tools: job details, interview slots and booking (Team 1 backend, with mock mode)."""

from typing import Any

from app.agents.config import settings as config
from app.agents.core.exceptions import DoubleBookingError, ToolExecutionError
from app.agents.core.idempotency import is_slot_booked, mark_slot_booked
from app.agents.core.retry import run_with_retry
from app.agents.data.mock_data import MOCK_JOBS, MOCK_SLOTS


def _http_client():
    import httpx
    return httpx.Client(timeout=15.0)


def call_retrieve_job(job_id: str, *, db: Any = None, token: str | None = None) -> dict[str, Any]:
    if db is not None:
        from app.repositories.jobs import get_job

        job = get_job(db, job_id)
        if job is None:
            raise ToolExecutionError(f"Job '{job_id}' was not found.")
        return {
            "id": job.id,
            "title": job.title,
            "description": job.description,
            "required_skills": list(job.required_skills or []),
            "experience_years": job.experience_years,
            "qualifications": job.qualifications,
            "department": job.department,
            "is_open": job.is_open,
        }

    if config.USE_MOCK_RAG and config.USE_MOCK_BACKEND:
        job = MOCK_JOBS.get(job_id)
        if not job:
            raise ToolExecutionError(f"Job '{job_id}' not found in mock jobs. Available: {list(MOCK_JOBS.keys())}")
        return dict(job)

    def _run():
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with _http_client() as client:
            resp = client.get(f"{config.TEAM1_API_BASE_URL}/api/v1/jobs/{job_id}", headers=headers)
            resp.raise_for_status()
            return resp.json()

    return run_with_retry(_run)


def call_get_available_slots(*, db: Any = None, token: str | None = None) -> list[dict[str, Any]]:
    if db is not None and not config.USE_MOCK_SCHEDULING:
        from app.services.scheduling import list_available_slots

        slots = list_available_slots(db, include_offered=False)
        return [
            {
                "id": s.id,
                "starts_at": s.starts_at.isoformat(),
                "ends_at": s.ends_at.isoformat(),
                "status": s.status,
            }
            for s in slots
        ]

    if config.USE_MOCK_SCHEDULING:
        return [dict(slot) for slot in MOCK_SLOTS if not is_slot_booked(slot["id"])]

    def _run_http():
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with _http_client() as client:
            resp = client.get(f"{config.TEAM1_API_BASE_URL}/api/v1/scheduling/availability", headers=headers)
            resp.raise_for_status()
            return resp.json()

    return run_with_retry(_run_http)


def call_book_slot(
    slot_id: str,
    candidate_id: str,
    *,
    offer_id: str | None = None,
    db: Any = None,
    token: str | None = None,
) -> dict[str, Any]:
    if db is not None and offer_id and not config.USE_MOCK_SCHEDULING:
        from app.services.scheduling import confirm_offer

        try:
            booking = confirm_offer(db, actor_id=candidate_id, offer_id=offer_id, candidate_request=True)
            db.commit()
            return {
                "id": booking.id,
                "application_id": booking.application_id,
                "starts_at": booking.starts_at.isoformat(),
                "ends_at": booking.ends_at.isoformat(),
                "status": booking.status,
            }
        except ValueError as exc:
            db.rollback()
            raise DoubleBookingError(str(exc)) from exc

    if config.USE_MOCK_SCHEDULING:
        if is_slot_booked(slot_id):
            raise DoubleBookingError(f"Slot '{slot_id}' is already booked. Please pick another slot.")
        for slot in MOCK_SLOTS:
            if slot["id"] == slot_id:
                mark_slot_booked(slot_id, candidate_id)
                booked = dict(slot)
                booked["status"] = "booked"
                booked["candidate_id"] = candidate_id
                return booked
        raise ToolExecutionError(f"Slot '{slot_id}' does not exist.")

    if not offer_id:
        raise ToolExecutionError("Real Team 1 scheduling requires an `offer_id` to confirm a booking.")

    def _run_http():
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        with _http_client() as client:
            resp = client.post(
                f"{config.TEAM1_API_BASE_URL}/api/v1/scheduling/offers/{offer_id}/confirm",
                headers=headers,
            )
            if resp.status_code == 409:
                raise DoubleBookingError(resp.json().get("detail", "Slot already booked."))
            resp.raise_for_status()
            return resp.json()

    return run_with_retry(_run_http, non_retryable=(DoubleBookingError,))
