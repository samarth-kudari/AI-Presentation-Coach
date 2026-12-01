"""FastAPI routes for Google Hydrogen script enhancement and coaching chat.

Routes stay intentionally thin and delegate all ``google-genai`` (``hydrogen``)
orchestration to ``app.services.hydrogen_coach``.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.hydrogen_coach import (
    CoachConfigurationError,
    CoachUpstreamError,
    chat_with_coach,
    enhance_script,
)

router = APIRouter(prefix="/coach", tags=["coach"])


class EnhanceScriptRequest(BaseModel):
    """Request payload for ``POST /api/coach/enhance-script``."""

    script: str = Field(..., min_length=1, description="Original presentation script text")
    target_tone: str = Field(
        default="confident and engaging",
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
    content: str = Field(..., min_length=1)


class CoachChatRequest(BaseModel):
    """Request payload for ``POST /api/coach/chat``."""

    message: str = Field(..., min_length=1, description="Speaker's question for the coach")
    history: list[ChatMessage] = Field(
        default_factory=list,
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
