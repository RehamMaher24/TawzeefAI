from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import CurrentUser, create_access_token
from app.models import User, UserRole
from app.schemas.common import PublicUserResponse, TokenResponse
from app.services.auth import authenticate, create_privileged_user, register_candidate

router = APIRouter(prefix="/auth", tags=["Authentication"])


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=256)


class RegistrationCredentials(Credentials):
    full_name: str = Field(min_length=1, max_length=255)

    @field_validator("full_name")
    @classmethod
    def full_name_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Full name must not be blank.")
        return normalized


class PrivilegedCreate(Credentials):
    role: str


def public_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at,
    }


@router.post("/register", response_model=PublicUserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegistrationCredentials, db: Session = Depends(get_db)):
    if not get_settings().enable_registration:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration is not available")
    try:
        user = register_candidate(
            db,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
        )
        db.commit()
        return public_user(user)
    except (ValueError, IntegrityError):
        db.rollback()
        raise HTTPException(status_code=400, detail="Unable to create account") from None


@router.post("/login", response_model=TokenResponse)
@router.post("/token", response_model=TokenResponse)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate(db, email=form.username, password=form.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password", headers={"WWW-Authenticate": "Bearer"})
    return {"access_token": create_access_token(user), "token_type": "bearer", "user": public_user(user)}


@router.get("/me", response_model=PublicUserResponse)
def me(user: CurrentUser):
    return public_user(user)


@router.post("/users", response_model=PublicUserResponse, status_code=status.HTTP_201_CREATED)
def create_user(payload: PrivilegedCreate, manager: CurrentUser, db: Session = Depends(get_db)):
    if manager.role != UserRole.HR_MANAGER.value:
        raise HTTPException(status_code=403, detail="Not authorized")
    try:
        user = create_privileged_user(db, email=payload.email, password=payload.password, role=payload.role)
        db.commit()
        return public_user(user)
    except (ValueError, IntegrityError):
        db.rollback()
        raise HTTPException(status_code=400, detail="Unable to create account") from None
