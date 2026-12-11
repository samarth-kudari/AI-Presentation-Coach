"""Audio feature extraction, Voice Activity Detection (VAD), and waveform visualizer pipeline.

This module processes 16 kHz mono ``.wav`` audio clips to produce:
1. Acoustic summary features (mean & std of ZCR, short-term energy, 13 MFCCs, and
   12 chroma features) via ``pyAudioAnalysis.ShortTermFeatures.feature_extraction``.
2. Speech timing & pause metrics using ``webrtcvad`` (with an RMS energy fallback):
   speaking rate (``wpm``), ``pause_count``, ``avg_pause_length``, and ``long_pauses``
   (``[start_sec, end_sec]`` for every pause > 1.2 seconds).
3. ``waveform_bars``: exactly 60 normalized bars for the frontend React visualizer.
"""

from __future__ import annotations

import logging
import wave
from pathlib import Path
from typing import Any

import numpy as np
from pyAudioAnalysis import ShortTermFeatures
from scipy.io import wavfile
from scipy.signal import resample_poly

try:
    import webrtcvad  # type: ignore
except Exception:  # pragma: no cover - fallback handled cleanly below
    webrtcvad = None  # type: ignore

logger = logging.getLogger(__name__)

# Feature extraction timing constants required by project spec
WINDOW_SEC = 0.050  # 50 ms short-term analysis window
STEP_SEC = 0.025    # 25 ms hop/step between consecutive windows

# VAD & pause detection constants
VAD_SAMPLE_RATE = 16000
VAD_FRAME_MS = 20                     # webrtcvad supports 10, 20, or 30 ms frames
MIN_PAUSE_SEC = 0.25                  # Minimum silence gap counted as a pause
LONG_PAUSE_THRESHOLD_SEC = 1.2        # Pauses strictly > 1.2s are flagged as long pauses
WAVEFORM_BAR_COUNT = 60               # Frontend visualizer expects exactly 60 bars

# Exact pyAudioAnalysis ShortTermFeatures indices verified against v0.3.14:
# 0: zcr, 1: energy, 8..20: mfcc_1..mfcc_13, 21..32: chroma_1..chroma_12
ACOUSTIC_FEATURE_INDICES: list[tuple[str, int]] = [
    ("zcr", 0),
    ("energy", 1),
    *[(f"mfcc_{i}", 7 + i) for i in range(1, 14)],
    *[(f"chroma_{i}", 20 + i) for i in range(1, 13)],
]


def load_mono_audio(audio_path: str | Path, target_sr: int = VAD_SAMPLE_RATE) -> tuple[np.ndarray, int]:
    """Load a ``.wav`` file as a 1D float32 array in ``[-1.0, 1.0]`` at ``target_sr`` Hz.

    Beginner tip: Audio files can be stereo (2 channels) or recorded at 44.1 kHz.
    Converting to mono and resampling to 16 kHz ensures every downstream algorithm
    receives the exact same format.
    """
    path = Path(audio_path)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    sample_rate, data = wavfile.read(str(path))
    if data.ndim > 1:
        data = data.mean(axis=1)

    # Convert integer PCM samples (e.g. int16) into normalized float32 in [-1, 1]
    if np.issubdtype(data.dtype, np.integer):
        max_val = float(np.iinfo(data.dtype).max)
        samples = data.astype(np.float32) / max_val
    else:
        samples = data.astype(np.float32)

    if int(sample_rate) != target_sr and len(samples) > 0:
        gcd = int(np.gcd(int(sample_rate), target_sr))
        up = target_sr // gcd
        down = int(sample_rate) // gcd
        samples = resample_poly(samples, up, down).astype(np.float32)
        sample_rate = target_sr

    return np.clip(samples, -1.0, 1.0), int(sample_rate)


def extract_pyaudio_features(samples: np.ndarray, sample_rate: int = VAD_SAMPLE_RATE) -> dict[str, float]:
    """Extract mean and std for ZCR, energy, 13 MFCCs, and 12 chroma features.

    Uses ``pyAudioAnalysis.ShortTermFeatures.feature_extraction`` with a 50 ms
    window and 25 ms step. Returns 54 numeric features (27 means + 27 stds).
    On recordings longer than 60s, samples 3 evenly spaced 20s windows so CPU
    and RAM stay bounded on 512MB cloud containers.
    """
    win_samples = max(1, int(round(WINDOW_SEC * sample_rate)))
    step_samples = max(1, int(round(STEP_SEC * sample_rate)))

    max_acoustic_samples = int(60 * sample_rate)
    if len(samples) > max_acoustic_samples and sample_rate > 0:
        chunk_len = int(20 * sample_rate)
        mid_start = max(0, (len(samples) - chunk_len) // 2)
        end_start = max(0, len(samples) - chunk_len)
        samples = np.concatenate(
            [
                samples[:chunk_len],
                samples[mid_start : mid_start + chunk_len],
                samples[end_start:],
            ]
        )

    # If the clip is shorter than one 50 ms window, pad it safely with zeros
    if len(samples) < win_samples:
        samples = np.pad(samples, (0, win_samples - len(samples)))

    # ShortTermFeatures expects float signal; scale to int16-like range for stable energy/MFCCs
    scaled_signal = (samples * 32767.0).astype(np.float64)
    feature_matrix, _feature_names = ShortTermFeatures.feature_extraction(
        scaled_signal,
        sample_rate,
        win_samples,
        step_samples,
    )

    # Replace any NaNs (which can occur on completely silent frames) with 0.0
    feature_matrix = np.nan_to_num(feature_matrix, nan=0.0, posinf=0.0, neginf=0.0)

    summary: dict[str, float] = {}
    if feature_matrix.size == 0 or feature_matrix.shape[1] == 0:
        for name, _idx in ACOUSTIC_FEATURE_INDICES:
            summary[f"{name}_mean"] = 0.0
            summary[f"{name}_std"] = 0.0
        return summary

    for name, idx in ACOUSTIC_FEATURE_INDICES:
        row = feature_matrix[idx, :]
        summary[f"{name}_mean"] = round(float(np.mean(row)), 6)
        summary[f"{name}_std"] = round(float(np.std(row)), 6)

    return summary


def detect_speech_frames(
    samples: np.ndarray,
    sample_rate: int = VAD_SAMPLE_RATE,
    frame_ms: int = VAD_FRAME_MS,
    aggressiveness: int = 2,
) -> list[tuple[float, float, bool]]:
    """Classify fixed-length frames (default 20 ms) as speech (True) or silence (False).

    Tries ``webrtcvad`` first; if ``webrtcvad`` is unavailable or rejects the sample rate,
    falls back to an adaptive RMS energy threshold so the pipeline never crashes.
    """
    frame_len = int(round(sample_rate * (frame_ms / 1000.0)))
    if frame_len <= 0 or len(samples) == 0:
        return []

    num_frames = int(np.ceil(len(samples) / frame_len))
    padded = np.pad(samples, (0, num_frames * frame_len - len(samples)))
    pcm16 = (np.clip(padded, -1.0, 1.0) * 32767.0).astype("<i2")

    use_webrtc = webrtcvad is not None and sample_rate in {8000, 16000, 32000, 48000} and frame_ms in {10, 20, 30}
    vad = webrtcvad.Vad(aggressiveness) if use_webrtc else None

    # Precompute RMS energy per frame for fallback (and to guard pure-zero clips)
    frame_energies = np.array(
        [
            float(np.sqrt(np.mean(padded[i * frame_len : (i + 1) * frame_len] ** 2)))
            for i in range(num_frames)
        ]
    )
    peak_rms = float(np.max(frame_energies)) if len(frame_energies) else 0.0
    p20_rms = float(np.percentile(frame_energies, 20)) if len(frame_energies) else 0.0
    # Dynamic energy threshold & quiet floor gate so room hiss isn't mistaken for speech
    energy_threshold = max(0.008, peak_rms * 0.12)
    quiet_gate = max(0.004, min(energy_threshold * 0.6, p20_rms * 1.15 + peak_rms * 0.02))

    results: list[tuple[float, float, bool]] = []
    for i in range(num_frames):
        start_sec = i * (frame_ms / 1000.0)
        end_sec = (i + 1) * (frame_ms / 1000.0)
        is_speech = False

        if vad is not None:
            chunk_bytes = pcm16[i * frame_len : (i + 1) * frame_len].tobytes()
            try:
                is_speech = bool(vad.is_speech(chunk_bytes, sample_rate)) and (
                    frame_energies[i] >= quiet_gate
                )
            except Exception:
                is_speech = frame_energies[i] >= energy_threshold
        else:
            is_speech = frame_energies[i] >= energy_threshold

        results.append((start_sec, end_sec, is_speech))

    # 3-frame median filter removes isolated 20 ms mic clicks inside pauses and micro-drops inside speech
    if len(results) >= 3:
        flags = [r[2] for r in results]
        smoothed = list(flags)
        for idx in range(1, len(flags) - 1):
            if flags[idx - 1] == flags[idx + 1] and flags[idx] != flags[idx - 1]:
                smoothed[idx] = flags[idx - 1]
        results = [(s, e, sm) for (s, e, _orig), sm in zip(results, smoothed)]

    return results


def analyze_pauses(frame_labels: list[tuple[float, float, bool]]) -> dict[str, Any]:
    """Compute pause counts, average pause duration, and ``[start_sec, end_sec]`` long pauses.

    A contiguous run of silent frames >= ``0.25 s`` counts as a pause.
    Any pause strictly longer than ``1.2 s`` is appended to ``long_pauses``.
    """
    if not frame_labels:
        return {
            "total_duration_sec": 0.0,
            "active_speech_sec": 0.0,
            "pause_count": 0,
            "avg_pause_length": 0.0,
            "long_pauses": [],
            "all_pauses": [],
        }

    total_duration = frame_labels[-1][1]
    active_speech_sec = sum((end - start) for start, end, speech in frame_labels if speech)

    pauses: list[tuple[float, float]] = []
    silence_start: float | None = None

    for start, end, is_speech in frame_labels:
        if not is_speech:
            if silence_start is None:
                silence_start = start
        else:
            if silence_start is not None:
                if (start - silence_start) >= MIN_PAUSE_SEC:
                    pauses.append((silence_start, start))
                silence_start = None

    # Handle trailing silence at the end of the recording
    if silence_start is not None:
        end_time = frame_labels[-1][1]
        if (end_time - silence_start) >= MIN_PAUSE_SEC:
            pauses.append((silence_start, end_time))

    pause_durations = [end - start for start, end in pauses]
    long_pauses = [
        [round(start, 3), round(end, 3)]
        for start, end in pauses
        if (end - start) > LONG_PAUSE_THRESHOLD_SEC
    ]
    all_pauses = [
        [round(start, 3), round(end, 3)]
        for start, end in pauses
        if (end - start) >= 0.45
    ]

    return {
        "total_duration_sec": round(total_duration, 3),
        "active_speech_sec": round(active_speech_sec, 3),
        "pause_count": len(pauses),
        "avg_pause_length": round(float(np.mean(pause_durations)), 3) if pause_durations else 0.0,
        "long_pauses": long_pauses,
        "all_pauses": all_pauses,
    }


PAUSE_TYPE_META: dict[str, tuple[str, str]] = {
    "micro": ("Micro-pause", "0.5 – 1 sec"),
    "emphasis": ("Emphasis pause", "1.5 – 3 sec"),
    "transition": ("Transition pause", "2 – 4 sec"),
    "reflection": ("Reflection / Question", "3 – 5 sec"),
    "extended": ("Extended silence", "> 5 sec"),
}

_TRANSITION_CUES = ("next", "now", "moving", "slide", "second", "third", "finally", "turning", "look")
_QUESTION_STARTERS = ("why", "how", "what", "who", "when", "where", "imagine", "have", "would", "could")


def classify_pauses(
    pauses: list[list[float]],
    words: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Differentiate pauses >= 0.45s into Micro, Emphasis, Transition, Reflection, or Extended."""
    counts = {"micro": 0, "emphasis": 0, "transition": 0, "reflection": 0, "extended": 0}
    events: list[dict[str, Any]] = []

    for pair in pauses:
        if len(pair) < 2:
            continue
        p_start, p_end = float(pair[0]), float(pair[1])
        dur = round(max(0.0, p_end - p_start), 2)
        if dur < 0.45:
            continue

        # Context clues from ASR word timestamps if present
        prev_words: list[str] = []
        next_words: list[str] = []
        if words:
            prev_words = [
                str(w.get("word", "")).strip()
                for w in words
                if float(w.get("end", 0.0)) <= p_start + 0.15
            ][-4:]
            next_words = [
                str(w.get("word", "")).strip().lower().strip(".,!?")
                for w in words
                if float(w.get("start", 0.0)) >= p_end - 0.15
            ][:4]

        prev_text = " ".join(prev_words).lower()
        ended_with_q = bool(prev_words and prev_words[-1].endswith("?"))
        has_q_starter = any(tok.strip(".,!?") in _QUESTION_STARTERS for tok in prev_words)
        has_transition_cue = any(tok in _TRANSITION_CUES for tok in next_words)

        if dur <= 1.25:
            ptype = "micro"
        elif dur > 5.5:
            ptype = "extended"
        elif (ended_with_q and dur >= 1.8) or (has_q_starter and dur >= 2.6) or (dur >= 3.4):
            ptype = "reflection"
        elif (has_transition_cue and dur >= 1.6) or (dur >= 2.25):
            ptype = "transition"
        else:
            ptype = "emphasis"

        counts[ptype] += 1
        label, sweet_spot = PAUSE_TYPE_META[ptype]
        events.append(
            {
                "type": ptype,
                "label": label,
                "sweet_spot": sweet_spot,
                "start": round(p_start, 3),
                "end": round(p_end, 3),
                "duration": dur,
            }
        )

    return {
        **counts,
        "total": sum(counts.values()),
        "events": events,
    }


def estimate_speaking_rate_wpm(
    samples: np.ndarray,
    sample_rate: int,
    active_speech_sec: float,
    transcript: str | None = None,
) -> float:
    """Compute speaking rate in words per minute (WPM).

    - When ``transcript`` is supplied, uses exact ``word_count / active_speech_minutes``
      (falling back to total clip duration if VAD detects zero active speech).
    - When ``transcript`` is empty/None (audio-only inference), estimates spoken word
      rate from syllable-rate energy envelope peaks (~1.5 syllables per English word).
    """
    total_sec = len(samples) / float(sample_rate) if sample_rate > 0 else 0.0
    effective_sec = active_speech_sec if active_speech_sec > 0.2 else total_sec
    if effective_sec <= 0.0:
        return 0.0

    clean_text = (transcript or "").strip()
    if clean_text:
        word_count = len(clean_text.split())
        return round((word_count / effective_sec) * 60.0, 2)

    # Audio-only syllable-peak heuristic using 20 ms smoothed RMS envelope
    hop = max(1, int(0.02 * sample_rate))
    num_bins = len(samples) // hop
    if num_bins < 3:
        return 0.0

    rms = np.array(
        [float(np.sqrt(np.mean(samples[i * hop : (i + 1) * hop] ** 2))) for i in range(num_bins)]
    )
    threshold = max(0.01, float(np.mean(rms)) * 1.1)
    # Count local maxima above the energy threshold separated by at least ~120 ms (6 bins)
    syllable_peaks = 0
    last_peak = -6
    for i in range(1, len(rms) - 1):
        if rms[i] > threshold and rms[i] >= rms[i - 1] and rms[i] > rms[i + 1]:
            if (i - last_peak) >= 6:
                syllable_peaks += 1
                last_peak = i

    estimated_words = syllable_peaks / 1.5
    return round((estimated_words / effective_sec) * 60.0, 2)


def bar_overlaps_long_pause(
    bar_start: float,
    bar_end: float,
    long_pauses: list[list[float]],
) -> bool:
    """Return True only when a >1.2s pause is centered in or substantially fills a bar."""
    bar_dur = max(1e-6, bar_end - bar_start)
    for p_start, p_end in long_pauses:
        overlap = min(bar_end, p_end) - max(bar_start, p_start)
        if overlap <= 0.0:
            continue
        p_mid = 0.5 * (p_start + p_end)
        if (bar_start <= p_mid < bar_end) or (overlap >= min(0.45 * bar_dur, 0.9)):
            return True
    return False


def build_waveform_bars(
    samples: np.ndarray,
    sample_rate: int,
    long_pauses: list[list[float]],
    num_bars: int = WAVEFORM_BAR_COUNT,
) -> list[dict[str, Any]]:
    """Downsample audio into exactly ``60`` speech-envelope bars for the frontend visualizer.

    Uses 50 ms sub-window speech-envelope energy normalized by the 96th percentile
    (with noise-floor subtraction) so quiet pauses visibly dip, emphasized speech
    peaks clearly, and a single mic pop never flattens the whole wave.

    Each bar dictionary matches the frontend contract:
    ``{"amplitude": float (0..1), "is_long_pause": bool, "timestamp": float}``.
    """
    total_duration = len(samples) / float(sample_rate) if sample_rate > 0 else 0.0
    if len(samples) == 0 or total_duration <= 0.0:
        return [
            {"amplitude": 0.0, "is_long_pause": False, "timestamp": 0.0}
            for _ in range(num_bars)
        ]

    # Split the audio evenly into `num_bars` segments and compute 50 ms sub-window energy
    chunks = np.array_split(samples, num_bars)
    sub_len = max(1, int(round(0.05 * sample_rate)))

    envelope_vals: list[float] = []
    quiet_vals: list[float] = []
    for chunk in chunks:
        if len(chunk) == 0:
            envelope_vals.append(0.0)
            quiet_vals.append(0.0)
            continue
        usable = (len(chunk) // sub_len) * sub_len
        if usable >= sub_len:
            frames = chunk[:usable].reshape(-1, sub_len)
            sub_rms = np.sqrt(np.mean(frames * frames, axis=1))
            env = 0.60 * float(np.percentile(sub_rms, 85)) + 0.40 * float(np.mean(sub_rms))
            q_low = float(np.percentile(sub_rms, 20))
        else:
            rms = float(np.sqrt(np.mean(chunk * chunk)))
            env = rms
            q_low = rms
        envelope_vals.append(env)
        quiet_vals.append(q_low)

    raw_env = np.array(envelope_vals, dtype=np.float32)
    raw_low = np.array(quiet_vals, dtype=np.float32)

    # Subtract subtle ambient floor & normalize by 96th percentile so loud outliers don't crush bars
    noise_floor = float(np.percentile(raw_env, 5)) * 0.70
    adj_env = np.maximum(0.0, raw_env - noise_floor)
    adj_low = np.maximum(0.0, raw_low - noise_floor)

    ref_peak = float(np.percentile(adj_env, 96))
    if ref_peak <= 1e-6:
        ref_peak = float(np.max(adj_env))

    norm_env = np.power(np.clip(adj_env / ref_peak, 0.0, 1.0), 0.85) if ref_peak > 0.0 else adj_env
    norm_low = np.power(np.clip(adj_low / ref_peak, 0.0, 1.0), 0.85) if ref_peak > 0.0 else adj_low

    bar_duration = total_duration / float(num_bars)
    bars: list[dict[str, Any]] = []

    for idx in range(num_bars):
        bar_start = idx * bar_duration
        bar_end = (idx + 1) * bar_duration
        midpoint = (bar_start + bar_end) / 2.0

        is_pause = bar_overlaps_long_pause(bar_start, bar_end, long_pauses)
        amp = float(norm_low[idx]) if is_pause else float(norm_env[idx])

        bars.append(
            {
                "amplitude": round(float(np.clip(amp, 0.0, 1.0)), 4),
                "is_long_pause": bool(is_pause),
                "timestamp": round(midpoint, 3),
            }
        )

    return bars


def extract_audio_features(
    audio_path: str | Path,
    transcript: str | None = None,
) -> dict[str, Any]:
    """Run the full audio pipeline on a ``.wav`` file and return acoustic, VAD, and UI data.

    Returns a dictionary containing:
    - ``acoustic_features``: 54 mean/std features from ``pyAudioAnalysis``
    - ``wpm``: speaking rate in words per minute
    - ``pause_count``, ``avg_pause_length``, ``long_pauses``
    - ``total_duration_sec``, ``active_speech_sec``
    - ``waveform_bars``: list of exactly 60 normalized visualizer bars
    """
    samples, sample_rate = load_mono_audio(audio_path, target_sr=VAD_SAMPLE_RATE)
    acoustic_features = extract_pyaudio_features(samples, sample_rate=sample_rate)
    frame_labels = detect_speech_frames(samples, sample_rate=sample_rate)
    pause_stats = analyze_pauses(frame_labels)
    wpm = estimate_speaking_rate_wpm(
        samples,
        sample_rate=sample_rate,
        active_speech_sec=pause_stats["active_speech_sec"],
        transcript=transcript,
    )
    waveform_bars = build_waveform_bars(
        samples,
        sample_rate=sample_rate,
        long_pauses=pause_stats["long_pauses"],
        num_bars=WAVEFORM_BAR_COUNT,
    )

    return {
        "acoustic_features": acoustic_features,
        "wpm": wpm,
        "pause_count": pause_stats["pause_count"],
        "avg_pause_length": pause_stats["avg_pause_length"],
        "long_pauses": pause_stats["long_pauses"],
        "all_pauses": pause_stats["all_pauses"],
        "total_duration_sec": pause_stats["total_duration_sec"],
        "active_speech_sec": pause_stats["active_speech_sec"],
        "waveform_bars": waveform_bars,
    }


def get_wav_info(audio_path: str | Path) -> dict[str, int]:
    """Quick helper to inspect sample rate, channels, and frame count of a WAV file."""
    with wave.open(str(audio_path), "rb") as wf:
        return {
            "channels": wf.getnchannels(),
            "sample_rate": wf.getframerate(),
            "sample_width": wf.getsampwidth(),
            "frames": wf.getnframes(),
        }
