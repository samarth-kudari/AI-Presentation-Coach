"""Prepare TESS (Toronto Emotional Speech Set Parquet) for AI Presentation Coach training.

Usage (from backend/ with .venv active):
    python -m scripts.prepare_tess --parquet "D:\\train-00000-of-00001.parquet"
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = PROJECT_ROOT / "data" / "raw" / "pusq" / "tess"

TESS_EMOTION_SCORES: dict[str, tuple[float, float]] = {
    "happy": (88.0, 90.0),
    "pleasant surprise": (82.0, 84.0),
    "pleasant_surprise": (82.0, 84.0),
    "surprise": (82.0, 84.0),
    "neutral": (54.0, 58.0),
    "angry": (66.0, 44.0),
    "disgust": (42.0, 35.0),
    "fear": (38.0, 34.0),
    "sad": (24.0, 28.0),
}


def prepare_tess(
    parquet_path: Path,
    out_dir: Path = DEFAULT_OUT_DIR,
    max_clips: int = 0,
) -> Path:
    """Extract WAV clips from TESS parquet and write `tess_metadata.csv` in data/raw/pusq/."""
    if not parquet_path.exists():
        raise FileNotFoundError(f"Parquet file not found: {parquet_path}")

    df = pd.read_parquet(parquet_path)
    wav_out = out_dir / "wav"
    wav_out.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, object]] = []
    for idx, row in df.iterrows():
        raw_name = str(row.get("file") or f"tess_{idx}.wav").strip()
        filename = Path(raw_name).name
        if not filename.lower().endswith(".wav"):
            filename = f"{Path(filename).stem}.wav"

        audio_obj = row.get("audio")
        audio_bytes = audio_obj.get("bytes") if isinstance(audio_obj, dict) else audio_obj
        if not isinstance(audio_bytes, (bytes, bytearray)) or len(audio_bytes) == 0:
            continue

        target_wav = wav_out / filename
        if not target_wav.exists():
            target_wav.write_bytes(bytes(audio_bytes))

        prefix = filename.split("_")[0].upper()
        speaker_code = "OAF" if prefix in {"OA", "OAF"} else ("YAF" if prefix == "YAF" else prefix)

        emo_key = str(row.get("emotion") or "neutral").strip().lower()
        expr, enj = TESS_EMOTION_SCORES.get(emo_key, (50.0, 50.0))
        avg = (expr + enj) / 2.0
        quality = "high" if avg >= 70.0 else ("medium" if avg >= 40.0 else "low")
        transcript = str(row.get("transcription") or "Presentation practice utterance.").strip()

        rows.append(
            {
                "sample_id": f"tess_{Path(filename).stem}",
                "speaker_id": f"tess_{speaker_code}",
                "filename": filename,
                "transcript": transcript,
                "expressiveness_score": expr,
                "enjoyment_score": enj,
                "quality_class": quality,
            }
        )
        if max_clips > 0 and len(rows) >= max_clips:
            break

    if not rows:
        raise RuntimeError(f"No valid audio rows found in {parquet_path}")

    csv_path = out_dir.parent / "tess_metadata.csv"
    fieldnames = [
        "sample_id",
        "speaker_id",
        "filename",
        "transcript",
        "expressiveness_score",
        "enjoyment_score",
        "quality_class",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Prepared {len(rows)} TESS clips in {wav_out}")
    print(f"Metadata written to {csv_path}")
    return csv_path


def main() -> None:
    default_pq = Path(r"D:\train-00000-of-00001.parquet")
    parser = argparse.ArgumentParser(description="Prepare TESS parquet dataset for training.")
    parser.add_argument(
        "--parquet",
        type=Path,
        default=default_pq,
        help="Path to TESS train-00000-of-00001.parquet",
    )
    parser.add_argument(
        "--max-clips",
        type=int,
        default=0,
        help="Optional cap on number of clips (0 = all 2,800 clips)",
    )
    args = parser.parse_args()
    prepare_tess(parquet_path=args.parquet, max_clips=args.max_clips)


if __name__ == "__main__":
    main()
