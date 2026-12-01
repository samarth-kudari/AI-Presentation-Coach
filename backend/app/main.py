"""FastAPI application entry point for AI Presentation Coach.

Start the development server from ``backend/`` with:
    uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.analyze import router as analyze_router
from app.api.coach import router as coach_router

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

# Mount API routers under /api (exposes POST /api/analyze and /api/coach/*)
app.include_router(analyze_router, prefix="/api")
app.include_router(coach_router, prefix="/api")


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Simple liveness check for local development and automated tests."""
    return {"status": "ok"}
