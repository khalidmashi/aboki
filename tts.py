import io
import os
import re
import threading
import time
import uuid
import wave
import numpy as np
import torch
from dotenv import load_dotenv
from openai import OpenAI
from scipy.io.wavfile import write
from transformers import AutoTokenizer, VitsModel

load_dotenv()

HAUSA_TTS_MODEL_ID = os.environ.get("TTS_MODEL_ID", "facebook/mms-tts-hau")
ENGLISH_MMS_MODEL_ID = os.environ.get("ENGLISH_MMS_MODEL_ID", "facebook/mms-tts-eng")
ENGLISH_TTS_PROVIDER = os.environ.get("ENGLISH_TTS_PROVIDER", "groq").strip().lower()
GROQ_TTS_MODEL = os.environ.get("GROQ_TTS_MODEL", "canopylabs/orpheus-v1-english")
GROQ_TTS_VOICE = os.environ.get("GROQ_TTS_VOICE", "troy")
ORPHEUS_MAX_CHARS = 190  # Stay safely under Groq's 200-character limit

AUDIO_DIR = os.path.join("static", "audio")
os.makedirs(AUDIO_DIR, exist_ok=True)

_mms_cache = {}
_load_lock = threading.Lock()
_groq_client = None


def _get_groq_client():
    global _groq_client
    if _groq_client is None:
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError("GROQ_API_KEY is missing in .env.")
        _groq_client = OpenAI(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
            timeout=45.0,
        )
    return _groq_client


def _load_mms_model(model_id):
    """Load and cache an MMS-TTS VITS checkpoint safely across threads."""
    with _load_lock:
        if model_id not in _mms_cache:
            device = "cuda" if torch.cuda.is_available() else "cpu"
            print(f"Loading {model_id} on {device}...")
            tokenizer = AutoTokenizer.from_pretrained(model_id)
            model = VitsModel.from_pretrained(model_id).to(device)
            model.eval()
            _mms_cache[model_id] = (model, tokenizer, device)
            print(f"{model_id} ready.")
    return _mms_cache[model_id]


def clean_text_for_tts(text, strip_brackets=False):
    text = text.replace("’", "'").replace("‘", "'")
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_`~#>]+", " ", text)
    if strip_brackets:
        # Prevent accidental Orpheus vocal direction tags like [whisper]
        text = text.replace("[", "").replace("]", "")
    return re.sub(r"\s+", " ", text).strip()


def cleanup_old_audio(max_age_seconds=600):
    now = time.time()
    for name in os.listdir(AUDIO_DIR):
        if name.endswith(".wav"):
            path = os.path.join(AUDIO_DIR, name)
            try:
                if now - os.path.getmtime(path) > max_age_seconds:
                    os.remove(path)
            except OSError:
                pass


def _new_filename(prefix="response"):
    return f"{prefix}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}.wav"


def _split_text_into_chunks(text, max_chars=ORPHEUS_MAX_CHARS):
    """Split text into <= max_chars segments on sentence or word boundaries."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) <= max_chars:
            candidate = f"{current} {sentence}".strip() if current else sentence
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = sentence
        else:
            if current:
                chunks.append(current)
                current = ""
            for word in sentence.split(" "):
                while len(word) > max_chars:
                    chunks.append(word[:max_chars])
                    word = word[max_chars:]
                candidate = f"{current} {word}".strip() if current else word
                if len(candidate) <= max_chars:
                    current = candidate
                else:
                    if current:
                        chunks.append(current)
                    current = word

    if current:
        chunks.append(current)
    return chunks


def _merge_wav_chunks(wav_chunks):
    """Concatenate multiple WAV byte payloads with identical audio parameters."""
    if len(wav_chunks) == 1:
        return wav_chunks[0]

    merged = io.BytesIO()
    params = None
    with wave.open(merged, "wb") as out_wav:
        for chunk in wav_chunks:
            with wave.open(io.BytesIO(chunk), "rb") as in_wav:
                if params is None:
                    params = in_wav.getparams()
                    out_wav.setparams(params)
                elif (
                    in_wav.getnchannels() != params.nchannels
                    or in_wav.getsampwidth() != params.sampwidth
                    or in_wav.getframerate() != params.framerate
                ):
                    raise ValueError("WAV chunk format mismatch while merging audio.")
                out_wav.writeframes(in_wav.readframes(in_wav.getnframes()))
    return merged.getvalue()


def _generate_mms_tts(text, model_id, prefix):
    cleaned = clean_text_for_tts(text)
    if not cleaned:
        raise ValueError("No speakable text left after cleaning.")

    cleanup_old_audio()
    model, tokenizer, device = _load_mms_model(model_id)
    inputs = tokenizer(cleaned, return_tensors="pt").to(device)
    if inputs["input_ids"].shape[1] == 0:
        raise ValueError("Tokenizer produced empty input for this text.")

    torch.manual_seed(42)
    with torch.no_grad():
        waveform = model(**inputs).waveform.squeeze().cpu().numpy()

    peak = float(np.max(np.abs(waveform))) if waveform.size else 0.0
    if peak > 1.0:
        waveform = waveform / peak
    pcm16 = (np.clip(waveform, -1.0, 1.0) * 32767).astype(np.int16)

    filename = _new_filename(prefix)
    write(os.path.join(AUDIO_DIR, filename), model.config.sampling_rate, pcm16)
    return filename


def _generate_orpheus_english(text):
    cleaned = clean_text_for_tts(text, strip_brackets=True)
    if not cleaned:
        raise ValueError("No speakable text left after cleaning.")

    cleanup_old_audio()
    client = _get_groq_client()
    chunks = _split_text_into_chunks(cleaned, ORPHEUS_MAX_CHARS)

    wav_chunks = []
    for chunk in chunks:
        resp = client.audio.speech.create(
            model=GROQ_TTS_MODEL,
            voice=GROQ_TTS_VOICE,
            input=chunk,
            response_format="wav",
        )
        wav_chunks.append(resp.read())

    combined_bytes = _merge_wav_chunks(wav_chunks)
    filename = _new_filename("en")
    with open(os.path.join(AUDIO_DIR, filename), "wb") as f:
        f.write(combined_bytes)
    return filename


def generate_hausa_tts(text):
    return _generate_mms_tts(text, HAUSA_TTS_MODEL_ID, prefix="ha")


def generate_english_tts(text):
    if ENGLISH_TTS_PROVIDER == "mms":
        return _generate_mms_tts(text, ENGLISH_MMS_MODEL_ID, prefix="en")

    try:
        return _generate_orpheus_english(text)
    except Exception as groq_err:
        print(f"Groq Orpheus TTS failed ({groq_err}); falling back to local MMS English.")
        return _generate_mms_tts(text, ENGLISH_MMS_MODEL_ID, prefix="en")


def generate_tts(text, lang="ha"):
    if lang == "en":
        return generate_english_tts(text)
    return generate_hausa_tts(text)


if __name__ == "__main__":
    ha_file = generate_tts("Sannu! Yaya kake? Ina fatan kana lafiya.", lang="ha")
    en_file = generate_tts("Hello! I can now speak both Hausa and English.", lang="en")
    print("Hausa WAV:", os.path.join(AUDIO_DIR, ha_file))
    print("English WAV:", os.path.join(AUDIO_DIR, en_file))