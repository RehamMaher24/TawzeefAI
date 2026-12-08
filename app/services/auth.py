from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import User, UserRole
from app.repositories.users import add, get_by_email


def normalize_email(email: str) -> str:
    return email.strip().lower()


def register_candidate(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str | None = None,
) -> User:
    email = normalize_email(email)
    if get_by_email(db, email):
        raise ValueError("Unable to create account")
    normalized_name = full_name.strip() if full_name and full_name.strip() else None
    return add(
        db,
        User(
            email=email,
            full_name=normalized_name,
            password_hash=hash_password(password),
            role=UserRole.CANDIDATE.value,
        ),
    )


def create_privileged_user(db: Session, *, email: str, password: str, role: str) -> User:
    if role not in {UserRole.EMPLOYEE.value, UserRole.HR_RECRUITER.value, UserRole.HR_MANAGER.value}:
        raise ValueError("Invalid privileged role")
    email = normalize_email(email)
    if get_by_email(db, email):
        raise ValueError("Unable to create account")
    return add(db, User(email=email, password_hash=hash_password(password), role=role))


def authenticate(db: Session, *, email: str, password: str) -> User | None:
    user = get_by_email(db, normalize_email(email))
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        return None
    return user
