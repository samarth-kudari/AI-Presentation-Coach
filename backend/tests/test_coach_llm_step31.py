"""Tests for Step 3.1 coach_llm service and /api/enhance-script & /api/chat-practice routes."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.services import coach_llm as cl
from app.utils.config import Settings


def test_enhance_script_calls_hydrogen_json_mode_and_parses_response() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(
        text=json.dumps(
            {
                "enhanced_script": "[EMPHASIS] Today we streamline presentations. [PAUSE 1.5s] Let us see how.",
                "changes_made": [
                    "Removed 3 filler words",
                    "Added 1.5s breathing pause before key point",
                ],
            }
        )
    )

    api_client = TestClient(app)
    with (
        patch.object(cl, "settings", Settings(gemini_api_key="test_key")),
        patch.object(cl, "_create_hydrogen_client", return_value=mock_client),
    ):
        resp = api_client.post(
            "/api/enhance-script",
            json={
                "transcript": "Um today we like basically streamline presentations.",
                "filler_words": {"total": 3, "breakdown": {"um": 1, "like": 1, "basically": 1}},
                "pause_timestamps": [[1.5, 3.0]],
            },
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["model"] == "hydrogen"
    assert data["used_fallback"] is False
    assert "[PAUSE 1.5s]" in data["enhanced_script"]
    assert "[EMPHASIS]" in data["enhanced_script"]
    assert len(data["changes_made"]) == 2

    call_kwargs = mock_client.models.generate_content.call_args.kwargs
    assert call_kwargs["model"] == "hydrogen"
    assert call_kwargs["config"].response_mime_type == "application/json"


def test_enhance_script_and_practice_chat_offline_fallback() -> None:
    api_client = TestClient(app)

    # 1. Offline when has_gemini is False
    with patch.object(cl, "settings", Settings()):
        enhance_resp = api_client.post(
            "/api/enhance-script",
            json={
                "transcript": "Um welcome everyone. Like let us look at the results basically.",
                "filler_words": {"total": 3},
                "pause_timestamps": [[2.0, 3.6]],
            },
        )
        chat_resp = api_client.post(
            "/api/chat-practice",
            json={
                "transcript": "Our microservices reduced inference latency across edge nodes.",
                "chat_history": [],
                "user_message": "",
            },
        )

    assert enhance_resp.status_code == 200
    e_data = enhance_resp.json()
    assert e_data["used_fallback"] is True
    assert "[PAUSE 1.5s]" in e_data["enhanced_script"]
    assert "um" not in e_data["enhanced_script"].lower().split()

    assert chat_resp.status_code == 200
    c_data = chat_resp.json()
    assert c_data["used_fallback"] is True
    assert len(c_data["audience_question"]) > 10

    # 2. Quota/network drop fallback when Gemini raises an error
    with (
        patch.object(cl, "settings", Settings(gemini_api_key="test_key")),
        patch.object(cl, "_create_hydrogen_client", side_effect=RuntimeError("429 Quota exceeded")),
    ):
        chat_fallback = api_client.post(
            "/api/chat-practice",
            json={
                "transcript": "We built a real-time speech coach.",
                "chat_history": [{"role": "assistant", "content": "What was the hardest bug?"}],
                "user_message": "Handling noisy microphone audio in real time was the hardest part.",
            },
        )
    assert chat_fallback.status_code == 200
    assert chat_fallback.json()["used_fallback"] is True
    assert len(chat_fallback.json()["feedback"]) > 10
