"""FastAPI routes for free local SQLite + JWT authentication (/api/auth/*)."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.services.auth_service import (
    DuplicateEmailError,
    InvalidCredentialsError,
    authenticate_user,
    register_user,
    verify_access_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    """Payload for ``POST /api/auth/register``."""

    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    """Payload for ``POST /api/auth/login``."""

    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(BaseModel):
    """Public user profile returned to the frontend (never includes password hash)."""

    id: int
    full_name: str
    email: str


class AuthResponse(BaseModel):
    """JWT access token plus user profile."""

    access_token: str
    token_type: str = "bearer"
    user: UserOut


@router.post("/register", response_model=AuthResponse)
async def register(payload: RegisterRequest) -> AuthResponse:
    """Create a new free local account stored in SQLite."""
    try:
        res = register_user(
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DuplicateEmailError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return AuthResponse(**res)


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest) -> AuthResponse:
    """Authenticate with email and password and return a 24-hour JWT token."""
    try:
        res = authenticate_user(email=payload.email, password=payload.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    return AuthResponse(**res)


@router.get("/me", response_model=UserOut)
async def get_current_user(authorization: str | None = Header(default=None)) -> UserOut:
    """Verify the Bearer JWT token and return the active user profile."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer authorization header.")

    token = authorization.split(" ", 1)[1].strip()
    try:
        user = verify_access_token(token)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    return UserOut(**user)
