# AI Presentation Coach (VTU CSE Mini-Project)

An end-to-end multimodal AI coaching studio that analyzes presentation recordings across **voice**, **language**, and **body language**, scores delivery on a calibrated `0–100` scale, visualizes live **3D virtual audience reactions**, rewrites scripts with **Google Hydrogen**, and synthesizes an **Improved Demonstration** voiceover with real `1.5s` pauses.

---

## System Architecture

```text
┌─────────────────────────── React + Vite Frontend (Port 5173) ───────────────────────────┐
│  LoginPage (SQLite/JWT or Demo Guest) ──► 0/100 Fresh Dashboard                         │
│   ├── Charcoal Media Player (.mp4/.webm/.wav upload + MediaRecorder live mic)           │
│   ├── 60-Bar Click-to-Seek Waveform (#6F7D50 speech, #A8381B pauses >1.2s)              │
│   ├── Expressiveness / Audience Enjoyment / Clarity & Pace Progress Bars                │
│   ├── Virtual Audience Card: 2D Silhouettes ↔ Interactive Three.js 3D Auditorium        │
│   └── Coaching Tabs: Script Enhancement │ AI Practice Coach │ Before & After Report PDF │
└─────────────────────────────────────────┬───────────────────────────────────────────────┘
                                          │ HTTP / JSON / Multipart (CORS localhost:5173)
┌─────────────────────────────────────────▼───────────────────────────────────────────────┐
│                            FastAPI Backend (Port 8000)                                  │
│  • Local Auth (/api/auth/*)  : SQLite (backend/app_users.db) + PBKDF2 + HS256 JWT       │
│  • Audio Pipeline            : pyAudioAnalysis (54 features) + webrtcvad (>1.2s pauses) │
│  • 3-Tier ASR & NLP Pipeline : AssemblyAI → Groq Whisper → Offline + BERT + FastText    │
│  • Video Pipeline (3 fps)    : MediaPipe / OpenCV (eye contact, posture, gestures)      │
│  • ML Scoring Engine         : StandardScaler + PCA(0.95) + SMOTETomek                  │
│                                SVC (Expressiveness), XGBoost (Enjoyment), LR/GNB Meta   │
│                                + TED-LIUM WPM/Pause Calibration                         │
│  • GenAI Coach (/api/enhance-script, /api/chat-practice): Google Hydrogen (google-genai)│
│  • Improved Demo (/api/generate-demo, /static/demos/): ElevenLabs TTS + pyttsx3 fallback│
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## Quick Setup Guide (Windows 11)

### 1. Backend Virtual Environment & Dependencies
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure API Keys (`backend/.env`)
Copy the template and fill in your free/developer keys:
```powershell
copy .env.example .env
```
Inside `backend/.env`:
```env
GEMINI_API_KEY=your_google_ai_studio_key
ASSEMBLYAI_API_KEY=your_assemblyai_key
GROQ_API_KEY=your_groq_key
ELEVENLABS_API_KEY=your_elevenlabs_key
```
Verify key loading safely (keys are masked automatically):
```powershell
python -m app.utils.config
```
> **Local Authentication Database:** User accounts created on the Login/Register screen are stored locally in `backend/app_users.db` (SQLite with salted PBKDF2-SHA256 hashes—no external auth service or billing required). Both `backend/.env` and `backend/app_users.db` are blocked from Git via `.gitignore`.

### 3. Prepare Datasets & Train Models
```powershell
# 1. Ingest datasets (or generate 12 synthetic verification clips when data/raw/ is empty)
python -m app.pipelines.dataset_loader --verify

# 2. Extract multimodal audio + BERT + FastText features into data/processed/features.parquet
python -m app.pipelines.feature_fusion

# 3. Calibrate on TED-LIUM and train SVC, XGBoost, LogisticRegression & GaussianNB
python -m app.models.ml_scoring
```

### 4. Frontend Dependencies
```powershell
cd ..\frontend
npm install
```

### 5. One-Click Startup (Windows 11)
Double-click both batch launchers in the project root folder:
1. `start_backend.bat` — starts FastAPI on **http://127.0.0.1:8000** (`/docs` for Swagger UI)
2. `start_frontend.bat` — starts Vite React UI on **http://localhost:5173**

Run automated tests anytime from `backend/`:
```powershell
pytest -v
```

---

## Dataset Attribution

- **PuSQ (Public Speaking Quality):** Annotated public speaking recordings with transcripts, vocal expressiveness, audience enjoyment, and overall quality ratings (`data/raw/pusq/`).
- **POM (Persuasive Opinion Multimedia):** Multimodal opinion videos annotated for persuasiveness, confidence, and expressiveness (`data/raw/pom/`).
- **TED-LIUM Release 3 (`dev/` & `test/`):** Real TED talks with NIST `.stm` transcripts and `.sph` audio used to calibrate natural speaking rate (WPM) and pause-ratio bounds (`data/raw/tedlium/`).
- **RAVDESS (Optional):** Emotional speech recordings (`Actor_*`) used to supplement vocal expressiveness classification (`data/raw/ravdess/`).

---

## 3-Minute Live Viva Demo Script

1. **Authentication (`0:00 – 0:25`):**
   - Open **http://localhost:5173/** to show `LoginPage.jsx`.
   - Click **"Create Account"** (or **"Continue as Demo Guest"** for instant evaluation) to enter the app. Point out the user badge and **"Log Out"** button in the olive-taupe window bar.
2. **Fresh `0/100` Dashboard & Recording Upload (`0:25 – 1:10`):**
   - Show that all scores start cleanly at `0/100` with a resting 60-bar waveform.
   - Click **"Upload Recording"** (select a sample `.mp4`/`.wav` clip) or **"Record Live"** to speak for 10 seconds.
   - Explain the backend pipeline: AssemblyAI/Groq word-level timestamps, `pyAudioAnalysis` + `webrtcvad`, `MediaPipe`/`OpenCV` (for video), and `SVC`/`XGBoost` scoring.
3. **Interactive Waveform & 3D Virtual Audience (`1:10 – 1:50`):**
   - Click Play, then click directly on a **terracotta-red long-pause bar (`>1.2s`)** to demonstrate instant audio seeking.
   - Toggle **"Virtual audience reaction"** from **2D View** to **3D Room**—show attentive olive avatars nodding during speech and restless avatars looking down/fidgeting when the playhead crosses a terracotta pause bar.
4. **Google Hydrogen Coach & AI Q&A (`1:50 – 2:30`):**
   - Open the **Script Enhancement** tab and click **"Enhance My Script"**. Highlight the side-by-side comparison, filler-word cleanup, and `[PAUSE 1.5s]` / `[EMPHASIS]` badges.
   - Switch to **AI Practice Coach** and click **"Start Audience Q&A"** to answer one question generated from your talk.
5. **ElevenLabs Improved Demo & PDF Report (`2:30 – 3:00`):**
   - Click **"Generate Improved Demo"** to play the ElevenLabs (or `pyttsx3` fallback) voiceover with real `1.5s` pauses.
   - Open **Before & After Report**, compare Attempt 1 vs Improved Demo / Attempt 2, and click **"Print / Save PDF Report"** to show the clean A4 project report layout.
