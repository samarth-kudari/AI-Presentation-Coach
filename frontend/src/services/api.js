/**
 * Backend API client & startup preview data for AI Presentation Coach.
 *
 * Beginner tip: By keeping all `fetch()` calls in one file (`services/api.js`),
 * React components stay clean and focused on UI rendering rather than HTTP details.
 */

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");

/**
 * Generate 60 flat resting baseline bars before any recording is uploaded.
 */
function buildEmptyWaveformBars() {
  return Array.from({ length: 60 }, () => ({
    amplitude: 0.08,
    is_long_pause: false,
    timestamp: 0,
  }));
}

/**
 * Clean zeroed initial state so the app opens fresh until the user uploads
 * or records a presentation.
 */
export const INITIAL_ANALYSIS = {
  scores: {
    expressiveness: 0,
    audience_enjoyment: 0,
    clarity_pace: 0,
  },
  waveform_bars: buildEmptyWaveformBars(),
  audience_reaction: Array(8).fill("neutral"),
  suggestion:
    "Upload a recording or click Record Live to analyze your presentation and receive personalized coaching.",
  transcript: "",
  wpm: 0,
  filler_words: {
    total: 0,
    breakdown: {
      um: 0,
      uh: 0,
      "uh-huh": 0,
      like: 0,
      "you know": 0,
      basically: 0,
    },
  },
  pause_timestamps: [],
  visual_metrics: null,
  previewDurationSec: 0,
};

export const PREVIEW_ANALYSIS = INITIAL_ANALYSIS;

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

  let response;
  try {
    response = await fetch(`${API_BASE_URL}/api/analyze`, {
      method: "POST",
      body: formData,
    });
  } catch {
    throw new Error(
      "Request timed out or the server is waking up. On the free cloud tier, wait ~30s and retry (clips under 3 minutes analyze fastest)."
    );
  }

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

/**
 * Call POST /api/enhance-script to polish the speaker's transcript using Google Hydrogen.
 */
export async function enhanceScript({ transcript, fillerWords, pauseTimestamps }) {
  const response = await fetch(`${API_BASE_URL}/api/enhance-script`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      transcript: transcript || "",
      filler_words: fillerWords ?? null,
      pause_timestamps: pauseTimestamps || [],
    }),
  });

  if (!response.ok) {
    throw new Error(`Script enhancement failed (HTTP ${response.status})`);
  }
  return response.json();
}

/**
 * Call POST /api/chat-practice to practice audience Q&A with Google Hydrogen.
 */
export async function chatPractice({ transcript, chatHistory, userMessage }) {
  const response = await fetch(`${API_BASE_URL}/api/chat-practice`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      transcript: transcript || "",
      chat_history: chatHistory || [],
      user_message: userMessage || "",
    }),
  });

  if (!response.ok) {
    throw new Error(`Practice chat failed (HTTP ${response.status})`);
  }
  return response.json();
}

/**
 * Call POST /api/generate-demo to synthesize ElevenLabs (or pyttsx3 fallback)
 * Improved Demonstration audio with 1.5s pauses and timed captions.
 */
export async function generateDemo({ enhancedScript, voiceId }) {
  const payload = { enhanced_script: enhancedScript };
  if (voiceId) {
    payload.voice_id = voiceId;
  }

  const response = await fetch(`${API_BASE_URL}/api/generate-demo`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    let detail = `Demo generation failed (HTTP ${response.status})`;
    try {
      const err = await response.json();
      if (err?.detail) detail = err.detail;
    } catch {
      // Ignore non-JSON error bodies
    }
    throw new Error(detail);
  }

  const data = await response.json();
  return {
    ...data,
    fullAudioUrl: `${API_BASE_URL}${data.audio_url}`,
  };
}

const AUTH_STORAGE_KEY = "ai_presentation_coach_auth";

export function getStoredAuth() {
  try {
    const raw = localStorage.getItem(AUTH_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveStoredAuth(authPayload) {
  localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(authPayload));
}

export function clearStoredAuth() {
  localStorage.removeItem(AUTH_STORAGE_KEY);
}

/**
 * Register a free local user account via POST /api/auth/register.
 */
export async function registerUser({ fullName, email, password }) {
  const response = await fetch(`${API_BASE_URL}/api/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      full_name: fullName,
      email,
      password,
    }),
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data?.detail || `Registration failed (HTTP ${response.status})`);
  }
  saveStoredAuth(data);
  return data;
}

/**
 * Sign in via POST /api/auth/login and persist the 24-hour JWT locally.
 */
export async function loginUser({ email, password }) {
  const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data?.detail || `Login failed (HTTP ${response.status})`);
  }
  saveStoredAuth(data);
  return data;
}

/**
 * Verify stored JWT token against GET /api/auth/me.
 */
export async function fetchCurrentUser(token) {
  const response = await fetch(`${API_BASE_URL}/api/auth/me`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    const err = new Error("Session expired");
    err.status = response.status;
    throw err;
  }
  return response.json();
}
