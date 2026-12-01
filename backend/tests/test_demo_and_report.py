"""Tests for Step 3.3 demo_enhancer, POST /api/generate-demo, and /static serving."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.services import demo_enhancer as de
from app.utils.config import Settings


def test_split_script_strips_emphasis_and_splits_pause_tags() -> None:
    script = (
        "[EMPHASIS] Good morning everyone. [PAUSE 1.5s] "
        "Here is our [EMPHASIS] core architecture. [PAUSE 1.5s] Thank you!"
    )
    segments = de.split_script_on_pauses(script)
    assert segments == [
        "Good morning everyone.",
        "Here is our core architecture.",
        "Thank you!",
    ]


def test_generate_demo_endpoint_serves_static_wav_and_timed_captions(tmp_path: Path) -> None:
    script = "[EMPHASIS] Welcome to the demo. [PAUSE 1.5s] Notice the clear pause."

    fake_pcm = b"\x02\x00" * 2400  # 0.1s at 24000 Hz
    mock_el = MagicMock()
    mock_el.text_to_speech.convert.return_value = [fake_pcm]

    out_dir = de.DEMOS_STATIC_DIR
    created_files: list[Path] = []
    client = TestClient(app)

    try:
        with (
            patch.object(de, "settings", Settings(elevenlabs_api_key="el_test_key")),
            patch.object(de, "ElevenLabs", return_value=mock_el),
        ):
            resp = client.post("/api/generate-demo", json={"enhanced_script": script})

        assert resp.status_code == 200
        payload = resp.json()
        assert payload["provider"] == "elevenlabs"
        assert payload["segment_count"] == 2
        assert payload["pause_count"] == 1
        assert payload["pause_duration_sec"] == 1.5
        assert payload["audio_url"].startswith("/static/demos/")
        assert len(payload["captions"]) == 2
        assert payload["captions"][0]["text"] == "Welcome to the demo."
        assert payload["captions"][0]["pause_after_sec"] == 1.5
        assert payload["captions"][1]["text"] == "Notice the clear pause."

        saved_file = out_dir / Path(payload["audio_url"]).name
        created_files.append(saved_file)
        assert saved_file.exists()

        # Verify FastAPI StaticFiles serves the generated WAV cleanly
        audio_resp = client.get(payload["audio_url"])
        assert audio_resp.status_code == 200
        assert audio_resp.content[:4] == b"RIFF"
    finally:
        for f in created_files:
            f.unlink(missing_ok=True)
