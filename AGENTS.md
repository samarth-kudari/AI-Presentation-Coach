# AGENTS.md — AI Presentation Coach (VTU CSE Mini-Project)

Welcome! This file defines the strict architectural rules, approved technology stack, design tokens, and folder conventions for **AI Presentation Coach**. Every contributor and AI coding assistant must follow these rules before adding or modifying code.

---

## 1. Strict Generative AI Rule

- **Approved Model & SDK Only:** Use **only** the Google Hydrogen model (`gemini-4-hydrogen`) via the official `google-genai` Python SDK for **all** generative AI tasks inside the application (including script enhancement and the coaching chatbot).
- **Prohibited Providers:** Do **not** use Ollama, local open-weight LLM servers, OpenAI, Anthropic, or any other third-party LLM APIs anywhere in the codebase.
- **Credentials:** Store all API keys in `backend/.env` (never hardcode keys in source files; document placeholders in `backend/.env.example`). All backend modules—including Step 2.2 ML scoring (`ml_scoring.py`), Step 3.1 Google Hydrogen coach (`hydrogen_coach.py` using Google Hydrogen `model="hydrogen"` / `gemini-4-hydrogen`), and Step 3.3 Improved Demo (`demo_enhancer.py`)—**must** import `settings` from `app.utils.config` instead of calling `os.getenv()` directly.

---

## 2. Approved Technology Stack

### Backend (`backend/`)
- **Runtime & Web Framework:** Python 3.10+, FastAPI, Uvicorn
- **Machine Learning & Resampling:** Scikit-Learn, Imbalanced-Learn (`SMOTE-Tomek`), XGBoost (`xgboost`)
- **Audio & Voice Activity Processing:** `pyAudioAnalysis`, `webrtcvad`, `assemblyai`, `groq`, `SpeechRecognition`
- **NLP & Text Modeling:** Hugging Face `transformers` (`bert-base-uncased`), `fasttext`
- **Computer Vision & Pose/Facial Analysis:** `mediapipe`, `opencv-python`
- **Generative AI & Voice Synthesis:** `google-genai` (Google Hydrogen: `hydrogen` / `gemini-4-hydrogen`), `elevenlabs`, `pyttsx3` (offline fallback), `python-dotenv` (`app.utils.config`)

> Do not introduce alternative frameworks (e.g., Flask, Django, PyTorch-free replacements, or other LLM SDKs) unless explicitly approved.

### Frontend (`frontend/`)
- **Framework & Build Tool:** React.js (Vite)
- **Styling:** Tailwind CSS
- **Icons:** Lucide Icons (`lucide-react`)
- **3D Rendering:** Three.js (`three`, `@react-three/fiber`, `@react-three/drei`)

---

## 3. Design Palette & UI Tokens

All UI components, Tailwind theme extensions, and 3D scene accents must adhere strictly to this **Modern Cobalt & Coral Studio** palette:

| Role | Color Name | Hex Code |
| --- | --- | --- |
| Window Bar | Deep slate navy | `#1E293B` |
| Page Canvas | Crisp snow white | `#F8FAFC` |
| Video / Media Player | Midnight slate | `#0F172A` |
| Primary Accent / Actions | Vibrant cobalt blue | `#2563EB` |
| Alerts / Errors / Emphasis | Vibrant coral red | `#EF4444` |
| Card Surfaces | Ice blue / Pure white | `#EFF6FF` / `#FFFFFF` |

---

## 4. Repository Structure

```text
AI_PRESENTATION_COACH/
├── AGENTS.md                   # Strict project rules & architecture guide
├── data/
│   ├── raw/
│   │   ├── pusq/               # Raw PUSQ dataset files
│   │   ├── pom/                # Raw POM dataset files
│   │   ├── ravdess/            # Raw RAVDESS dataset files
│   │   ├── tedlium/            # Raw TED-LIUM dataset files
│   │   │   ├── dev/            # TED-LIUM development split
│   │   │   └── test/           # TED-LIUM test split
│   │   └── jfleg/              # Raw JFLEG dataset files
│   └── processed/              # Cleaned features, splits, and intermediate artifacts
├── backend/
│   ├── .env.example            # Environment variable template (GEMINI_API_KEY)
│   ├── requirements.txt        # Pinned/approved Python dependencies
│   ├── app/
│   │   ├── api/                # FastAPI route handlers / endpoints
│   │   ├── pipelines/          # Audio, video, and NLP feature extraction & training pipelines
│   │   ├── models/             # Trained model wrappers, schemas, and inference loaders
│   │   ├── services/           # Business logic & google-genai (`hydrogen`) integration
│   │   └── utils/              # Shared helpers, logging, and file/media utilities
│   └── tests/                  # Pytest unit & integration tests
└── frontend/
    ├── package.json            # Vite, React, Tailwind CSS, Lucide, Three.js dependencies
    └── src/
        ├── components/         # Reusable UI & R3F 3D components
        ├── pages/              # Top-level route views
        ├── services/           # Backend API client calls
        └── assets/             # Static images, fonts, and 3D assets
```

---

## 5. Engineering & Development Guidelines

1. **Environment Isolation:** Always run backend code inside a Python 3.10+ virtual environment and install dependencies from `backend/requirements.txt`.
2. **Configuration Hygiene:** Copy `backend/.env.example` to `backend/.env` locally; never commit `.env`, API keys, or large raw datasets (`data/raw/`) to version control.
3. **Separation of Concerns:** Keep FastAPI routes thin (`backend/app/api/`), place orchestration and `google-genai` calls in `backend/app/services/`, and isolate ML/CV/audio processing in `backend/app/pipelines/` and `backend/app/models/`.
4. **Testing:** Place backend tests in `backend/tests/` and verify API endpoints and pipeline utilities before merging changes.
