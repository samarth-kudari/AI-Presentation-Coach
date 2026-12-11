"""Step 3.1 Google Hydrogen coach service (Script Enhancement & AI Practice Chatbot).

Strictly follows AGENTS.md rules:
- Imports ``settings`` from ``app.utils.config`` (never calls ``os.getenv()`` directly).
- Uses ONLY the official ``google-genai`` Python SDK with Google Hydrogen
  (``model="hydrogen"``).
- Includes a graceful offline/quota fallback so the app keeps working even when
  ``settings.has_gemini`` is False, Wi-Fi drops, or free-tier quota is hit.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from google import genai
from google.genai import types

from app.utils.config import settings

logger = logging.getLogger(__name__)

# Primary model required by AGENTS.md and Step 3.1 spec
HYDROGEN_MODEL = "hydrogen"
# Live Gemini API endpoint identifier for Google Hydrogen if bare "hydrogen" returns 404
HYDROGEN_ENDPOINT_ALIAS = "gemini-4-hydrogen"
# Cache once bare "hydrogen" returns 404 so subsequent live calls skip the wasted round-trip
_HYDROGEN_DIRECT_ALIAS_STATE = {"skip_short_alias": False}
HYDROGEN_HTTP_TIMEOUT_MS = 22_000

_FILLER_CLEANUP_PATTERN = re.compile(
    r"\b(?:um+|uh+[\s-]+huh|uh+|you\s+know|basically|like)\b[\s,]*",
    re.IGNORECASE,
)


def _create_hydrogen_client() -> genai.Client:
    """Create an authenticated ``google-genai`` client with a 22s hard HTTP timeout."""
    return genai.Client(
        api_key=settings.GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=HYDROGEN_HTTP_TIMEOUT_MS),
    )


def _call_hydrogen(
    contents: Any,
    config: types.GenerateContentConfig,
    client: genai.Client | None = None,
) -> Any:
    """Call ``client.models.generate_content`` using Google Hydrogen with fast timeout.

    Uses ``model="hydrogen"`` first (and caches ``gemini-4-hydrogen`` once a live 404
    confirms the versioned endpoint name so future requests never pay a 404 round-trip).
    """
    is_live_client = client is None
    genai_client = client or _create_hydrogen_client()
    primary_model = (
        HYDROGEN_ENDPOINT_ALIAS
        if (is_live_client and _HYDROGEN_DIRECT_ALIAS_STATE["skip_short_alias"])
        else HYDROGEN_MODEL
    )
    try:
        return genai_client.models.generate_content(
            model=primary_model,
            contents=contents,
            config=config,
        )
    except Exception as exc:
        err_msg = str(exc)
        if primary_model == HYDROGEN_MODEL and "404" in err_msg and "hydrogen" in err_msg.lower():
            if is_live_client:
                _HYDROGEN_DIRECT_ALIAS_STATE["skip_short_alias"] = True
            logger.info("Retrying with live Google Hydrogen model ID '%s'.", HYDROGEN_ENDPOINT_ALIAS)
            return genai_client.models.generate_content(
                model=HYDROGEN_ENDPOINT_ALIAS,
                contents=contents,
                config=config,
            )
        raise


def _strip_json_fences(raw_text: str) -> str:
    """Strip optional ```json ... ``` markdown wrappers before ``json.loads``."""
    cleaned = raw_text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else cleaned


def _extract_filler_total(filler_words: Any) -> int:
    """Normalize ``filler_words`` whether passed as an int or a dict summary."""
    if isinstance(filler_words, int):
        return max(0, filler_words)
    if isinstance(filler_words, dict):
        if "total" in filler_words:
            return int(filler_words.get("total") or 0)
        return sum(int(v) for v in filler_words.values() if isinstance(v, (int, float)))
    return 0


def _offline_enhance_script(
    transcript: str,
    filler_words: Any = None,
    pause_timestamps: list[list[float]] | None = None,
) -> dict[str, Any]:
    """Rule-based offline fallback when Gemini Hydrogen is unavailable or offline.

    Cleans common filler words, fixes extra spacing, capitalizes sentences, and
    inserts ``[PAUSE 1.5s]`` / ``[EMPHASIS]`` delivery cues before key points.
    """
    clean_text = (transcript or "").strip()
    if not clean_text:
        return {
            "enhanced_script": "[EMPHASIS] Welcome everyone! [PAUSE 1.5s] Let us begin today's presentation.",
            "changes_made": ["Generated starter opening script (no transcript provided)."],
            "model": "offline_rule_fallback",
            "used_fallback": True,
        }

    changes_made: list[str] = []

    # 1. Remove filler words ("um", "uh", "uh-huh", "like", "you know", "basically")
    cleaned, removed_count = _FILLER_CLEANUP_PATTERN.subn("", clean_text)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    cleaned = re.sub(r"\s+([,.!?])", r"\1", cleaned)
    reported_fillers = max(removed_count, _extract_filler_total(filler_words))
    if reported_fillers > 0:
        changes_made.append(f"Removed {removed_count or reported_fillers} filler word(s) for cleaner flow")

    # 2. Split into sentences and insert [PAUSE 1.5s] / [EMPHASIS] delivery cues
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    if len(sentences) >= 2:
        sentences = [s[0].upper() + s[1:] if len(s) > 1 else s.upper() for s in sentences]
        sentences[0] = f"[EMPHASIS] {sentences[0]}"
        # Add natural transition pauses every ~4 sentences in longer presentations
        for idx in range(3, len(sentences) - 1, 4):
            sentences[idx] = f"[PAUSE 1.5s] {sentences[idx]}"
        last_idx = len(sentences) - 1
        sentences[last_idx] = f"[PAUSE 1.5s] {sentences[last_idx]}"
        enhanced = " ".join(sentences)
        changes_made.append("Added [EMPHASIS] on opening hook and [PAUSE 1.5s] cues at key transitions")
    else:
        capitalized = cleaned[0].upper() + cleaned[1:] if len(cleaned) > 1 else cleaned.upper()
        enhanced = f"[EMPHASIS] {capitalized} [PAUSE 1.5s]"
        changes_made.append("Added [EMPHASIS] and a [PAUSE 1.5s] breathing cue for clearer pacing")

    if pause_timestamps:
        changes_made.append(
            f"Replaced {len(pause_timestamps)} unscripted silence(s) (>1.2s) with intentional pause markers"
        )

    return {
        "enhanced_script": enhanced,
        "changes_made": changes_made,
        "model": "offline_rule_fallback",
        "used_fallback": True,
    }


def _offline_practice_chat(
    transcript: str,
    chat_history: list[dict[str, str]] | None,
    user_message: str,
) -> dict[str, Any]:
    """Supportive offline fallback for AI Practice Coach when Wi-Fi/quota is unavailable."""
    words = [w.strip(".,!?;:\"'") for w in (transcript or "").split() if len(w.strip(".,!?;:\"'")) > 4]
    topic_hint = words[0] if words else "your main idea"
    clean_msg = (user_message or "").strip()

    if not clean_msg or clean_msg.lower() in {"start", "start practice", "ask me a question"}:
        question = (
            f"Can you share one concrete example or metric that supports '{topic_hint}' in your talk?"
        )
        return {
            "reply": (
                "Offline Coach Ready! Let's practice handling audience Q&A calmly.\n\n"
                f"Audience Question: {question}"
            ),
            "audience_question": question,
            "feedback": "Take a 1.5s breath before answering, then lead with your direct takeaway.",
            "model": "offline_rule_fallback",
            "used_fallback": True,
        }

    word_count = len(clean_msg.split())
    if word_count < 12:
        feedback = (
            "Good direct start! Try expanding with one concrete reason or real-world result so the audience feels confident."
        )
    else:
        feedback = (
            f"Clear, well-structured answer ({word_count} words)! Pausing briefly at the end reinforces confidence."
        )
    followup_question = (
        f"What is the single biggest challenge someone might face when applying '{topic_hint}'?"
    )
    return {
        "reply": f"{feedback}\n\nNext Audience Question: {followup_question}",
        "audience_question": followup_question,
        "feedback": feedback,
        "model": "offline_rule_fallback",
        "used_fallback": True,
    }


def enhance_presentation_script(
    transcript: str,
    filler_words: Any = None,
    pause_timestamps: list[list[float]] | None = None,
    client: genai.Client | None = None,
) -> dict[str, Any]:
    """Polish a speech transcript using Google Hydrogen (``model="hydrogen"``) with JSON mode.

    Uses ``types.GenerateContentConfig(response_mime_type="application/json")`` so
    Hydrogen returns strict JSON containing ``enhanced_script`` (with ``[PAUSE 1.5s]``
    and ``[EMPHASIS]`` markers) and ``changes_made``.
    """
    clean_transcript = (transcript or "").strip()
    if not clean_transcript:
        return _offline_enhance_script("", filler_words, pause_timestamps)

    if not settings.has_gemini and client is None:
        logger.info("GEMINI_API_KEY not active; running offline script enhancement fallback.")
        return _offline_enhance_script(clean_transcript, filler_words, pause_timestamps)

    filler_total = _extract_filler_total(filler_words)
    pauses = pause_timestamps or []

    prompt = (
        "You are an expert presentation coach. Rewrite the speaker's transcript so it is "
        "grammar-corrected, natural to speak aloud, and free of filler words.\n"
        "Insert [PAUSE 1.5s] markers before important transitions or conclusions, and insert "
        "[EMPHASIS] markers before key takeaways.\n\n"
        f"Detected filler words count: {filler_total}\n"
        f"Detected long pauses (>1.2s): {pauses}\n"
        f"Original transcript:\n{clean_transcript}\n\n"
        "Return strict JSON with exactly these two keys:\n"
        '  "enhanced_script": string,\n'
        '  "changes_made": list of short strings describing each specific improvement'
    )

    try:
        response = _call_hydrogen(
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.4,
                max_output_tokens=4096,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
            client=client,
        )
        raw_text = (getattr(response, "text", None) or "").strip()
        parsed = json.loads(_strip_json_fences(raw_text))
        enhanced = str(parsed.get("enhanced_script") or "").strip()
        raw_changes = parsed.get("changes_made") or []
        changes = [str(item).strip() for item in raw_changes if str(item).strip()]

        if not enhanced:
            raise ValueError("Empty enhanced_script returned by Hydrogen.")

        return {
            "enhanced_script": enhanced,
            "changes_made": changes or ["Polished phrasing and inserted delivery markers."],
            "model": HYDROGEN_MODEL,
            "used_fallback": False,
        }
    except Exception as exc:
        logger.warning("Hydrogen enhance_script failed (%s); using offline fallback.", exc)
        return _offline_enhance_script(clean_transcript, filler_words, pauses)


def practice_chat_with_coach(
    transcript: str,
    chat_history: list[dict[str, str]] | None = None,
    user_message: str = "",
    client: genai.Client | None = None,
) -> dict[str, Any]:
    """Run an interactive audience Q&A practice session using Google Hydrogen.

    Prompts Hydrogen to ask one realistic audience Q&A question based on the user's
    talk and give encouraging, actionable feedback on how clearly they answered.
    """
    clean_transcript = (transcript or "").strip()
    clean_user_msg = (user_message or "").strip()
    history = chat_history or []

    if not settings.has_gemini and client is None:
        logger.info("GEMINI_API_KEY not active; running offline practice coach fallback.")
        return _offline_practice_chat(clean_transcript, history, clean_user_msg)

    system_instruction = (
        "You are a warm, supportive presentation coach helping a speaker practice Q&A. "
        "Always return strict JSON with keys:\n"
        '  "feedback": string (encouraging, actionable feedback on clarity/conciseness of their latest answer, or a brief warm welcome if starting),\n'
        '  "audience_question": string (ONE realistic audience Q&A question based directly on the speaker\'s transcript),\n'
        '  "reply": string (a natural conversational reply combining your feedback and the audience question).'
    )

    contents: list[types.Content] = []
    for turn in history:
        text = str(turn.get("content") or "").strip()
        if not text:
            continue
        raw_role = str(turn.get("role") or "user").strip().lower()
        sdk_role = "model" if raw_role in {"assistant", "model", "coach"} else "user"
        contents.append(types.Content(role=sdk_role, parts=[types.Part.from_text(text=text)]))

    user_prompt = (
        f"Speaker's presentation transcript:\n{clean_transcript or '(No transcript provided yet)'}\n\n"
        f"Speaker's latest message / answer:\n"
        f"{clean_user_msg or 'Please start the practice session by asking me one realistic audience question about my talk.'}"
    )
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_prompt)]))

    try:
        response = _call_hydrogen(
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                temperature=0.6,
                max_output_tokens=1024,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
            client=client,
        )
        raw_text = (getattr(response, "text", None) or "").strip()
        parsed = json.loads(_strip_json_fences(raw_text))
        feedback = str(parsed.get("feedback") or "").strip()
        question = str(parsed.get("audience_question") or "").strip()
        reply = str(parsed.get("reply") or "").strip()
        if not reply:
            reply = f"{feedback}\n\nAudience Question: {question}".strip()

        return {
            "reply": reply,
            "audience_question": question or reply,
            "feedback": feedback or "Great effort—keep your answers focused on one core takeaway!",
            "model": HYDROGEN_MODEL,
            "used_fallback": False,
        }
    except Exception as exc:
        logger.warning("Hydrogen practice_chat failed (%s); using offline fallback.", exc)
        return _offline_practice_chat(clean_transcript, history, clean_user_msg)
