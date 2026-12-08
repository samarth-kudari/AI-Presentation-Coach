"""Dataset ingestion, standardization, and speaker-disjoint splitting pipeline.

This module loads raw presentation/speech datasets from ``data/raw/``:
- ``pusq/``: Public Speaking Quality dataset (audio/video + transcripts + human ratings)
- ``pom/``: Persuasive Opinion Multimedia dataset (metadata/CSD + mp4/wav clips)
- ``tedlium/dev/`` & ``tedlium/test/``: TED-LIUM speech talks (.stm + .sph/.wav)
- ``ravdess/``: Optional RAVDESS emotional speech dataset (Actor_* folders)

All audio tracks are standardized to 16 kHz mono 16-bit PCM ``.wav`` inside
``data/processed/audio_16k/``, and a unified ``data/processed/dataset_manifest.csv``
is written with speaker-disjoint ``train`` / ``val`` / ``test`` splits.

Run verification mode from ``backend/`` with:
    python -m app.pipelines.dataset_loader --verify
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
from scipy.io import wavfile
from scipy.signal import resample_poly
from sklearn.model_selection import GroupShuffleSplit

# Configure a beginner-friendly logger so pipeline progress is easy to follow.
logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# Resolve project root paths relative to this file:
# backend/app/pipelines/dataset_loader.py -> parents[3] is AI_PRESENTATION_COACH/
PROJECT_ROOT = Path(__file__).resolve().parents[3]
RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
AUDIO_16K_DIR = PROCESSED_DATA_DIR / "audio_16k"
MANIFEST_PATH = PROCESSED_DATA_DIR / "dataset_manifest.csv"
DEMO_WAV_PATH = PROCESSED_DATA_DIR / "sample_demo.wav"

# Exact output column order required in data/processed/dataset_manifest.csv
MANIFEST_COLUMNS = [
    "sample_id",
    "dataset_source",
    "speaker_id",
    "audio_path",
    "video_path",
    "transcript",
    "reference_wpm",
    "expressiveness_score",
    "enjoyment_score",
    "quality_class",
    "split",
]

# Supported file extensions per dataset role
METADATA_EXTENSIONS = {".csv", ".tsv", ".json", ".xlsx"}
POM_METADATA_EXTENSIONS = {".csv", ".tsv", ".json", ".csd"}
AUDIO_VIDEO_EXTENSIONS = {".wav", ".mp3", ".mp4", ".flac"}
TEDLIUM_AUDIO_EXTENSIONS = {".sph", ".wav"}

# RAVDESS filename emotion mapping (3rd hyphenated field: MM-VC-EE-II-SS-RR-AA)
RAVDESS_EMOTION_LEVELS = {
    "01": ("neutral", "low", 25.0),
    "02": ("calm", "low", 30.0),
    "03": ("happy", "high", 85.0),
    "04": ("sad", "medium", 50.0),
    "05": ("angry", "medium", 65.0),
    "06": ("fearful", "medium", 55.0),
    "07": ("disgust", "medium", 55.0),
    "08": ("surprised", "high", 90.0),
}

TARGET_SAMPLE_RATE = 16000


def is_ignored_path(path: Path, base_dir: Path | None = None) -> bool:
    """Return True if a file or any parent folder is hidden or a ``.gitkeep`` placeholder.

    Why we need this: empty folders in Git contain ``.gitkeep`` files, and OS tools
    create hidden files like ``.DS_Store``. Skipping them ensures empty folders
    never trigger parsing errors.
    """
    check_path = path.relative_to(base_dir) if base_dir is not None else path
    for part in check_path.parts:
        if part == ".gitkeep" or part.startswith("."):
            return True
    return False


def iter_visible_files(
    root_dir: Path,
    allowed_extensions: set[str] | None = None,
) -> list[Path]:
    """Recursively list non-hidden files under ``root_dir`` matching ``allowed_extensions``.

    Returns an empty list safely if ``root_dir`` does not exist yet.
    """
    if not root_dir.exists():
        return []

    matched_files: list[Path] = []
    for candidate in sorted(root_dir.rglob("*")):
        if not candidate.is_file():
            continue
        if is_ignored_path(candidate, base_dir=root_dir):
            continue
        if allowed_extensions is not None:
            if candidate.suffix.lower() not in allowed_extensions:
                continue
        matched_files.append(candidate)
    return matched_files


def normalize_score_to_100(value: Any, default: float = 50.0) -> float:
    """Convert ratings from common scales (0-1, 1-5, 1-7, -3..3, or 0-100) to ``0-100``.

    Keeping all dataset scores on the same 0-100 scale lets downstream ML models
    combine PuSQ, POM, and RAVDESS targets without scale mismatch.
    """
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return default
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return default

    if np.isnan(numeric):
        return default

    # Heuristic scale detection:
    # - [-3, 3] (common in POM sentiment/persuasiveness annotations)
    # - [0, 1] normalized probability/ratio
    # - [1, 5] or [1, 7] Likert rating scales
    # - [0, 100] already percentage-scaled
    if numeric < 0.0:
        # Assume symmetric [-3, 3] scale
        scaled = ((numeric + 3.0) / 6.0) * 100.0
    elif numeric <= 1.0:
        scaled = numeric * 100.0
    elif numeric <= 5.0:
        scaled = ((numeric - 1.0) / 4.0) * 100.0
    elif numeric <= 7.0:
        scaled = ((numeric - 1.0) / 6.0) * 100.0
    else:
        scaled = numeric

    return round(float(np.clip(scaled, 0.0, 100.0)), 2)


def derive_quality_class(
    expressiveness_score: float,
    enjoyment_score: float,
    raw_quality: Any = None,
) -> str:
    """Map an explicit quality label or average 0-100 score to ``low``, ``medium``, or ``high``."""
    if raw_quality is not None and not (isinstance(raw_quality, float) and np.isnan(raw_quality)):
        label_str = str(raw_quality).strip().lower()
        if label_str in {"low", "medium", "high"}:
            return label_str
        # If numeric quality rating was provided, normalize and threshold it
        numeric_q = normalize_score_to_100(raw_quality, default=-1.0)
        if numeric_q >= 0.0:
            if numeric_q >= 70.0:
                return "high"
            if numeric_q >= 40.0:
                return "medium"
            return "low"

    avg_score = (expressiveness_score + enjoyment_score) / 2.0
    if avg_score >= 70.0:
        return "high"
    if avg_score >= 40.0:
        return "medium"
    return "low"


def compute_wpm(transcript: str, duration_seconds: float) -> float:
    """Compute spoken words-per-minute (WPM) safely, returning 0.0 if duration <= 0."""
    words = [w for w in str(transcript).strip().split() if w]
    if not words or duration_seconds <= 0.0:
        return 0.0
    return round((len(words) / duration_seconds) * 60.0, 2)


def _first_present(row: dict[str, Any], candidate_keys: Iterable[str], default: Any = None) -> Any:
    """Return the first non-empty value from ``row`` matching ``candidate_keys`` (case-insensitive)."""
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for key in candidate_keys:
        val = lowered.get(key.lower())
        if val is not None and not (isinstance(val, float) and np.isnan(val)) and str(val).strip() != "":
            return val
    return default


def _read_metadata_table(meta_path: Path) -> list[dict[str, Any]]:
    """Load a metadata file (``.csv``, ``.tsv``, ``.json``, ``.xlsx``, or JSON ``.csd``) into row dicts."""
    suffix = meta_path.suffix.lower()
    try:
        if suffix == ".csv":
            return pd.read_csv(meta_path).to_dict(orient="records")
        if suffix == ".tsv":
            return pd.read_csv(meta_path, sep="\t").to_dict(orient="records")
        if suffix == ".xlsx":
            return pd.read_excel(meta_path).to_dict(orient="records")
        if suffix in {".json", ".csd"}:
            with meta_path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
            if isinstance(payload, list):
                return [item for item in payload if isinstance(item, dict)]
            if isinstance(payload, dict):
                # Support either {"samples": [...]} or {clip_id: {...}} dictionaries
                for list_key in ("samples", "data", "records", "items", "annotations"):
                    if isinstance(payload.get(list_key), list):
                        return [item for item in payload[list_key] if isinstance(item, dict)]
                rows = []
                for clip_key, attrs in payload.items():
                    if isinstance(attrs, dict):
                        row = dict(attrs)
                        row.setdefault("clip_id", clip_key)
                        rows.append(row)
                return rows
    except UnicodeDecodeError:
        logger.warning("Skipping binary/non-UTF8 metadata file: %s", meta_path)
    except ImportError as exc:
        logger.warning("Optional reader missing for %s (%s); skipping.", meta_path, exc)
    except Exception as exc:
        logger.warning("Could not parse metadata file %s: %s", meta_path, exc)
    return []


def _build_media_lookup(media_files: list[Path]) -> dict[str, Path]:
    """Index media files by both exact filename and stem for fast metadata matching."""
    lookup: dict[str, Path] = {}
    for media_path in media_files:
        lookup.setdefault(media_path.name.lower(), media_path)
        lookup.setdefault(media_path.stem.lower(), media_path)
    return lookup


def _match_media_file(row: dict[str, Any], lookup: dict[str, Path]) -> Path | None:
    """Find the audio or video file corresponding to a metadata row."""
    raw_ref = _first_present(
        row,
        ("audio_path", "video_path", "file", "filename", "clip_name", "clip_id", "media_id", "id"),
    )
    if raw_ref is None:
        return None
    ref_path = Path(str(raw_ref).strip())
    return lookup.get(ref_path.name.lower()) or lookup.get(ref_path.stem.lower())


def _read_nist_sphere_pcm(sph_path: Path) -> tuple[np.ndarray, int]:
    """Read an uncompressed 16-bit PCM NIST SPHERE (``.sph``) audio file in pure Python.

    TED-LIUM audio files often use the NIST SPHERE format with a 1024-byte ASCII header.
    If the file is compressed (e.g. ``shorten``), this raises ValueError so ``ffmpeg``
    can decode it instead.
    """
    raw_bytes = sph_path.read_bytes()
    if len(raw_bytes) < 1024 or not raw_bytes.startswith(b"NIST_1A"):
        raise ValueError(f"Not a valid NIST_1A SPHERE header: {sph_path}")

    header_text = raw_bytes[:1024].decode("ascii", errors="ignore")
    if "shorten" in header_text.lower():
        raise ValueError(f"Compressed SPHERE file requires ffmpeg/sph2pipe: {sph_path}")

    sample_rate = TARGET_SAMPLE_RATE
    channels = 1
    byte_format = "01"  # 01 = little-endian, 10 = big-endian

    for line in header_text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 3:
            field_name, value = parts[0], parts[2]
            if field_name == "sample_rate":
                sample_rate = int(value)
            elif field_name == "channel_count":
                channels = int(value)
            elif field_name == "sample_byte_format":
                byte_format = value

    dtype = ">i2" if byte_format == "10" else "<i2"
    pcm_data = raw_bytes[1024:]
    usable_bytes = len(pcm_data) - (len(pcm_data) % (2 * channels))
    samples = np.frombuffer(pcm_data[:usable_bytes], dtype=dtype).astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, sample_rate


def _write_pcm16_wav(output_path: Path, samples: np.ndarray, sample_rate: int = TARGET_SAMPLE_RATE) -> None:
    """Write a mono float32 array in [-1, 1] to a 16-bit PCM ``.wav`` file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples, -1.0, 1.0)
    int16_audio = (clipped * 32767.0).astype("<i2")
    with wave.open(str(output_path), "wb") as wav_handle:
        wav_handle.setnchannels(1)
        wav_handle.setsampwidth(2)  # 16-bit PCM
        wav_handle.setframerate(sample_rate)
        wav_handle.writeframes(int16_audio.tobytes())


def _resample_to_16k(samples: np.ndarray, orig_sr: int) -> np.ndarray:
    """Resample a 1D float32 audio array from ``orig_sr`` to 16,000 Hz."""
    if orig_sr == TARGET_SAMPLE_RATE or len(samples) == 0:
        return samples.astype(np.float32)
    gcd = int(np.gcd(orig_sr, TARGET_SAMPLE_RATE))
    up = TARGET_SAMPLE_RATE // gcd
    down = orig_sr // gcd
    return resample_poly(samples, up, down).astype(np.float32)


def standardize_audio_to_16k(input_path: Path, output_path: Path) -> Path:
    """Convert any supported audio/video file into a 16 kHz mono 16-bit PCM ``.wav``.

    Skips conversion if ``output_path`` already exists and is non-empty so repeated
    pipeline runs stay fast.
    """
    if output_path.exists() and output_path.stat().st_size > 0:
        return output_path

    output_path.parent.mkdir(parents=True, exist_ok=True)
    suffix = input_path.suffix.lower()

    # 1. Fast native path for standard .wav files using scipy (no external binary needed)
    if suffix == ".wav":
        orig_sr, data = wavfile.read(str(input_path))
        if data.ndim > 1:
            data = data.mean(axis=1)
        if np.issubdtype(data.dtype, np.integer):
            max_val = float(np.iinfo(data.dtype).max)
            samples = data.astype(np.float32) / max_val
        else:
            samples = data.astype(np.float32)
        resampled = _resample_to_16k(samples, int(orig_sr))
        _write_pcm16_wav(output_path, resampled, TARGET_SAMPLE_RATE)
        return output_path

    # 2. Try ffmpeg CLI on PATH or bundled imageio-ffmpeg wheel FIRST for video containers
    # (avoids importing heavy librosa/numba on 512MB containers just to demux .mp4/.webm)
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        try:
            import imageio_ffmpeg  # type: ignore

            ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ffmpeg_bin = None

    if ffmpeg_bin:
        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-ac",
            "1",
            "-sample_fmt",
            "s16",
            str(output_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode == 0 and output_path.exists():
            return output_path
        logger.warning("ffmpeg failed for %s: %s", input_path, result.stderr.strip())

    # 3. Try librosa/soundfile fallback when ffmpeg isn't available
    try:
        import librosa  # type: ignore

        samples, _ = librosa.load(str(input_path), sr=TARGET_SAMPLE_RATE, mono=True)
        _write_pcm16_wav(output_path, samples, TARGET_SAMPLE_RATE)
        return output_path
    except Exception:
        pass

    # 4. Pure-Python uncompressed NIST SPHERE (.sph) fallback
    if suffix == ".sph":
        samples, orig_sr = _read_nist_sphere_pcm(input_path)
        resampled = _resample_to_16k(samples, orig_sr)
        _write_pcm16_wav(output_path, resampled, TARGET_SAMPLE_RATE)
        return output_path

    raise RuntimeError(
        f"Cannot convert '{input_path}' to 16 kHz mono WAV. "
        "Install 'ffmpeg' on PATH or 'librosa' + 'soundfile' inside your venv."
    )


def get_wav_duration_seconds(wav_path: Path) -> float:
    """Measure the duration of a ``.wav`` file in seconds using Python's built-in ``wave``."""
    try:
        with wave.open(str(wav_path), "rb") as wav_handle:
            frames = wav_handle.getnframes()
            rate = wav_handle.getframerate()
            return frames / float(rate) if rate > 0 else 0.0
    except Exception:
        return 0.0


def _standardize_for_source(
    source_name: str,
    sample_id: str,
    media_path: Path,
    audio_out_dir: Path,
) -> Path:
    """Standardize ``media_path`` into ``audio_out_dir/<source_name>/<sample_id>.wav``."""
    safe_id = re.sub(r"[^A-Za-z0-9._-]+", "_", sample_id)
    target_wav = audio_out_dir / source_name / f"{safe_id}.wav"
    return standardize_audio_to_16k(media_path, target_wav)


def load_pusq_dataset(
    pusq_dir: Path = RAW_DATA_DIR / "pusq",
    audio_out_dir: Path = AUDIO_16K_DIR,
) -> list[dict[str, Any]]:
    """Ingest PuSQ metadata and audio/video files from ``data/raw/pusq/``.

    Matches each clip to its transcript and human ratings (``expressiveness``,
    ``audience_enjoyment``, overall quality) and tags ``dataset_source="pusq"``.
    """
    metadata_files = iter_visible_files(pusq_dir, METADATA_EXTENSIONS)
    media_files = iter_visible_files(pusq_dir, AUDIO_VIDEO_EXTENSIONS)
    if not metadata_files and not media_files:
        return []

    media_lookup = _build_media_lookup(media_files)
    records: list[dict[str, Any]] = []
    matched_media: set[Path] = set()

    for meta_file in metadata_files:
        for idx, row in enumerate(_read_metadata_table(meta_file)):
            media_path = _match_media_file(row, media_lookup)
            if media_path is None:
                continue
            matched_media.add(media_path)

            clip_stem = media_path.stem
            sample_id = str(_first_present(row, ("sample_id", "clip_id", "id"), default=f"pusq_{clip_stem}_{idx}"))
            speaker_id = str(_first_present(row, ("speaker_id", "speaker", "presenter_id"), default=f"pusq_{clip_stem}"))
            transcript = str(_first_present(row, ("transcript", "text", "speech_text"), default="")).strip()

            expressiveness = normalize_score_to_100(
                _first_present(row, ("expressiveness", "expressiveness_score", "vocal_expressiveness")),
                default=50.0,
            )
            enjoyment = normalize_score_to_100(
                _first_present(row, ("audience_enjoyment", "enjoyment", "enjoyment_score", "engagement")),
                default=50.0,
            )
            raw_quality = _first_present(row, ("quality_class", "overall_quality", "quality"))
            quality_class = derive_quality_class(expressiveness, enjoyment, raw_quality)

            std_wav = _standardize_for_source("pusq", sample_id, media_path, audio_out_dir)
            duration = get_wav_duration_seconds(std_wav)
            wpm_val = _first_present(row, ("reference_wpm", "wpm"))
            reference_wpm = float(wpm_val) if wpm_val is not None else compute_wpm(transcript, duration)

            records.append(
                {
                    "sample_id": sample_id,
                    "dataset_source": "pusq",
                    "speaker_id": speaker_id,
                    "audio_path": str(std_wav),
                    "video_path": str(media_path) if media_path.suffix.lower() == ".mp4" else "",
                    "transcript": transcript,
                    "reference_wpm": round(reference_wpm, 2),
                    "expressiveness_score": expressiveness,
                    "enjoyment_score": enjoyment,
                    "quality_class": quality_class,
                    "split": "",
                }
            )

    # Fallback: if media files exist without metadata rows, still ingest them cleanly
    for media_path in media_files:
        if media_path in matched_media:
            continue
        sample_id = f"pusq_{media_path.stem}"
        std_wav = _standardize_for_source("pusq", sample_id, media_path, audio_out_dir)
        records.append(
            {
                "sample_id": sample_id,
                "dataset_source": "pusq",
                "speaker_id": f"pusq_{media_path.stem}",
                "audio_path": str(std_wav),
                "video_path": str(media_path) if media_path.suffix.lower() == ".mp4" else "",
                "transcript": "",
                "reference_wpm": 0.0,
                "expressiveness_score": 50.0,
                "enjoyment_score": 50.0,
                "quality_class": "medium",
                "split": "",
            }
        )

    return records


def load_pom_dataset(
    pom_dir: Path = RAW_DATA_DIR / "pom",
    audio_out_dir: Path = AUDIO_16K_DIR,
) -> list[dict[str, Any]]:
    """Ingest POM metadata/annotation tables and ``.mp4``/``.wav`` clips from ``data/raw/pom/``.

    Extracts speaker ID, transcript, and persuasiveness/confidence/expressiveness
    ratings normalized to ``0-100`` (``expressiveness_score``, ``enjoyment_score``),
    tagging ``dataset_source="pom"`` and ``has_video=True`` when an ``.mp4`` exists.
    """
    metadata_files = iter_visible_files(pom_dir, POM_METADATA_EXTENSIONS)
    media_files = iter_visible_files(pom_dir, {".mp4", ".wav"})
    if not metadata_files and not media_files:
        return []

    # Separate lookup tables so we can reliably detect whether an .mp4 video exists per clip
    mp4_lookup = _build_media_lookup([p for p in media_files if p.suffix.lower() == ".mp4"])
    wav_lookup = _build_media_lookup([p for p in media_files if p.suffix.lower() == ".wav"])
    all_lookup = _build_media_lookup(media_files)

    records: list[dict[str, Any]] = []
    matched_stems: set[str] = set()

    for meta_file in metadata_files:
        for idx, row in enumerate(_read_metadata_table(meta_file)):
            media_path = _match_media_file(row, all_lookup)
            if media_path is None:
                continue

            stem_key = media_path.stem.lower()
            matched_stems.add(stem_key)
            mp4_path = mp4_lookup.get(stem_key)
            wav_path = wav_lookup.get(stem_key)
            has_video = mp4_path is not None

            # Prefer pre-extracted .wav for faster audio conversion if both .wav and .mp4 exist
            audio_source = wav_path if wav_path is not None else media_path
            sample_id = str(_first_present(row, ("sample_id", "clip_id", "id"), default=f"pom_{media_path.stem}_{idx}"))
            speaker_id = str(_first_present(row, ("speaker_id", "speaker", "person_id"), default=f"pom_{media_path.stem}"))
            transcript = str(_first_present(row, ("transcript", "text", "utterance"), default="")).strip()

            expressiveness = normalize_score_to_100(
                _first_present(row, ("expressiveness", "expressiveness_score", "confidence", "enthusiasm")),
                default=50.0,
            )
            enjoyment = normalize_score_to_100(
                _first_present(row, ("persuasiveness", "enjoyment", "enjoyment_score", "audience_enjoyment", "engaging")),
                default=expressiveness,
            )
            quality_class = derive_quality_class(
                expressiveness,
                enjoyment,
                _first_present(row, ("quality_class", "overall_quality", "quality")),
            )

            std_wav = _standardize_for_source("pom", sample_id, audio_source, audio_out_dir)
            duration = get_wav_duration_seconds(std_wav)
            wpm_val = _first_present(row, ("reference_wpm", "wpm"))
            reference_wpm = float(wpm_val) if wpm_val is not None else compute_wpm(transcript, duration)

            records.append(
                {
                    "sample_id": sample_id,
                    "dataset_source": "pom",
                    "speaker_id": speaker_id,
                    "audio_path": str(std_wav),
                    "video_path": str(mp4_path) if has_video else "",
                    "has_video": has_video,
                    "transcript": transcript,
                    "reference_wpm": round(reference_wpm, 2),
                    "expressiveness_score": expressiveness,
                    "enjoyment_score": enjoyment,
                    "quality_class": quality_class,
                    "split": "",
                }
            )

    # Fallback for unmatched media clips
    for stem_key in sorted({p.stem.lower() for p in media_files}):
        if stem_key in matched_stems:
            continue
        mp4_path = mp4_lookup.get(stem_key)
        wav_path = wav_lookup.get(stem_key)
        has_video = mp4_path is not None
        audio_source = wav_path if wav_path is not None else mp4_path
        if audio_source is None:
            continue
        sample_id = f"pom_{audio_source.stem}"
        std_wav = _standardize_for_source("pom", sample_id, audio_source, audio_out_dir)
        records.append(
            {
                "sample_id": sample_id,
                "dataset_source": "pom",
                "speaker_id": f"pom_{audio_source.stem}",
                "audio_path": str(std_wav),
                "video_path": str(mp4_path) if has_video else "",
                "has_video": has_video,
                "transcript": "",
                "reference_wpm": 0.0,
                "expressiveness_score": 50.0,
                "enjoyment_score": 50.0,
                "quality_class": "medium",
                "split": "",
            }
        )

    return records


def parse_stm_file(stm_path: Path) -> list[dict[str, Any]]:
    """Parse a TED-LIUM ``.stm`` file into structured speech segments.

    Standard NIST ``.stm`` format per line:
        ``<talk_id> <channel> <speaker_id> <start_sec> <end_sec> [<label>] <transcript>``
    Lines starting with ``;;`` or marked ``inter_segment_gap`` / ``ignore_time_segment_in_scoring``
    are skipped automatically.
    """
    segments: list[dict[str, Any]] = []
    with stm_path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped or stripped.startswith(";;"):
                continue
            parts = stripped.split(maxsplit=5)
            if len(parts) < 6:
                continue

            talk_id, _channel, speaker_id, start_str, end_str, remainder = parts
            if speaker_id == "inter_segment_gap":
                continue

            try:
                start_time = float(start_str)
                end_time = float(end_str)
            except ValueError:
                continue

            # Strip optional angle-bracket metadata tag like <o,f0,male>
            transcript = re.sub(r"^<[^>]+>\s*", "", remainder).strip()
            if not transcript or transcript == "ignore_time_segment_in_scoring":
                continue

            segments.append(
                {
                    "talk_id": talk_id,
                    "speaker_id": speaker_id,
                    "start_time": start_time,
                    "end_time": end_time,
                    "duration": max(0.0, end_time - start_time),
                    "transcript": transcript,
                }
            )
    return segments


def load_tedlium_dataset(
    tedlium_dir: Path = RAW_DATA_DIR / "tedlium",
    audio_out_dir: Path = AUDIO_16K_DIR,
) -> list[dict[str, Any]]:
    """Ingest TED-LIUM ``dev/`` (as ``val``) and ``test/`` (as ``test``) folders.

    Parses ``.stm`` transcript files, aggregates speaker segments per talk to compute
    accurate ``reference_wpm``, matches ``.sph``/``.wav`` audio, and standardizes audio.
    """
    split_folders = [("dev", "val"), ("test", "test")]
    records: list[dict[str, Any]] = []

    for folder_name, split_label in split_folders:
        split_dir = tedlium_dir / folder_name
        stm_files = iter_visible_files(split_dir, {".stm"})
        audio_files = iter_visible_files(split_dir, TEDLIUM_AUDIO_EXTENSIONS)
        if not stm_files:
            continue

        audio_lookup = _build_media_lookup(audio_files)

        for stm_path in stm_files:
            segments = parse_stm_file(stm_path)
            if not segments:
                continue

            # Group segments by speaker_id inside this talk so each talk/speaker gets
            # one clean record with exact summed spoken duration and WPM.
            by_speaker: dict[str, list[dict[str, Any]]] = {}
            for seg in segments:
                by_speaker.setdefault(seg["speaker_id"], []).append(seg)

            for speaker_id, spk_segs in by_speaker.items():
                talk_id = spk_segs[0]["talk_id"]
                matched_audio = audio_lookup.get(stm_path.stem.lower()) or audio_lookup.get(talk_id.lower())
                if matched_audio is None:
                    logger.warning("No .sph/.wav audio matched for TED-LIUM STM %s", stm_path.name)
                    continue

                sample_id = f"tedlium_{folder_name}_{stm_path.stem}_{speaker_id}"
                std_wav = _standardize_for_source("tedlium", sample_id, matched_audio, audio_out_dir)
                full_transcript = " ".join(seg["transcript"] for seg in spk_segs)
                spoken_duration = sum(seg["duration"] for seg in spk_segs)
                reference_wpm = compute_wpm(full_transcript, spoken_duration)

                records.append(
                    {
                        "sample_id": sample_id,
                        "dataset_source": "tedlium",
                        "speaker_id": f"tedlium_{speaker_id}",
                        "audio_path": str(std_wav),
                        "video_path": "",
                        "transcript": full_transcript,
                        "reference_wpm": reference_wpm,
                        "expressiveness_score": 65.0,
                        "enjoyment_score": 65.0,
                        "quality_class": "medium",
                        "split": split_label,
                    }
                )

    return records


def load_ravdess_dataset(
    ravdess_dir: Path = RAW_DATA_DIR / "ravdess",
    audio_out_dir: Path = AUDIO_16K_DIR,
) -> list[dict[str, Any]]:
    """Optionally ingest RAVDESS ``Actor_*`` folders if present in ``data/raw/ravdess/``.

    Parses the standard 7-part filename (``MM-VC-EE-II-SS-RR-AA.ext``):
    emotion codes ``03``/``08`` map to high expressiveness, and ``01``/``02`` map to low.
    """
    if not ravdess_dir.exists():
        return []

    actor_dirs = [p for p in sorted(ravdess_dir.iterdir()) if p.is_dir() and p.name.startswith("Actor_")]
    if not actor_dirs:
        return []

    records: list[dict[str, Any]] = []
    for actor_dir in actor_dirs:
        media_files = iter_visible_files(actor_dir, {".wav", ".mp4"})
        for media_path in media_files:
            parts = media_path.stem.split("-")
            if len(parts) != 7:
                continue

            emotion_code = parts[2]
            actor_code = parts[6]
            _emotion_name, expr_level, expr_score = RAVDESS_EMOTION_LEVELS.get(
                emotion_code, ("unknown", "medium", 50.0)
            )
            sample_id = f"ravdess_{media_path.stem}"
            std_wav = _standardize_for_source("ravdess", sample_id, media_path, audio_out_dir)

            records.append(
                {
                    "sample_id": sample_id,
                    "dataset_source": "ravdess",
                    "speaker_id": f"ravdess_actor_{actor_code}",
                    "audio_path": str(std_wav),
                    "video_path": str(media_path) if media_path.suffix.lower() == ".mp4" else "",
                    "transcript": "",
                    "reference_wpm": 0.0,
                    "expressiveness_score": expr_score,
                    "enjoyment_score": expr_score,
                    "quality_class": expr_level,
                    "split": "",
                }
            )

    return records


def assign_speaker_disjoint_splits(
    records: list[dict[str, Any]],
    random_state: int = 42,
) -> list[dict[str, Any]]:
    """Assign ``train`` (70%), ``val`` (15%), and ``test`` (15%) with zero speaker overlap.

    TED-LIUM records already carry ``val`` (from ``dev/``) or ``test`` (from ``test/``)
    and keep their original folder split. PuSQ, POM, and RAVDESS records are split
    using ``GroupShuffleSplit`` on ``speaker_id``.
    """
    tedlium_records = [r for r in records if r["dataset_source"] == "tedlium" and r.get("split") in {"val", "test"}]
    to_split = [r for r in records if r not in tedlium_records]

    if not to_split:
        return tedlium_records

    unique_speakers = sorted({r["speaker_id"] for r in to_split})
    if len(unique_speakers) < 3:
        # Too few unique speakers for a 3-way GroupShuffleSplit; assign deterministically without overlap
        split_cycle = ["train", "val", "test"]
        speaker_map = {spk: split_cycle[i % 3] for i, spk in enumerate(unique_speakers)}
        for row in to_split:
            row["split"] = speaker_map[row["speaker_id"]]
        return tedlium_records + to_split

    indices = np.arange(len(to_split))
    groups = np.array([r["speaker_id"] for r in to_split])

    # First pass: 70% train vs 30% temporary (val + test)
    gss_train = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=random_state)
    train_idx, temp_idx = next(gss_train.split(indices, groups=groups))

    for i in train_idx:
        to_split[int(i)]["split"] = "train"

    temp_groups = groups[temp_idx]
    if len(set(temp_groups)) < 2:
        # Edge case when remaining temp set has only 1 speaker
        for i in temp_idx:
            to_split[int(i)]["split"] = "val"
    else:
        # Second pass: split 30% temp evenly into 15% val and 15% test
        gss_val_test = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=random_state)
        rel_val_idx, rel_test_idx = next(gss_val_test.split(temp_idx, groups=temp_groups))
        for rel_i in rel_val_idx:
            to_split[int(temp_idx[int(rel_i)])]["split"] = "val"
        for rel_i in rel_test_idx:
            to_split[int(temp_idx[int(rel_i)])]["split"] = "test"

    return tedlium_records + to_split


def raw_folders_are_empty(raw_dir: Path = RAW_DATA_DIR) -> bool:
    """Return True if ``data/raw/`` contains no non-hidden dataset files (only ``.gitkeep`` etc.)."""
    return len(iter_visible_files(raw_dir)) == 0


def _synthesize_tone_wav(output_path: Path, freq_hz: float, duration_sec: float = 2.0) -> Path:
    """Create a clean 16 kHz mono 16-bit PCM ``.wav`` file with a gentle amplitude envelope."""
    num_samples = int(TARGET_SAMPLE_RATE * duration_sec)
    t = np.linspace(0.0, duration_sec, num_samples, endpoint=False)
    # Modulated sine wave simulates voiced speech cadence cleanly for pipeline testing
    envelope = 0.5 * (1.0 + np.sin(2.0 * np.pi * 2.5 * t))
    waveform = 0.25 * envelope * np.sin(2.0 * np.pi * freq_hz * t)
    _write_pcm16_wav(output_path, waveform, TARGET_SAMPLE_RATE)
    return output_path


def generate_synthetic_verification_dataset(
    processed_dir: Path = PROCESSED_DATA_DIR,
) -> list[dict[str, Any]]:
    """Generate 12 synthetic 16 kHz mono ``.wav`` clips + ``sample_demo.wav`` for ``--verify``.

    Used when ``data/raw/`` only contains ``.gitkeep`` placeholders so we can validate
    the full manifest schema, audio standardization, and speaker-disjoint splitting
    without modifying ``data/raw/``.
    """
    audio_out_dir = processed_dir / "audio_16k"
    demo_path = processed_dir / "sample_demo.wav"
    _synthesize_tone_wav(demo_path, freq_hz=220.0, duration_sec=2.5)

    synthetic_specs = [
        # 4 PuSQ samples (4 distinct speakers)
        ("pusq", "pusq_verify_01", "pusq_spk_01", 180.0, "Welcome everyone to our presentation on resilient software architecture.", 82.0, 78.0, ""),
        ("pusq", "pusq_verify_02", "pusq_spk_02", 200.0, "Today we will examine clear communication patterns for engineering teams.", 64.0, 62.0, ""),
        ("pusq", "pusq_verify_03", "pusq_spk_03", 220.0, "Notice how steady pacing helps your audience follow complex diagrams.", 88.0, 85.0, ""),
        ("pusq", "pusq_verify_04", "pusq_spk_04", 240.0, "Um maybe this slide shows some numbers from last quarter.", 32.0, 35.0, ""),
        # 4 POM samples (4 distinct speakers)
        ("pom", "pom_verify_01", "pom_spk_01", 260.0, "I strongly recommend adopting automated testing before every release.", 79.0, 81.0, ""),
        ("pom", "pom_verify_02", "pom_spk_02", 280.0, "Here is why concise storytelling makes technical demos memorable.", 74.0, 76.0, ""),
        ("pom", "pom_verify_03", "pom_spk_03", 300.0, "We observed a noticeable drop in latency after caching embeddings.", 58.0, 60.0, ""),
        ("pom", "pom_verify_04", "pom_spk_04", 320.0, "So yeah that basically wraps up the overview of the module.", 36.0, 38.0, ""),
        # 4 TED-LIUM samples (2 dev->val, 2 test->test)
        ("tedlium", "tedlium_dev_01", "tedlium_spk_01", 340.0, "Imagine standing on stage and sharing an idea worth spreading clearly.", 72.0, 74.0, "val"),
        ("tedlium", "tedlium_dev_02", "tedlium_spk_02", 360.0, "Every great talk starts with curiosity and ends with a clear takeaway.", 70.0, 72.0, "val"),
        ("tedlium", "tedlium_test_01", "tedlium_spk_03", 380.0, "When we measure voice cadence and posture together feedback becomes actionable.", 75.0, 77.0, "test"),
        ("tedlium", "tedlium_test_02", "tedlium_spk_04", 400.0, "Thank you for listening and let us build thoughtful tools together.", 68.0, 70.0, "test"),
    ]

    records: list[dict[str, Any]] = []
    for source, sample_id, speaker_id, freq, transcript, expr_score, enjoy_score, preset_split in synthetic_specs:
        wav_path = audio_out_dir / source / f"{sample_id}.wav"
        _synthesize_tone_wav(wav_path, freq_hz=freq, duration_sec=2.0)
        duration = get_wav_duration_seconds(wav_path)
        records.append(
            {
                "sample_id": sample_id,
                "dataset_source": source,
                "speaker_id": speaker_id,
                "audio_path": str(wav_path),
                "video_path": "",
                "transcript": transcript,
                "reference_wpm": compute_wpm(transcript, duration),
                "expressiveness_score": expr_score,
                "enjoyment_score": enjoy_score,
                "quality_class": derive_quality_class(expr_score, enjoy_score),
                "split": preset_split,
            }
        )

    return records


def save_manifest(records: list[dict[str, Any]], manifest_path: Path = MANIFEST_PATH) -> pd.DataFrame:
    """Save normalized records to ``data/processed/dataset_manifest.csv`` with fixed columns."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(records)
    for col in MANIFEST_COLUMNS:
        if col not in df.columns:
            df[col] = ""
    df = df[MANIFEST_COLUMNS]
    df.to_csv(manifest_path, index=False)
    return df


def print_summary_table(df: pd.DataFrame) -> None:
    """Print a readable summary table grouped by ``dataset_source`` and ``split``."""
    if df.empty:
        print("Dataset manifest is empty (0 samples).")
        return

    summary = (
        df.groupby(["dataset_source", "split"], dropna=False)
        .agg(
            samples=("sample_id", "count"),
            unique_speakers=("speaker_id", "nunique"),
            avg_wpm=("reference_wpm", "mean"),
            avg_expressiveness=("expressiveness_score", "mean"),
        )
        .reset_index()
    )
    summary["avg_wpm"] = summary["avg_wpm"].round(1)
    summary["avg_expressiveness"] = summary["avg_expressiveness"].round(1)

    print("\n=== Dataset Manifest Summary ===")
    print(summary.to_string(index=False))
    print(f"Total samples: {len(df)} | Unique speakers: {df['speaker_id'].nunique()}")


def run_pipeline(
    raw_dir: Path = RAW_DATA_DIR,
    processed_dir: Path = PROCESSED_DATA_DIR,
    verify: bool = False,
) -> pd.DataFrame:
    """Run the complete dataset ingestion, audio standardization, and splitting pipeline."""
    audio_out_dir = processed_dir / "audio_16k"
    manifest_path = processed_dir / "dataset_manifest.csv"

    if verify and raw_folders_are_empty(raw_dir):
        logger.info("All data/raw/ folders contain only .gitkeep files; generating 12 synthetic verification clips...")
        all_records = generate_synthetic_verification_dataset(processed_dir=processed_dir)
    else:
        all_records = []
        all_records.extend(load_pusq_dataset(raw_dir / "pusq", audio_out_dir))
        all_records.extend(load_pom_dataset(raw_dir / "pom", audio_out_dir))
        all_records.extend(load_tedlium_dataset(raw_dir / "tedlium", audio_out_dir))
        all_records.extend(load_ravdess_dataset(raw_dir / "ravdess", audio_out_dir))

    split_records = assign_speaker_disjoint_splits(all_records)
    df = save_manifest(split_records, manifest_path=manifest_path)
    print_summary_table(df)
    logger.info("Saved manifest to %s", manifest_path)
    return df


def main() -> None:
    """CLI entry point for ``python -m app.pipelines.dataset_loader``."""
    parser = argparse.ArgumentParser(
        description="Ingest, standardize (16 kHz mono WAV), and split presentation datasets."
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Generate synthetic clips and verify the pipeline if data/raw/ only has .gitkeep files.",
    )
    args = parser.parse_args()
    run_pipeline(verify=args.verify)


if __name__ == "__main__":
    main()
