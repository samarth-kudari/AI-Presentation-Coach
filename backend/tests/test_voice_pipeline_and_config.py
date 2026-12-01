"""Tests for app.utils.config, 3-tier transcription waterfall, and demo_enhancer."""

from __future__ import annotations

import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.pipelines import text_pipeline as tp
from app.services import demo_enhancer as de
from app.utils.config import Settings, mask_key, print_key_status


def test_config_loads_flags_ignores_placeholders_and_masks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "GEMINI_API_KEY=AIzaSyExampleKey1234569xQ",
                "ASSEMBLYAI_API_KEY=your_assemblyai_key_here",
                "GROQ_API_KEY=   ",
                "ELEVENLABS_API_KEY=sk_test_secret_999",
            ]
        ),
        encoding="utf-8",
    )
    for k in ("GEMINI_API_KEY", "ASSEMBLYAI_API_KEY", "GROQ_API_KEY", "ELEVENLABS_API_KEY"):
        monkeypatch.delenv(k, raising=False)

    cfg = Settings.from_env(env_path=env_file)
    assert cfg.has_gemini is True
    assert cfg.has_assemblyai is False
    assert cfg.has_groq is False
    assert cfg.has_elevenlabs is True
    assert mask_key("AIzaSyExampleKey1234569xQ") == "AIza****9xQ"

    print_key_status(cfg)
    captured = capsys.readouterr().out
    assert "ACTIVE (AIza****9xQ)" in captured
    assert "OFFLINE FALLBACK" in captured
    assert "AIzaSyExampleKey1234569xQ" not in captured
    assert "sk_test_secret_999" not in captured


def test_three_tier_transcription_waterfall_and_pause_gaps(tmp_path: Path) -> None:
    wav_path = tmp_path / "sample.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 1600)

    # Tier 1: AssemblyAI succeeds -> ms converted to sec, >1.2s pause detected
    active_all = Settings(
        gemini_api_key="g",
        assemblyai_api_key="aai_key",
        groq_api_key="groq_key",
        elevenlabs_api_key="el_key",
    )
    aai_result = {
        "transcript": "Hello um uh-huh everyone",
        "source": "assemblyai",
        "words": [
            {"word": "Hello", "start": 0.1, "end": 0.5},
            {"word": "um", "start": 2.0, "end": 2.2},  # 1.5s gap > 1.2s
            {"word": "uh-huh", "start": 2.3, "end": 2.6},
            {"word": "everyone", "start": 2.7, "end": 3.1},
        ],
        "long_pauses": [[0.5, 2.0]],
    }
    with (
        patch.object(tp, "settings", active_all),
        patch.object(tp, "_transcribe_with_assemblyai", return_value=aai_result),
    ):
        res1 = tp.transcribe_audio(wav_path, use_online_asr=True)
    assert res1["source"] == "assemblyai"
    assert res1["long_pauses"] == [[0.5, 2.0]]

    # Tier 2: AssemblyAI fails -> falls back to Groq Whisper
    groq_result = {
        "transcript": "Hello everyone",
        "source": "groq_whisper",
        "words": [
            {"word": "Hello", "start": 0.0, "end": 0.4},
            {"word": "everyone", "start": 1.9, "end": 2.4},  # 1.5s gap > 1.2s
        ],
        "long_pauses": [[0.4, 1.9]],
    }
    with (
        patch.object(tp, "settings", active_all),
        patch.object(tp, "_transcribe_with_assemblyai", side_effect=RuntimeError("Rate limited")),
        patch.object(tp, "_transcribe_with_groq", return_value=groq_result),
    ):
        res2 = tp.transcribe_audio(wav_path, use_online_asr=True)
    assert res2["source"] == "groq_whisper"
    assert res2["long_pauses"] == [[0.4, 1.9]]

    # Tier 3: Both fail -> offline fallback returns fallback_transcript cleanly
    with (
        patch.object(tp, "settings", active_all),
        patch.object(tp, "_transcribe_with_assemblyai", side_effect=RuntimeError("Offline")),
        patch.object(tp, "_transcribe_with_groq", side_effect=RuntimeError("Offline")),
        patch.object(tp, "_transcribe_offline", return_value={"transcript": "Offline text", "source": "offline_fallback", "words": [], "long_pauses": []}),
    ):
        res3 = tp.transcribe_audio(wav_path, fallback_transcript="Offline text", use_online_asr=True)
    assert res3["source"] == "offline_fallback"
    assert res3["transcript"] == "Offline text"


def test_demo_enhancer_splits_pauses_stitches_1500ms_silence_and_falls_back(tmp_path: Path) -> None:
    script = "Welcome everyone. [PAUSE 1.5s] Let us review our architecture. [PAUSE 1.5s] Thank you."
    segments = de.split_script_on_pauses(script)
    assert segments == [
        "Welcome everyone.",
        "Let us review our architecture.",
        "Thank you.",
    ]

    # Mock ElevenLabs client yielding 0.1s (2400 frames = 4800 bytes) of PCM per segment
    fake_chunk = b"\x01\x00" * 2400
    mock_el_instance = MagicMock()
    mock_el_instance.text_to_speech.convert.return_value = [fake_chunk]

    out_wav = tmp_path / "demo_el.wav"
    with (
        patch.object(de, "settings", Settings(elevenlabs_api_key="el_active")),
        patch.object(de, "ElevenLabs", return_value=mock_el_instance),
    ):
        el_res = de.generate_demo_voiceover(script, out_wav)

    assert el_res["provider"] == "elevenlabs"
    assert el_res["segment_count"] == 3
    assert el_res["pause_count"] == 2
    assert out_wav.exists()

    # Verify total WAV frames: 3 * 0.1s speech + 2 * 1.5s silence = 3.3s at 24000 Hz = 79200 frames
    with wave.open(str(out_wav), "rb") as wf:
        assert wf.getframerate() == 24000
        assert wf.getnchannels() == 1
        assert wf.getnframes() == (3 * 2400) + (2 * int(24000 * 1.5))

    # Verify offline pyttsx3 fallback runs when ElevenLabs is disabled
    out_fallback = tmp_path / "demo_fallback.wav"
    with (
        patch.object(de, "settings", Settings()),
        patch.object(de, "_synthesize_with_pyttsx3", side_effect=lambda segs, p: de._synthesize_offline_placeholder(segs, p)) as mock_tts,
    ):
        fb_res = de.generate_demo_voiceover(script, out_fallback)
    assert mock_tts.called
    assert fb_res["provider"] == "pyttsx3_offline"
    assert out_fallback.exists()
