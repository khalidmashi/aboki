import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # Loads variables from .env into os.environ

API_KEY = os.environ.get("GROQ_API_KEY")
if not API_KEY:
    raise RuntimeError(
        "GROQ_API_KEY environment variable is missing. "
        "Add it to your .env file or hosting environment settings."
    )

MODEL_NAME = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")
STT_MODEL = os.environ.get("GROQ_STT_MODEL", "whisper-large-v3")
MAX_HISTORY_MESSAGES = 10  # Keeps the last 5 user/assistant turns per language

client = OpenAI(
    api_key=API_KEY,
    base_url="https://api.groq.com/openai/v1",
    timeout=45.0,
)

CHAT_PROMPTS = {
    "ha": (
        "You are a Hausa conversational assistant. "
        "Respond in natural Hausa concisely (1-2 sentences). "
        "Write all numbers, years, and figures in words."
    ),
    "en": (
        "You are a helpful, friendly conversational assistant. "
        "Respond in clear, natural English concisely (1-2 sentences)."
    ),
}

TRANSLATION_PROMPTS = {
    "ha-en": (
        "You are a Hausa-to-English translator. "
        "Translate the user's Hausa text accurately into natural English. "
        "Return only the English translation with no extra explanation."
    ),
    "en-ha": (
        "You are an English-to-Hausa translator. "
        "Translate the user's English text accurately into natural Hausa (Boko orthography). "
        "Return only the Hausa translation with no extra explanation."
    ),
}

FALLBACK_MESSAGES = {
    "ha": {
        "empty": "Don Allah, rubuta sako.",
        "no_reply": "Yi hakuri, ban samu amsa ba. Ka sake gwadawa.",
        "error": "Yi hakuri, an samu matsala. Ka sake gwadawa.",
    },
    "en": {
        "empty": "Please type a message.",
        "no_reply": "Sorry, I didn't get a response. Please try again.",
        "error": "Sorry, something went wrong. Please try again.",
    },
}

# Fallback memory for single-user local testing, separated by language.
# For multi-user deployments, pass a per-session history list into get_ai_response().
_fallback_history = {"ha": [], "en": []}


def get_ai_response(user_input, language="ha", history=None):
    """Generate a concise conversational response in Hausa ('ha') or English ('en')."""
    lang = "en" if language == "en" else "ha"
    msgs = FALLBACK_MESSAGES[lang]
    text = (user_input or "").strip()
    if not text:
        return msgs["empty"]

    active_history = _fallback_history[lang] if history is None else history
    recent_history = active_history[-MAX_HISTORY_MESSAGES:]
    messages = recent_history + [{"role": "user", "content": text}]

    try:
        response = client.responses.create(
            model=MODEL_NAME,
            instructions=CHAT_PROMPTS[lang],
            input=messages,
            temperature=0.7,
        )

        bot_response = (response.output_text or "").strip()
        if not bot_response:
            return msgs["no_reply"]

        if history is None:
            _fallback_history[lang].append({"role": "user", "content": text})
            _fallback_history[lang].append({"role": "assistant", "content": bot_response})
            if len(_fallback_history[lang]) > MAX_HISTORY_MESSAGES:
                del _fallback_history[lang][:-MAX_HISTORY_MESSAGES]

        return bot_response

    except Exception as e:
        print(f"Groq API Error: {e}")
        return msgs["error"]


def translate_text(text, direction="ha-en"):
    """Translate text between Hausa and English using a dedicated prompt."""
    clean_text = (text or "").strip()
    if not clean_text:
        return {"error": "Empty text"}

    prompt = TRANSLATION_PROMPTS.get(direction)
    if not prompt:
        return {"error": f"Unsupported translation direction: {direction}"}

    try:
        response = client.responses.create(
            model=MODEL_NAME,
            instructions=prompt,
            input=clean_text,
            temperature=0.2,
        )

        translated = (response.output_text or "").strip()
        if not translated:
            return {"error": "Translation returned empty output."}

        return {"translation": translated, "direction": direction}

    except Exception as e:
        print(f"Groq Translation Error ({direction}): {e}")
        return {"error": "Translation service failed. Please try again."}


def transcribe_audio(file_bytes, filename="recording.webm", language="ha"):
    """Transcribe browser-recorded audio using Groq Whisper."""
    if not file_bytes:
        return {"error": "Empty audio recording."}

    try:
        kwargs = {
            "file": (filename, file_bytes),
            "model": STT_MODEL,
            "response_format": "json",
            "temperature": 0.0,
        }
        if language:
            kwargs["language"] = language

        transcription = client.audio.transcriptions.create(**kwargs)
        text = (getattr(transcription, "text", "") or "").strip()
        if not text:
            return {"error": "No speech detected. Please try speaking closer to the mic."}

        return {"text": text}

    except Exception as e:
        print(f"Groq STT Error: {e}")
        return {"error": "Speech transcription failed. Please try again."}