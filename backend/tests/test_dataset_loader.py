"""Unit tests for backend/app/pipelines/dataset_loader.py."""

from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pandas as pd

from app.pipelines import dataset_loader as dl


def _write_test_wav(path: Path, sample_rate: int = 44100, channels: int = 2, duration_sec: float = 0.5) -> None:
    """Create a synthetic WAV file with configurable sample rate and channels."""
    path.parent.mkdir(parents=True, exist_ok=True)
    num_frames = int(sample_rate * duration_sec)
    t = np.linspace(0.0, duration_sec, num_frames, endpoint=False)
    mono = (0.3 * np.sin(2.0 * np.pi * 440.0 * t) * 32767.0).astype("<i2")
    if channels == 2:
        data = np.column_stack([mono, mono]).reshape(-1)
    else:
        data = mono
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(data.tobytes())


def _write_test_sph(path: Path, sample_rate: int = 16000, duration_sec: float = 0.5) -> None:
    """Create a synthetic uncompressed 16-bit PCM NIST_1A SPHERE (.sph) file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    num_frames = int(sample_rate * duration_sec)
    t = np.linspace(0.0, duration_sec, num_frames, endpoint=False)
    pcm = (0.25 * np.sin(2.0 * np.pi * 300.0 * t) * 32767.0).astype("<i2")
    header_lines = [
        "NIST_1A",
        "   1024",
        f"sample_rate -i {sample_rate}",
        "channel_count -i 1",
        "sample_byte_format -s2 01",
        "end_head",
    ]
    header_text = "\n".join(header_lines) + "\n"
    header_bytes = header_text.encode("ascii").ljust(1024, b" ")
    path.write_bytes(header_bytes + pcm.tobytes())


def test_ignores_gitkeep_and_hidden_files(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    for folder in ["pusq", "pom", "ravdess", "tedlium/dev", "tedlium/test", "jfleg"]:
        target = raw_dir / folder
        target.mkdir(parents=True, exist_ok=True)
        (target / ".gitkeep").write_text("", encoding="utf-8")
        (target / ".DS_Store").write_text("junk", encoding="utf-8")

    assert dl.raw_folders_are_empty(raw_dir) is True
    assert dl.load_pusq_dataset(raw_dir / "pusq", tmp_path / "audio_16k") == []
    assert dl.load_pom_dataset(raw_dir / "pom", tmp_path / "audio_16k") == []
    assert dl.load_tedlium_dataset(raw_dir / "tedlium", tmp_path / "audio_16k") == []
    assert dl.load_ravdess_dataset(raw_dir / "ravdess", tmp_path / "audio_16k") == []


def test_standardize_audio_converts_stereo_44k_to_mono_16k_and_skips_existing(tmp_path: Path) -> None:
    src = tmp_path / "stereo_44k.wav"
    dst = tmp_path / "out" / "mono_16k.wav"
    _write_test_wav(src, sample_rate=44100, channels=2, duration_sec=0.5)

    out_path = dl.standardize_audio_to_16k(src, dst)
    assert out_path.exists()
    with wave.open(str(out_path), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == 16000
        assert wf.getsampwidth() == 2

    # Mutate mtime check: calling again must skip without rewriting
    first_mtime = out_path.stat().st_mtime_ns
    dl.standardize_audio_to_16k(src, dst)
    assert out_path.stat().st_mtime_ns == first_mtime


def test_pusq_and_pom_and_ravdess_loaders(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    out_dir = tmp_path / "audio_16k"

    # PuSQ fixture
    pusq_dir = raw_dir / "pusq"
    _write_test_wav(pusq_dir / "clips" / "talk1.wav", sample_rate=22050, channels=1, duration_sec=1.0)
    pd.DataFrame(
        [
            {
                "clip_id": "talk1",
                "speaker_id": "spk_p1",
                "transcript": "Hello world this is a clear presentation test",
                "expressiveness": 4.5,  # 1-5 scale -> 87.5
                "audience_enjoyment": 4.0,  # 1-5 scale -> 75.0
                "overall_quality": "high",
            }
        ]
    ).to_csv(pusq_dir / "metadata.csv", index=False)

    pusq_rows = dl.load_pusq_dataset(pusq_dir, out_dir)
    assert len(pusq_rows) == 1
    assert pusq_rows[0]["dataset_source"] == "pusq"
    assert pusq_rows[0]["expressiveness_score"] == 87.5
    assert pusq_rows[0]["enjoyment_score"] == 75.0
    assert pusq_rows[0]["quality_class"] == "high"
    assert Path(pusq_rows[0]["audio_path"]).exists()

    # POM fixture (.csd JSON + paired .wav and .mp4)
    pom_dir = raw_dir / "pom"
    _write_test_wav(pom_dir / "pom_clip_1.wav", sample_rate=16000, channels=1, duration_sec=1.0)
    (pom_dir / "pom_clip_1.mp4").write_bytes(b"fake_mp4_placeholder")
    (pom_dir / "annotations.csd").write_text(
        json.dumps(
            {
                "pom_clip_1": {
                    "speaker_id": "pom_spk_1",
                    "transcript": "I strongly encourage trying this approach today",
                    "confidence": 6.0,  # 1-7 scale -> 83.33
                    "persuasiveness": 5.5,  # 1-7 scale -> 75.0
                }
            }
        ),
        encoding="utf-8",
    )

    pom_rows = dl.load_pom_dataset(pom_dir, out_dir)
    assert len(pom_rows) == 1
    assert pom_rows[0]["dataset_source"] == "pom"
    assert pom_rows[0]["has_video"] is True
    assert pom_rows[0]["video_path"].endswith("pom_clip_1.mp4")
    assert pom_rows[0]["expressiveness_score"] == 83.33
    assert pom_rows[0]["enjoyment_score"] == 75.0

    # RAVDESS fixture (03 = high, 01 = low)
    ravdess_actor = raw_dir / "ravdess" / "Actor_01"
    _write_test_wav(ravdess_actor / "03-01-03-01-01-01-01.wav", sample_rate=16000, channels=1)
    _write_test_wav(ravdess_actor / "03-01-01-01-01-01-01.wav", sample_rate=16000, channels=1)
    rav_rows = dl.load_ravdess_dataset(raw_dir / "ravdess", out_dir)
    assert len(rav_rows) == 2
    assert {r["quality_class"] for r in rav_rows} == {"high", "low"}
    assert all(r["dataset_source"] == "ravdess" for r in rav_rows)


def test_tedlium_stm_and_sph_loader(tmp_path: Path) -> None:
    ted_dir = tmp_path / "tedlium"
    out_dir = tmp_path / "audio_16k"

    _write_test_sph(ted_dir / "dev" / "sph" / "TalkA.sph", sample_rate=16000, duration_sec=1.0)
    (ted_dir / "dev" / "stm").mkdir(parents=True, exist_ok=True)
    (ted_dir / "dev" / "stm" / "TalkA.stm").write_text(
        "\n".join(
            [
                ";; comment line",
                "TalkA 1 TalkA_spk 0.0 2.0 <o,f0,male> Hello everyone welcome to the talk",
                "TalkA 1 inter_segment_gap 2.0 3.0 <o,,> ignore_time_segment_in_scoring",
                "TalkA 1 TalkA_spk 3.0 5.0 <o,f0,male> Let us begin right now",
            ]
        ),
        encoding="utf-8",
    )

    _write_test_wav(ted_dir / "test" / "TalkB.wav", sample_rate=16000, channels=1, duration_sec=1.0)
    (ted_dir / "test" / "TalkB.stm").write_text(
        "TalkB 1 TalkB_spk 0.0 3.0 <o,f0,female> Testing final presentation segment today\n",
        encoding="utf-8",
    )

    rows = dl.load_tedlium_dataset(ted_dir, out_dir)
    assert len(rows) == 2
    by_split = {r["split"]: r for r in rows}
    assert set(by_split.keys()) == {"val", "test"}
    assert by_split["val"]["dataset_source"] == "tedlium"
    assert by_split["val"]["reference_wpm"] > 0.0
    assert Path(by_split["val"]["audio_path"]).exists()


def test_verify_pipeline_creates_12_clips_demo_and_disjoint_manifest(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"
    (raw_dir / "pusq").mkdir(parents=True)
    (raw_dir / "pusq" / ".gitkeep").write_text("", encoding="utf-8")

    df = dl.run_pipeline(raw_dir=raw_dir, processed_dir=processed_dir, verify=True)

    assert len(df) == 12
    assert list(df.columns) == dl.MANIFEST_COLUMNS
    assert (processed_dir / "sample_demo.wav").exists()
    assert (processed_dir / "dataset_manifest.csv").exists()

    # Check speaker-disjoint guarantee across train, val, and test
    train_spk = set(df[df["split"] == "train"]["speaker_id"])
    val_spk = set(df[df["split"] == "val"]["speaker_id"])
    test_spk = set(df[df["split"] == "test"]["speaker_id"])
    assert train_spk.isdisjoint(val_spk)
    assert train_spk.isdisjoint(test_spk)
    assert val_spk.isdisjoint(test_spk)
