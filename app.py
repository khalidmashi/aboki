import os
from flask import Flask, render_template, request, jsonify
import chatbot  # Calls load_dotenv() on import
import tts

app = Flask(__name__)

ENABLE_TTS = os.environ.get("ENABLE_TTS", "true").lower() == "true"
MAX_AUDIO_UPLOAD_BYTES = 25 * 1024 * 1024


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/transcribe", methods=["POST"])
def transcribe():
    audio_file = request.files.get("audio")
    if not audio_file or not audio_file.filename:
        return jsonify({"error": "No audio file uploaded."}), 400

    audio_bytes = audio_file.read()
    if len(audio_bytes) > MAX_AUDIO_UPLOAD_BYTES:
        return jsonify({"error": "Audio file exceeds 25 MB limit."}), 413

    language = (request.form.get("language") or "ha").strip()
    result = chatbot.transcribe_audio(audio_bytes, filename=audio_file.filename, language=language)
    if "error" in result:
        return jsonify(result), 500
    return jsonify(result)


@app.route("/chat", methods=["POST"])
def chat():
    try:
        data = request.get_json(silent=True) or {}
        user_message = (data.get("message") or "").strip()
        language = "en" if data.get("language") == "en" else "ha"

        if not user_message:
            return jsonify({"error": "Empty message"}), 400

        bot_response = chatbot.get_ai_response(user_message, language=language)
        audio_url = None
        if ENABLE_TTS:
            try:
                audio_filename = tts.generate_tts(bot_response, lang=language)
                audio_url = f"/static/audio/{audio_filename}"
            except Exception as tts_err:
                print(f"TTS Error ({language}, falling back to text): {tts_err}")

        return jsonify({
            "response": bot_response,
            "language": language,
            "audio_url": audio_url,
        })
    except Exception as e:
        print(f"Error in /chat endpoint: {e}")
        return jsonify({"error": "Failed to process request"}), 500


@app.route("/tts", methods=["POST"])
def synthesize():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    language = "en" if data.get("language") == "en" else "ha"
    if not text:
        return jsonify({"error": "Empty text"}), 400

    try:
        audio_filename = tts.generate_tts(text, lang=language)
        return jsonify({"audio_url": f"/static/audio/{audio_filename}", "language": language})
    except Exception as e:
        print(f"TTS Error ({language}): {e}")
        return jsonify({"error": "Speech generation failed."}), 500
    

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=True)