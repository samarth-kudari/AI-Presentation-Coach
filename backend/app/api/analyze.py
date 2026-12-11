"""FastAPI route handler for presentation audio/video analysis (POST /api/analyze).

Keeps the route thin: validates the uploaded media file, saves it safely to a
temporary directory, delegates ML scoring + feature extraction to ``ml_scoring``,
and returns structured JSON for the React frontend.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.models.ml_scoring import predict_presentation

logger = logging.getLogger(__name__)
router = APIRouter(tags=["analysis"])

ALLOWED_MEDIA_EXTENSIONS = {".mp4", ".webm", ".wav"}
MAX_UPLOAD_BYTES = 250 * 1024 * 1024  # 250 MB safety cap against disk exhaustion DoS
UPLOAD_CHUNK_BYTES = 1024 * 1024


class ScoresResponse(BaseModel):
    """0-100 presentation scores returned to the frontend dashboard."""

    expressiveness: float
    audience_enjoyment: float
    clarity_pace: float


class WaveformBar(BaseModel):
    """Single bar in the 60-bar interactive audio waveform visualizer."""

    amplitude: float
    is_long_pause: bool
    timestamp: float


class FillerWordsSummary(BaseModel):
    """Total filler-word count plus per-phrase breakdown."""

    total: int
    breakdown: dict[str, int]


class VisualMetricsResponse(BaseModel):
    """Body-capture metrics and posture/eye-contact/gesture tips from OpenCV / MediaPipe."""

    has_video: bool = False
    eye_contact_pct: float | None = None
    posture_score: float | None = None
    gesture_activity: float | None = None
    frames_analyzed: int = 0
    backend: str = "skipped"
    suggestion_tip: str = ""
    visual_tips: list[str] = Field(default_factory=list)


class PauseEventResponse(BaseModel):
    """Classified pause event with presentation role and target sweet spot."""

    type: Literal["micro", "emphasis", "transition", "reflection", "extended"]
    label: str
    sweet_spot: str
    start: float
    end: float
    duration: float


class PauseBreakdownResponse(BaseModel):
    """Counts and typed events across Micro, Emphasis, Transition, and Reflection pauses."""

    micro: int = 0
    emphasis: int = 0
    transition: int = 0
    reflection: int = 0
    extended: int = 0
    total: int = 0
    events: list[PauseEventResponse] = Field(default_factory=list)


class AnalyzeResponse(BaseModel):
    """Exact JSON payload returned by ``POST /api/analyze``."""

    scores: ScoresResponse
    waveform_bars: list[WaveformBar] = Field(..., min_length=60, max_length=60)
    audience_reaction: list[Literal["attentive", "neutral", "distracted"]] = Field(
        ..., min_length=8, max_length=8
    )
    suggestion: str
    transcript: str
    wpm: float
    filler_words: FillerWordsSummary
    pause_timestamps: list[list[float]]
    pause_breakdown: PauseBreakdownResponse | None = None
    visual_metrics: VisualMetricsResponse | None = None


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_presentation(
    file: UploadFile = File(..., description="Presentation recording (.mp4, .webm, or .wav)"),
    transcript: str = Form(default="", max_length=25_000, description="Optional speaker script/transcript"),
) -> AnalyzeResponse:
    """Analyze an uploaded ``.mp4``, ``.webm``, or ``.wav`` presentation clip."""
    filename = Path(file.filename or "recording.wav").name
    suffix = Path(filename).suffix.lower()

    if suffix not in ALLOWED_MEDIA_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file type '{suffix}'. "
                f"Please upload one of: {', '.join(sorted(ALLOWED_MEDIA_EXTENSIONS))}."
            ),
        )

    # Save uploaded stream in bounded chunks into a self-cleaning temp folder
    with tempfile.TemporaryDirectory() as tmp_dir:
        temp_media_path = Path(tmp_dir) / f"upload{suffix}"
        total_bytes = 0
        with temp_media_path.open("wb") as buffer:
            while True:
                chunk = file.file.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Uploaded file exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
                    )
                buffer.write(chunk)

        if total_bytes == 0:
            raise HTTPException(status_code=400, detail="Uploaded media file is empty.")

        try:
            result = predict_presentation(
                audio_path=temp_media_path,
                transcript=transcript,
            )
        except RuntimeError as exc:
            # Raised when .mp4/.webm decoding requires ffmpeg/librosa that isn't installed
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("Presentation analysis failed unexpectedly")
            raise HTTPException(
                status_code=500,
                detail="Analysis failed due to an internal processing error.",
            ) from exc

    return AnalyzeResponse(
        scores=ScoresResponse(**result["scores"]),
        waveform_bars=[WaveformBar(**bar) for bar in result["waveform_bars"]],
        audience_reaction=result["audience_reaction"],
        suggestion=result["suggestion"],
        transcript=result["transcript"],
        wpm=result["wpm"],
        filler_words=FillerWordsSummary(**result["filler_words"]),
        pause_timestamps=result["pause_timestamps"],
        pause_breakdown=(
            PauseBreakdownResponse(**result["pause_breakdown"])
            if result.get("pause_breakdown")
            else None
        ),
        visual_metrics=(
            VisualMetricsResponse(**result["visual_metrics"])
            if result.get("visual_metrics")
            else None
        ),
    )
