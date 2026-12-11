"""NLP transcription waterfall, embedding extraction (BERT & FastText), and fluency metrics.

This module handles text and word-timing processing for presentation coaching:
1. 3-tier speech-to-text & pause-timing waterfall:
   - Tier 1: AssemblyAI (``disfluencies=True``, word timestamps -> ``>1.2s`` gaps)
   - Tier 2: GroqCloud Whisper (``whisper-large-v3-turbo``, ``verbose_json``, word timing)
   - Tier 3: Offline fallback (``faster-whisper`` / ``SpeechRecognition`` / fallback text)
2. 768-dimensional ``bert-base-uncased`` embeddings inside ``torch.no_grad()``.
3. 300-dimensional ``FastText`` embeddings (using a ``.bin`` model when present,
   or a deterministic subword n-gram hash fallback offline).
4. Fluency diagnostics: filler-word count (``um``, ``uh``, ``uh-huh``, ``like``,
   ``you know``, ``basically``) and grammar error count.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from pathlib import Path
from typing import Any

import numpy as np
import torch

from app.utils.config import settings

try:
    import assemblyai as aai  # type: ignore
except Exception:  # pragma: no cover - optional SDK when offline
    aai = None  # type: ignore

try:
    from groq import Groq  # type: ignore
except Exception:  # pragma: no cover - optional SDK when offline
    Groq = None  # type: ignore

try:
    from faster_whisper import WhisperModel  # type: ignore
except Exception:  # pragma: no cover - optional offline model
    WhisperModel = None  # type: ignore

try:
    import speech_recognition as sr  # type: ignore
except Exception:  # pragma: no cover - optional fallback
    sr = None  # type: ignore

try:
    import fasttext  # type: ignore
except Exception:  # pragma: no cover - optional fallback
    fasttext = None  # type: ignore

from transformers import AutoModel, AutoTokenizer

logger = logging.getLogger(__name__)

BERT_MODEL_NAME = "bert-base-uncased"
BERT_EMBEDDING_DIM = 768
FASTTEXT_EMBEDDING_DIM = 300
LONG_PAUSE_THRESHOLD_SEC = 1.2
GROQ_WHISPER_MODEL = "whisper-large-v3-turbo"

# Exact filler phrases tracked for presentation coaching feedback.
# Note: "uh-huh" is matched BEFORE "uh" so it is never double-counted.
FILLER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("you know", re.compile(r"\byou\s+know\b", re.IGNORECASE)),
    ("uh-huh", re.compile(r"\buh[\s-]+huh\b", re.IGNORECASE)),
    ("basically", re.compile(r"\bbasically\b", re.IGNORECASE)),
    ("like", re.compile(r"\blike\b", re.IGNORECASE)),
    ("um", re.compile(r"\bum+\b", re.IGNORECASE)),
    ("uh", re.compile(r"\buh+\b", re.IGNORECASE)),
)

# Disfluency tokens explicitly checked on AssemblyAI/Groq word-level output
DISFLUENCY_TOKENS = {"um", "uh", "uh-huh"}

# Common English grammar patterns for fast, zero-dependency offline scoring
_AN_EXCEPTIONS = ("hour", "honest", "honor", "honour", "heir")
_A_VOWEL_EXCEPTIONS = ("uni", "use", "user", "usual", "eu", "one", "once", "utensil", "ubiquit")
_GRAMMAR_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b([a-z]{2,})\s+\1\b", re.IGNORECASE),  # Repeated consecutive words: "the the"
    re.compile(r"\b(they|we|you)\s+(is|was)\b", re.IGNORECASE),
    re.compile(r"\bi\s+is\b", re.IGNORECASE),
    re.compile(r"\b(he|she|it)\s+(are|were|don't)\b", re.IGNORECASE),
    re.compile(r"\b(could|should|would|might|must)\s+of\b", re.IGNORECASE),
    re.compile(
        r"\b(didn't|didnt|doesn't|doesnt)\s+(went|saw|did|came|ate|took|wrote|spoke)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bthere\s+is\s+(many|several|multiple|lots)\b", re.IGNORECASE),
)

# Module-level caches so heavy NLP models load only once during batch runs
_BERT_CACHE: dict[str, Any] = {"tokenizer": None, "model": None, "failed": False}
_FASTTEXT_CACHE: dict[str, Any] = {"model": None, "path": None}
_FASTER_WHISPER_CACHE: dict[str, Any] = {"model": None}


def extract_long_pauses_from_words(
    words: list[dict[str, Any]],
    threshold_sec: float = LONG_PAUSE_THRESHOLD_SEC,
) -> list[list[float]]:
    """Find ``[start_sec, end_sec]`` silent gaps strictly longer than ``1.2`` seconds.

    Beginner tip: When a speech API returns word-by-word timestamps, comparing each
    word's ``start`` time to the previous word's ``end`` time reveals exact awkward
    silences that we highlight in terracotta red on the 60-bar dashboard waveform.
    """
    long_pauses: list[list[float]] = []
    for i in range(1, len(words)):
        prev_end = float(words[i - 1].get("end", 0.0))
        curr_start = float(words[i].get("start", 0.0))
        if (curr_start - prev_end) > threshold_sec:
            long_pauses.append([round(prev_end, 3), round(curr_start, 3)])
    return long_pauses


def _transcribe_with_assemblyai(audio_path: Path) -> dict[str, Any]:
    """Tier 1: Transcribe via AssemblyAI with ``disfluencies=True`` (word timestamps included automatically)."""
    if aai is None:
        raise ImportError("assemblyai SDK is not installed.")

    aai.settings.api_key = settings.assemblyai_api_key
    config = aai.TranscriptionConfig(disfluencies=True)
    transcriber = aai.Transcriber()
    result = transcriber.transcribe(str(audio_path), config=config)

    if getattr(result, "status", None) == getattr(aai.TranscriptStatus, "error", "error"):
        raise RuntimeError(f"AssemblyAI error: {getattr(result, 'error', 'unknown error')}")

    words: list[dict[str, Any]] = []
    for w in getattr(result, "words", None) or []:
        # AssemblyAI timestamps are in milliseconds -> convert to seconds
        words.append(
            {
                "word": str(getattr(w, "text", "")).strip(),
                "start": round(float(getattr(w, "start", 0)) / 1000.0, 3),
                "end": round(float(getattr(w, "end", 0)) / 1000.0, 3),
            }
        )

    long_pauses = extract_long_pauses_from_words(words)
    return {
        "transcript": (getattr(result, "text", None) or "").strip(),
        "source": "assemblyai",
        "words": words,
        "long_pauses": long_pauses,
    }


def _transcribe_with_groq(audio_path: Path) -> dict[str, Any]:
    """Tier 2: Transcribe via GroqCloud Whisper (``whisper-large-v3-turbo``) with word timing."""
    if Groq is None:
        raise ImportError("groq SDK is not installed.")

    client = Groq(api_key=settings.groq_api_key)
    with audio_path.open("rb") as audio_file:
        result = client.audio.transcriptions.create(
            model=GROQ_WHISPER_MODEL,
            file=audio_file,
            response_format="verbose_json",
            timestamp_granularities=["word"],
        )

    words: list[dict[str, Any]] = []
    for w in getattr(result, "words", None) or []:
        if isinstance(w, dict):
            text_val = str(w.get("word", "")).strip()
            start_val = float(w.get("start", 0.0))
            end_val = float(w.get("end", 0.0))
        else:
            text_val = str(getattr(w, "word", "")).strip()
            start_val = float(getattr(w, "start", 0.0))
            end_val = float(getattr(w, "end", 0.0))
        words.append(
            {
                "word": text_val,
                "start": round(start_val, 3),
                "end": round(end_val, 3),
            }
        )

    long_pauses = extract_long_pauses_from_words(words)
    return {
        "transcript": (getattr(result, "text", None) or "").strip(),
        "source": "groq_whisper",
        "words": words,
        "long_pauses": long_pauses,
    }


def _transcribe_offline(
    audio_path: Path,
    fallback_transcript: str = "",
    allow_google_sr: bool = False,
) -> dict[str, Any]:
    """Tier 3: Local offline fallback using ``faster-whisper``, ``SpeechRecognition``, or fallback text."""
    # 3a. Try local faster-whisper if installed and cached
    if WhisperModel is not None and audio_path.exists():
        try:
            if _FASTER_WHISPER_CACHE["model"] is None:
                _FASTER_WHISPER_CACHE["model"] = WhisperModel("tiny.en", device="cpu", compute_type="int8")
            segments, _info = _FASTER_WHISPER_CACHE["model"].transcribe(str(audio_path), word_timestamps=True)
            words: list[dict[str, Any]] = []
            texts: list[str] = []
            for seg in segments:
                texts.append(seg.text.strip())
                for w in getattr(seg, "words", None) or []:
                    words.append(
                        {
                            "word": w.word.strip(),
                            "start": round(float(w.start), 3),
                            "end": round(float(w.end), 3),
                        }
                    )
            return {
                "transcript": " ".join(texts).strip(),
                "source": "faster_whisper_offline",
                "words": words,
                "long_pauses": extract_long_pauses_from_words(words),
            }
        except Exception as exc:
            logger.debug("faster-whisper fallback failed (%s).", exc)

    # 3b. Try SpeechRecognition if installed (Sphinx offline or Google Speech when online)
    if sr is not None and allow_google_sr and audio_path.exists():
        recognizer = sr.Recognizer()
        try:
            with sr.AudioFile(str(audio_path)) as audio_source:
                # Cap fallback chunk at 45s so Google Free Speech API stays fast & within size limits
                audio_data = recognizer.record(audio_source, duration=45)
            text = recognizer.recognize_google(audio_data)
            return {
                "transcript": text.strip(),
                "source": "speech_recognition",
                "words": [],
                "long_pauses": [],
            }
        except Exception as exc:
            logger.debug("SpeechRecognition fallback failed for %s (%s).", audio_path.name, exc)

    return {
        "transcript": (fallback_transcript or "").strip(),
        "source": "offline_fallback",
        "words": [],
        "long_pauses": [],
    }


def transcribe_audio(
    audio_path: str | Path,
    fallback_transcript: str = "",
    use_online_asr: bool = True,
) -> dict[str, Any]:
    """Run the 3-tier transcription waterfall: AssemblyAI -> Groq Whisper -> Offline.

    Beginner tip: A waterfall tries the richest cloud service first (AssemblyAI with
    ``disfluencies=True`` + word timestamps), automatically fails over to Groq's fast
    Whisper API if AssemblyAI hits a limit, and safely falls back offline if disconnected.
    """
    path = Path(audio_path)
    clean_fallback = (fallback_transcript or "").strip()

    if not path.exists():
        return {
            "transcript": clean_fallback,
            "source": "offline_fallback",
            "words": [],
            "long_pauses": [],
        }

    if use_online_asr:
        # Tier 1: AssemblyAI (disfluencies + millisecond word timestamps)
        if settings.has_assemblyai:
            try:
                return _transcribe_with_assemblyai(path)
            except Exception as exc:
                logger.warning("Tier 1 AssemblyAI failed (%s); falling back to Tier 2 Groq.", exc)

        # Tier 2: GroqCloud Whisper (whisper-large-v3-turbo)
        if settings.has_groq:
            try:
                return _transcribe_with_groq(path)
            except Exception as exc:
                logger.warning("Tier 2 Groq Whisper failed (%s); falling back to Tier 3 offline.", exc)

    # Tier 3: Offline fallback (faster-whisper / SpeechRecognition / fallback_transcript)
    offline_res = _transcribe_offline(
        path,
        fallback_transcript=clean_fallback,
        allow_google_sr=use_online_asr,
    )
    if not offline_res["transcript"] and clean_fallback:
        offline_res["transcript"] = clean_fallback
    return offline_res


def _get_bert_components() -> tuple[Any, Any] | tuple[None, None]:
    """Lazy-load and cache ``bert-base-uncased`` tokenizer and model once."""
    if os.environ.get("LOW_MEMORY_MODE", "").lower() in {"1", "true", "yes"}:
        return None, None
    if _BERT_CACHE["model"] is not None and _BERT_CACHE["tokenizer"] is not None:
        return _BERT_CACHE["tokenizer"], _BERT_CACHE["model"]
    if _BERT_CACHE["failed"]:
        return None, None

    try:
        try:
            tokenizer = AutoTokenizer.from_pretrained(BERT_MODEL_NAME, local_files_only=True)
            model = AutoModel.from_pretrained(BERT_MODEL_NAME, local_files_only=True)
        except Exception:
            tokenizer = AutoTokenizer.from_pretrained(BERT_MODEL_NAME)
            model = AutoModel.from_pretrained(BERT_MODEL_NAME)
        model.eval()
        _BERT_CACHE["tokenizer"] = tokenizer
        _BERT_CACHE["model"] = model
        return tokenizer, model
    except Exception as exc:
        logger.warning(
            "Could not load '%s' (%s). Using deterministic offline 768-d fallback embedding.",
            BERT_MODEL_NAME,
            exc,
        )
        _BERT_CACHE["failed"] = True
        return None, None


def _deterministic_hashed_embedding(text: str, dim: int) -> np.ndarray:
    """Create a reproducible ``dim``-dimensional unit vector from word & char n-grams."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = re.findall(r"[a-z0-9']+", text.lower())
    if not tokens:
        return vec

    features: list[str] = []
    for tok in tokens:
        features.append(f"w:{tok}")
        padded = f"<{tok}>"
        for n in (3, 4, 5):
            if len(padded) >= n:
                for i in range(len(padded) - n + 1):
                    features.append(f"ng:{padded[i : i + n]}")

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little")
        idx = val % dim
        sign = 1.0 if ((val >> 8) & 1) == 0 else -1.0
        vec[idx] += sign

    norm = float(np.linalg.norm(vec))
    return (vec / norm).astype(np.float32) if norm > 0.0 else vec


def extract_bert_embedding(text: str, allow_offline_fallback: bool = True) -> np.ndarray:
    """Extract a 768-dimensional ``bert-base-uncased`` sentence embedding inside ``torch.no_grad()``."""
    clean_text = (text or "").strip()
    if not clean_text:
        return np.zeros(BERT_EMBEDDING_DIM, dtype=np.float32)

    tokenizer, model = _get_bert_components()
    if tokenizer is None or model is None:
        if not allow_offline_fallback:
            raise RuntimeError("bert-base-uncased weights are unavailable offline.")
        return _deterministic_hashed_embedding(clean_text, BERT_EMBEDDING_DIM)

    encoded = tokenizer(
        clean_text,
        return_tensors="pt",
        truncation=True,
        max_length=512,
        padding=True,
    )

    with torch.no_grad():
        outputs = model(**encoded)
        mask = encoded["attention_mask"].unsqueeze(-1).expand(outputs.last_hidden_state.size()).float()
        summed = torch.sum(outputs.last_hidden_state * mask, dim=1)
        counts = torch.clamp(mask.sum(dim=1), min=1e-9)
        pooled = (summed / counts).squeeze(0)

    return pooled.cpu().numpy().astype(np.float32)


def _get_fasttext_model(model_path: str | Path | None = None) -> Any | None:
    """Lazy-load a FastText ``.bin`` model if provided or found via ``FASTTEXT_MODEL_PATH``."""
    candidate = model_path or os.environ.get("FASTTEXT_MODEL_PATH")
    if candidate is None:
        default_bin = Path(__file__).resolve().parents[3] / "data" / "processed" / "cc.en.300.bin"
        if default_bin.exists():
            candidate = default_bin

    if candidate is None:
        return None

    resolved = str(Path(candidate))
    if _FASTTEXT_CACHE["model"] is not None and _FASTTEXT_CACHE["path"] == resolved:
        return _FASTTEXT_CACHE["model"]

    if fasttext is None or not Path(resolved).exists():
        return None

    try:
        model = fasttext.load_model(resolved)
        _FASTTEXT_CACHE["model"] = model
        _FASTTEXT_CACHE["path"] = resolved
        return model
    except Exception as exc:
        logger.warning("Failed to load FastText model at %s (%s); using offline fallback.", resolved, exc)
        return None


def extract_fasttext_embedding(
    text: str,
    model_path: str | Path | None = None,
) -> np.ndarray:
    """Extract a 300-dimensional FastText sentence embedding."""
    clean_text = re.sub(r"\s+", " ", (text or "").strip())
    if not clean_text:
        return np.zeros(FASTTEXT_EMBEDDING_DIM, dtype=np.float32)

    model = _get_fasttext_model(model_path=model_path)
    if model is not None:
        vec = np.asarray(model.get_sentence_vector(clean_text), dtype=np.float32)
        if vec.shape[0] == FASTTEXT_EMBEDDING_DIM:
            return vec

    return _deterministic_hashed_embedding(clean_text, FASTTEXT_EMBEDDING_DIM)


def count_filler_words(text: str) -> dict[str, Any]:
    """Count filler words (``um``, ``uh``, ``uh-huh``, ``like``, ``you know``, ``basically``)."""
    clean_text = (text or "").strip()
    if not clean_text:
        return {
            "filler_word_count": 0,
            "breakdown": {label: 0 for label, _pat in FILLER_PATTERNS},
        }

    # Mask "uh-huh" before matching standalone "uh" so it is not double-counted
    working_text = clean_text
    breakdown: dict[str, int] = {}
    total = 0
    for label, pattern in FILLER_PATTERNS:
        matches = pattern.findall(working_text)
        breakdown[label] = len(matches)
        total += len(matches)
        if label == "uh-huh" and matches:
            working_text = pattern.sub(" ", working_text)

    return {"filler_word_count": total, "breakdown": breakdown}


def count_grammar_errors(text: str) -> int:
    """Estimate grammar errors in a transcript using lightweight offline English rules."""
    clean_text = (text or "").strip()
    if not clean_text:
        return 0

    errors = 0
    for pattern in _GRAMMAR_PATTERNS:
        errors += len(pattern.findall(clean_text))

    for match in re.finditer(r"\ba\s+([aeiou][a-z]+)\b", clean_text, re.IGNORECASE):
        word = match.group(1).lower()
        if not word.startswith(_A_VOWEL_EXCEPTIONS):
            errors += 1

    for match in re.finditer(r"\ban\s+([bcdfghjklmnpqrstvwxyz][a-z]+)\b", clean_text, re.IGNORECASE):
        word = match.group(1).lower()
        if not word.startswith(_AN_EXCEPTIONS):
            errors += 1

    return errors


def extract_text_features(
    text: str | None = None,
    audio_path: str | Path | None = None,
    use_online_asr: bool = False,
    fasttext_model_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run the full NLP pipeline: 3-tier ASR, BERT (768-d), FastText (300-d), fillers & grammar."""
    resolved_text = (text or "").strip()
    transcription_source = "provided"
    word_timestamps: list[dict[str, Any]] = []
    long_pauses: list[list[float]] = []

    if not resolved_text and audio_path is not None:
        asr_result = transcribe_audio(
            audio_path,
            fallback_transcript="",
            use_online_asr=use_online_asr,
        )
        resolved_text = asr_result["transcript"]
        transcription_source = asr_result["source"]
        word_timestamps = asr_result.get("words", [])
        long_pauses = asr_result.get("long_pauses", [])

    from app.models.jfleg_fluency import score_jfleg_fluency

    bert_vec = extract_bert_embedding(resolved_text)
    fasttext_vec = extract_fasttext_embedding(resolved_text, model_path=fasttext_model_path)
    filler_info = count_filler_words(resolved_text)
    grammar_errors = count_grammar_errors(resolved_text)
    jfleg_res = score_jfleg_fluency(resolved_text)

    return {
        "transcript": resolved_text,
        "transcription_source": transcription_source,
        "word_count": len(resolved_text.split()) if resolved_text else 0,
        "filler_word_count": filler_info["filler_word_count"],
        "filler_breakdown": filler_info["breakdown"],
        "grammar_error_count": grammar_errors,
        "fluency_score": jfleg_res["fluency_score"],
        "jfleg_flagged_sentences": jfleg_res["flagged_sentences"],
        "jfleg_used": jfleg_res["jfleg_used"],
        "bert_embedding": bert_vec,
        "fasttext_embedding": fasttext_vec,
        "words": word_timestamps,
        "long_pauses": long_pauses,
    }
