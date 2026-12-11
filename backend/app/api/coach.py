"""FastAPI routes for Google Hydrogen script enhancement and coaching chat.

Routes stay intentionally thin and delegate all ``google-genai`` (``hydrogen``)
orchestration to ``app.services.hydrogen_coach``.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.coach_llm import (
    enhance_presentation_script as enhance_script_step31,
    practice_chat_with_coach,
)
from app.services.demo_enhancer import (
    DEFAULT_ELEVENLABS_VOICE_ID,
    generate_demo_voiceover,
)
from app.services.hydrogen_coach import (
    CoachConfigurationError,
    CoachUpstreamError,
    chat_with_coach,
    enhance_script,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/coach", tags=["coach"])
practice_router = APIRouter(tags=["coach-practice"])


class Step31EnhanceRequest(BaseModel):
    """Request payload for ``POST /api/enhance-script``."""

    transcript: str = Field(default="", max_length=25_000, description="Original speech transcript")
    filler_words: dict[str, Any] | int | None = Field(
        default=None,
        description="Detected filler word summary or count",
    )
    pause_timestamps: list[list[float]] = Field(
        default_factory=list,
        max_length=500,
        description="Long pause intervals [[start_sec, end_sec], ...]",
    )


class Step31EnhanceResponse(BaseModel):
    """Strict JSON response returned by ``POST /api/enhance-script``."""

    enhanced_script: str
    changes_made: list[str]
    model: str
    used_fallback: bool


class Step31ChatTurn(BaseModel):
    """Single message turn in AI Practice Coach history."""

    role: Literal["user", "assistant", "model", "coach"]
    content: str = Field(..., max_length=4_000)


class Step31ChatPracticeRequest(BaseModel):
    """Request payload for ``POST /api/chat-practice``."""

    transcript: str = Field(default="", max_length=25_000, description="Speaker's presentation transcript")
    chat_history: list[Step31ChatTurn] = Field(
        default_factory=list,
        max_length=40,
        description="Prior Q&A practice turns",
    )
    user_message: str = Field(
        default="",
        max_length=4_000,
        description="Speaker's answer or starter request",
    )


class Step31ChatPracticeResponse(BaseModel):
    """Response payload returned by ``POST /api/chat-practice``."""

    reply: str
    audience_question: str
    feedback: str
    model: str
    used_fallback: bool


@practice_router.post("/enhance-script", response_model=Step31EnhanceResponse)
async def api_enhance_script(payload: Step31EnhanceRequest) -> Step31EnhanceResponse:
    """Enhance a presentation transcript with [PAUSE 1.5s] and [EMPHASIS] markers."""
    result = enhance_script_step31(
        transcript=payload.transcript,
        filler_words=payload.filler_words,
        pause_timestamps=payload.pause_timestamps,
    )
    return Step31EnhanceResponse(**result)


@practice_router.post("/chat-practice", response_model=Step31ChatPracticeResponse)
async def api_chat_practice(payload: Step31ChatPracticeRequest) -> Step31ChatPracticeResponse:
    """Practice answering realistic audience Q&A questions with Google Hydrogen."""
    result = practice_chat_with_coach(
        transcript=payload.transcript,
        chat_history=[turn.model_dump() for turn in payload.chat_history],
        user_message=payload.user_message,
    )
    return Step31ChatPracticeResponse(**result)


class GenerateDemoRequest(BaseModel):
    """Request payload for ``POST /api/generate-demo``."""

    enhanced_script: str = Field(
        ...,
        min_length=1,
        max_length=25_000,
        description="Enhanced script with [PAUSE 1.5s] and [EMPHASIS] cues",
    )
    voice_id: str = Field(
        default=DEFAULT_ELEVENLABS_VOICE_ID,
        pattern=r"^[A-Za-z0-9_-]{4,64}$",
        description="ElevenLabs voice ID",
    )


class TimedCaption(BaseModel):
    """Timed caption segment aligned to generated demonstration audio."""

    index: int
    text: str
    start_sec: float
    end_sec: float
    pause_after_sec: float


class GenerateDemoResponse(BaseModel):
    """Response payload returned by ``POST /api/generate-demo``."""

    audio_url: str
    provider: str
    segment_count: int
    pause_count: int
    pause_duration_sec: float
    total_duration_sec: float
    captions: list[TimedCaption]


@practice_router.post("/generate-demo", response_model=GenerateDemoResponse)
async def api_generate_demo(payload: GenerateDemoRequest) -> GenerateDemoResponse:
    """Synthesize an Improved Demonstration WAV with 1.5s pauses via ElevenLabs or pyttsx3."""
    try:
        result = generate_demo_voiceover(
            enhanced_script=payload.enhanced_script,
            voice_id=payload.voice_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Demo generation failed unexpectedly")
        raise HTTPException(status_code=500, detail="Demo generation failed due to an internal error.") from exc

    return GenerateDemoResponse(
        audio_url=result["audio_url"],
        provider=result["provider"],
        segment_count=result["segment_count"],
        pause_count=result["pause_count"],
        pause_duration_sec=result["pause_duration_sec"],
        total_duration_sec=result["total_duration_sec"],
        captions=[TimedCaption(**cap) for cap in result["captions"]],
    )


class EnhanceScriptRequest(BaseModel):
    """Request payload for ``POST /api/coach/enhance-script``."""

    script: str = Field(..., min_length=1, max_length=25_000, description="Original presentation script text")
    target_tone: str = Field(
        default="confident and engaging",
        max_length=100,
        description="Desired delivery tone (e.g. 'persuasive', 'academic', 'confident')",
    )
    target_duration_minutes: float | None = Field(
        default=None,
        gt=0.0,
        le=60.0,
        description="Optional target talk duration in minutes",
    )
    focus_areas: list[str] = Field(
        default_factory=list,
        description="Optional coaching focus areas (e.g. ['storytelling', 'clarity'])",
    )
    analysis_context: dict[str, Any] | None = Field(
        default=None,
        description="Optional JSON metrics from POST /api/analyze",
    )


class EnhanceScriptResponse(BaseModel):
    """Structured script enhancement output from Google Hydrogen."""

    enhanced_script: str
    key_improvements: list[str]
    estimated_wpm_target: int
    opening_hook_tip: str
    model: str


class ChatMessage(BaseModel):
    """Single message in conversation history."""

    role: Literal["user", "assistant", "model"]
    content: str = Field(..., min_length=1, max_length=4_000)


class CoachChatRequest(BaseModel):
    """Request payload for ``POST /api/coach/chat``."""

    message: str = Field(..., min_length=1, max_length=4_000, description="Speaker's question for the coach")
    history: list[ChatMessage] = Field(
        default_factory=list,
        max_length=40,
        description="Optional prior chat turns",
    )
    analysis_context: dict[str, Any] | None = Field(
        default=None,
        description="Optional JSON metrics from POST /api/analyze",
    )


class CoachChatResponse(BaseModel):
    """Response payload from Google Hydrogen coaching chat."""

    reply: str
    model: str
    suggested_followups: list[str]


@router.post("/enhance-script", response_model=EnhanceScriptResponse)
async def enhance_presentation_script(payload: EnhanceScriptRequest) -> EnhanceScriptResponse:
    """Enhance a presentation script using Google Hydrogen (``hydrogen``)."""
    try:
        result = enhance_script(
            script=payload.script,
            target_tone=payload.target_tone,
            target_duration_minutes=payload.target_duration_minutes,
            focus_areas=payload.focus_areas or None,
            analysis_context=payload.analysis_context,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CoachConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except CoachUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return EnhanceScriptResponse(**result)


@router.post("/chat", response_model=CoachChatResponse)
async def coach_chat(payload: CoachChatRequest) -> CoachChatResponse:
    """Ask the AI Presentation Coach chatbot a question using Google Hydrogen."""
    try:
        result = chat_with_coach(
            message=payload.message,
            history=[turn.model_dump() for turn in payload.history],
            analysis_context=payload.analysis_context,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CoachConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except CoachUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return CoachChatResponse(**result)
