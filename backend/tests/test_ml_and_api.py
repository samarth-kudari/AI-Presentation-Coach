"""Tests for ml_scoring.py (training, calibration, joblib saving, prediction) and FastAPI /api/analyze."""

from __future__ import annotations

import io
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.main import app
from app.models import ml_scoring as ms
from app.pipelines import text_pipeline as tp


def _make_wav_bytes(duration_sec: float = 2.0, sr: int = 16000) -> bytes:
    """Create in-memory 16 kHz mono WAV bytes with a short silence gap."""
    t1 = np.linspace(0.0, 0.8, int(0.8 * sr), endpoint=False)
    s1 = 0.35 * np.sin(2 * np.pi * 220 * t1)
    silence = np.zeros(int(0.4 * sr), dtype=np.float32)
    t2 = np.linspace(0.0, 0.8, int(0.8 * sr), endpoint=False)
    s2 = 0.35 * np.sin(2 * np.pi * 260 * t2)
    pcm = (np.concatenate([s1, silence, s2]) * 32767.0).astype("<i2")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _build_synthetic_features_df(rng: np.random.Generator) -> pd.DataFrame:
    """Build a realistic synthetic features DataFrame matching features.parquet schema."""
    rows = []

    # TED-LIUM val + test calibration rows
    for i in range(6):
        rows.append(
            {
                "sample_id": f"ted_{i}",
                "dataset_source": "tedlium",
                "speaker_id": f"ted_spk_{i}",
                "split": "val" if i < 3 else "test",
                "reference_wpm": 150.0 + i * 5.0,
                "wpm": 150.0 + i * 5.0,
                "total_duration_sec": 100.0,
                "active_speech_sec": 80.0,
                "expressiveness_score": 65.0,
                "enjoyment_score": 65.0,
                "quality_class": "medium",
            }
        )

    # Supervised pusq / pom / ravdess rows across train (24) and test (9)
    class_specs = [
        ("low", 25.0, -1.0),
        ("medium", 58.0, 0.0),
        ("high", 88.0, 1.0),
    ]
    sources = ["pusq", "pom", "ravdess"]
    idx = 0
    for split_name, per_class in [("train", 8), ("test", 3)]:
        for cls_name, score_base, signal_shift in class_specs:
            for k in range(per_class):
                row = {
                    "sample_id": f"sup_{split_name}_{idx}",
                    "dataset_source": sources[idx % len(sources)],
                    "speaker_id": f"spk_{split_name}_{idx}",
                    "split": split_name,
                    "reference_wpm": 145.0,
                    "wpm": 145.0 + signal_shift * 15.0,
                    "pause_count": 2,
                    "avg_pause_length": 0.4,
                    "long_pause_count": 0 if cls_name == "high" else 1,
                    "total_duration_sec": 10.0,
                    "active_speech_sec": 8.0,
                    "word_count": 25,
                    "filler_word_count": 0 if cls_name == "high" else 2,
                    "grammar_error_count": 0,
                    "expressiveness_score": score_base + float(rng.normal(0, 3)),
                    "enjoyment_score": score_base + float(rng.normal(0, 3)),
                    "quality_class": cls_name,
                }
                for col in ms.AUDIO_FEATURE_COLS:
                    row[col] = float(signal_shift + rng.normal(0, 0.25))
                for col in ms.BERT_FEATURE_COLS:
                    row[col] = float(signal_shift + rng.normal(0, 0.25))
                for col in ms.FASTTEXT_FEATURE_COLS:
                    row[col] = float(signal_shift + rng.normal(0, 0.25))
                rows.append(row)
                idx += 1

    return pd.DataFrame(rows)


def test_ml_scoring_train_save_and_predict(tmp_path: Path) -> None:
    rng = np.random.default_rng(42)
    df = _build_synthetic_features_df(rng)
    features_path = tmp_path / "features.parquet"
    save_dir = tmp_path / "saved_models"

    # Mock parquet read so test runs cleanly even if pyarrow isn't installed in a minimal env
    with patch.object(pd, "read_parquet", return_value=df):
        features_path.write_bytes(b"placeholder")
        train_res = ms.train_and_evaluate(features_path=features_path, save_dir=save_dir)

    bundle_path = Path(train_res["bundle_path"])
    assert bundle_path.exists()
    assert (save_dir / "tedlium_calibration.joblib").exists()
    assert (save_dir / "svc_expressiveness.joblib").exists()
    assert (save_dir / "xgb_audience_enjoyment.joblib").exists()
    assert (save_dir / "meta_classifiers.joblib").exists()

    # Confirm all model metrics were computed and BERT vs FastText logged
    metrics = train_res["metrics"]
    for key in (
        "svc_expressiveness",
        "xgb_bert_enjoyment",
        "xgb_fasttext_comparison",
        "meta_logistic_regression",
        "meta_gaussian_nb",
    ):
        assert key in metrics
        assert "f1_weighted" in metrics[key]
        assert "pearson_r" in metrics[key]

    # Run predict_presentation on a WAV clip using the newly saved bundle
    wav_path = tmp_path / "demo.wav"
    wav_path.write_bytes(_make_wav_bytes())

    with patch.object(tp, "_get_bert_components", return_value=(None, None)):
        prediction = ms.predict_presentation(
            audio_path=wav_path,
            transcript="Hello everyone today we explore clean presentation coaching",
            bundle_path=bundle_path,
            use_online_asr=False,
        )

    assert set(prediction["scores"].keys()) == {"expressiveness", "audience_enjoyment", "clarity_pace"}
    for val in prediction["scores"].values():
        assert 0.0 <= val <= 100.0
    assert len(prediction["audience_reaction"]) == 8
    assert all(s in {"attentive", "neutral", "distracted"} for s in prediction["audience_reaction"])
    assert isinstance(prediction["suggestion"], str) and len(prediction["suggestion"]) > 0
    assert prediction["used_ml_models"] is True


def test_fastapi_health_cors_and_analyze_endpoint(tmp_path: Path) -> None:
    client = TestClient(app)

    # Health check + CORS header for Vite dev server
    health_resp = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert health_resp.status_code == 200
    assert health_resp.json() == {"status": "ok"}
    assert health_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    # Unsupported extension -> 400
    bad_resp = client.post(
        "/api/analyze",
        files={"file": ("notes.txt", b"not audio", "text/plain")},
    )
    assert bad_resp.status_code == 400

    # Valid .wav upload -> 200 with exact JSON payload structure
    wav_bytes = _make_wav_bytes(duration_sec=2.0)
    with patch.object(tp, "_get_bert_components", return_value=(None, None)):
        resp = client.post(
            "/api/analyze",
            files={"file": ("speech.wav", wav_bytes, "audio/wav")},
            data={"transcript": "Um basically this presentation tests the FastAPI analyze route"},
        )

    assert resp.status_code == 200
    payload = resp.json()
    assert set(payload.keys()) == {
        "scores",
        "waveform_bars",
        "audience_reaction",
        "suggestion",
        "transcript",
        "wpm",
        "filler_words",
        "pause_timestamps",
        "pause_breakdown",
        "visual_metrics",
    }
    assert set(payload["scores"].keys()) == {"expressiveness", "audience_enjoyment", "clarity_pace"}
    assert len(payload["waveform_bars"]) == 60
    assert len(payload["audience_reaction"]) == 8
    assert payload["filler_words"]["total"] == 2
