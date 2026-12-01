"""End-to-end integration and fresh-state tests for AI Presentation Coach.

Verifies the complete project pipeline offline in seconds using ``unittest.mock.patch``:
1. ``dataset_loader`` ignores ``.gitkeep`` placeholders and maintains zero speaker overlap.
2. ``config.py`` loads all four API keys safely without exposing raw secrets.
3. Authenticated (JWT) and Demo Guest requests succeed end-to-end across
   ``/api/analyze``, ``/api/enhance-script``, ``/api/chat-practice``, and
   ``/api/generate-demo`` (with 1.5s silence stitching).
4. Frontend ``INITIAL_ANALYSIS`` starts cleanly at ``0/100`` scores and ``0`` WPM/fillers.
"""

from __future__ import annotations

import io
import json
import re
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.pipelines import dataset_loader as dl
from app.pipelines import text_pipeline as tp
from app.services import auth_service as auth_svc
from app.services import coach_llm as cl
from app.services import demo_enhancer as de
from app.utils.config import Settings, mask_key


def _make_demo_wav_bytes(duration_sec: float = 1.6, sr: int = 16000) -> bytes:
    """Create a small in-memory 16 kHz mono WAV clip for API integration tests."""
    t = np.linspace(0.0, duration_sec, int(sr * duration_sec), endpoint=False)
    pcm = (0.3 * np.sin(2.0 * np.pi * 240.0 * t) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def test_dataset_loader_gitkeep_and_zero_speaker_overlap(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"
    for folder in ("pusq", "pom", "tedlium/dev", "tedlium/test"):
        target = raw_dir / folder
        target.mkdir(parents=True, exist_ok=True)
        (target / ".gitkeep").write_text("", encoding="utf-8")

    assert dl.raw_folders_are_empty(raw_dir) is True

    df = dl.run_pipeline(raw_dir=raw_dir, processed_dir=processed_dir, verify=True)
    assert len(df) == 12
    train_spk = set(df[df["split"] == "train"]["speaker_id"])
    val_spk = set(df[df["split"] == "val"]["speaker_id"])
    test_spk = set(df[df["split"] == "test"]["speaker_id"])
    assert train_spk.isdisjoint(val_spk)
    assert train_spk.isdisjoint(test_spk)
    assert val_spk.isdisjoint(test_spk)


def test_config_loads_all_four_keys_safely(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "GEMINI_API_KEY=AIzaTestKey12345XYZ",
                "ASSEMBLYAI_API_KEY=aai_test_key_999",
                "GROQ_API_KEY=gsk_test_key_888",
                "ELEVENLABS_API_KEY=sk_test_key_777",
            ]
        ),
        encoding="utf-8",
    )
    for var in ("GEMINI_API_KEY", "ASSEMBLYAI_API_KEY", "GROQ_API_KEY", "ELEVENLABS_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    cfg = Settings.from_env(env_path=env_file)
    assert cfg.has_gemini and cfg.has_assemblyai and cfg.has_groq and cfg.has_elevenlabs
    assert cfg.GEMINI_API_KEY == "AIzaTestKey12345XYZ"
    assert mask_key(cfg.GEMINI_API_KEY) == "AIza****XYZ"


def test_authenticated_and_guest_end_to_end_flow_offline(tmp_path: Path) -> None:
    client = TestClient(app)
    test_db = tmp_path / "e2e_users.db"
    created_demos: list[Path] = []

    mock_hydrogen = MagicMock()
    mock_hydrogen.models.generate_content.side_effect = [
        SimpleNamespace(
            text=json.dumps(
                {
                    "enhanced_script": "[EMPHASIS] Good morning! [PAUSE 1.5s] Let us inspect our results.",
                    "changes_made": ["Removed filler words", "Inserted 1.5s pause before key point"],
                }
            )
        ),
        SimpleNamespace(
            text=json.dumps(
                {
                    "feedback": "Clear, confident summary!",
                    "audience_question": "How did you ensure speaker-disjoint dataset splits?",
                    "reply": "Clear, confident summary! How did you ensure speaker-disjoint dataset splits?",
                }
            )
        ),
    ]

    mock_elevenlabs = MagicMock()
    mock_elevenlabs.text_to_speech.convert.return_value = [b"\x01\x00" * 2400]

    try:
        with (
            patch.object(auth_svc, "DEFAULT_AUTH_DB_PATH", test_db),
            patch.object(tp, "_get_bert_components", return_value=(None, None)),
            patch.object(cl, "settings", Settings(gemini_api_key="test_gemini")),
            patch.object(cl, "_create_hydrogen_client", return_value=mock_hydrogen),
            patch.object(de, "settings", Settings(elevenlabs_api_key="test_elevenlabs")),
            patch.object(de, "ElevenLabs", return_value=mock_elevenlabs),
        ):
            # 1. Register a local user & obtain JWT
            reg = client.post(
                "/api/auth/register",
                json={
                    "full_name": "E2E Presenter",
                    "email": "presenter@vtu.edu",
                    "password": "password123",
                },
            )
            assert reg.status_code == 200
            token = reg.json()["access_token"]
            auth_headers = {"Authorization": f"Bearer {token}"}

            me = client.get("/api/auth/me", headers=auth_headers)
            assert me.status_code == 200
            assert me.json()["email"] == "presenter@vtu.edu"

            # 2. Analyze presentation clip (authenticated)
            analyze_resp = client.post(
                "/api/analyze",
                headers=auth_headers,
                files={"file": ("e2e.wav", _make_demo_wav_bytes(), "audio/wav")},
                data={"transcript": "Um welcome everyone to our AI presentation coach demo."},
            )
            assert analyze_resp.status_code == 200
            analysis = analyze_resp.json()
            assert len(analysis["waveform_bars"]) == 60
            assert len(analysis["audience_reaction"]) == 8

            # 3. Enhance script with Google Hydrogen (model="hydrogen")
            enhance_resp = client.post(
                "/api/enhance-script",
                headers=auth_headers,
                json={
                    "transcript": analysis["transcript"],
                    "filler_words": analysis["filler_words"],
                    "pause_timestamps": analysis["pause_timestamps"],
                },
            )
            assert enhance_resp.status_code == 200
            enhanced = enhance_resp.json()
            assert enhanced["model"] == "hydrogen"
            assert "[PAUSE 1.5s]" in enhanced["enhanced_script"]

            # 4. Practice Q&A with Demo Guest (no Bearer header required)
            chat_resp = client.post(
                "/api/chat-practice",
                json={
                    "transcript": analysis["transcript"],
                    "chat_history": [],
                    "user_message": "We used GroupShuffleSplit on speaker_id.",
                },
            )
            assert chat_resp.status_code == 200
            assert "speaker-disjoint" in chat_resp.json()["audience_question"]

            # 5. Generate Improved Demo with ElevenLabs + 1.5s silence stitching
            demo_resp = client.post(
                "/api/generate-demo",
                json={"enhanced_script": enhanced["enhanced_script"]},
            )
            assert demo_resp.status_code == 200
            demo_data = demo_resp.json()
            assert demo_data["provider"] == "elevenlabs"
            assert demo_data["pause_count"] == 1
            assert demo_data["pause_duration_sec"] == 1.5

            saved_wav = de.DEMOS_STATIC_DIR / Path(demo_data["audio_url"]).name
            created_demos.append(saved_wav)
            assert saved_wav.exists()
    finally:
        for wav in created_demos:
            wav.unlink(missing_ok=True)


def test_frontend_initial_analysis_is_zeroed() -> None:
    """Confirm frontend/src/services/api.js opens cleanly at 0/100 fresh state."""
    api_js_path = Path(__file__).resolve().parents[2] / "frontend" / "src" / "services" / "api.js"
    content = api_js_path.read_text(encoding="utf-8")

    assert "export const INITIAL_ANALYSIS" in content
    assert re.search(r"expressiveness:\s*0\b", content)
    assert re.search(r"audience_enjoyment:\s*0\b", content)
    assert re.search(r"clarity_pace:\s*0\b", content)
    assert re.search(r"wpm:\s*0\b", content)
    assert re.search(r"previewDurationSec:\s*0\b", content)
