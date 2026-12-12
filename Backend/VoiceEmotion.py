"""
VoiceEmotion.py

WHAT WAS BROKEN:
1. get_current_emotion() always returned "neutral" because nothing in the app
   ever called get_detector() to start the background thread. The detector
   existed but was never switched on.
2. The old VoiceEmotionDetector opened the mic continuously via PyAudio, on
   its own thread, completely separate from SpeechToText.py (which opens the
   mic via sounddevice whenever it listens). Two libraries fighting over the
   same mic device at once causes silent failures / "device busy" errors on
   many systems, especially Windows.

THE FIX:
Emotion is now detected from the SAME audio clip SpeechToText already
records for transcription — one mic capture feeds both. This means:
  - No mic contention (only one thing ever opens the microphone at a time).
  - Emotion reflects the sentence actually being spoken, not a stale
    background sample.
  - PyAudio is no longer required for normal operation — it's only needed if
    you deliberately use the legacy always-listening VoiceEmotionDetector
    class below, which is now optional and imports pyaudio lazily so a
    missing/broken pyaudio install can't crash the rest of the assistant.

Chatbot.py needs ZERO changes — get_current_emotion() and EMOTION_TONE keep
the exact same names/signatures it already imports.
"""

import threading
import time
import numpy as np

RATE = 16000  # matches SpeechToText.SAMPLE_RATE (Whisper's expected rate)

# Emotion thresholds (tuned for accuracy + speed)
ENERGY_HIGH = 0.08
ENERGY_LOW = 0.01
PITCH_HIGH = 220.0  # Hz — excited/angry
PITCH_LOW = 130.0   # Hz — sad/calm
ZCR_HIGH = 0.15      # zero crossing rate — nervousness/stress

# Minimum clip length to trust an analysis. Lower than before (was 1 full
# second) since a real utterance from SpeechToText can be shorter than that.
MIN_SECONDS_FOR_ANALYSIS = 0.5


# ----------------------------
# Shared emotion state (simple, no detector thread required)
# ----------------------------
_lock = threading.Lock()
_last_emotion = "neutral"
_last_emotion_at = 0.0


def set_current_emotion(emotion: str):
    """Called by SpeechToText.py after each utterance is analyzed."""
    global _last_emotion, _last_emotion_at
    with _lock:
        _last_emotion = emotion
        _last_emotion_at = time.monotonic()


def get_current_emotion() -> str:
    with _lock:
        if time.monotonic() - _last_emotion_at > 60:
            return "neutral"
        return _last_emotion


# ----------------------------
# Core Analysis
# ----------------------------
def analyze_emotion(audio_bytes: bytes, sample_rate: int = RATE) -> str:
    """
    Analyzes raw 16-bit PCM audio bytes and returns detected emotion.
    Returns: 'angry' | 'excited' | 'sad' | 'stressed' | 'calm' | 'neutral'
    """
    try:
        audio_np = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32)
        audio_np /= 32768.0  # normalize to [-1, 1]

        if len(audio_np) < sample_rate * MIN_SECONDS_FOR_ANALYSIS:
            return "neutral"

        # Lightweight NumPy features keep emotion analysis out of the response
        # latency budget; importing/running librosa added a large first-use pause.
        rms = float(np.sqrt(np.mean(audio_np ** 2)))
        zcr = float(np.mean(np.signbit(audio_np[1:]) != np.signbit(audio_np[:-1])))

        # Estimate pitch from a short downsampled autocorrelation window.
        pitch_window = audio_np[::4][: max(256, int(sample_rate * 0.4 / 4))]
        pitch_window = pitch_window - np.mean(pitch_window)
        downsampled_rate = sample_rate / 4
        avg_pitch = 0.0
        if np.sqrt(np.mean(pitch_window ** 2)) > 0.005:
            fft_size = 1 << (2 * len(pitch_window) - 1).bit_length()
            spectrum = np.fft.rfft(pitch_window, n=fft_size)
            autocorrelation = np.fft.irfft(spectrum * np.conjugate(spectrum))[:len(pitch_window)]
            low_lag = max(1, int(downsampled_rate / 400))
            high_lag = min(len(autocorrelation) - 1, int(downsampled_rate / 80))
            if high_lag > low_lag:
                lag = low_lag + int(np.argmax(autocorrelation[low_lag:high_lag + 1]))
                if autocorrelation[lag] > 0:
                    avg_pitch = downsampled_rate / lag

        print(f"[VoiceEmotion] RMS={rms:.4f} | Pitch={avg_pitch:.1f}Hz | ZCR={zcr:.4f}")

        if rms > ENERGY_HIGH and avg_pitch > PITCH_HIGH:
            emotion = "angry"
        elif rms > ENERGY_HIGH and avg_pitch >= PITCH_LOW:
            emotion = "excited"
        elif rms < ENERGY_LOW and avg_pitch < PITCH_LOW:
            emotion = "sad"
        elif zcr > ZCR_HIGH and rms > ENERGY_LOW:
            emotion = "stressed"
        elif rms < ENERGY_LOW:
            emotion = "calm"
        else:
            emotion = "neutral"

        return emotion

    except Exception as e:
        print(f"[VoiceEmotion] Analysis error: {e}")
        return "neutral"


def analyze_emotion_from_array(audio_int16: np.ndarray, sample_rate: int = RATE) -> str:
    """Convenience wrapper — takes the numpy int16 array SpeechToText already
    has in memory (no need to round-trip through a WAV file)."""
    if audio_int16 is None or len(audio_int16) == 0:
        return "neutral"
    return analyze_emotion(audio_int16.astype(np.int16).tobytes(), sample_rate=sample_rate)


def analyze_and_store(audio_int16: np.ndarray, sample_rate: int = RATE) -> str:
    """Analyzes the given audio AND updates the shared emotion state that
    get_current_emotion() reads. This is what SpeechToText.py calls."""
    emotion = analyze_emotion_from_array(audio_int16, sample_rate=sample_rate)
    set_current_emotion(emotion)
    return emotion


# ----------------------------
# Emotion → Response Modifier
# ----------------------------
EMOTION_TONE = {
    "angry": "The user sounds angry or frustrated. Respond calmly, be empathetic, keep it short and helpful. Don't argue.",
    "excited": "The user sounds excited or energetic. Match their enthusiasm, be upbeat and engaging.",
    "sad": "The user sounds sad or low. Be gentle, warm, and supportive. Offer encouragement.",
    "stressed": "The user sounds stressed or anxious. Be reassuring, clear, and calming. Simplify your response.",
    "calm": "The user is calm. Respond normally and clearly.",
    "neutral": ""
}


def get_emotion_instruction(emotion: str) -> str:
    """Returns a system instruction string based on detected emotion."""
    return EMOTION_TONE.get(emotion, "")


# ==========================================================
# LEGACY: always-listening detector (OPTIONAL, not used by
# default — only for standalone continuous monitoring, e.g. a
# desk-mounted assistant that's never using SpeechToText's mic
# at the same time). Do NOT run this alongside SpeechToText's
# listen_and_transcribe() calls — both will try to open the mic
# and conflict.
# ==========================================================
class VoiceEmotionDetector:
    """Records mic in background on a fixed timer, detects emotion every
    RECORD_SECS seconds. Thread-safe. Requires pyaudio (imported lazily so a
    broken/missing pyaudio install doesn't crash anything that merely imports
    this module)."""

    RECORD_SECS = 3

    def __init__(self, callback=None, device_index=None):
        self._callback = callback
        self._device_index = device_index
        self._running = False
        self._thread = None

    def start(self):
        if self._running:
            return
        try:
            import pyaudio  # noqa: F401  (import check only)
        except ImportError:
            print("[VoiceEmotion] pyaudio not installed — legacy continuous "
                  "detector unavailable. Install with: pip install pyaudio")
            return
        self._running = True
        self._thread = threading.Thread(target=self._record_loop, daemon=True)
        self._thread.start()
        print("[VoiceEmotion] Legacy continuous detector started.")

    def stop(self):
        self._running = False
        print("[VoiceEmotion] Legacy continuous detector stopped.")

    def _record_loop(self):
        import pyaudio

        pa = pyaudio.PyAudio()
        chunk = 1024
        try:
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=RATE,
                input=True,
                input_device_index=self._device_index,
                frames_per_buffer=chunk,
            )
            frames_needed = int(RATE / chunk * self.RECORD_SECS)

            while self._running:
                frames = []
                for _ in range(frames_needed):
                    if not self._running:
                        break
                    try:
                        data = stream.read(chunk, exception_on_overflow=False)
                        frames.append(data)
                    except Exception:
                        pass

                if frames:
                    raw = b"".join(frames)
                    emotion = analyze_emotion(raw, sample_rate=RATE)
                    set_current_emotion(emotion)
                    if self._callback:
                        self._callback(emotion)

            stream.stop_stream()
            stream.close()

        except Exception as e:
            print(f"[VoiceEmotion] Stream error: {e}")
        finally:
            pa.terminate()


_legacy_detector: "VoiceEmotionDetector | None" = None


def get_detector(callback=None, device_index=None) -> VoiceEmotionDetector:
    """Only use this if you explicitly want the legacy always-on mode
    (and are NOT using SpeechToText's mic capture at the same time)."""
    global _legacy_detector
    if _legacy_detector is None:
        _legacy_detector = VoiceEmotionDetector(callback=callback, device_index=device_index)
        _legacy_detector.start()
    return _legacy_detector


# ----------------------------
# Test
# ----------------------------
if __name__ == "__main__":
    print("Testing per-utterance emotion analysis via SpeechToText's recorder...")
    try:
        from Backend.SpeechToText import record_until_silence
    except ImportError:
        from SpeechToText import record_until_silence

    audio = record_until_silence()
    result = analyze_and_store(audio)
    print(f"\nDetected emotion: {result.upper()}")
    print(f"get_current_emotion() now returns: {get_current_emotion()}")
