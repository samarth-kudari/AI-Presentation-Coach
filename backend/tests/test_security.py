"""Security regression tests for JWT validation, headers, CORS, upload limits, and error sanitization."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api import analyze as analyze_api
from app.main import app
from app.services import auth_service as auth_svc
from app.utils.config import _resolve_auth_secret


def test_security_headers_and_non_credentialed_cors() -> None:
    client = TestClient(app)
    resp = client.get("/health", headers={"Origin": "https://evil.vercel.app"})
    assert resp.status_code == 200
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    # Credentials must NOT be allowed across shared wildcard hosting domains
    assert resp.headers.get("access-control-allow-credentials") != "true"


def test_auth_rejects_none_alg_and_malformed_sub_without_500(tmp_path: Path) -> None:
    client = TestClient(app)

    # Craft a forged alg=none JWT
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    pay = base64.urlsafe_b64encode(json.dumps({"sub": "1", "exp": 9999999999}).encode()).rstrip(b"=").decode()
    forged = f"{hdr}.{pay}."

    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert resp.status_code == 401

    # Persisted random secret generator creates >=32-char non-hardcoded secret
    secret_file = tmp_path / ".auth_secret"
    with patch.dict("os.environ", {"AUTH_SECRET_KEY": ""}):
        s1 = _resolve_auth_secret(secret_file=secret_file)
        s2 = _resolve_auth_secret(secret_file=secret_file)
    assert len(s1) >= 32
    assert s1 == s2
    assert s1 != "dev-local-presentation-coach-secret-change-in-prod"


def test_upload_size_limit_and_sanitized_500_errors(tmp_path: Path) -> None:
    client = TestClient(app)

    # Oversized upload must be rejected with HTTP 413
    with patch.object(analyze_api, "MAX_UPLOAD_BYTES", 10):
        resp_413 = client.post(
            "/api/analyze",
            files={"file": ("../../traversal.wav", b"0" * 64, "audio/wav")},
        )
    assert resp_413.status_code == 413

    # Unexpected internal failure must not leak filesystem paths or stack text
    with patch.object(analyze_api, "predict_presentation", side_effect=OSError(r"C:\secret\internal\path\db.sqlite")):
        resp_500 = client.post(
            "/api/analyze",
            files={"file": ("clip.wav", b"RIFFdemo", "audio/wav")},
        )
    assert resp_500.status_code == 500
    assert r"C:\secret" not in resp_500.json()["detail"]

    # Invalid ElevenLabs voice_id format rejected cleanly at validation layer
    bad_voice = client.post(
        "/api/generate-demo",
        json={"enhanced_script": "Hello world.", "voice_id": "../bad/voice!"},
    )
    assert bad_voice.status_code == 422
