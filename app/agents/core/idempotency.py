"""Simple idempotency store to prevent double-booking slots in mock/offline mode."""

_BOOKED_SLOTS: dict[str, str] = {}


def is_slot_booked(slot_id: str) -> bool:
    return slot_id in _BOOKED_SLOTS


def mark_slot_booked(slot_id: str, candidate_id: str) -> None:
    _BOOKED_SLOTS[slot_id] = candidate_id


def get_booked_by(slot_id: str) -> str | None:
    return _BOOKED_SLOTS.get(slot_id)


def reset_booked_slots() -> None:
    _BOOKED_SLOTS.clear()
