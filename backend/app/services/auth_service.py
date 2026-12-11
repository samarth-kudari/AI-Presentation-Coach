"""Free local authentication service (SQLite + salted PBKDF2 + HS256 JWT).

Zero external paid auth providers or extra packages required—built entirely
with Python's standard library (``sqlite3``, ``hashlib``, ``hmac``, ``secrets``).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

from app.utils.config import settings

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_AUTH_DB_PATH = BACKEND_DIR / "app_users.db"
TOKEN_TTL_SECONDS = 60 * 60 * 24  # 24 hours


class AuthError(Exception):
    """Base authentication error."""


class DuplicateEmailError(AuthError):
    """Raised when registering an email that already exists."""


class InvalidCredentialsError(AuthError):
    """Raised when email/password or JWT token verification fails."""


def _b64url_encode(data: bytes) -> str:
    """Encode bytes as URL-safe base64 without trailing ``=`` padding (JWT standard)."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    """Decode URL-safe base64 string with missing padding restored."""
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + padding).encode("ascii"))


def _init_db(db_path: Path | None = None) -> Path:
    """Create the ``users`` SQLite table if it does not exist yet."""
    target = db_path or DEFAULT_AUTH_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """
        )
        conn.commit()
    return target


def _hash_password(password: str, salt_hex: str) -> str:
    """Derive a salted PBKDF2-HMAC-SHA256 hash (never store plain-text passwords)."""
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        120_000,
    )
    return derived.hex()


def create_access_token(user: dict[str, Any], secret_key: str | None = None) -> str:
    """Sign a compact HS256 JWT token valid for 24 hours."""
    key = (secret_key or settings.auth_secret_key).encode("utf-8")
    now = int(time.time())
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": str(user["id"]),
                "email": user["email"],
                "full_name": user["full_name"],
                "iat": now,
                "exp": now + TOKEN_TTL_SECONDS,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = hmac.new(key, signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(signature)}"


def verify_access_token(
    token: str,
    db_path: Path | None = None,
    secret_key: str | None = None,
) -> dict[str, Any]:
    """Verify JWT signature + expiration and return the active user record."""
    parts = (token or "").strip().split(".")
    if len(parts) != 3:
        raise InvalidCredentialsError("Invalid authentication token format.")

    header_b64, payload_b64, sig_b64 = parts
    key = (secret_key or settings.auth_secret_key).encode("utf-8")
    expected_sig = hmac.new(key, f"{header_b64}.{payload_b64}".encode("ascii"), hashlib.sha256).digest()

    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        provided_sig = _b64url_decode(sig_b64)
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise InvalidCredentialsError("Malformed authentication token.") from exc

    if header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise InvalidCredentialsError("Unsupported authentication token header.")

    if not hmac.compare_digest(expected_sig, provided_sig):
        raise InvalidCredentialsError("Invalid token signature.")

    if int(payload.get("exp", 0)) < int(time.time()):
        raise InvalidCredentialsError("Session expired. Please log in again.")

    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidCredentialsError("Invalid token subject.") from exc

    target_db = _init_db(db_path)
    with sqlite3.connect(target_db) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, full_name, email FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

    if row is None:
        raise InvalidCredentialsError("User account no longer exists.")

    return {"id": int(row["id"]), "full_name": row["full_name"], "email": row["email"]}


def register_user(
    full_name: str,
    email: str,
    password: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Register a new local user in SQLite and return a signed JWT session."""
    clean_name = (full_name or "").strip()
    clean_email = (email or "").strip().lower()
    if len(clean_name) < 2:
        raise ValueError("Please enter your full name (at least 2 characters).")
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise ValueError("Please enter a valid email address.")
    if len(password or "") < 6:
        raise ValueError("Password must be at least 6 characters long.")
    if len(password or "") > 128:
        raise ValueError("Password must not exceed 128 characters.")

    target_db = _init_db(db_path)
    salt_hex = secrets.token_hex(16)
    pw_hash = _hash_password(password, salt_hex)
    created_at = int(time.time())

    try:
        with sqlite3.connect(target_db) as conn:
            cursor = conn.execute(
                "INSERT INTO users (full_name, email, password_hash, salt, created_at) VALUES (?, ?, ?, ?, ?)",
                (clean_name, clean_email, pw_hash, salt_hex, created_at),
            )
            conn.commit()
            user_id = int(cursor.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise DuplicateEmailError("An account with this email already exists. Please log in.") from exc

    user = {"id": user_id, "full_name": clean_name, "email": clean_email}
    return {
        "access_token": create_access_token(user),
        "token_type": "bearer",
        "user": user,
    }


def authenticate_user(
    email: str,
    password: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Verify email and password against SQLite and return a signed JWT session."""
    clean_email = (email or "").strip().lower()
    if not clean_email or not password:
        raise InvalidCredentialsError("Email and password are required.")

    target_db = _init_db(db_path)
    with sqlite3.connect(target_db) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, full_name, email, password_hash, salt FROM users WHERE email = ?",
            (clean_email,),
        ).fetchone()

    if row is None:
        raise InvalidCredentialsError("Invalid email or password.")

    candidate_hash = _hash_password(password, row["salt"])
    if not hmac.compare_digest(candidate_hash, row["password_hash"]):
        raise InvalidCredentialsError("Invalid email or password.")

    user = {"id": int(row["id"]), "full_name": row["full_name"], "email": row["email"]}
    return {
        "access_token": create_access_token(user),
        "token_type": "bearer",
        "user": user,
    }
