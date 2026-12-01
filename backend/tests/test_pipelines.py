"""Unit tests for audio_pipeline.py, text_pipeline.py, and feature_fusion.py."""

from __future__ import annotations

import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from app.pipelines import audio_pipeline as ap
from app.pipelines import feature_fusion as ff
from app.pipelines import text_pipeline as tp


def _create_speech_with_long_pause_wav(path: Path, sr: int = 16000) -> Path:
    """Synthesize a 4.0s clip: 1.0s voiced tone -> 1.8s silence -> 1.2s voiced tone."""
    path.parent.mkdir(parents=True, exist_ok=True)
    t1 = np.linspace(0.0, 1.0, sr, endpoint=False)
    # Multi-harmonic signal resembles voiced speech energy across frequencies
    speech1 = 0.35 * (np.sin(2 * np.pi * 220 * t1) + 0.5 * np.sin(2 * np.pi * 440 * t1))
    silence = np.zeros(int(1.8 * sr), dtype=np.float32)
    t2 = np.linspace(0.0, 1.2, int(1.2 * sr), endpoint=False)
    speech2 = 0.35 * (np.sin(2 * np.pi * 240 * t2) + 0.5 * np.sin(2 * np.pi * 480 * t2))

    signal = np.concatenate([speech1, silence, speech2])
    pcm16 = (np.clip(signal, -1.0, 1.0) * 32767.0).astype("<i2")

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    return path


def test_audio_pipeline_extracts_54_features_long_pauses_and_60_bars(tmp_path: Path) -> None:
    wav_path = _create_speech_with_long_pause_wav(tmp_path / "pause_demo.wav")
    transcript = "Um basically this presentation demonstrates steady pacing and clear vocal delivery"

    result = ap.extract_audio_features(wav_path, transcript=transcript)

    # 54 acoustic features: (zcr + energy + 13 MFCCs + 12 chroma) * (mean + std)
    acoustic = result["acoustic_features"]
    assert len(acoustic) == 54
    assert "zcr_mean" in acoustic and "energy_std" in acoustic
    assert "mfcc_1_mean" in acoustic and "mfcc_13_std" in acoustic
    assert "chroma_1_mean" in acoustic and "chroma_12_std" in acoustic
    assert all(np.isfinite(val) for val in acoustic.values())

    # Long pause (> 1.2 s) must be detected around [1.0, 2.8]
    assert result["pause_count"] >= 1
    assert result["avg_pause_length"] > 1.2
    assert len(result["long_pauses"]) >= 1
    start_sec, end_sec = result["long_pauses"][0]
    assert (end_sec - start_sec) > 1.2

    # Exactly 60 normalized visualizer bars
    bars = result["waveform_bars"]
    assert len(bars) == 60
    assert all(set(b.keys()) == {"amplitude", "is_long_pause", "timestamp"} for b in bars)
    assert all(0.0 <= b["amplitude"] <= 1.0 for b in bars)
    assert any(b["is_long_pause"] is True for b in bars)
    assert any(b["is_long_pause"] is False for b in bars)
    assert result["wpm"] > 0.0


def test_text_pipeline_embeddings_fillers_grammar_and_fallback(tmp_path: Path) -> None:
    wav_path = _create_speech_with_long_pause_wav(tmp_path / "asr_fallback.wav")

    # Offline fallback returns fallback_transcript cleanly without crashing
    asr_res = tp.transcribe_audio(wav_path, fallback_transcript="Hello world", use_online_asr=False)
    assert asr_res == {
        "transcript": "Hello world",
        "source": "offline_fallback",
        "words": [],
        "long_pauses": [],
    }

    sample_text = (
        "Um, you know, I like basically wanted to show a apple to the the audience "
        "because they is ready and could of finished earlier, uh, uh-huh."
    )
    filler_res = tp.count_filler_words(sample_text)
    assert filler_res["filler_word_count"] == 6
    assert filler_res["breakdown"] == {
        "you know": 1,
        "uh-huh": 1,
        "basically": 1,
        "like": 1,
        "um": 1,
        "uh": 1,
    }

    grammar_count = tp.count_grammar_errors(sample_text)
    # "a apple", "the the", "they is", "could of" -> 4 errors
    assert grammar_count >= 4

    # Avoid network download in unit test if bert-base-uncased is not cached locally
    with patch.object(tp, "_get_bert_components", return_value=(None, None)):
        text_res = tp.extract_text_features(text=sample_text)

    assert text_res["bert_embedding"].shape == (768,)
    assert text_res["fasttext_embedding"].shape == (300,)
    assert text_res["bert_embedding"].dtype == np.float32
    assert text_res["fasttext_embedding"].dtype == np.float32
    assert text_res["filler_word_count"] == 6
    assert text_res["grammar_error_count"] >= 4


def test_feature_fusion_preserves_metadata_and_fuses_columns(tmp_path: Path) -> None:
    wav1 = _create_speech_with_long_pause_wav(tmp_path / "clip1.wav")
    wav2 = _create_speech_with_long_pause_wav(tmp_path / "clip2.wav")

    manifest_path = tmp_path / "dataset_manifest.csv"
    pd.DataFrame(
        [
            {
                "sample_id": "s1",
                "dataset_source": "pusq",
                "speaker_id": "spk_1",
                "audio_path": str(wav1),
                "video_path": "",
                "transcript": "Welcome to our presentation on resilient audio pipelines",
                "reference_wpm": 140.0,
                "expressiveness_score": 82.0,
                "enjoyment_score": 80.0,
                "quality_class": "high",
                "split": "train",
            },
            {
                "sample_id": "s2",
                "dataset_source": "tedlium",
                "speaker_id": "spk_2",
                "audio_path": str(wav2),
                "video_path": "",
                "transcript": "Um basically we tested voice activity detection today",
                "reference_wpm": 150.0,
                "expressiveness_score": 65.0,
                "enjoyment_score": 65.0,
                "quality_class": "medium",
                "split": "val",
            },
        ]
    ).to_csv(manifest_path, index=False)

    out_parquet = tmp_path / "features.parquet"

    with patch.object(tp, "_get_bert_components", return_value=(None, None)):
        try:
            fused_df = ff.build_fused_features(manifest_path=manifest_path, output_path=out_parquet)
            assert out_parquet.exists()
        except ImportError:
            # pyarrow/fastparquet not compatible/installed yet in sandbox; verify DataFrame fusion via mock
            with (
                patch.object(ff, "_ensure_parquet_engine", return_value=None),
                patch.object(pd.DataFrame, "to_parquet", return_value=None) as mock_parquet,
            ):
                fused_df = ff.build_fused_features(manifest_path=manifest_path, output_path=out_parquet)
                mock_parquet.assert_called_once()

    assert len(fused_df) == 2
    assert list(fused_df["dataset_source"]) == ["pusq", "tedlium"]
    assert list(fused_df["split"]) == ["train", "val"]
    assert list(fused_df["reference_wpm"]) == [140.0, 150.0]
    assert list(fused_df["quality_class"]) == ["high", "medium"]
    assert "bert_0" in fused_df.columns and "bert_767" in fused_df.columns
    assert "ft_0" in fused_df.columns and "ft_299" in fused_df.columns
    assert "mfcc_1_mean" in fused_df.columns and "chroma_12_std" in fused_df.columns
    assert fused_df.loc[1, "filler_word_count"] == 2  # "Um", "basically"
