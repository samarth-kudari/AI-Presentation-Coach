"""Central environment & API key manager for AI Presentation Coach.

Loads ``backend/.env`` once via ``python-dotenv`` and exposes clean boolean flags
(``has_gemini``, ``has_assemblyai``, ``has_groq``, ``has_elevenlabs``) so every
pipeline and service can check key availability without calling ``os.getenv()``
directly or leaking full secrets.

Check key status from ``backend/`` with:
    python -m app.utils.config
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_ENV_PATH = BACKEND_DIR / ".env"
DEFAULT_AUTH_SECRET_FILE = BACKEND_DIR / ".auth_secret"

# Known template/placeholder values that must be treated as "not configured"
_PLACEHOLDER_PREFIXES = ("your_", "<your", "replace_", "example", "changeme")
_PLACEHOLDER_EXACT = {
    "",
    "your_key_here",
    "your_api_key_here",
    "your_assemblyai_key_here",
    "your_groq_key_here",
    "your_elevenlabs_key_here",
    "none",
    "null",
    "undefined",
}


def _clean_secret(raw_value: str | None) -> str:
    """Return stripped secret string, or ``""`` if blank or a placeholder."""
    if not raw_value:
        return ""
    cleaned = raw_value.strip().strip('"').strip("'")
    lowered = cleaned.lower()
    if lowered in _PLACEHOLDER_EXACT or lowered.startswith(_PLACEHOLDER_PREFIXES):
        return ""
    return cleaned


def mask_key(secret: str) -> str:
    """Mask an API key for safe terminal display (e.g. ``AIza****9xQ``)."""
    if not secret:
        return ""
    if len(secret) <= 7:
        return f"{secret[:2]}****"
    return f"{secret[:4]}****{secret[-3:]}"


def _resolve_auth_secret(secret_file: Path = DEFAULT_AUTH_SECRET_FILE) -> str:
    """Use ``AUTH_SECRET_KEY`` when set, else load/generate a persistent local secret."""
    configured = _clean_secret(os.environ.get("AUTH_SECRET_KEY"))
    if configured:
        return configured
    try:
        if secret_file.exists():
            stored = secret_file.read_text(encoding="utf-8").strip()
            if len(stored) >= 32:
                return stored
        generated = secrets.token_urlsafe(48)
        secret_file.write_text(generated, encoding="utf-8")
        return generated
    except OSError:
        # Read-only filesystem fallback: generate a strong per-process secret
        return secrets.token_urlsafe(48)


@dataclass(frozen=True)
class Settings:
    """Immutable application settings loaded from ``backend/.env`` and process env."""

    gemini_api_key: str = ""
    assemblyai_api_key: str = ""
    groq_api_key: str = ""
    elevenlabs_api_key: str = ""
    auth_secret_key: str = ""
    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )

    @property
    def GEMINI_API_KEY(self) -> str:
        """Uppercase alias so callers can read ``settings.GEMINI_API_KEY`` directly."""
        return self.gemini_api_key

    @property
    def ASSEMBLYAI_API_KEY(self) -> str:
        """Uppercase alias for ``settings.assemblyai_api_key``."""
        return self.assemblyai_api_key

    @property
    def GROQ_API_KEY(self) -> str:
        """Uppercase alias for ``settings.groq_api_key``."""
        return self.groq_api_key

    @property
    def ELEVENLABS_API_KEY(self) -> str:
        """Uppercase alias for ``settings.elevenlabs_api_key``."""
        return self.elevenlabs_api_key

    @property
    def has_gemini(self) -> bool:
        """True when a non-placeholder ``GEMINI_API_KEY`` is configured."""
        return bool(self.gemini_api_key)

    @property
    def has_assemblyai(self) -> bool:
        """True when a non-placeholder ``ASSEMBLYAI_API_KEY`` is configured."""
        return bool(self.assemblyai_api_key)

    @property
    def has_groq(self) -> bool:
        """True when a non-placeholder ``GROQ_API_KEY`` is configured."""
        return bool(self.groq_api_key)

    @property
    def has_elevenlabs(self) -> bool:
        """True when a non-placeholder ``ELEVENLABS_API_KEY`` is configured."""
        return bool(self.elevenlabs_api_key)

    @classmethod
    def from_env(cls, env_path: Path = DEFAULT_ENV_PATH) -> "Settings":
        """Load ``backend/.env`` (without clobbering real shell env vars) and build Settings."""
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)

        raw_cors = os.environ.get("CORS_ORIGINS", "")
        parsed_cors = tuple(
            origin.strip().rstrip("/") for origin in raw_cors.split(",") if origin.strip()
        ) or ("http://localhost:5173", "http://127.0.0.1:5173")

        return cls(
            gemini_api_key=_clean_secret(os.environ.get("GEMINI_API_KEY")),
            assemblyai_api_key=_clean_secret(os.environ.get("ASSEMBLYAI_API_KEY")),
            groq_api_key=_clean_secret(os.environ.get("GROQ_API_KEY")),
            elevenlabs_api_key=_clean_secret(os.environ.get("ELEVENLABS_API_KEY")),
            auth_secret_key=_resolve_auth_secret(),
            cors_origins=parsed_cors,
        )

    def status_rows(self) -> list[tuple[str, str, str]]:
        """Return safe ``(env_var_name, status, masked_preview)`` rows for diagnostics."""
        entries = [
            ("GEMINI_API_KEY", self.gemini_api_key),
            ("ASSEMBLYAI_API_KEY", self.assemblyai_api_key),
            ("GROQ_API_KEY", self.groq_api_key),
            ("ELEVENLABS_API_KEY", self.elevenlabs_api_key),
        ]
        rows: list[tuple[str, str, str]] = []
        for name, val in entries:
            if val:
                rows.append((name, "ACTIVE", mask_key(val)))
            else:
                rows.append((name, "OFFLINE FALLBACK", "-"))
        return rows


# Shared singleton imported across pipelines, models, and services
settings = Settings.from_env()


def print_key_status(current_settings: Settings = settings) -> None:
    """Print masked API key status (ACTIVE vs OFFLINE FALLBACK) cleanly."""
    print("\n=== API Key Configuration Status ===")
    for env_name, status, masked in current_settings.status_rows():
        detail = f"({masked})" if status == "ACTIVE" else ""
        print(f"  {env_name:<20} : {status} {detail}".rstrip())


if __name__ == "__main__":
    print_key_status()
