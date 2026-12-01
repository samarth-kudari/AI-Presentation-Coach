"""Improved Demonstration voiceover generator (ElevenLabs primary, pyttsx3 offline fallback).

Takes an enhanced script from Google Hydrogen (containing ``[PAUSE 1.5s]`` cues),
synthesizes expressive human speech for each segment, and stitches real 1.5-second
silent audio intervals between segments into a playable ``.wav`` demonstration.
"""

from __future__ import annotations

import logging
import re
import tempfile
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

logger = logging.getLogger(__name__)

# Default ElevenLabs voice ("George" / warm narration voice) & model
DEFAULT_ELEVENLABS_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"
DEFAULT_ELEVENLABS_MODEL_ID = "eleven_multilingual_v2"
ELEVENLABS_PCM_SAMPLE_RATE = 24000
PAUSE_DURATION_SEC = 1.5

# Match "[PAUSE 1.5s]" (and generic "[PAUSE]" tags) case-insensitively
PAUSE_TAG_PATTERN = re.compile(r"\[PAUSE(?:\s+\d+(?:\.\d+)?s?)?\]", re.IGNORECASE)


def split_script_on_pauses(script: str) -> list[str]:
    """Split an enhanced script at ``[PAUSE 1.5s]`` markers into spoken segments.

    Beginner tip: TTS engines read literal brackets aloud if you leave ``[PAUSE 1.5s]``
    inside the text. Splitting on the tag removes it and lets us insert exact
    1.5-second digital silence between sentences.
    """
    raw_segments = PAUSE_TAG_PATTERN.split((script or "").strip())
    return [seg.strip() for seg in raw_segments if seg.strip()]


def _write_stitched_pcm_wav(
    output_path: Path,
    pcm_chunks: list[bytes],
    sample_rate: int,
    pause_sec: float = PAUSE_DURATION_SEC,
) -> Path:
    """Write PCM-16 mono speech chunks interleaved with ``pause_sec`` silent frames."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    silence_frames = int(round(sample_rate * pause_sec))
    silence_bytes = b"\x00\x00" * silence_frames  # 2 bytes per mono int16 sample

    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        for idx, chunk in enumerate(pcm_chunks):
            wf.writeframes(chunk)
            if idx < len(pcm_chunks) - 1:
                wf.writeframes(silence_bytes)
    return output_path


def _synthesize_with_elevenlabs(
    segments: list[str],
    output_path: Path,
    voice_id: str = DEFAULT_ELEVENLABS_VOICE_ID,
) -> Path:
    """Primary TTS: Synthesize each segment with ElevenLabs PCM output & stitch 1.5s silences."""
    if ElevenLabs is None:
        raise ImportError("elevenlabs SDK is not installed.")

    client = ElevenLabs(api_key=settings.elevenlabs_api_key)
    pcm_chunks: list[bytes] = []

    for segment in segments:
        audio_stream = client.text_to_speech.convert(
            text=segment,
            voice_id=voice_id,
            model_id=DEFAULT_ELEVENLABS_MODEL_ID,
            output_format="pcm_24000",
        )
        raw_pcm = b"".join(chunk for chunk in audio_stream if chunk)
        # Ensure even byte count for 16-bit PCM framing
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


def _synthesize_with_pyttsx3(segments: list[str], output_path: Path) -> Path:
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


def _synthesize_offline_placeholder(segments: list[str], output_path: Path) -> Path:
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


def generate_demo_voiceover(
    enhanced_script: str,
    output_path: str | Path,
    voice_id: str = DEFAULT_ELEVENLABS_VOICE_ID,
) -> dict[str, Any]:
    """Generate Improved Demonstration ``.wav`` audio with real ``1.5s`` pauses.

    Uses ElevenLabs when ``settings.has_elevenlabs`` is True, falling back to
    offline ``pyttsx3`` if ElevenLabs is unconfigured or unavailable.
    """
    segments = split_script_on_pauses(enhanced_script)
    if not segments:
        raise ValueError("Enhanced script contains no spoken text to synthesize.")

    dest_path = Path(output_path)
    provider = "offline_placeholder"

    if settings.has_elevenlabs:
        try:
            _synthesize_with_elevenlabs(segments, dest_path, voice_id=voice_id)
            provider = "elevenlabs"
            return {
                "audio_path": str(dest_path),
                "provider": provider,
                "segment_count": len(segments),
                "pause_count": max(0, len(segments) - 1),
                "pause_duration_sec": PAUSE_DURATION_SEC,
            }
        except Exception as exc:
            logger.warning("ElevenLabs synthesis failed (%s); falling back to pyttsx3.", exc)

    try:
        _synthesize_with_pyttsx3(segments, dest_path)
        provider = "pyttsx3_offline"
    except Exception as exc:
        logger.warning("pyttsx3 unavailable (%s); writing offline tone placeholder.", exc)
        _synthesize_offline_placeholder(segments, dest_path)
        provider = "offline_placeholder"

    return {
        "audio_path": str(dest_path),
        "provider": provider,
        "segment_count": len(segments),
        "pause_count": max(0, len(segments) - 1),
        "pause_duration_sec": PAUSE_DURATION_SEC,
    }
