# Production-ready backend Dockerfile (works on Hugging Face Spaces, Render, Railway, or Docker)
FROM python:3.12-slim

# Install system audio/video/TTS dependencies: ffmpeg (.mp4/.webm), espeak-ng (pyttsx3), OpenCV libs
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    espeak-ng \
    libgl1 \
    libglib2.0-0 \
    libsndfile1 \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source code
COPY . .

# Ensure runtime directories exist (Hugging Face Spaces runs on port 7860 by default)
RUN mkdir -p /app/static/demos /app/saved_models

EXPOSE 7860

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
