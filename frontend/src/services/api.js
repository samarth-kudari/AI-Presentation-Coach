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
  pause_breakdown: {
    micro: 0,
    emphasis: 0,
    transition: 0,
    reflection: 0,
    extended: 0,
    total: 0,
    events: [],
  },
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
export async function analyzeRecording(
  fileOrBlob,
  filename = "recording.webm",
  transcript = "",
  onProgress = null
) {
  const formData = new FormData();
  formData.append("file", fileOrBlob, filename);

  if (transcript && transcript.trim()) {
    formData.append("transcript", transcript.trim());
  }

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE_URL}/api/analyze`);

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && typeof onProgress === "function") {
        const pct = Math.min(100, Math.round((event.loaded / event.total) * 100));
        onProgress({
          pct,
          loadedMb: (event.loaded / (1024 * 1024)).toFixed(1),
          totalMb: (event.total / (1024 * 1024)).toFixed(1),
        });
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch {
          reject(new Error("Invalid JSON response from analysis server."));
        }
      } else {
        let errorDetail = `Server returned HTTP ${xhr.status}`;
        try {
          const errJson = JSON.parse(xhr.responseText);
          if (errJson?.detail) {
            errorDetail = errJson.detail;
          }
        } catch {
          // Ignore non-JSON error body
        }
        reject(new Error(errorDetail));
      }
    };

    xhr.onerror = () => {
      reject(
        new Error(
          "Upload connection dropped or timed out. Your upload bandwidth to the cloud server may be slow—try a smaller clip (<2 MB), Record Live, or run locally via start_backend.bat."
        )
      );
    };

    xhr.ontimeout = () => {
      reject(
        new Error(
          "Upload timed out on the cloud server. Try a smaller clip (<2 MB) or run the app locally for large multi-minute videos."
        )
      );
    };

    xhr.timeout = 180000;
    xhr.send(formData);
  });
}

async function postJsonWithTimeout(url, body, timeoutMs = 35000, fallbackError = "Request failed") {
  const controller = new AbortController();
  const timerId = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: controller.signal,
    });

    if (!response.ok) {
      let detail = `${fallbackError} (HTTP ${response.status})`;
      try {
        const err = await response.json();
        if (err?.detail) detail = typeof err.detail === "string" ? err.detail : detail;
      } catch {
        // Ignore non-JSON error bodies
      }
      throw new Error(detail);
    }
    return await response.json();
  } catch (err) {
    if (err?.name === "AbortError") {
      throw new Error("Request timed out waiting for the AI server. Please try again.");
    }
    throw err;
  } finally {
    clearTimeout(timerId);
  }
}

/**
 * Call POST /api/enhance-script to polish the speaker's transcript using Google Hydrogen.
 */
export async function enhanceScript({ transcript, fillerWords, pauseTimestamps }) {
  return postJsonWithTimeout(
    `${API_BASE_URL}/api/enhance-script`,
    {
      transcript: (transcript || "").slice(0, 24000),
      filler_words: fillerWords ?? null,
      pause_timestamps: (pauseTimestamps || []).slice(0, 500),
    },
    35000,
    "Script enhancement failed"
  );
}

/**
 * Call POST /api/chat-practice to practice audience Q&A with Google Hydrogen.
 */
export async function chatPractice({ transcript, chatHistory, userMessage }) {
  return postJsonWithTimeout(
    `${API_BASE_URL}/api/chat-practice`,
    {
      transcript: (transcript || "").slice(0, 24000),
      chat_history: (chatHistory || []).slice(-40),
      user_message: (userMessage || "").slice(0, 4000),
    },
    35000,
    "Practice chat failed"
  );
}

/**
 * Call POST /api/generate-demo to synthesize ElevenLabs (or pyttsx3 fallback)
 * Improved Demonstration audio with 1.5s pauses and timed captions.
 */
export async function generateDemo({ enhancedScript, voiceId }) {
  const payload = { enhanced_script: (enhancedScript || "").slice(0, 24000) };
  if (voiceId) {
    payload.voice_id = voiceId;
  }

  const data = await postJsonWithTimeout(
    `${API_BASE_URL}/api/generate-demo`,
    payload,
    45000,
    "Demo generation failed"
  );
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
