"""Prepare CREMA-D (crema_d.tar.gz or extracted AudioWAV/) for AI Presentation Coach training.

Usage (from backend/ with .venv active):
    python scripts/prepare_crema_d.py --archive "C:\\Users\\Samarth\\Downloads\\crema_d.tar.gz"
"""

from __future__ import annotations

import argparse
import csv
import shutil
import tarfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = PROJECT_ROOT / "data" / "raw" / "pusq" / "crema_d"

# Official CREMA-D sentence codes mapped to exact spoken English transcripts
CREMA_SENTENCES: dict[str, str] = {
    "IEO": "It's eleven o'clock.",
    "TIE": "That is exactly what happened.",
    "IOM": "I'm on my way to the meeting.",
    "IWW": "I wonder what this is about.",
    "TAI": "The airplane is almost full.",
    "MTI": "Maybe tomorrow it will be cold.",
    "IWL": "I would like a new alarm clock.",
    "ITH": "I think I have a doctor's appointment.",
    "DFA": "Don't forget a jacket.",
    "ITS": "I think I've seen this before.",
    "WSI": "The surface is slick.",
    "TSI": "We'll stop in a couple of minutes.",
}

# Map CREMA-D emotion + intensity tags onto 0-100 expressiveness & enjoyment targets
EMOTION_SCORES: dict[str, tuple[float, float]] = {
    "HAP": (86.0, 88.0),  # Energetic, warm -> high expressiveness & audience enjoyment
    "NEU": (52.0, 56.0),  # Calm baseline -> medium
    "ANG": (66.0, 44.0),  # High vocal force, lower audience warmth
    "DIS": (42.0, 35.0),
    "FEA": (38.0, 34.0),
    "SAD": (24.0, 28.0),  # Flat/low vocal energy -> low expressiveness
}

INTENSITY_OFFSET: dict[str, float] = {
    "LO": -6.0,
    "MD": 0.0,
    "HI": 7.0,
    "XX": 0.0,
}


def parse_crema_filename(filename: str) -> dict[str, object]:
    """Parse `<actor>_<sentence>_<emotion>_<level>.wav` metadata safely."""
    stem = Path(filename).stem
    parts = stem.split("_")
    actor_id = parts[0] if len(parts) >= 1 else stem
    sent_code = parts[1].upper() if len(parts) >= 2 else ""
    emo_code = parts[2].upper() if len(parts) >= 3 else "NEU"
    level_code = parts[3].upper() if len(parts) >= 4 else "XX"

    base_expr, base_enj = EMOTION_SCORES.get(emo_code, (50.0, 50.0))
    offset = INTENSITY_OFFSET.get(level_code, 0.0)
    expr = max(5.0, min(98.0, round(base_expr + offset, 2)))
    enj = max(5.0, min(98.0, round(base_enj + offset * 0.7, 2)))
    avg = (expr + enj) / 2.0
    quality = "high" if avg >= 70.0 else ("medium" if avg >= 40.0 else "low")

    return {
        "sample_id": f"crema_{stem}",
        "speaker_id": f"crema_actor_{actor_id}",
        "filename": Path(filename).name,
        "transcript": CREMA_SENTENCES.get(sent_code, "Presentation practice utterance."),
        "expressiveness_score": expr,
        "enjoyment_score": enj,
        "quality_class": quality,
    }


def prepare_crema_d(
    archive_path: Path | None,
    wav_dir: Path | None,
    out_dir: Path = DEFAULT_OUT_DIR,
    max_clips: int = 0,
) -> Path:
    """Extract/copy CREMA-D WAV files and write `crema_d_metadata.csv` for dataset_loader."""
    wav_out = out_dir / "wav"
    wav_out.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []

    if archive_path is not None:
        if not archive_path.exists():
            raise FileNotFoundError(f"Archive not found: {archive_path}")
        print(f"Extracting WAVs from {archive_path} into {wav_out} ...")
        with tarfile.open(archive_path, "r:*") as tf:
            for member in tf:
                if not member.isfile() or not member.name.lower().endswith(".wav"):
                    continue
                target_file = wav_out / Path(member.name).name
                if not target_file.exists():
                    src = tf.extractfile(member)
                    if src is not None:
                        with src, target_file.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                rows.append(parse_crema_filename(target_file.name))
                if max_clips > 0 and len(rows) >= max_clips:
                    break
    elif wav_dir is not None:
        if not wav_dir.exists():
            raise FileNotFoundError(f"WAV directory not found: {wav_dir}")
        for wav_file in sorted(wav_dir.rglob("*.wav")):
            target_file = wav_out / wav_file.name
            if not target_file.exists():
                shutil.copy2(wav_file, target_file)
            rows.append(parse_crema_filename(target_file.name))
            if max_clips > 0 and len(rows) >= max_clips:
                break
    else:
        raise ValueError("Provide either --archive path/to/crema_d.tar.gz or --wav-dir path/to/AudioWAV")

    if not rows:
        raise RuntimeError("No .wav files were found inside the provided CREMA-D source.")

    csv_path = out_dir.parent / "crema_d_metadata.csv"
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

    print(f"Prepared {len(rows)} CREMA-D clips in {wav_out}")
    print(f"Metadata written to {csv_path}")
    return csv_path


def main() -> None:
    default_dl = Path.home() / "Downloads" / "crema_d.tar.gz"
    parser = argparse.ArgumentParser(description="Prepare CREMA-D clips for training.")
    parser.add_argument(
        "--archive",
        type=Path,
        default=default_dl if default_dl.exists() else None,
        help="Path to crema_d.tar.gz",
    )
    parser.add_argument(
        "--wav-dir",
        type=Path,
        default=None,
        help="Optional folder of already-extracted CREMA-D .wav files",
    )
    parser.add_argument(
        "--max-clips",
        type=int,
        default=0,
        help="Optional cap on number of clips (0 = all clips, e.g. 2000 for faster training)",
    )
    args = parser.parse_args()
    prepare_crema_d(archive_path=args.archive, wav_dir=args.wav_dir, max_clips=args.max_clips)


if __name__ == "__main__":
    main()
