/**
 * Backend API client & startup preview data for AI Presentation Coach.
 *
 * Beginner tip: By keeping all `fetch()` calls in one file (`services/api.js`),
 * React components stay clean and focused on UI rendering rather than HTTP details.
 */

export const API_BASE_URL = "http://127.0.0.1:8000";

/**
 * Generate 60 realistic preview waveform bars spanning an illustrative 12-second clip.
 * Bars between indices 21 and 28 simulate a >1.2s long pause highlighted in terracotta red.
 */
function buildPreviewWaveformBars() {
  const totalSeconds = 12.0;
  const barCount = 60;

  return Array.from({ length: barCount }, (_, idx) => {
    const isLongPause = idx >= 21 && idx <= 28;
    // Use a gentle sine pattern for natural speech amplitude variation
    const speechWave = 0.35 + 0.55 * Math.abs(Math.sin(idx * 0.45 + 0.7));
    const amplitude = isLongPause ? 0.14 : Number(speechWave.toFixed(3));
    const timestamp = Number((((idx + 0.5) / barCount) * totalSeconds).toFixed(2));

    return {
      amplitude,
      is_long_pause: isLongPause,
      timestamp,
    };
  });
}

/**
 * Pre-loaded dashboard preview state shown on startup so the UI matches the
 * Dashboard Concept immediately before the user uploads or records a clip.
 */
export const PREVIEW_ANALYSIS = {
  scores: {
    expressiveness: 78,
    audience_enjoyment: 71,
    clarity_pace: 84,
  },
  waveform_bars: buildPreviewWaveformBars(),
  audience_reaction: [
    "attentive",
    "attentive",
    "neutral",
    "attentive",
    "attentive",
    "distracted",
    "attentive",
    "neutral",
  ],
  suggestion: "slow down in the introduction and add a pause before each key point.",
  transcript:
    "Welcome everyone! Today I want to show how clear vocal pacing and intentional pauses keep an audience engaged.",
  wpm: 148,
  filler_words: {
    total: 2,
    breakdown: {
      um: 1,
      uh: 1,
      "uh-huh": 0,
      like: 0,
      "you know": 0,
      basically: 0,
    },
  },
  pause_timestamps: [[4.2, 5.8]],
  previewDurationSec: 12.0,
};

/**
 * Upload an audio/video File or recorded Blob to FastAPI (`POST /api/analyze`).
 *
 * How multipart upload works:
 * 1. `FormData` packages binary file bytes just like an HTML file form.
 * 2. We intentionally do NOT set a manual `Content-Type` header—the browser
 *    automatically adds `multipart/form-data; boundary=...` for us.
 * 3. FastAPI returns `{ scores, waveform_bars, audience_reaction, suggestion, ... }`.
 */
export async function analyzeRecording(fileOrBlob, filename = "recording.webm", transcript = "") {
  const formData = new FormData();
  formData.append("file", fileOrBlob, filename);

  if (transcript && transcript.trim()) {
    formData.append("transcript", transcript.trim());
  }

  const response = await fetch(`${API_BASE_URL}/api/analyze`, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    let errorDetail = `Server returned HTTP ${response.status}`;
    try {
      const errJson = await response.json();
      if (errJson?.detail) {
        errorDetail = errJson.detail;
      }
    } catch {
      // Fallback if response body isn't JSON
    }
    throw new Error(errorDetail);
  }

  return response.json();
}
