"""Multimodal feature fusion pipeline: combine audio + NLP features into Parquet.

Reads ``data/processed/dataset_manifest.csv``, runs ``audio_pipeline`` and
``text_pipeline`` on every row while preserving ``dataset_source``, ``split``,
``reference_wpm``, and target labels, and saves ``data/processed/features.parquet``.

Run from ``backend/`` with:
    python -m app.pipelines.feature_fusion
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pandas.io.parquet import get_engine

from app.pipelines.audio_pipeline import extract_audio_features
from app.pipelines.text_pipeline import (
    BERT_EMBEDDING_DIM,
    FASTTEXT_EMBEDDING_DIM,
    extract_text_features,
)

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
DEFAULT_MANIFEST_PATH = PROCESSED_DATA_DIR / "dataset_manifest.csv"
DEFAULT_OUTPUT_PATH = PROCESSED_DATA_DIR / "features.parquet"

BERT_COLUMNS = [f"bert_{i}" for i in range(BERT_EMBEDDING_DIM)]
FASTTEXT_COLUMNS = [f"ft_{i}" for i in range(FASTTEXT_EMBEDDING_DIM)]


def _safe_str(value: Any) -> str:
    """Convert pandas cell values (including NaN/None) cleanly to a stripped string."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    return str(value).strip()


def _safe_float(value: Any, default: float = 0.0) -> float:
    """Convert pandas numeric cell values safely, replacing NaN/None with ``default``."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return default
    try:
        num = float(value)
        return default if np.isnan(num) else num
    except (TypeError, ValueError):
        return default


def _ensure_parquet_engine() -> None:
    """Fail fast before processing clips if Parquet writing (pyarrow/fastparquet) is broken."""
    try:
        get_engine("auto")
    except Exception as exc:
        raise ImportError(
            "Parquet support is not ready (requires pyarrow<26 for NumPy 1.x, or fastparquet). "
            f"Run: pip install \"pyarrow>=17.0.0,<26.0.0\". Underlying error: {exc}"
        ) from exc


def _audio_cache_key(audio_path: Path) -> str:
    """Compute a fast fingerprint from file size + first 64 KB to skip duplicate audio work."""
    stat = audio_path.stat()
    with audio_path.open("rb") as handle:
        head = handle.read(65536)
    digest = hashlib.blake2b(head, digest_size=8).hexdigest()
    return f"{stat.st_size}:{digest}"


def build_fused_features(
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    use_online_asr: bool = False,
    limit: int | None = None,
) -> pd.DataFrame:
    """Extract and fuse audio + text features for every row in ``dataset_manifest.csv``.

    Beginner tip: Rather than creating 1,000+ dictionary keys inside a loop per row,
    we collect scalar metadata/acoustic features in a lightweight list and stack the
    768-d BERT and 300-d FastText arrays with NumPy before concatenating. This keeps
    memory usage low and runs much faster on thousands of clips.
    """
    _ensure_parquet_engine()

    if not manifest_path.exists():
        raise FileNotFoundError(
            f"Manifest not found at '{manifest_path}'. "
            "Run `python -m app.pipelines.dataset_loader --verify` first."
        )

    manifest_df = pd.read_csv(manifest_path)
    if limit is not None and limit > 0:
        manifest_df = manifest_df.head(limit)

    if manifest_df.empty:
        raise ValueError(f"Manifest '{manifest_path}' contains 0 rows.")

    scalar_rows: list[dict[str, Any]] = []
    bert_vectors: list[np.ndarray] = []
    fasttext_vectors: list[np.ndarray] = []
    audio_cache: dict[str, dict[str, Any]] = {}

    total_rows = len(manifest_df)
    for idx, row in manifest_df.iterrows():
        clip_start = time.perf_counter()
        sample_id = _safe_str(row.get("sample_id"))
        audio_path = Path(_safe_str(row.get("audio_path")))
        transcript = _safe_str(row.get("transcript"))

        # Reuse acoustic/VAD extraction when multiple TED-LIUM speaker rows share identical audio
        cache_key = _audio_cache_key(audio_path) if audio_path.exists() else str(audio_path)
        if cache_key in audio_cache:
            cached = audio_cache[cache_key]
            audio_res = dict(cached)
            if transcript:
                eff_sec = cached["active_speech_sec"] if cached["active_speech_sec"] > 0.2 else cached["total_duration_sec"]
                audio_res["wpm"] = round((len(transcript.split()) / eff_sec) * 60.0, 2) if eff_sec > 0 else 0.0
        else:
            audio_res = extract_audio_features(audio_path, transcript=transcript)
            audio_cache[cache_key] = audio_res

        text_res = extract_text_features(
            text=transcript,
            audio_path=audio_path,
            use_online_asr=use_online_asr,
        )

        # Combine preserved manifest columns with scalar audio + text fluency metrics
        fused_row: dict[str, Any] = {
            "sample_id": sample_id,
            "dataset_source": _safe_str(row.get("dataset_source")),
            "speaker_id": _safe_str(row.get("speaker_id")),
            "audio_path": str(audio_path),
            "video_path": _safe_str(row.get("video_path")),
            "transcript": text_res["transcript"],
            "split": _safe_str(row.get("split")),
            "reference_wpm": _safe_float(row.get("reference_wpm"), 0.0),
            "expressiveness_score": _safe_float(row.get("expressiveness_score"), 50.0),
            "enjoyment_score": _safe_float(row.get("enjoyment_score"), 50.0),
            "quality_class": _safe_str(row.get("quality_class")) or "medium",
            # Audio timing & fluency metrics
            "wpm": float(audio_res["wpm"]),
            "pause_count": int(audio_res["pause_count"]),
            "avg_pause_length": float(audio_res["avg_pause_length"]),
            "long_pause_count": len(audio_res["long_pauses"]),
            "total_duration_sec": float(audio_res["total_duration_sec"]),
            "active_speech_sec": float(audio_res["active_speech_sec"]),
            # Text fluency metrics
            "word_count": int(text_res["word_count"]),
            "filler_word_count": int(text_res["filler_word_count"]),
            "grammar_error_count": int(text_res["grammar_error_count"]),
        }
        fused_row.update(audio_res["acoustic_features"])

        scalar_rows.append(fused_row)
        bert_vectors.append(text_res["bert_embedding"])
        fasttext_vectors.append(text_res["fasttext_embedding"])

        done = len(scalar_rows)
        elapsed = time.perf_counter() - clip_start
        # Log every long clip (> 30s) individually and every 25 short clips so progress stays visible
        if audio_res["total_duration_sec"] > 30.0 or (done % 25 == 0) or (done == total_rows):
            logger.info(
                "Processed %d / %d (%s, %.1fs audio in %.1fs)",
                done,
                total_rows,
                sample_id,
                audio_res["total_duration_sec"],
                elapsed,
            )

    scalar_df = pd.DataFrame(scalar_rows)
    bert_df = pd.DataFrame(np.vstack(bert_vectors), columns=BERT_COLUMNS)
    fasttext_df = pd.DataFrame(np.vstack(fasttext_vectors), columns=FASTTEXT_COLUMNS)

    fused_df = pd.concat([scalar_df, bert_df, fasttext_df], axis=1)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fused_df.to_parquet(output_path, index=False)
    except ImportError as exc:
        raise ImportError(
            "Saving Parquet requires 'pyarrow' (or 'fastparquet'). "
            "Install it inside your venv with: pip install pyarrow"
        ) from exc

    logger.info(
        "Saved fused features (%d rows x %d columns) to %s",
        fused_df.shape[0],
        fused_df.shape[1],
        output_path,
    )
    return fused_df


def main() -> None:
    """CLI entry point for ``python -m app.pipelines.feature_fusion``."""
    parser = argparse.ArgumentParser(
        description="Extract audio + text features from dataset_manifest.csv and save features.parquet."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST_PATH,
        help="Path to dataset_manifest.csv",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Output path for features.parquet",
    )
    parser.add_argument(
        "--online-asr",
        action="store_true",
        help="Enable Google SpeechRecognition API when transcript is blank.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional max number of rows to process (useful for quick smoke tests).",
    )
    args = parser.parse_args()

    build_fused_features(
        manifest_path=args.manifest,
        output_path=args.output,
        use_online_asr=args.online_asr,
        limit=args.limit,
    )


if __name__ == "__main__":
    main()
