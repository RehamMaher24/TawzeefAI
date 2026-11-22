#!/usr/bin/env python3
"""Create the first HR manager without ever printing or storing a password."""
from __future__ import annotations

import getpass
import os

from sqlalchemy.exc import IntegrityError

from app.core.database import get_session_factory
from app.core.security import hash_password
from app.models import User, UserRole


def main() -> int:
    email = (os.environ.get("BOOTSTRAP_ADMIN_EMAIL") or input("Manager email: ")).strip().lower()
    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD") or getpass.getpass("Manager password: ")
    if not email or not password:
        raise SystemExit("Email and password are required")
    session_factory = get_session_factory()
    with session_factory() as db:
        existing = db.query(User).filter(User.email == email).first()
        if existing:
            raise SystemExit("A user with that email already exists")
        db.add(User(email=email, password_hash=hash_password(password), role=UserRole.HR_MANAGER.value))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise SystemExit("Unable to create manager") from None
    print("HR manager created")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
