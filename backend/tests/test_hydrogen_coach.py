"""Unit and API tests for Google Hydrogen (hydrogen) script enhancement & coach chat."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import hydrogen_coach as hc


def test_missing_or_placeholder_api_key_returns_503(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    empty_env = tmp_path / ".env"
    empty_env.write_text("GEMINI_API_KEY=your_key_here\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(hc.CoachConfigurationError):
        hc.get_genai_client(env_path=empty_env)

    client = TestClient(app)
    with patch.object(hc, "get_genai_client", side_effect=hc.CoachConfigurationError("Missing key")):
        resp = client.post("/api/coach/enhance-script", json={"script": "Hello everyone."})
        assert resp.status_code == 503


def test_enhance_script_uses_hydrogen_model_and_parses_json() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(
        text=(
            "```json\n"
            + json.dumps(
                {
                    "enhanced_script": "Good morning! [PAUSE] Let us look at how AI improves delivery.",
                    "key_improvements": ["Removed filler words", "Added opening pause cue"],
                    "estimated_wpm_target": 150,
                    "opening_hook_tip": "Smile and pause 1 second after your greeting.",
                }
            )
            + "\n```"
        )
    )

    api_client = TestClient(app)
    with patch.object(hc, "get_genai_client", return_value=mock_client):
        resp = api_client.post(
            "/api/coach/enhance-script",
            json={
                "script": "Um basically today I want to talk about AI.",
                "target_tone": "confident",
                "target_duration_minutes": 3.0,
                "focus_areas": ["clarity", "pacing"],
            },
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["model"] == "gemini-4-hydrogen"
    assert "[PAUSE]" in data["enhanced_script"]
    assert len(data["key_improvements"]) == 2
    assert data["estimated_wpm_target"] == 150

    call_kwargs = mock_client.models.generate_content.call_args.kwargs
    assert call_kwargs["model"] == "gemini-4-hydrogen"


def test_chat_with_coach_formats_history_context_and_uses_hydrogen() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(
        text="Your 172 WPM pace is right near the TED benchmark—just trim the 1.8s pause at 12s."
    )

    api_client = TestClient(app)
    with patch.object(hc, "get_genai_client", return_value=mock_client):
        resp = api_client.post(
            "/api/coach/chat",
            json={
                "message": "How can I improve my pacing?",
                "history": [
                    {"role": "user", "content": "How did I do?"},
                    {"role": "assistant", "content": "Great energy overall!"},
                ],
                "analysis_context": {
                    "scores": {"expressiveness": 78, "audience_enjoyment": 74, "clarity_pace": 81},
                    "wpm": 172.0,
                    "filler_words": {"total": 1, "breakdown": {"um": 1}},
                    "pause_timestamps": [[12.0, 13.8]],
                },
            },
        )

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["model"] == "gemini-4-hydrogen"
    assert "172 WPM" in payload["reply"]
    assert len(payload["suggested_followups"]) == 3

    call_kwargs = mock_client.models.generate_content.call_args.kwargs
    assert call_kwargs["model"] == "gemini-4-hydrogen"
    contents = call_kwargs["contents"]
    assert [c.role for c in contents] == ["user", "model", "user"]
    assert "172.0 WPM" in contents[-1].parts[0].text
