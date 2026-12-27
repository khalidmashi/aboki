# Aboki AI Chatbot — Bilingual Hausa & English Voice Agent

A responsive web-based conversational agent supporting **Hausa (`ha`)** and **English (`en`)** text and voice interaction with a **Three.js 3D animated avatar** and real-time audio-driven mouth animation.

Developed as the prototype implementation for the MAAUN B.Sc. Computer Science undergraduate project: *Design and Implementation of an AI-Based Hausa Conversational Agent with Voice Interaction, 3D Avatar and Hausa-English Translation* (Khalid Abubakar Mashi, `MAAUN/23/CSC/0013`).

---

## Features

- **Bilingual Chat (`HA | EN` toggle):** Powered by Groq's OpenAI-compatible Responses API using `openai/gpt-oss-20b`, with separate conversation history buffers per language (last 5 turns each).
- **Speech-to-Text (Voice Input):** Browser `MediaRecorder` captures audio (`audio/webm;codecs=opus` with `audio/mp4` fallback) and sends it to `/transcribe` using Groq `whisper-large-v3`. Transcribed text populates the input box so users can review or edit Hausa characters (`ɓ`, `ɗ`, `ƙ`) before sending.
- **Text-to-Speech (Voice Output):**
  - **Hausa (`ha`):** Synthesized locally via `facebook/mms-tts-hau` (VITS checkpoint through Hugging Face Transformers + PyTorch), exported as 16-bit PCM WAV for broad browser playback.
  - **English (`en`):** Synthesized via Groq `canopylabs/orpheus-v1-english` (automatically chunked to stay under the 200-character request limit and merged into one WAV), with automatic fallback to local `facebook/mms-tts-eng`.
  - Falls back gracefully to text-only replies if audio synthesis fails.
  - Temporary `.wav` files in `static/audio/` are automatically cleaned up after 10 minutes.
- **3D Avatar & Lip-Sync:** Renders `avatar2.0.glb` with Three.js (`r128`) and `GLTFLoader`, plays idle sway when quiet, blends animation clips when speaking, and drives available mouth morph targets (`mouthOpen`, `jawOpen`, `viseme_aa`) using the Web Audio API.
- **Minimal, Mobile-Responsive UI:** Adaptive side-by-side desktop layout and stacked `100dvh` mobile layout (`<= 768px`) with safe-area padding and `16px` mobile input text to prevent iOS Safari zoom.
- **Backend Translation Helper:** `chatbot.translate_text()` supports `ha-en` and `en-ha` translation prompts (UI tabs and `/translate` route are planned next).

---

## Project Structure

```text
project/
├── app.py                  # Flask server & routes (/, /chat, /transcribe, /tts)
├── chatbot.py              # Groq LLM chat, translation helper, and Whisper STT
├── tts.py                  # Hausa (MMS) & English (Orpheus / MMS fallback) TTS
├── .env                    # API keys and runtime configuration (gitignored)
├── .gitignore              # Excludes .env, virtual env, caches, and temp audio
├── README.md
├── templates/
│   └── index.html          # Main page layout & Three.js avatar setup
└── static/
    ├── style.css           # Minimal, mobile-responsive styles
    ├── script.js           # Chat, HA|EN toggle, recording, audio & lip-sync
    ├── Aboki_logo.png  # Header logo
    ├── favicon.ico         # Browser favicon
    ├── models/
    │   └── avatar2.0.glb   # 3D avatar model
    └── audio/              # Auto-generated temporary WAV responses
```

---

## Prerequisites

- **Python 3.10+** (recommended)
- A **Groq API key** for chat (`openai/gpt-oss-20b`), STT (`whisper-large-v3`), and English TTS (`canopylabs/orpheus-v1-english`)
- Disk space and internet access on first run to download `facebook/mms-tts-hau` (and `facebook/mms-tts-eng` if using the English local fallback)
- A modern browser with WebGL and microphone support

---

## Setup & Installation

### 1. Create and activate a virtual environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Python dependencies

```bash
pip install flask openai python-dotenv
pip install torch --index-url [https://download.pytorch.org/whl/cpu](https://download.pytorch.org/whl/cpu)
pip install transformers scipy numpy
```

*(If you have an NVIDIA GPU with CUDA configured, install the matching CUDA build of PyTorch instead of the CPU wheel.)*

### 3. Configure environment variables

Create a `.env` file in the project root:

```env
GROQ_API_KEY=gsk_your_actual_key_here
GROQ_MODEL=openai/gpt-oss-20b
GROQ_STT_MODEL=whisper-large-v3
GROQ_TTS_MODEL=canopylabs/orpheus-v1-english
GROQ_TTS_VOICE=troy
ENGLISH_TTS_PROVIDER=groq
ENABLE_TTS=true
```

| Variable | Default | Description |
| :--- | :--- | :--- |
| `GROQ_API_KEY` | *(required)* | Your Groq API key (server-side only; never commit to Git). |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Conversational and translation model ID on Groq. |
| `GROQ_STT_MODEL` | `whisper-large-v3` | Speech-to-text model ID on Groq (`whisper-large-v3-turbo` is a faster option). |
| `GROQ_TTS_MODEL` | `canopylabs/orpheus-v1-english` | English TTS model ID on Groq. |
| `GROQ_TTS_VOICE` | `troy` | Orpheus English voice (`autumn`, `diana`, `hannah`, `austin`, `daniel`, `troy`). |
| `ENGLISH_TTS_PROVIDER` | `groq` | Set to `groq` (Orpheus with MMS fallback) or `mms` (local only). |
| `TTS_MODEL_ID` | `facebook/mms-tts-hau` | Local Hugging Face model ID for Hausa TTS. |
| `ENGLISH_MMS_MODEL_ID` | `facebook/mms-tts-eng` | Local Hugging Face model ID for English TTS fallback. |
| `ENABLE_TTS` | `true` | Set to `false` to run chat in text-only mode. |
| `PORT` | `8000` | Port Flask binds to. |

### 4. Add `.gitignore`

Ensure secrets and generated audio files stay out of version control:

```gitignore
.env
.venv/
__pycache__/
*.pyc
static/audio/*.wav
```

### 5. Pre-download and test TTS (recommended)

Running `tts.py` once before starting the web server caches the model weights and confirms audio output works:

```bash
python tts.py
```

### 6. Start the application

```bash
python app.py
```

Open **`http://localhost:8000`** in your browser.

---

## API Endpoints

| Method | Endpoint | Request | Response |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | — | Renders `templates/index.html`. |
| `POST` | `/chat` | JSON `{ "message": "...", "language": "ha" \| "en" }` | JSON `{ "response": "...", "language": "...", "audio_url": "/static/audio/..." \| null }` |
| `POST` | `/transcribe` | `multipart/form-data` with `audio` file (max 25 MB) and optional `language` (`"ha"` default) | JSON `{ "text": "..." }` |
| `POST` | `/tts` | JSON `{ "text": "...", "language": "ha" \| "en" }` | JSON `{ "audio_url": "/static/audio/...", "language": "..." }` |

---

## Troubleshooting

- **`RuntimeError: GROQ_API_KEY environment variable is missing`** — Verify `.env` sits in the same folder as `app.py` with no extra spaces around `=`. Test with:
  ```bash
  python -c "from dotenv import load_dotenv; import os; load_dotenv(); print(bool(os.environ.get('GROQ_API_KEY')))"
  ```
- **First Hausa reply is slow or times out** — The initial call loads `facebook/mms-tts-hau` into memory. Run `python tts.py` once beforehand so weights are cached locally.
- **Microphone button fails on phone / remote URL** — Browsers allow microphone capture on `http://localhost:8000`, but require **HTTPS** when accessed over Wi-Fi or a deployed URL.
- **3D avatar does not appear** — Confirm `static/models/avatar2.0.glb` exists and check the browser DevTools console for loading or clip warnings.
- **English audio falls back to MMS voice** — Check terminal logs for Groq Orpheus API errors or rate-limit responses; switch `ENGLISH_TTS_PROVIDER=mms` if you prefer local-only English synthesis.

---

## Limitations & Responsible Use

- **Prototype scope:** In-memory conversation history (`_fallback_history`) is shared across requests and resets when the server restarts. Replace it with per-session storage for multi-user deployments.
- **Language accuracy:** AI responses and transcriptions can contain errors, especially on idioms, mixed-language input, or regional Hausa dialects. Do not rely on this system for legal, medical, or other high-stakes translation.
- **Avatar motion:** Mouth movement is driven by Web Audio frequency amplitude rather than phoneme-level lip synchronization, and falls back to general idle/talking animation if expected morph targets are absent.
- **Deployment notes:** Set `debug=False` in `app.py` before deploying publicly, add your environment variables in the hosting dashboard (`.env` is not uploaded), and ensure your hosting tier has enough RAM for PyTorch and `facebook/mms-tts-hau`.

---

## Notes on Design Changes from Chapters 1–2 Draft

The initial proposal draft listed Google Gemini for conversation and Facebook MMS-STT as a candidate speech-to-text model. This implementation uses **Groq** (`openai/gpt-oss-20b` for chat/translation, `whisper-large-v3` for STT, and `canopylabs/orpheus-v1-english` for English TTS) alongside local **`facebook/mms-tts-hau`** for Hausa speech synthesis. Update Chapters 1–3 and References accordingly before final submission.

---

## Next Steps

- Wire up a `/translate` endpoint in `app.py` using `chatbot.translate_text()`
- Add dedicated *Chat*, *Hausa → English*, and *English → Hausa* tabs with playback buttons in the UI
- Add per-session conversation history
- Document `avatar2.0.glb` animation clip names and morph targets and run formal evaluation tests (translation accuracy/BLEU + human review, STT WER, TTS listening checks, and usability feedback)

---

## Model & Library Attribution

- `openai/gpt-oss-20b` & `whisper-large-v3` via [Groq](https://groq.com/)
- `canopylabs/orpheus-v1-english` via Groq Audio Speech API
- `facebook/mms-tts-hau` (and optional `facebook/mms-tts-eng`) via [Hugging Face Transformers](https://huggingface.co/docs/transformers/) (CC-BY-NC 4.0)
- [Three.js](https://threejs.org/) (`r128`) & `GLTFLoader`
- [Flask](https://flask.palletsprojects.com/)