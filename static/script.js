const BACKEND_URL = ""; // Same origin as Flask (works locally and in production)
const REQUEST_TIMEOUT_MS = 60000; // Extra headroom for first-time CPU TTS load

let currentLang = "ha";

// Single shared audio engine for reliable playback & Web Audio lip-sync
let audioCtx = null;
let sharedAudio = null;
let analyser = null;
let dataArray = null;
let lipSyncRafId = null;
let secondAnimTimer = null;
let currentMouthLevel = 0;

// Voice recording state
let mediaRecorder = null;
let recordedChunks = [];
let activeStream = null;
let isRecording = false;

window.isAvatarTalking = false;

function ensureAudioEngine() {
    if (!audioCtx) {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return;

        audioCtx = new AudioCtx();
        sharedAudio = new Audio();
        sharedAudio.preload = "auto";

        const source = audioCtx.createMediaElementSource(sharedAudio);
        analyser = audioCtx.createAnalyser();
        analyser.fftSize = 256;
        analyser.smoothingTimeConstant = 0.7;

        source.connect(analyser);
        analyser.connect(audioCtx.destination);
        dataArray = new Uint8Array(analyser.frequencyBinCount);
    }

    if (audioCtx.state === "suspended") {
        audioCtx.resume().catch(() => {});
    }
}

function getMouthMorphTargets() {
    const targets = [];
    if (!window.model) return targets;

    const candidates = ["mouthOpen", "jawOpen", "viseme_aa"];
    window.model.traverse(child => {
        if (!child.isMesh || !child.morphTargetDictionary || !child.morphTargetInfluences) return;
        for (const name of candidates) {
            const idx = child.morphTargetDictionary[name];
            if (idx !== undefined) {
                targets.push({ mesh: child, index: idx });
                break;
            }
        }
    });
    return targets;
}

function stopAvatarSpeech() {
    if (lipSyncRafId) {
        cancelAnimationFrame(lipSyncRafId);
        lipSyncRafId = null;
    }
    if (secondAnimTimer) {
        clearTimeout(secondAnimTimer);
        secondAnimTimer = null;
    }
    if (sharedAudio) {
        sharedAudio.onended = null;
        sharedAudio.onerror = null;
        if (!sharedAudio.paused) {
            sharedAudio.pause();
            sharedAudio.currentTime = 0;
        }
    }

    currentMouthLevel = 0;
    for (const { mesh, index } of getMouthMorphTargets()) {
        mesh.morphTargetInfluences[index] = 0;
    }

    window.talkingAction1?.fadeOut(0.4);
    window.talkingAction2?.fadeOut(0.4);
    window.isAvatarTalking = false;
}

async function speakAvatar(audioUrl) {
    if (!audioUrl) return;
    ensureAudioEngine();
    if (!sharedAudio || !analyser || !dataArray) return;

    stopAvatarSpeech();

    const mouthTargets = getMouthMorphTargets();
    sharedAudio.src = audioUrl;

    window.isAvatarTalking = true;
    window.talkingAction1?.reset().fadeIn(0.25).play();
    secondAnimTimer = setTimeout(() => {
        if (window.isAvatarTalking) {
            window.talkingAction2?.reset().fadeIn(0.25).play();
        }
    }, 500);

    function updateLipSync() {
        if (!window.isAvatarTalking || sharedAudio.paused || sharedAudio.ended) {
            stopAvatarSpeech();
            return;
        }

        analyser.getByteFrequencyData(dataArray);
        // Focus on lower/mid bins where most speech energy sits
        const speechBins = Math.floor(dataArray.length * 0.55);
        let sum = 0;
        for (let i = 0; i < speechBins; i++) sum += dataArray[i];
        const avg = sum / speechBins;

        const targetLevel = Math.min(1, Math.max(0, (avg - 8) / 85));
        currentMouthLevel = currentMouthLevel * 0.55 + targetLevel * 0.45;

        for (const { mesh, index } of mouthTargets) {
            mesh.morphTargetInfluences[index] = currentMouthLevel;
        }

        lipSyncRafId = requestAnimationFrame(updateLipSync);
    }

    sharedAudio.onended = stopAvatarSpeech;
    sharedAudio.onerror = stopAvatarSpeech;

    try {
        if (audioCtx.state === "suspended") {
            await audioCtx.resume();
        }
        await sharedAudio.play();
        lipSyncRafId = requestAnimationFrame(updateLipSync);
    } catch (err) {
        console.warn("Audio playback blocked or failed:", err);
        stopAvatarSpeech();
    }
}

function createMessageElement({ role = "bot", text = "", extraClass = "" }) {
    const div = document.createElement("div");
    div.classList.add("message", role === "user" ? "user-message" : "bot-message");
    if (extraClass) div.classList.add(extraClass);

    const content = document.createElement("div");
    content.classList.add("message-content");
    content.textContent = text;
    div.appendChild(content);
    return div;
}

function appendMessage(chatBox, options) {
    if (!chatBox) return;
    chatBox.appendChild(createMessageElement(options));
    chatBox.scrollTop = chatBox.scrollHeight;
}

function showTypingIndicator(chatBox) {
    const typing = document.createElement("div");
    typing.classList.add("message", "bot-message", "typing-indicator");

    const content = document.createElement("div");
    content.classList.add("message-content");
    content.textContent = "...";
    typing.appendChild(content);
    chatBox.appendChild(typing);
    chatBox.scrollTop = chatBox.scrollHeight;
    return typing;
}

function updateLanguageUI(lang) {
    currentLang = lang === "en" ? "en" : "ha";
    document.querySelectorAll(".lang-btn").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.lang === currentLang);
    });

    const userInput = document.getElementById("user-input");
    if (userInput) {
        userInput.placeholder = currentLang === "en"
            ? "Type or speak English..."
            : "Type or speak Hausa...";
    }

    const micBtn = document.getElementById("mic-btn");
    if (micBtn && !isRecording) {
        micBtn.setAttribute(
            "aria-label",
            currentLang === "en" ? "Record English voice message" : "Record Hausa voice message"
        );
    }
}

async function sendMessage() {
    ensureAudioEngine(); // Unlock audio synchronously on user gesture

    const inputField = document.getElementById("user-input");
    const sendButton = document.getElementById("send-btn");
    const chatBox = document.getElementById("chat-box");
    if (!inputField || !chatBox) return;

    const userMessage = inputField.value.trim();
    if (!userMessage) return;

    appendMessage(chatBox, { role: "user", text: userMessage });
    inputField.value = "";
    inputField.focus();

    const typingNode = showTypingIndicator(chatBox);
    if (sendButton) {
        sendButton.disabled = true;
        sendButton.setAttribute("aria-busy", "true");
    }

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

    try {
        const resp = await fetch(`${BACKEND_URL}/chat`, {
            method: "POST",
            signal: controller.signal,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ message: userMessage, language: currentLang })
        });

        clearTimeout(timeout);
        typingNode?.remove();

        if (!resp.ok) {
            let errText = `Server responded with status ${resp.status}`;
            try {
                const errJson = await resp.json();
                if (errJson?.error) errText += `: ${errJson.error}`;
            } catch (_) {}
            throw new Error(errText);
        }

        const data = await resp.json();
        const botText = data?.response || data?.text || "No response from server.";
        appendMessage(chatBox, { role: "bot", text: botText });

        const audioUrl = data?.audio_url || data?.audioUrl;
        if (audioUrl) {
            speakAvatar(audioUrl);
        }
    } catch (err) {
        typingNode?.remove();
        console.error("Chat error:", err);

        const friendlyMsg = err.name === "AbortError"
            ? "The request timed out. If this is the first Hausa audio reply, wait a moment while the model finishes loading and try again."
            : `Sorry, I'm having trouble connecting to the server. ${err.message || ""}`;

        appendMessage(chatBox, {
            role: "bot",
            text: friendlyMsg,
            extraClass: "error"
        });
    } finally {
        clearTimeout(timeout);
        if (sendButton) {
            sendButton.disabled = false;
            sendButton.removeAttribute("aria-busy");
        }
    }
}

function stopActiveStream() {
    if (activeStream) {
        activeStream.getTracks().forEach(track => track.stop());
        activeStream = null;
    }
}

async function toggleRecording() {
    ensureAudioEngine();

    const micBtn = document.getElementById("mic-btn");
    const inputField = document.getElementById("user-input");
    const chatBox = document.getElementById("chat-box");
    if (!micBtn || !inputField) return;

    if (isRecording && mediaRecorder) {
        mediaRecorder.stop();
        return;
    }

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
        appendMessage(chatBox, {
            role: "bot",
            text: "Voice recording is not supported in this browser.",
            extraClass: "error"
        });
        return;
    }

    try {
        activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
            ? "audio/webm;codecs=opus"
            : MediaRecorder.isTypeSupported("audio/mp4")
                ? "audio/mp4"
                : "";

        const recorder = mimeType
            ? new MediaRecorder(activeStream, { mimeType })
            : new MediaRecorder(activeStream);
        mediaRecorder = recorder;
        recordedChunks = [];

        recorder.ondataavailable = (ev) => {
            if (ev.data && ev.data.size > 0) recordedChunks.push(ev.data);
        };

        recorder.onstop = async () => {
            isRecording = false;
            micBtn.classList.remove("recording");
            stopActiveStream();
            updateLanguageUI(currentLang);

            const actualType = recorder.mimeType || "audio/webm";
            const ext = actualType.includes("mp4") ? "m4a" : "webm";
            const blob = new Blob(recordedChunks, { type: actualType });
            if (blob.size === 0) return;

            const prevPlaceholder = inputField.placeholder;
            inputField.placeholder = currentLang === "en"
                ? "Transcribing English..."
                : "Transcribing Hausa...";
            micBtn.disabled = true;

            try {
                const formData = new FormData();
                formData.append("audio", blob, `recording.${ext}`);
                formData.append("language", currentLang);

                const resp = await fetch(`${BACKEND_URL}/transcribe`, {
                    method: "POST",
                    body: formData
                });

                let data = {};
                try {
                    data = await resp.json();
                } catch (_) {
                    throw new Error(`Server responded with status ${resp.status}`);
                }

                if (!resp.ok || data.error) {
                    throw new Error(data.error || "Transcription failed.");
                }

                // Populate input so the user can review/edit before sending
                inputField.value = data.text || "";
                inputField.focus();
            } catch (err) {
                console.error("STT error:", err);
                appendMessage(chatBox, {
                    role: "bot",
                    text: `Voice input error: ${err.message}`,
                    extraClass: "error"
                });
            } finally {
                inputField.placeholder = prevPlaceholder;
                micBtn.disabled = false;
            }
        };

        recorder.start();
        isRecording = true;
        micBtn.classList.add("recording");
        micBtn.setAttribute("aria-label", "Stop recording");
    } catch (err) {
        stopActiveStream();
        isRecording = false;
        micBtn.classList.remove("recording");
        console.error("Mic permission error:", err);
        appendMessage(chatBox, {
            role: "bot",
            text: "Microphone permission was denied or unavailable. Check your browser settings.",
            extraClass: "error"
        });
    }
}

function getCanvasSize() {
    const container = document.getElementById("canvas-container");
    return {
        width: container?.clientWidth || 350,
        height: container?.clientHeight || 420
    };
}

document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("send-btn")?.addEventListener("click", sendMessage);
    document.getElementById("mic-btn")?.addEventListener("click", toggleRecording);

    document.querySelectorAll(".lang-btn").forEach(btn => {
        btn.addEventListener("click", () => updateLanguageUI(btn.dataset.lang));
    });

    const userInput = document.getElementById("user-input");
    if (userInput) {
        userInput.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter" && !ev.isComposing) {
                ev.preventDefault();
                sendMessage();
            }
        });
        userInput.focus();
    }

    updateLanguageUI(currentLang);
});