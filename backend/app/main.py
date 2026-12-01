"""FastAPI application entry point for AI Presentation Coach.

Start the development server from ``backend/`` with:
    uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.analyze import router as analyze_router
from app.api.auth import router as auth_router
from app.api.coach import practice_router, router as coach_router
from app.services.demo_enhancer import DEMOS_STATIC_DIR
from app.utils.config import settings

app = FastAPI(
    title="AI Presentation Coach API",
    description="Multimodal audio, text, and ML presentation coaching backend.",
    version="0.1.0",
)

# Allow local Vite (localhost:5173), configured CORS_ORIGINS, and standard free static hosts
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_origin_regex=r"^https://.*\.(vercel\.app|netlify\.app|pages\.dev|hf\.space|onrender\.com)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API routers under /api (exposes /api/auth/*, /api/analyze, /api/enhance-script, /api/chat-practice, /api/generate-demo, /api/coach/*)
app.include_router(auth_router, prefix="/api")
app.include_router(analyze_router, prefix="/api")
app.include_router(practice_router, prefix="/api")
app.include_router(coach_router, prefix="/api")

# Serve generated ElevenLabs / pyttsx3 demo WAVs under /static/demos/*
STATIC_ROOT = DEMOS_STATIC_DIR.parent
DEMOS_STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_ROOT)), name="static")


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Simple liveness check for local development and automated tests."""
    return {"status": "ok"}
