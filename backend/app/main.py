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

app = FastAPI(
    title="AI Presentation Coach API",
    description="Multimodal audio, text, and ML presentation coaching backend.",
    version="0.1.0",
)

# Allow the Vite React dev server (localhost:5173) to call backend endpoints
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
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
