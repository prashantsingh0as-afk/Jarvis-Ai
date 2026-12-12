"""
SpeechToText.py

Speech-to-text using Groq's hosted Whisper (large-v3-turbo) — same account/keys
you already use for the LLM in RealtimeSearchEngine.py, so no new signup.

Why this instead of the free browser Web Speech API or a raw local Whisper:
- Web Speech API only works reliably in Chrome/Edge and quality varies a lot.
- Local Whisper needs real CPU/GPU power to be fast, which most phones/laptops
  won't have spare for a real-time assistant.
- Groq's Whisper endpoint is cloud-hosted (so it's the same on any device) and
  their hardware makes it noticeably faster than most other cloud STT options.

Install what this needs:
    pip install sounddevice scipy groq python-dotenv

If sounddevice fails to install/import on your device (common on some Linux
distros without PortAudio), install PortAudio first:
    sudo apt install portaudio19-dev   # Linux
    brew install portaudio             # macOS
Windows usually works out of the box.
"""

import os
import io
import wave
import tempfile

import numpy as np
import sounddevice as sd
from scipy.io.wavfile import write as wav_write
from dotenv import load_dotenv
from groq import Groq

try:
    from Backend.VoiceEmotion import analyze_and_store
except ImportError:
    try:
        from VoiceEmotion import analyze_and_store
    except ImportError:
        analyze_and_store = None  # emotion detection just becomes a no-op if module missing

load_dotenv(override=True)

GROQ_KEYS = [
    os.getenv("GROQ_API_KEY_1"),
    os.getenv("GROQ_API_KEY_2"),
    os.getenv("GROQ_API_KEY_3"),
    os.getenv("GROQ_API_KEY_4"),
]
GROQ_KEYS = [k for k in GROQ_KEYS if k]

if not GROQ_KEYS:
    raise ValueError("No GROQ_API_KEY found in .env file.")

SAMPLE_RATE = 16000  # Whisper expects 16kHz mono
_key_index = 0


def _get_client():
    return Groq(api_key=GROQ_KEYS[_key_index])


def _rotate_key():
    global _key_index
    _key_index = (_key_index + 1) % len(GROQ_KEYS)


def record_audio(duration_seconds=5, sample_rate=SAMPLE_RATE):
    """Records fixed-length audio from the default mic. Returns a numpy array."""
    print(f"[Speech] Recording for {duration_seconds}s... speak now.")
    audio = sd.rec(
        int(duration_seconds * sample_rate),
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
    )
    sd.wait()
    print("[Speech] Recording finished.")
    return audio


def record_until_silence(sample_rate=SAMPLE_RATE, silence_threshold=500,
                          silence_duration=1.2, max_duration=15, chunk_ms=100):
    """Records until the user stops talking (auto-stop), instead of a fixed
    duration. More natural for a voice assistant than record_audio()."""
    chunk_samples = int(sample_rate * chunk_ms / 1000)
    silence_chunks_needed = int(silence_duration * 1000 / chunk_ms)
    max_chunks = int(max_duration * 1000 / chunk_ms)

    frames = []
    silent_streak = 0
    started_talking = False

    print("[Speech] Listening...")
    with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16") as stream:
        for _ in range(max_chunks):
            chunk, _ = stream.read(chunk_samples)
            frames.append(chunk)

            volume = np.abs(chunk).mean()
            if volume > silence_threshold:
                started_talking = True
                silent_streak = 0
            elif started_talking:
                silent_streak += 1
                if silent_streak >= silence_chunks_needed:
                    break

    print("[Speech] Done listening.")
    return np.concatenate(frames, axis=0) if frames else np.array([], dtype="int16")


def _audio_to_wav_bytes(audio, sample_rate=SAMPLE_RATE):
    buffer = io.BytesIO()
    wav_write(buffer, sample_rate, audio)
    buffer.seek(0)
    return buffer


def transcribe(audio, sample_rate=SAMPLE_RATE, language=None):
    """Sends recorded audio to Groq's Whisper endpoint and returns the text.
    language: pass 'hi' for Hindi, 'en' for English, or leave None for
    auto-detect (Whisper is good at this)."""
    if audio is None or len(audio) == 0:
        return ""

    wav_bytes = _audio_to_wav_bytes(audio, sample_rate)

    tries = 0
    while tries < len(GROQ_KEYS):
        try:
            client = _get_client()
            kwargs = {
                "file": ("speech.wav", wav_bytes.read()),
                "model": "whisper-large-v3-turbo",
                "response_format": "text",
            }
            if language:
                kwargs["language"] = language

            transcript = client.audio.transcriptions.create(**kwargs)
            # response_format="text" returns a plain string in recent SDK versions;
            # older versions return an object with a .text attribute — handle both.
            text = transcript if isinstance(transcript, str) else getattr(transcript, "text", str(transcript))
            return text.strip()

        except Exception as e:
            error_str = str(e).lower()
            if "rate_limit" in error_str or "429" in error_str or "quota" in error_str:
                print("[Speech] Rate limit hit — rotating key...")
                _rotate_key()
                tries += 1
                wav_bytes.seek(0)
            else:
                print(f"[Speech] Transcription error: {e}")
                return ""

    return ""


def listen_and_transcribe(language=None, auto_stop=True, duration_seconds=5, detect_emotion=True):
    """One call: record mic audio once, then both transcribe it AND (by
    default) analyze it for emotion — using the SAME audio clip, so there's
    no second mic capture and no conflict with VoiceEmotion.py's detector.
    Emotion is stored via VoiceEmotion.set_current_emotion() so Chatbot.py's
    get_current_emotion() picks it up automatically.

    Returns just the transcribed text (same as before), unless you want the
    emotion back too — use listen_transcribe_and_get_emotion() for that.
    """
    audio = record_until_silence() if auto_stop else record_audio(duration_seconds)

    if detect_emotion and analyze_and_store is not None:
        analyze_and_store(audio, sample_rate=SAMPLE_RATE)

    return transcribe(audio, language=language)


def listen_transcribe_and_get_emotion(language=None, auto_stop=True, duration_seconds=5):
    """Same as listen_and_transcribe() but returns (text, emotion) if you
    want the emotion value directly instead of reading it back separately."""
    audio = record_until_silence() if auto_stop else record_audio(duration_seconds)

    emotion = "neutral"
    if analyze_and_store is not None:
        emotion = analyze_and_store(audio, sample_rate=SAMPLE_RATE)

    text = transcribe(audio, language=language)
    return text, emotion


if __name__ == "__main__":
    print("Speech recognition test. Speak after 'Recording'/'Listening' appears.")
    text, emotion = listen_transcribe_and_get_emotion()
    print(f"\nTranscribed text: {text!r}")
    print(f"Detected emotion: {emotion}")