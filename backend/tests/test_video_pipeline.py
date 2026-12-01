"""Unit and integration tests for backend/app/pipelines/video_pipeline.py."""

from __future__ import annotations

import wave
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import pandas as pd

from app.models import ml_scoring as ms
from app.pipelines import text_pipeline as tp
from app.pipelines import video_pipeline as vp


def _create_synthetic_mp4(path: Path, fps: float = 30.0, seconds: float = 2.0) -> Path:
    """Write a small synthetic .mp4 video with moving shapes for 3-fps sampling tests."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (320, 240))
    total_frames = int(fps * seconds)

    for i in range(total_frames):
        frame = np.full((240, 320, 3), 240, dtype=np.uint8)
        # Draw a moving circle to simulate hand gesture motion in lower half
        cx = 100 + (i * 3) % 120
        cv2.circle(frame, (cx, 175), 18, (80, 125, 111), -1)
        writer.write(frame)

    writer.release()
    return path


def test_video_pipeline_skips_audio_only_and_samples_mp4_at_3fps(tmp_path: Path) -> None:
    wav_path = tmp_path / "audio_only.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 1600)

    audio_res = vp.analyze_video_file(wav_path)
    assert audio_res["has_video"] is False
    assert audio_res["frames_analyzed"] == 0

    mp4_path = _create_synthetic_mp4(tmp_path / "talk.mp4", fps=30.0, seconds=2.0)
    video_res = vp.analyze_video_file(mp4_path, sample_fps=3.0)
    assert video_res["has_video"] is True
    # 2.0s at 3 fps -> ~6 sampled frames (well below 60 total frames)
    assert 4 <= video_res["frames_analyzed"] <= 8
    assert 0.0 <= video_res["eye_contact_pct"] <= 100.0
    assert 0.0 <= video_res["posture_score"] <= 100.0
    assert 0.0 <= video_res["gesture_activity"] <= 100.0
    assert isinstance(video_res["suggestion_tip"], str) and len(video_res["suggestion_tip"]) > 0


def test_pom_visual_calibration_and_ml_scoring_blend(tmp_path: Path) -> None:
    mp4_path = _create_synthetic_mp4(tmp_path / "pom_demo.mp4", fps=30.0, seconds=1.5)
    manifest_path = tmp_path / "dataset_manifest.csv"
    pd.DataFrame(
        [
            {
                "sample_id": "pom_1",
                "dataset_source": "pom",
                "video_path": str(mp4_path),
            }
        ]
    ).to_csv(manifest_path, index=False)

    save_path = tmp_path / "pom_visual_baselines.joblib"
    baselines = vp.calibrate_pom_visual_baselines(manifest_path=manifest_path, save_path=save_path)
    assert save_path.exists()
    assert baselines["clips_calibrated"] == 1

    # Verify predict_presentation blends visual engagement and appends body-language tip
    wav_path = tmp_path / "sample.wav"
    t = np.linspace(0.0, 1.5, int(16000 * 1.5), endpoint=False)
    pcm = (0.3 * np.sin(2 * np.pi * 220 * t) * 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm.tobytes())

    mock_video = {
        "has_video": True,
        "eye_contact_pct": 42.0,
        "posture_score": 85.0,
        "gesture_activity": 60.0,
        "frames_analyzed": 5,
        "backend": "opencv_cascade",
        "suggestion_tip": "Maintain steadier eye contact with the camera during your opening.",
    }
    with (
        patch.object(tp, "_get_bert_components", return_value=(None, None)),
        patch.object(ms, "analyze_video_file", return_value=mock_video),
    ):
        pred = ms.predict_presentation(
            audio_path=wav_path,
            transcript="Hello everyone today we test visual body language scoring.",
            bundle_path=tmp_path / "missing_bundle.joblib",
            use_online_asr=False,
        )

    assert "Maintain steadier eye contact with the camera during your opening." in pred["suggestion"]
    assert pred["visual_metrics"]["has_video"] is True
    assert 0.0 <= pred["scores"]["audience_enjoyment"] <= 100.0
