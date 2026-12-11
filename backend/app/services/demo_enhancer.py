"""Improved Demonstration voiceover generator (ElevenLabs primary, pyttsx3 offline fallback).

Takes an enhanced script from Google Hydrogen (containing ``[PAUSE 1.5s]`` and
``[EMPHASIS]`` delivery cues), strips ``[EMPHASIS]`` markers, splits on
``[PAUSE 1.5s]``, synthesizes expressive speech per segment, stitches real 1.5-second
digital silence intervals between segments, and writes a playable ``.wav`` into
``backend/static/demos/`` alongside timed caption segments.
"""

from __future__ import annotations

import logging
import re
import tempfile
import uuid
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

from app.utils.config import settings

try:
    from elevenlabs.client import ElevenLabs  # type: ignore
except Exception:  # pragma: no cover - optional SDK when offline
    ElevenLabs = None  # type: ignore

try:
    import pyttsx3  # type: ignore
except Exception:  # pragma: no cover - optional offline TTS engine
    pyttsx3 = None  # type: ignore

try:
    import soundfile as sf  # type: ignore
except Exception:  # pragma: no cover - wave fallback handles PCM WAV cleanly
    sf = None  # type: ignore

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEMOS_STATIC_DIR = BACKEND_DIR / "static" / "demos"

# Default ElevenLabs voice ("George" / warm narration voice) & model
DEFAULT_ELEVENLABS_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"
DEFAULT_ELEVENLABS_MODEL_ID = "eleven_multilingual_v2"
ELEVENLABS_PCM_SAMPLE_RATE = 24000
PAUSE_DURATION_SEC = 1.5

# Match "[PAUSE 1.5s]" (and generic "[PAUSE]" tags) and "[EMPHASIS]" tags
PAUSE_TAG_PATTERN = re.compile(r"\[PAUSE(?:\s+\d+(?:\.\d+)?s?)?\]", re.IGNORECASE)
EMPHASIS_TAG_PATTERN = re.compile(r"\[EMPHASIS\]", re.IGNORECASE)


def split_script_on_pauses(script: str) -> list[str]:
    """Strip ``[EMPHASIS]`` cues and split script at ``[PAUSE 1.5s]`` markers.

    Beginner tip: TTS models would read literal square brackets like ``[EMPHASIS]``
    aloud if left in the text. Stripping ``[EMPHASIS]`` and splitting on ``[PAUSE 1.5s]``
    gives clean spoken sentences separated by real 1.5-second silent intervals.
    """
    no_emphasis = EMPHASIS_TAG_PATTERN.sub("", (script or "").strip())
    raw_segments = PAUSE_TAG_PATTERN.split(no_emphasis)
    cleaned_segments: list[str] = []
    for seg in raw_segments:
        normalized = re.sub(r"\s{2,}", " ", seg).strip()
        if normalized:
            cleaned_segments.append(normalized)
    return cleaned_segments


def _write_stitched_pcm_wav(
    output_path: Path,
    pcm_chunks: list[bytes],
    sample_rate: int,
    pause_sec: float = PAUSE_DURATION_SEC,
) -> tuple[Path, list[float]]:
    """Stitch PCM-16 mono speech chunks with ``pause_sec`` numpy silence intervals.

    Returns ``(output_path, segment_durations_sec)`` so timed captions match exact playback.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    silence_frames = int(round(sample_rate * pause_sec))
    silence_int16 = np.zeros(silence_frames, dtype=np.int16)

    arrays: list[np.ndarray] = []
    segment_durations: list[float] = []

    for idx, chunk in enumerate(pcm_chunks):
        usable = len(chunk) - (len(chunk) % 2)
        seg_arr = np.frombuffer(chunk[:usable], dtype="<i2")
        segment_durations.append(round(len(seg_arr) / float(sample_rate), 3))
        arrays.append(seg_arr)
        if idx < len(pcm_chunks) - 1:
            arrays.append(silence_int16)

    combined_int16 = np.concatenate(arrays) if arrays else np.zeros(0, dtype=np.int16)

    if sf is not None:
        sf.write(str(output_path), combined_int16, sample_rate, subtype="PCM_16")
    else:
        with wave.open(str(output_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(combined_int16.astype("<i2").tobytes())

    return output_path, segment_durations


def _build_timed_captions(
    segments: list[str],
    segment_durations: list[float],
    pause_sec: float = PAUSE_DURATION_SEC,
) -> list[dict[str, Any]]:
    """Build timed caption entries aligned to the stitched audio timeline."""
    captions: list[dict[str, Any]] = []
    cursor = 0.0
    for idx, (text, dur) in enumerate(zip(segments, segment_durations)):
        start_sec = round(cursor, 3)
        end_sec = round(cursor + dur, 3)
        has_pause_after = idx < len(segments) - 1
        captions.append(
            {
                "index": idx,
                "text": text,
                "start_sec": start_sec,
                "end_sec": end_sec,
                "pause_after_sec": pause_sec if has_pause_after else 0.0,
            }
        )
        cursor = end_sec + (pause_sec if has_pause_after else 0.0)
    return captions


def _synthesize_with_elevenlabs(
    segments: list[str],
    output_path: Path,
    voice_id: str = DEFAULT_ELEVENLABS_VOICE_ID,
) -> tuple[Path, list[float]]:
    """Primary TTS: Synthesize each segment with ElevenLabs & stitch 1.5s silences."""
    if ElevenLabs is None:
        raise ImportError("elevenlabs SDK is not installed.")

    client = ElevenLabs(api_key=settings.ELEVENLABS_API_KEY)
    pcm_chunks: list[bytes] = []

    for segment in segments:
        audio_stream = client.text_to_speech.convert(
            text=segment,
            voice_id=voice_id,
            model_id=DEFAULT_ELEVENLABS_MODEL_ID,
            output_format="pcm_24000",
        )
        raw_pcm = b"".join(chunk for chunk in audio_stream if chunk)
        if len(raw_pcm) % 2 != 0:
            raw_pcm = raw_pcm[:-1]
        pcm_chunks.append(raw_pcm)

    return _write_stitched_pcm_wav(
        output_path=output_path,
        pcm_chunks=pcm_chunks,
        sample_rate=ELEVENLABS_PCM_SAMPLE_RATE,
        pause_sec=PAUSE_DURATION_SEC,
    )


def _read_wav_as_mono_pcm16(wav_path: Path, target_sr: int = 22050) -> bytes:
    """Load a temporary pyttsx3 WAV file and normalize to mono 16-bit PCM bytes at ``target_sr``."""
    sr, data = wavfile.read(str(wav_path))
    if data.ndim > 1:
        data = data.mean(axis=1)

    if np.issubdtype(data.dtype, np.integer):
        samples = data.astype(np.float32) / float(np.iinfo(data.dtype).max)
    else:
        samples = data.astype(np.float32)

    if int(sr) != target_sr and len(samples) > 0:
        gcd = int(np.gcd(int(sr), target_sr))
        samples = resample_poly(samples, target_sr // gcd, int(sr) // gcd).astype(np.float32)

    int16_pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    return int16_pcm.tobytes()


def _synthesize_with_pyttsx3(segments: list[str], output_path: Path) -> tuple[Path, list[float]]:
    """Offline fallback TTS: Synthesize each segment via ``pyttsx3`` & stitch 1.5s silences."""
    if pyttsx3 is None:
        raise ImportError("pyttsx3 is not installed.")

    engine = pyttsx3.init()
    engine.setProperty("rate", 155)
    target_sr = 22050
    pcm_chunks: list[bytes] = []

    with tempfile.TemporaryDirectory() as tmp_dir:
        for idx, segment in enumerate(segments):
            seg_wav = Path(tmp_dir) / f"seg_{idx}.wav"
            engine.save_to_file(segment, str(seg_wav))
            engine.runAndWait()
            if not seg_wav.exists() or seg_wav.stat().st_size == 0:
                raise RuntimeError(f"pyttsx3 produced no audio for segment {idx}.")
            pcm_chunks.append(_read_wav_as_mono_pcm16(seg_wav, target_sr=target_sr))

    return _write_stitched_pcm_wav(
        output_path=output_path,
        pcm_chunks=pcm_chunks,
        sample_rate=target_sr,
        pause_sec=PAUSE_DURATION_SEC,
    )


def _synthesize_offline_placeholder(segments: list[str], output_path: Path) -> tuple[Path, list[float]]:
    """Last-resort offline audio stub if neither ElevenLabs nor pyttsx3 is available."""
    sr = 16000
    pcm_chunks: list[bytes] = []
    for segment in segments:
        dur = max(0.5, min(3.0, len(segment.split()) * 0.35))
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        tone = (0.2 * np.sin(2.0 * np.pi * 220.0 * t) * 32767.0).astype("<i2")
        pcm_chunks.append(tone.tobytes())

    return _write_stitched_pcm_wav(
        output_path=output_path,
        pcm_chunks=pcm_chunks,
        sample_rate=sr,
        pause_sec=PAUSE_DURATION_SEC,
    )


_VOICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
MAX_SAVED_DEMOS = 50


def _prune_old_demos(demos_dir: Path, keep_latest: int = MAX_SAVED_DEMOS) -> None:
    """Keep disk usage bounded by removing oldest generated ``demo_*.wav`` files."""
    if not demos_dir.exists():
        return
    wav_files = sorted(
        demos_dir.glob("demo_*.wav"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for stale in wav_files[keep_latest:]:
        stale.unlink(missing_ok=True)


def generate_demo_voiceover(
    enhanced_script: str,
    output_path: str | Path | None = None,
    voice_id: str = DEFAULT_ELEVENLABS_VOICE_ID,
) -> dict[str, Any]:
    """Generate Improved Demonstration ``.wav`` audio with real ``1.5s`` pauses.

    Saves to ``backend/static/demos/`` by default and returns ``audio_url``,
    ``provider``, ``captions`` (timed segment captions), and duration summary.
    """
    clean_voice_id = (voice_id or DEFAULT_ELEVENLABS_VOICE_ID).strip()
    if not _VOICE_ID_PATTERN.match(clean_voice_id):
        raise ValueError("Invalid ElevenLabs voice_id format.")

    segments = split_script_on_pauses(enhanced_script)
    if not segments:
        raise ValueError("Enhanced script contains no spoken text to synthesize.")

    if output_path is None:
        DEMOS_STATIC_DIR.mkdir(parents=True, exist_ok=True)
        _prune_old_demos(DEMOS_STATIC_DIR)
        filename = f"demo_{uuid.uuid4().hex[:10]}.wav"
        dest_path = DEMOS_STATIC_DIR / filename
    else:
        dest_path = Path(output_path)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        filename = dest_path.name

    provider = "offline_placeholder"
    segment_durations: list[float] = []

    if settings.has_elevenlabs:
        try:
            _path, segment_durations = _synthesize_with_elevenlabs(
                segments, dest_path, voice_id=clean_voice_id
            )
            provider = "elevenlabs"
        except Exception as exc:
            logger.warning("ElevenLabs synthesis failed (%s); falling back to pyttsx3.", exc)
            segment_durations = []

    if not segment_durations:
        try:
            _path, segment_durations = _synthesize_with_pyttsx3(segments, dest_path)
            provider = "pyttsx3_offline"
        except Exception as exc:
            logger.warning("pyttsx3 unavailable (%s); writing offline tone placeholder.", exc)
            _path, segment_durations = _synthesize_offline_placeholder(segments, dest_path)
            provider = "offline_placeholder"

    captions = _build_timed_captions(segments, segment_durations, pause_sec=PAUSE_DURATION_SEC)
    total_duration = round(
        sum(segment_durations) + max(0, len(segments) - 1) * PAUSE_DURATION_SEC,
        3,
    )

    return {
        "audio_path": str(dest_path),
        "audio_url": f"/static/demos/{filename}",
        "provider": provider,
        "segment_count": len(segments),
        "pause_count": max(0, len(segments) - 1),
        "pause_duration_sec": PAUSE_DURATION_SEC,
        "total_duration_sec": total_duration,
        "captions": captions,
    }
