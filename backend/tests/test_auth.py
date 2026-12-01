"""Unit and API integration tests for free local SQLite + JWT authentication."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.services import auth_service as auth_svc


def test_register_login_me_and_password_hashing(tmp_path: Path) -> None:
    test_db = tmp_path / "test_users.db"
    client = TestClient(app)

    with patch.object(auth_svc, "DEFAULT_AUTH_DB_PATH", test_db):
        # 1. Register new user
        reg_resp = client.post(
            "/api/auth/register",
            json={
                "full_name": "Samarth Kudari",
                "email": "samarth@vtu.edu",
                "password": "secretpassword",
            },
        )
        assert reg_resp.status_code == 200
        reg_data = reg_resp.json()
        assert reg_data["token_type"] == "bearer"
        assert reg_data["user"]["email"] == "samarth@vtu.edu"
        assert reg_data["user"]["full_name"] == "Samarth Kudari"
        token = reg_data["access_token"]

        # Verify password is NOT stored in plain text inside SQLite
        with sqlite3.connect(test_db) as conn:
            row = conn.execute("SELECT password_hash, salt FROM users WHERE email = ?", ("samarth@vtu.edu",)).fetchone()
        assert row is not None
        assert row[0] != "secretpassword"
        assert len(row[1]) == 32

        # 2. Duplicate registration -> 409
        dup_resp = client.post(
            "/api/auth/register",
            json={
                "full_name": "Samarth Kudari",
                "email": "samarth@vtu.edu",
                "password": "secretpassword",
            },
        )
        assert dup_resp.status_code == 409

        # 3. Wrong password -> 401
        bad_login = client.post(
            "/api/auth/login",
            json={"email": "samarth@vtu.edu", "password": "wrongpassword"},
        )
        assert bad_login.status_code == 401

        # 4. Valid login -> 200 + token
        good_login = client.post(
            "/api/auth/login",
            json={"email": "samarth@vtu.edu", "password": "secretpassword"},
        )
        assert good_login.status_code == 200
        assert good_login.json()["user"]["email"] == "samarth@vtu.edu"

        # 5. GET /api/auth/me with Bearer token -> 200
        me_resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me_resp.status_code == 200
        assert me_resp.json()["full_name"] == "Samarth Kudari"

        # 6. Tampered token -> 401
        tampered = token[:-3] + "xyz"
        bad_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"})
        assert bad_me.status_code == 401
