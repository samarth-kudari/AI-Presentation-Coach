"""Google Hydrogen generative AI service for script enhancement and coaching chat.

Strictly follows AGENTS.md Rule 1:
- Uses ONLY the Google Hydrogen model (``hydrogen``) via ``google-genai``.
- Reads credentials from ``GEMINI_API_KEY`` (loaded from ``backend/.env``).
- Never hardcodes API keys or calls third-party / local LLM providers.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from app.utils.config import settings

# Strict Google Hydrogen model mandated by AGENTS.md (official Gemini API ID: gemini-4-hydrogen)
HYDROGEN_MODEL = "gemini-4-hydrogen"

SCRIPT_COACH_SYSTEM_PROMPT = (
    "You are an encouraging, expert presentation coach helping a student or speaker "
    "refine their presentation script for spoken delivery. Make sentences crisp, natural "
    "to say aloud, and free of filler words ('um', 'uh', 'like', 'you know', 'basically'). "
    "Insert subtle [PAUSE] or [EMPHASIS] cues only where genuinely impactful. "
    "Always respond with valid JSON matching the requested schema."
)

CHAT_COACH_SYSTEM_PROMPT = (
    "You are an encouraging, practical AI Presentation Coach. Give concise, actionable, "
    "speaker-friendly feedback grounded in the user's delivery metrics (WPM, vocal "
    "expressiveness, long pauses, filler words, and transcript) when provided. "
    "Keep responses clear, structured, and easy to act on during rehearsal."
)


class CoachConfigurationError(RuntimeError):
    """Raised when GEMINI_API_KEY is missing or still set to the example placeholder."""


class CoachUpstreamError(RuntimeError):
    """Raised when the Google Hydrogen API call fails."""


def get_genai_client(env_path: Path | None = None) -> genai.Client:
    """Build a ``google-genai`` client using ``settings`` from ``app.utils.config``.

    Beginner tip: Centralizing keys in ``app.utils.config`` ensures we never scatter
    ``os.getenv()`` calls across services and always filter out blank/placeholder keys.
    """
    active_settings = settings.from_env(env_path) if env_path is not None else settings
    if not active_settings.has_gemini:
        raise CoachConfigurationError(
            "GEMINI_API_KEY is not configured. Get a free key at https://aistudio.google.com/ "
            "and set GEMINI_API_KEY=<your_key> inside backend/.env."
        )
    return genai.Client(
        api_key=active_settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=22_000),
    )


def _strip_markdown_fences(raw_text: str) -> str:
    """Remove optional ```json ... ``` wrappers before JSON parsing."""
    cleaned = raw_text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else cleaned


def _format_analysis_context(analysis_context: dict[str, Any] | None) -> str:
    """Summarize `/api/analyze` metrics into a compact prompt section for Hydrogen."""
    if not analysis_context:
        return ""

    parts: list[str] = []
    scores = analysis_context.get("scores")
    if isinstance(scores, dict):
        parts.append(
            "Scores (0-100): "
            f"expressiveness={scores.get('expressiveness', 'N/A')}, "
            f"audience_enjoyment={scores.get('audience_enjoyment', 'N/A')}, "
            f"clarity_pace={scores.get('clarity_pace', 'N/A')}"
        )
    if "wpm" in analysis_context:
        parts.append(f"Speaking rate: {analysis_context['wpm']} WPM")
    filler = analysis_context.get("filler_words")
    if isinstance(filler, dict):
        parts.append(f"Filler words: total={filler.get('total', 0)}, breakdown={filler.get('breakdown', {})}")
    pauses = analysis_context.get("pause_timestamps")
    if isinstance(pauses, list):
        parts.append(f"Long pauses (>1.2s): {len(pauses)} at {pauses}")
    if analysis_context.get("suggestion"):
        parts.append(f"ML diagnostic tip: {analysis_context['suggestion']}")
    if analysis_context.get("transcript"):
        parts.append(f"Transcript excerpt: {str(analysis_context['transcript'])[:800]}")

    return "\n".join(parts)


def enhance_script(
    script: str,
    target_tone: str = "confident and engaging",
    target_duration_minutes: float | None = None,
    focus_areas: list[str] | None = None,
    analysis_context: dict[str, Any] | None = None,
    client: genai.Client | None = None,
) -> dict[str, Any]:
    """Rewrite and polish a presentation script using Google Hydrogen (``hydrogen``)."""
    clean_script = (script or "").strip()
    if not clean_script:
        raise ValueError("Script text cannot be empty.")

    genai_client = client or get_genai_client()

    constraints: list[str] = [f"Target tone: {target_tone}"]
    if target_duration_minutes is not None:
        approx_words = int(round(target_duration_minutes * 150))
        constraints.append(
            f"Target speaking duration: ~{target_duration_minutes:.1f} minutes (~{approx_words} words at 150 WPM)"
        )
    if focus_areas:
        constraints.append(f"Focus areas: {', '.join(focus_areas)}")

    context_block = _format_analysis_context(analysis_context)
    prompt_parts = [
        "Enhance the following presentation script for live spoken delivery.",
        "Constraints:\n- " + "\n- ".join(constraints),
    ]
    if context_block:
        prompt_parts.append(f"Recent rehearsal metrics:\n{context_block}")

    prompt_parts.append(
        "Return a JSON object with these exact keys:\n"
        '  "enhanced_script": string (polished spoken script),\n'
        '  "key_improvements": list of 3 to 5 short strings describing changes made,\n'
        '  "estimated_wpm_target": integer (recommended speaking pace, e.g. 150),\n'
        '  "opening_hook_tip": string (one concise tip for delivering the opening)\n\n'
        f"Original script:\n{clean_script}"
    )

    try:
        response = genai_client.models.generate_content(
            model=HYDROGEN_MODEL,
            contents="\n\n".join(prompt_parts),
            config=types.GenerateContentConfig(
                system_instruction=SCRIPT_COACH_SYSTEM_PROMPT,
                temperature=0.5,
                max_output_tokens=4096,
                response_mime_type="application/json",
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
    except Exception as exc:
        raise CoachUpstreamError(f"Hydrogen script enhancement failed: {exc}") from exc

    raw_text = (getattr(response, "text", None) or "").strip()
    parsed: dict[str, Any] = {}
    if raw_text:
        try:
            candidate = json.loads(_strip_markdown_fences(raw_text))
            if isinstance(candidate, dict):
                parsed = candidate
        except json.JSONDecodeError:
            parsed = {}

    enhanced_script = str(parsed.get("enhanced_script") or raw_text or clean_script).strip()
    raw_improvements = parsed.get("key_improvements")
    key_improvements = (
        [str(item).strip() for item in raw_improvements if str(item).strip()]
        if isinstance(raw_improvements, list)
        else ["Refined phrasing for clearer spoken rhythm and audience engagement."]
    )
    try:
        wpm_target = int(parsed.get("estimated_wpm_target") or 150)
    except (TypeError, ValueError):
        wpm_target = 150

    opening_tip = str(
        parsed.get("opening_hook_tip")
        or "Make eye contact, smile briefly, and pause for 1 second after your opening line."
    ).strip()

    return {
        "enhanced_script": enhanced_script,
        "key_improvements": key_improvements,
        "estimated_wpm_target": wpm_target,
        "opening_hook_tip": opening_tip,
        "model": HYDROGEN_MODEL,
    }


def chat_with_coach(
    message: str,
    history: list[dict[str, str]] | None = None,
    analysis_context: dict[str, Any] | None = None,
    client: genai.Client | None = None,
) -> dict[str, Any]:
    """Run a multi-turn coaching conversation with Google Hydrogen (``hydrogen``)."""
    clean_message = (message or "").strip()
    if not clean_message:
        raise ValueError("Chat message cannot be empty.")

    genai_client = client or get_genai_client()

    # Build multi-turn Content list; Google GenAI uses 'user' and 'model' roles
    contents: list[types.Content] = []
    for turn in history or []:
        text = str(turn.get("content") or "").strip()
        if not text:
            continue
        raw_role = str(turn.get("role") or "user").strip().lower()
        sdk_role = "model" if raw_role in {"assistant", "model"} else "user"
        contents.append(
            types.Content(role=sdk_role, parts=[types.Part.from_text(text=text)])
        )

    context_block = _format_analysis_context(analysis_context)
    current_prompt = (
        f"[Current Rehearsal Context]\n{context_block}\n\n[Speaker Question]\n{clean_message}"
        if context_block
        else clean_message
    )
    contents.append(
        types.Content(role="user", parts=[types.Part.from_text(text=current_prompt)])
    )

    try:
        response = genai_client.models.generate_content(
            model=HYDROGEN_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=CHAT_COACH_SYSTEM_PROMPT,
                temperature=0.6,
                max_output_tokens=1024,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
    except Exception as exc:
        raise CoachUpstreamError(f"Hydrogen coaching chat failed: {exc}") from exc

    reply = (getattr(response, "text", None) or "").strip()
    if not reply:
        reply = "Try slowing down slightly on key points and pausing cleanly between slides."

    return {
        "reply": reply,
        "model": HYDROGEN_MODEL,
        "suggested_followups": [
            "How can I make my opening 30 seconds stronger?",
            "Rewrite my conclusion with a memorable call to action.",
            "Give me a 2-minute drill to reduce filler words.",
        ],
    }
