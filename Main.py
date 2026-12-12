import os
import sys
import threading
import time
import traceback
import re
from contextlib import contextmanager


def _restart_with_project_venv():
    """Use the bundled virtual environment when Main.py is run with system Python."""
    project_dir = os.path.dirname(os.path.abspath(__file__))
    venv_python = os.path.join(project_dir, ".venv", "Scripts", "python.exe")

    if not os.path.exists(venv_python):
        return

    if not sys.argv or sys.argv[0] in ("", "-c"):
        return

    main_script = os.path.normcase(os.path.abspath(__file__))
    launched_script = os.path.normcase(os.path.abspath(sys.argv[0]))
    if launched_script != main_script:
        return

    current_python = os.path.normcase(os.path.abspath(sys.executable))
    expected_python = os.path.normcase(os.path.abspath(venv_python))

    if current_python != expected_python:
        os.environ.setdefault("PYTHONUTF8", "1")
        os.execv(venv_python, [venv_python] + sys.argv)


def _configure_console_encoding():
    """Prevent Windows cp1252 consoles/log redirection from crashing on emoji text."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_restart_with_project_venv()
_configure_console_encoding()

from dotenv import load_dotenv

load_dotenv(override=True)

Username = os.getenv("Username", "User")
PreferredAddress = os.getenv("PreferredAddress", "Sir")
Assistantname = os.getenv("Assistantname", "Max")

# ==========================================
# IMPORTS
# ==========================================
from Backend.FaceAuth import authenticate_owner
from Backend.TextToSpeech import TextToSpeech
from Backend.Personality import HandlePersonality, GetTimeBasedGreeting
from Backend.ScreenReader import HandleScreenReader
from Backend.CodeEngine import HandleCodeEngine
from Backend.ReminderSystem import HandleReminder, start_reminder_checker
from Backend.VoiceEmotion import analyze_and_store
from Backend.FaceEmotion import start_face_emotion_detector, get_current_face_emotion, get_emotion_string
from Backend.OfflineMode import handle_offline
from Backend.MathEngine import solve_math
from Backend.RealtimeSearchEngine import RealtimeSearchEngine, ShouldUseRealtimeSearch
from Backend.QueryRouter import (
    ClassifyQuery,
    INTENT_CODE,
    INTENT_IMAGE,
    INTENT_MATH,
    INTENT_REALTIME,
    INTENT_REMINDER,
    INTENT_SCREEN,
)
from Backend.Chatbot import ChatBot
from Backend.LongTermMemory import extract_and_save_facts, get_memory_context
from Backend.Automation import Automation
from Backend.AppControl import plan_app_task
from Backend.VoiceRuntime import (
    PrefixedAudioStream as _PrefixedAudioStream,
    race_transcripts,
    short_voice_response as _short_voice_response,
    should_speak,
)
from Backend.WomenSafety import HandleWomenSafety, IsWomenSafetyQuery
from Backend.Greeting import HandleTargetedGreeting, IsTargetedGreetingQuery
from Backend.SpeechToText import transcribe as GroqWhisperTranscribe

from Frontend.GUI import (
    SetAssistantStatus, ShowTextToScreen, SetMode, GetMode,
    GetChatInput, SetChatInput, GraphicalUserInterface,
    SetMiniAssistantCallback
)

import speech_recognition as sr
from vosk import Model, KaldiRecognizer
import pyaudio
import audioop
import json
import numpy as np
from concurrent.futures import ThreadPoolExecutor

# ==========================================
# GLOBAL VARIABLES
# ==========================================
recognizer = sr.Recognizer()
recognizer.operation_timeout = 4.0
_stt_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="jarvis-stt")
VOSK_MODEL_PATH = r"vosk-model-small-en-us-0.15"


def _parse_optional_int(value, default=None):
    try:
        if value in (None, ""):
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_optional_float(value, default):
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


_MIC_DEVICE_INDEX_ENV = os.getenv("MIC_DEVICE_INDEX")
_MIC_CHANNELS_ENV = os.getenv("MIC_CHANNELS")
_MIC_RATE_ENV = os.getenv("MIC_RATE")
_MIC_DEVICE_NAME_ENV = os.getenv("MIC_DEVICE_NAME", "jack mic,realtek hd audio mic input")
MIC_DEVICE_INDEX = _parse_optional_int(_MIC_DEVICE_INDEX_ENV)
MIC_CHANNELS = _parse_optional_int(_MIC_CHANNELS_ENV)
MIC_RATE = _parse_optional_int(_MIC_RATE_ENV)
MIC_DEVICE_NAME_HINTS = [
    hint.strip().lower()
    for hint in _MIC_DEVICE_NAME_ENV.split(",")
    if hint.strip() and hint.strip().lower() != "auto"
]
INPUT_LANGUAGE = os.getenv("InputLanguage", "en-IN")
STT_ENGINE = os.getenv("STT_ENGINE", "google").strip().lower()
LISTEN_TIMEOUT = _parse_optional_float(os.getenv("LISTEN_TIMEOUT"), 6.0)
PHRASE_TIME_LIMIT = _parse_optional_float(os.getenv("PHRASE_TIME_LIMIT"), 12.0)
AMBIENT_NOISE_DURATION = _parse_optional_float(os.getenv("MIC_AMBIENT_DURATION"), 0.25)
MIC_PAUSE_THRESHOLD = _parse_optional_float(os.getenv("MIC_PAUSE_THRESHOLD"), 1.0)
MIC_PHRASE_THRESHOLD = _parse_optional_float(os.getenv("MIC_PHRASE_THRESHOLD"), 0.2)
MIC_NON_SPEAKING_DURATION = _parse_optional_float(os.getenv("MIC_NON_SPEAKING_DURATION"), 0.55)
MIC_MIN_ENERGY = _parse_optional_int(os.getenv("MIC_MIN_ENERGY"), 120)
MIC_MAX_ENERGY = _parse_optional_int(os.getenv("MIC_MAX_ENERGY"), 900)
VOSK_MIN_CONFIDENCE = _parse_optional_float(os.getenv("VOSK_MIN_CONFIDENCE"), 0.62)
VOSK_MIN_SINGLE_WORD_CONFIDENCE = _parse_optional_float(os.getenv("VOSK_MIN_SINGLE_WORD_CONFIDENCE"), 0.65)
AVOID_HEADSET_MIC = os.getenv("AVOID_HEADSET_MIC", "true").strip().lower() not in ("0", "false", "no")
WAKE_ON_VOICE_FALLBACK = os.getenv("WAKE_ON_VOICE_FALLBACK", "true").strip().lower() not in ("0", "false", "no")
WAKE_RMS_TRIGGER = _parse_optional_int(os.getenv("WAKE_RMS_TRIGGER"), 450)
WAKE_RMS_FRAMES = _parse_optional_int(os.getenv("WAKE_RMS_FRAMES"), 2)
WAKE_WORD_ALIASES = [
    alias.strip().lower()
    for alias in os.getenv(
        "WAKE_WORD_ALIASES",
        f"{Assistantname},hey {Assistantname},hi {Assistantname},hello {Assistantname},mac,mack,marks"
    ).split(",")
    if alias.strip()
]
vosk_model = None
wake_word_detected = False
vosk_state = None
_is_processing = False
_command_capture_active = False
_mic_configured = False
_mic_calibrated = False
_mic_energy_threshold = None
_last_document_search_query = ""
_wake_preroll_audio = b""
_wake_preroll_lock = threading.Lock()

reminder_keywords = ["remind", "reminder", "alert", "याद दिलाओ"]
math_keywords = ["differentiate", "integrate", "derivative", "integral", "simplify",
                 "expand", "factor", "factorize", "factorise", "equation",
                 "roots", "zeroes", "zeros", "matrix", "determinant",
                 "standard deviation", "variance", "probability", "sqrt", "square root", "cube root"]
screen_keywords = ["screen", "look at", "what's on", "what is on", "what do you see"]
code_keywords = ["write code", "create code", "code likho", "run code", "execute", "explain code"]
realtime_keywords = [
    "weather", "temperature", "mausam", "rain", "humidity",
    "stock", "share price", "shares", "nse", "bse", "market price",
    "news", "latest", "current price", "net worth", "networth",
    "today's", "today news", "live", "price", "rate", "gold", "silver",
    "petrol", "diesel", "currency", "exchange rate", "compare", "comparison",
    "versus", " vs ", "processor", "cpu", "snapdragon", "mediatek", "dimensity", "soc",
    "near me", "nearby", "nearest", "closest", "around me",
    "address", "phone number", "timing", "rating", "reviews", "open now"
]
image_keywords = ["generate image", "create image", "make image", "draw image"]


def _probe_input_device(pa, index, default_rate, max_channels):
    channels_to_try = []
    if max_channels >= 1:
        channels_to_try.append(1)
    if max_channels >= 2:
        channels_to_try.append(2)

    rates_to_try = []
    if MIC_RATE:
        rates_to_try.append(MIC_RATE)
    for rate in (default_rate, 16000, 48000, 44100):
        if rate and rate not in rates_to_try:
            rates_to_try.append(rate)

    best_probe = None
    best_score = None
    for rate in rates_to_try:
        for channels in channels_to_try:
            stream = None
            try:
                stream = pa.open(
                    format=pyaudio.paInt16,
                    channels=channels,
                    rate=rate,
                    input=True,
                    input_device_index=index,
                    frames_per_buffer=4096
                )
                raw = stream.read(4096, exception_on_overflow=False)
                probe = {
                    "channels": channels,
                    "rate": rate,
                    "rms": audioop.rms(raw, 2),
                }
                score = (
                    1 if probe["rms"] > 0 else 0,
                    1 if probe["rate"] == default_rate else 0,
                    1 if probe["channels"] == 1 else 0,
                    min(probe["rms"], 5000),
                )
                if best_probe is None or score > best_score:
                    best_probe = probe
                    best_score = score
            except Exception:
                pass
            finally:
                try:
                    if stream is not None:
                        stream.stop_stream()
                        stream.close()
                except Exception:
                    pass

    return best_probe


def _is_offline_mode_enabled() -> bool:
    """Check if offline mode is enabled in settings"""
    try:
        from Frontend.GUI import FilesPath
        settings_file = FilesPath("Settings.json")
        if os.path.exists(settings_file):
            with open(settings_file, "r", encoding="utf-8") as f:
                settings = json.load(f)
                return settings.get("OfflineMode", "false").lower() == "true"
    except Exception:
        pass
    return False


def _is_always_listening_enabled() -> bool:
    """Check if always listening mode is enabled"""
    try:
        from Frontend.GUI import FilesPath
        settings_file = FilesPath("Settings.json")
        if os.path.exists(settings_file):
            with open(settings_file, "r", encoding="utf-8") as f:
                settings = json.load(f)
                return settings.get("AlwaysListening", "false").lower() == "true"
    except Exception:
        pass
    return False


def _is_voice_emotion_enabled() -> bool:
    """Check if voice emotion detection is enabled"""
    try:
        from Frontend.GUI import FilesPath
        settings_file = FilesPath("Settings.json")
        if os.path.exists(settings_file):
            with open(settings_file, "r", encoding="utf-8") as f:
                settings = json.load(f)
                return settings.get("VoiceEmotion", True)
    except Exception:
        pass
    return True


def _is_face_emotion_enabled() -> bool:
    """Check if face emotion detection is enabled"""
    try:
        from Frontend.GUI import FilesPath
        settings_file = FilesPath("Settings.json")
        if os.path.exists(settings_file):
            with open(settings_file, "r", encoding="utf-8") as f:
                settings = json.load(f)
                return settings.get("FaceEmotion", True)
    except Exception:
        pass
    return True


def PrintInputDevices():
    pa = None
    try:
        pa = pyaudio.PyAudio()
        try:
            default_info = pa.get_default_input_device_info()
            print(f"[MicScan] Default input: {default_info.get('index')} - {default_info.get('name')}")
        except Exception as e:
            print(f"[MicScan] No default input: {e}")

        for index in range(pa.get_device_count()):
            info = pa.get_device_info_by_index(index)
            max_channels = int(info.get("maxInputChannels", 0))
            if max_channels <= 0:
                continue
            name = info.get("name", "Unknown")
            rate = int(float(info.get("defaultSampleRate", 0)))
            selected = " <- selected" if MIC_DEVICE_INDEX == index else ""
            print(f"[MicScan] {index}: {name} | ch={max_channels} | default_rate={rate}{selected}")
    except Exception as e:
        print(f"[MicScan] Failed: {e}")
    finally:
        if pa is not None:
            pa.terminate()


def ConfigureMicrophone():
    """Quick mic configuration with minimal probing - optimize for speed."""
    global MIC_DEVICE_INDEX, MIC_CHANNELS, MIC_RATE, _mic_configured

    if _mic_configured:
        return True

    pa = None
    try:
        pa = pyaudio.PyAudio()
        
        # Try configured device first (quick path)
        if MIC_DEVICE_INDEX is not None:
            try:
                selected_index = int(MIC_DEVICE_INDEX)
                info = pa.get_device_info_by_index(selected_index)
                max_channels = int(info.get("maxInputChannels", 1))
                default_rate = int(float(info.get("defaultSampleRate", 16000)))
                MIC_CHANNELS = MIC_CHANNELS or 1
                MIC_RATE = MIC_RATE or default_rate
                print(f"[Mic] Using configured device {selected_index}")
                _mic_configured = True
                return True
            except Exception:
                pass
        
        # Fallback to default device (fastest)
        try:
            default_index = pa.get_default_input_device_info()["index"]
            info = pa.get_device_info_by_index(default_index)
            max_channels = int(info.get("maxInputChannels", 1))
            default_rate = int(float(info.get("defaultSampleRate", 16000)))
            MIC_DEVICE_INDEX = default_index
            MIC_CHANNELS = MIC_CHANNELS or 1
            MIC_RATE = MIC_RATE or default_rate
            name = str(info.get("name", "System default"))
            print(f"[Mic] Using default device {default_index}: {name}")
            SetAssistantStatus(f"Mic: {name[:30]}")
            _mic_configured = True
            return True
        except Exception as e:
            print(f"[Mic] Quick setup failed: {e}, will retry later")
            return False

    except Exception as e:
        print(f"[Mic] Setup failed: {e}")
        return False
    finally:
        if pa is not None:
            pa.terminate()


def _audio_to_vosk_mono_16k(raw_audio):
    global vosk_state

    audio = raw_audio
    if MIC_CHANNELS == 2:
        audio = audioop.tomono(audio, 2, 0.5, 0.5)

    if MIC_RATE != 16000:
        audio, vosk_state = audioop.ratecv(audio, 2, 1, MIC_RATE, 16000, vosk_state)

    return audio


@contextmanager
def OpenCommandMicrophoneSource():
    mic = sr.Microphone(device_index=MIC_DEVICE_INDEX, sample_rate=MIC_RATE, chunk_size=1024)
    source = None
    try:
        source = mic.__enter__()
        if getattr(source, "stream", None) is None:
            raise RuntimeError(f"input device {MIC_DEVICE_INDEX} could not be opened")
        with _wake_preroll_lock:
            global _wake_preroll_audio
            preroll = _wake_preroll_audio
            _wake_preroll_audio = b""
        if preroll:
            if not _mic_calibrated or _mic_energy_threshold is None:
                _prepare_command_recognizer(source)
            source.stream = _PrefixedAudioStream(source.stream, preroll, source.SAMPLE_WIDTH)
        yield source
    finally:
        stream = getattr(mic, "stream", None)
        if stream is not None:
            try:
                stream.close()
            finally:
                mic.stream = None
        audio = getattr(mic, "audio", None)
        if audio is not None:
            try:
                audio.terminate()
            except Exception:
                pass


def _heard_wake_word(text):
    text = text.lower().strip()
    if not text:
        return False

    for alias in WAKE_WORD_ALIASES:
        if re.search(rf"\b{re.escape(alias)}\b", text):
            return True
    return False


def IsVoiceActivationQuery(query_lower):
    normalized = re.sub(r"[^a-z0-9\s]", "", query_lower.lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    if IsSimpleGreeting(normalized):
        return True
    if _heard_wake_word(normalized):
        return True
    return normalized in {
        Assistantname.lower(),
        f"ok {Assistantname.lower()}",
        f"okay {Assistantname.lower()}",
        "start listening",
        "listen",
        "voice",
        "voice mode",
    }


def ActivateVoiceListening(source="manual"):
    global wake_word_detected, _command_capture_active
    SetMode("voice")
    wake_word_detected = True
    _command_capture_active = True
    SetAssistantStatus("Listening...")
    ShowTextToScreen(f"{Assistantname}: Listening...")
    print(f"[{Assistantname}] Voice listening activated from {source}.")


def IsSimpleGreeting(query_lower):
    normalized = re.sub(r"[^a-z0-9\s]", "", query_lower).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized in {
        "hi",
        "hii",
        "hello",
        "hey",
        f"hi {Assistantname.lower()}",
        f"hey {Assistantname.lower()}",
        f"hello {Assistantname.lower()}",
    }


def IsSleepCommand(query_lower):
    normalized = re.sub(r"[^a-z0-9\s]", "", query_lower).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized in {
        "sleep",
        "sleep mode",
        "go to sleep",
        "stop listening",
        "stop continuous listening",
        "wait for wake word",
        "wake word mode",
        f"sleep {Assistantname.lower()}",
        f"{Assistantname.lower()} sleep",
        f"stop listening {Assistantname.lower()}",
    }


def _stt_engine_order():
    if STT_ENGINE in ("google", "online", "auto"):
        return ("google", "vosk")
    if STT_ENGINE in ("vosk", "offline"):
        return ("vosk", "google")
    if STT_ENGINE in ("groq", "whisper"):
        return ("groq", "google", "vosk")
    return ("google", "vosk")


def _clean_transcript_for_validation(text):
    normalized = re.sub(r"[^a-z0-9\s]", "", str(text).lower()).strip()
    return re.sub(r"\s+", " ", normalized)


def _average_vosk_confidence(result):
    words = result.get("result") or []
    confidences = [
        float(word.get("conf"))
        for word in words
        if isinstance(word, dict) and word.get("conf") is not None
    ]
    if not confidences:
        return None
    return sum(confidences) / len(confidences)


def _is_reliable_transcript(text, confidence=None, source=""):
    normalized = _clean_transcript_for_validation(text)
    if not normalized:
        return False

    if normalized in {"i", "a", "uh", "um", "hm", "hmm"}:
        return False

    if IsSimpleGreeting(normalized) or IsSleepCommand(normalized) or _heard_wake_word(normalized):
        return True

    words = normalized.split()
    if len(normalized) == 1:
        return False

    if len(words) == 1:
        if len(words[0]) < 3:
            return False
        if confidence is not None and confidence < VOSK_MIN_SINGLE_WORD_CONFIDENCE:
            return False
    elif confidence is not None and confidence < VOSK_MIN_CONFIDENCE:
        return False

    return True


def RecognizeWithGoogle(audio):
    try:
        query = recognizer.recognize_google(audio, language=INPUT_LANGUAGE).strip()
        if not query:
            return ""
        if not _is_reliable_transcript(query, source="Google"):
            print(f"[Google STT] Ignored weak transcript: {query}")
            return ""
        print(f"[You: Google] {query}")
        return query
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        print(f"[Google STT] {e}")
        return ""


def RecognizeWithVosk(audio):
    if vosk_model is None:
        return ""

    try:
        raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
        rec = KaldiRecognizer(vosk_model, 16000)
        rec.SetWords(True)
        if rec.AcceptWaveform(raw):
            result = json.loads(rec.Result())
        else:
            result = json.loads(rec.FinalResult())
        query = result.get("text", "").strip()
        confidence = _average_vosk_confidence(result)
        if not query:
            return ""
        if not _is_reliable_transcript(query, confidence, source="Vosk"):
            confidence_text = "unknown" if confidence is None else f"{confidence:.2f}"
            print(f"[Vosk STT] Ignored weak transcript: {query} (confidence={confidence_text})")
            return ""
        print(f"[You: Vosk] {query}")
        return query
    except Exception as e:
        print(f"[Vosk STT] {e}")
        return ""


def RecognizeWithGroq(audio_np, sample_rate=16000):
    """Groq-hosted Whisper large-v3-turbo. Reuses the SAME captured audio as
    Google/Vosk (converted to a numpy array once in GetVoiceInput) — no extra
    mic access, so it can't conflict with the wake-word thread."""
    if audio_np is None or len(audio_np) == 0:
        return ""
    try:
        query = GroqWhisperTranscribe(audio_np, sample_rate=sample_rate, language=None)
        query = (query or "").strip()
        if not query:
            return ""
        if not _is_reliable_transcript(query, source="Groq"):
            print(f"[Groq STT] Ignored weak transcript: {query}")
            return ""
        print(f"[You: Groq] {query}")
        return query
    except Exception as e:
        print(f"[Groq STT] {e}")
        return ""


def RecognizeAudioFast(audio, audio_np):
    """Race local Vosk against Google STT; use the first reliable transcript."""
    if STT_ENGINE in ("google", "auto", "online") and vosk_model is not None:
        return race_transcripts(
            _stt_executor,
            RecognizeWithGoogle,
            RecognizeWithVosk,
            audio,
        )

    for engine in _stt_engine_order():
        if engine == "google":
            transcript = RecognizeWithGoogle(audio)
        elif engine == "groq":
            transcript = RecognizeWithGroq(audio_np)
        else:
            transcript = RecognizeWithVosk(audio)
        if transcript:
            return transcript
    return ""


def Respond(text, speech_text=None, speak=True):
    ShowTextToScreen(f"{Assistantname}: {text}")
    if should_speak(GetMode(), speak):
        spoken = speech_text if speech_text is not None else _short_voice_response(text)
        SetAssistantStatus("Speaking...")
        try:
            if not TextToSpeech(spoken):
                print("[TTS] Could not speak this response; check the configured speech providers.")
        finally:
            SetAssistantStatus("Listening...")


def _clean_command_text(query):
    text = query.strip()
    text = re.sub(
        rf"^(please\s+|can you\s+|could you\s+|would you\s+|hey\s+{re.escape(Assistantname.lower())}\s+|{re.escape(Assistantname.lower())}\s+|jarvis\s+)",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return text.strip()


def _document_search_command(query):
    global _last_document_search_query
    query = re.sub(r"\s+", " ", str(query or "")).strip(" .")
    query = re.sub(r"\bchem\b", "chemistry", query, flags=re.IGNORECASE)
    if re.search(r"\breactions?\b", query, re.IGNORECASE):
        query = re.sub(r"^all\s+", "", query, flags=re.IGNORECASE)
    if not query:
        return []
    _last_document_search_query = query
    return [f"document search {query}"]


def GetAutomationCommands(query):
    global _last_document_search_query
    text = _clean_command_text(query)
    lower = text.lower()

    download_choice = re.fullmatch(
        r"(?:please\s+)?(?:download|save)\s+(?:the\s+)?"
        r"(?:best(?:\s+(?:one|document|file))?|it|that|this|"
        r"option\s+\d+|result\s+\d+|\d+(?:st|nd|rd|th)?|"
        r"first|second|third|fourth)(?:\s+one)?",
        text,
        re.IGNORECASE,
    )
    if download_choice:
        choice = download_choice.group(0).lower()
        if "option" in choice or "result" in choice:
            index_match = re.search(r"\d+", choice)
            return [f"document download {index_match.group(0)}"]
        ordinal = re.search(r"\b(first|second|third|fourth|\d+)", choice)
        if ordinal:
            ordinal_indexes = {"first": "1", "second": "2", "third": "3", "fourth": "4"}
            return [f"document download {ordinal_indexes.get(ordinal.group(0), ordinal.group(0))}"]
        return ["document download best"]

    download_request = re.match(r"^(?:download|save)\s+(.+)$", text, re.IGNORECASE)
    if download_request:
        target = download_request.group(1).strip()
        if re.match(r"^https?://", target, re.IGNORECASE):
            return [f"download {target}"]
        target = re.sub(
            r"\b(?:(?:the\s+)?(?:best|top)\s+(?:matching\s+)?(?:one|document|file)|"
            r"(?:this|that|the)\s+(?:document|file|one))\b",
            "",
            target,
            flags=re.IGNORECASE,
        )
        target = re.sub(r"\b(?:it|that|this|one)\b", "", target, flags=re.IGNORECASE)
        target = re.sub(r"\s+", " ", target).strip(" .")
        if not target:
            target = _last_document_search_query
        if target:
            return _document_search_command(target)
        return ["document search"]

    if re.search(r"\b(?:pdf|documents?|files?)\b", lower) and re.search(
        r"\b(?:download|save)\b", lower
    ):
        document_query = re.sub(
            r"^(?:(?:please|can you|could you)\s+)?"
            r"(?:(?:search(?:\s+query)?\s*:?\s*(?:for\s+)?)|"
            r"(?:find|look up)\s+(?:for\s+)?)",
            "",
            text,
            flags=re.IGNORECASE,
        )
        document_query = re.sub(
            r"\s+(?:in|as)\s+(?:one|a|single)\s+(?:pdf|document|file)\b.*$",
            "",
            document_query,
            flags=re.IGNORECASE,
        )
        document_query = re.sub(
            r"\s+(?:and\s+)?(?:download|save)(?:\s+it)?\s*$",
            "",
            document_query,
            flags=re.IGNORECASE,
        ).strip(" .")
        if document_query:
            return _document_search_command(document_query)

    subject_search = re.match(
        r"^(?:search|find)\s+(?:for\s+)?(?:all\s+)?(.+)$",
        text,
        re.IGNORECASE,
    )
    if subject_search and re.search(
        r"\b(?:chem(?:istry)?|reaction|equation|class\s+\d+|chapter|"
        r"worksheet|textbook|study\s+notes|revision)\b",
        subject_search.group(1),
        re.IGNORECASE,
    ):
        return _document_search_command(subject_search.group(1))

    local_document_search = re.match(
        r"^(?:find|search(?:\s+for)?)\s+(?:my\s+)?documents?\s+(?:(?:for|about|named|called)\s+)?(.+)$",
        text,
        re.IGNORECASE,
    )
    if local_document_search:
        return _document_search_command(local_document_search.group(1))

    local_file_search = re.match(
        r"^(?:find|search(?:\s+for)?)\s+(?:my\s+)?files?\s+(?:(?:for|named|called)\s+)?(.+)$",
        text,
        re.IGNORECASE,
    )
    if local_file_search:
        return _document_search_command(local_file_search.group(1))

    named_document = re.match(
        r"^(?:find|open)\s+(?:the\s+)?(?:document|file)\s+(?:(?:named|called)\s+)?(.+)$",
        text,
        re.IGNORECASE,
    )
    if named_document:
        return _document_search_command(named_document.group(1))

    app_task = plan_app_task(text)
    if app_task is not None:
        return app_task

    app_action = re.match(
        r"^(double click(?:\s+at)?\s+\d{1,5}[, ]\s*\d{1,5}|"
        r"right click(?:\s+at)?\s+\d{1,5}[, ]\s*\d{1,5}|"
        r"click(?:\s+at)?\s+\d{1,5}[, ]\s*\d{1,5}|"
        r"double click|right click|click|scroll\s+(?:up|down)(?:\s+\d+)?|"
        r"press\s+.+|key\s+.+|type\s+.+)$",
        text,
        re.IGNORECASE,
    )
    if app_action:
        return [app_action.group(1).strip()]

    media_actions = (
        (r"^(pause|pause music|pause the music|pause song|pause the song)$", "pause"),
        (r"^(resume|resume music|resume the music|resume song|continue music|continue playing)$", "resume"),
        (r"^(next|next song|next track|skip|skip song|skip track)$", "next"),
        (r"^(previous|previous song|previous track|back song|go back a song)$", "previous"),
        (r"^(stop music|stop the music|stop song|stop the song|stop playing)$", "stop"),
    )
    for pattern, action in media_actions:
        if re.fullmatch(pattern, lower):
            return [f"media {action}"]

    system_actions = ["mute", "unmute", "volume up", "volume down"]
    for action in system_actions:
        if re.search(r"(?<!\w)" + re.escape(action) + r"(?!\w)", lower):
            return [f"system {action}"]

    search_match = re.match(r"^(google search|search google|search on google|search for)\s+(.+)$", text, re.IGNORECASE)
    if search_match:
        search_mode = search_match.group(1).strip().lower()
        search_target = search_match.group(2).strip()
        if search_mode == "search for" and (
            ShouldUseRealtimeSearch(search_target)
            or ClassifyQuery(search_target).intent == INTENT_REALTIME
        ):
            return []
        return [f"google search {search_target}"]

    youtube_search = re.match(r"^(youtube search|search youtube|search on youtube)\s+(.+)$", text, re.IGNORECASE)
    if youtube_search:
        return [f"youtube search {youtube_search.group(2).strip()}"]

    for verb, command in [
        ("open", "open"),
        ("launch", "open"),
        ("start", "open"),
        ("close", "close"),
        ("play", "play"),
    ]:
        match = re.match(rf"^{verb}\s+(.+)$", text, re.IGNORECASE)
        if match:
            raw_targets = match.group(1).strip()
            targets = [
                target.strip()
                for target in re.split(r"\s*,\s*|\s+and\s+", raw_targets)
                if target.strip()
            ]
            return [f"{command} {target}" for target in targets]

    return []


def IsCodeQuery(query_lower):
    direct_keywords = [
        "write code", "create code", "make code", "code likho",
        "run code", "execute code", "explain code", "debug code",
        "fix this error", "fix screen error", "code run karo",
        "write a program", "create a program", "make a program",
        "write a script", "create a function", "write a function",
    ]
    if any(keyword in query_lower for keyword in direct_keywords):
        return True

    languages = ["python", "javascript", "html", "css", "java", "c++", "cpp"]
    code_nouns = ["code", "program", "script", "function", "class", "app", "website", "game"]
    return any(lang in query_lower for lang in languages) and any(noun in query_lower for noun in code_nouns)


def IsMathQuery(query_lower):
    if any(
        re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", query_lower)
        for word in math_keywords
    ):
        return True
    advanced_words = ["sine", "cosine", "tangent", "logarithm", "trigonometry"]
    if any(
        re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", query_lower)
        for word in advanced_words
    ):
        return True
    if any(
        re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", query_lower)
        for word in ["solve", "plot", "graph", "limit", "mean", "median", "sin", "cos", "tan", "log", "ln", "calculate", "compute", "evaluate"]
    ):
        math_context = ["equation", "function", "derivative", "integral", "statistics", "average", "for x", "of x", "polynomial", "degrees", "radians", "base", "trigonometric", "interest"]
        if any(context in query_lower for context in math_context) or re.search(r"\d.*[=^*/+-].*\d", query_lower):
            return True
    if re.search(
        r"\b\d+(?:\.\d+)?\s*(?:plus|minus|times|multiplied by|divided by|over)\s*\d+(?:\.\d+)?\b",
        query_lower,
    ):
        return True
    if re.search(r"\b\d+(?:\.\d+)?\s*(?:x|×|by)\s*\d+(?:\.\d+)?\b", query_lower):
        return True
    return bool(re.search(r"\d+\s*[\+\-\*/\^]\s*\d+", query_lower))


def IsRealtimeQuery(query_lower):
    explicit_freshness = any(
        re.search(r"(?<!\w)" + re.escape(keyword) + r"(?!\w)", query_lower)
        for keyword in realtime_keywords
    )
    return ShouldUseRealtimeSearch(query_lower) or explicit_freshness


def IsImageQuery(query_lower):
    return any(keyword in query_lower for keyword in image_keywords)


def ExtractImagePrompt(query):
    prompt = query.strip()
    for keyword in image_keywords:
        prompt = re.sub(keyword, "", prompt, flags=re.IGNORECASE).strip()
    prompt = re.sub(r"^(of|for|a|an)\s+", "", prompt, flags=re.IGNORECASE).strip()
    return prompt or query.strip()


# ==========================================
# INITIALIZATION
# ==========================================
_vosk_loading = False
_vosk_ready = False

def _load_vosk_model_async():
    """Load Vosk model in background without blocking GUI."""
    global vosk_model, _vosk_loading, _vosk_ready
    
    if _vosk_loading or _vosk_ready:
        return
    
    _vosk_loading = True
    try:
        print(f"[{Assistantname}] Loading vosk model in background...")
        vosk_model = Model(VOSK_MODEL_PATH)
        _vosk_ready = True
        print(f"[{Assistantname}] Vosk model loaded!")
    except Exception as e:
        print(f"[Vosk] Failed to load: {e}")
        _vosk_loading = False

def InitialExecution():
    """Quick initialization - load heavy components async."""
    print(f"\n{'='*60}")
    print(f"{Assistantname} v2.0 — Advanced AI Assistant")
    print(f"Owner: {Username}")
    print(f"{'='*60}\n")

    SetChatInput("")
    
    # Load Vosk in background (non-blocking)
    threading.Thread(target=_load_vosk_model_async, daemon=True).start()

    print(f"[{Assistantname}] Voice emotion detection wired into command capture.")
    
    # Face scanning follows its setting and shares the camera with Vision.
    if _is_face_emotion_enabled():
        try:
            print(f"[{Assistantname}] Starting face emotion detection...")
            start_face_emotion_detector()
        except Exception as e:
            print(f"[{Assistantname}] Face emotion detector not available: {e}")
    
    print(f"[{Assistantname}] Starting reminder system...")
    start_reminder_checker(tts_callback=TextToSpeech)

    print(f"[{Assistantname}] Core systems ready! 🚀\n")


# ==========================================
# AUDIO INPUT
# ==========================================
def _prepare_command_recognizer(source, force_calibration=False):
    global _mic_calibrated, _mic_energy_threshold

    recognizer.pause_threshold = MIC_PAUSE_THRESHOLD
    recognizer.phrase_threshold = MIC_PHRASE_THRESHOLD
    recognizer.non_speaking_duration = MIC_NON_SPEAKING_DURATION

    if force_calibration or not _mic_calibrated or _mic_energy_threshold is None:
        recognizer.dynamic_energy_threshold = True
        recognizer.adjust_for_ambient_noise(source, duration=AMBIENT_NOISE_DURATION)
        _mic_energy_threshold = int(max(MIC_MIN_ENERGY, min(recognizer.energy_threshold, MIC_MAX_ENERGY)))
        _mic_calibrated = True
        print(f"[Mic] Calibrated speech threshold {_mic_energy_threshold}")

    recognizer.energy_threshold = _mic_energy_threshold
    recognizer.dynamic_energy_threshold = False


def CalibrateCommandMicrophone():
    try:
        ConfigureMicrophone()
        with OpenCommandMicrophoneSource() as source:
            _prepare_command_recognizer(source, force_calibration=True)
        return True
    except Exception as e:
        print(f"[Mic] Speech calibration failed: {e}")
        return False


def GetVoiceInput():
    listen_started = time.perf_counter()
    try:
        if not ConfigureMicrophone():
            return None
        with OpenCommandMicrophoneSource() as source:
            _prepare_command_recognizer(source)
            print(f"[Mic] Listening with threshold {recognizer.energy_threshold}")
            audio = recognizer.listen(source, timeout=LISTEN_TIMEOUT, phrase_time_limit=PHRASE_TIME_LIMIT)

        # One captured utterance is shared by emotion analysis and both STT engines.
        audio_np = None
        try:
            raw_16k = audio.get_raw_data(convert_rate=16000, convert_width=2)
            audio_np = np.frombuffer(raw_16k, dtype=np.int16)
            if _is_voice_emotion_enabled():
                emotion = analyze_and_store(audio_np, sample_rate=16000)
                print(f"[VoiceEmotion] Detected: {emotion}")
        except Exception as e:
            print(f"[VoiceEmotion] Skipped (analysis failed): {e}")

        query = RecognizeAudioFast(audio, audio_np)
        print(f"[Voice] Captured and transcribed in {time.perf_counter() - listen_started:.2f}s")
        return query

    except sr.WaitTimeoutError:
        return None
    except Exception as e:
        print(f"[Mic Error] {e}")
        return None


# ==========================================
# WAKE WORD
# ==========================================
def WakeWordThread():
    global wake_word_detected, vosk_state, _command_capture_active, _wake_preroll_audio

    # Wait for Vosk to be loaded
    attempts = 0
    while not _vosk_ready and attempts < 60:
        time.sleep(0.5)
        attempts += 1
    
    if not _vosk_ready or vosk_model is None:
        print(f"[{Assistantname}] Wake word disabled: Vosk model failed to load.")
        return

    ConfigureMicrophone()
    rec = KaldiRecognizer(vosk_model, 16000)
    last_heard = ""
    last_meter_log = 0
    loud_frames = 0

    while True:
        pa = pyaudio.PyAudio()
        stream = None
        try:
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=MIC_CHANNELS,
                rate=MIC_RATE,
                input=True,
                input_device_index=MIC_DEVICE_INDEX,
                frames_per_buffer=4096
            )
            stream.start_stream()
            print(f"[WakeMic] opened device={MIC_DEVICE_INDEX} channels={MIC_CHANNELS} rate={MIC_RATE}")
            print(f"[{Assistantname}] Wake word active. Say 'Hey {Assistantname}'.\n")
            preroll = b""
            preroll_limit = max(1, int((MIC_RATE or 16000) * 0.35 * 2))

            while True:
                if _command_capture_active:
                    break

                raw = stream.read(4096, exception_on_overflow=False)
                mono_raw = audioop.tomono(raw, 2, 0.5, 0.5) if MIC_CHANNELS == 2 else raw
                preroll = (preroll + mono_raw)[-preroll_limit:]
                rms = audioop.rms(raw, 2)
                now = time.time()
                if now - last_meter_log >= 2:
                    last_meter_log = now
                    print(f"[WakeMic] rms={rms}")
                if rms >= WAKE_RMS_TRIGGER:
                    loud_frames += 1
                else:
                    loud_frames = 0

                converted = _audio_to_vosk_mono_16k(raw)

                if rec.AcceptWaveform(converted):
                    result = json.loads(rec.Result())
                    text = result.get("text", "").lower()
                else:
                    result = json.loads(rec.PartialResult())
                    text = result.get("partial", "").lower()

                if text and text != last_heard:
                    last_heard = text
                    print(f"[Vosk heard] {text}")

                if _heard_wake_word(text) and not wake_word_detected and not _is_processing:
                    with _wake_preroll_lock:
                        _wake_preroll_audio = preroll
                    wake_word_detected = True
                    _command_capture_active = True
                    vosk_state = None
                    rec = KaldiRecognizer(vosk_model, 16000)
                    print(f"[{Assistantname}] Wake word detected!")
                    SetAssistantStatus("Listening...")
                    break

                if WAKE_ON_VOICE_FALLBACK and loud_frames >= WAKE_RMS_FRAMES and not wake_word_detected and not _is_processing:
                    with _wake_preroll_lock:
                        _wake_preroll_audio = preroll
                    wake_word_detected = True
                    _command_capture_active = True
                    loud_frames = 0
                    vosk_state = None
                    rec = KaldiRecognizer(vosk_model, 16000)
                    print(f"[{Assistantname}] Voice detected. Listening...")
                    SetAssistantStatus("Listening...")
                    break

        except Exception as e:
            print(f"[WakeWord] Microphone unavailable: {e}")
            SetAssistantStatus("Microphone unavailable")
            time.sleep(0.5)
        finally:
            try:
                if stream is not None:
                    stream.stop_stream()
                    stream.close()
            except Exception:
                pass
            pa.terminate()

        while _command_capture_active:
            time.sleep(0.1)


# ==========================================
# MAIN EXECUTION
# ==========================================
def MainExecution(Query):
    global _is_processing

    if not Query or not Query.strip():
        return

    _is_processing = True
    query_lower = Query.lower().strip()
    route = ClassifyQuery(Query)
    print(f"[{Assistantname}] Processing: {Query}")
    print(f"[Router] {route.intent} ({route.confidence:.2f}) - {route.reason}")

    try:
        if IsSleepCommand(query_lower):
            Respond(f"Okay {PreferredAddress}, I will wait for 'Hey {Assistantname}'.")
            return "sleep"

        if IsSimpleGreeting(query_lower):
            Respond(f"Hi {PreferredAddress}! How can I help?")
            return

        if any(w in query_lower for w in ["chat mode", "switch to chat"]):
            SetMode("chat")
            Respond("Switched to chat mode!")
            return

        if any(w in query_lower for w in ["voice mode", "switch to voice"]):
            SetMode("voice")
            Respond("Switched to voice mode!")
            return

        if IsTargetedGreetingQuery(Query):
            greeting_result = HandleTargetedGreeting(Query)
            if greeting_result:
                Respond(greeting_result)
                return

        if IsWomenSafetyQuery(Query):
            SetAssistantStatus("Safety mode...")
            safety_result = HandleWomenSafety(Query)
            if safety_result:
                Respond(safety_result)
                return

        automation_commands = GetAutomationCommands(Query)
        if automation_commands:
            SetAssistantStatus("Working...")
            result = Automation(automation_commands)
            Respond(result or "Done.")
            return

        if route.intent == INTENT_IMAGE or IsImageQuery(query_lower):
            prompt = ExtractImagePrompt(Query)
            SetAssistantStatus("Generating image...")

            def _generate_images():
                try:
                    from Backend.ImageGeneration import GenerateImages
                    GenerateImages(prompt)
                    ShowTextToScreen(f"{Assistantname}: Image generation finished for: {prompt}")
                except Exception as e:
                    ShowTextToScreen(f"{Assistantname}: Image generation failed: {e}")

            threading.Thread(target=_generate_images, daemon=True).start()
            Respond(
                f"Generating images for: {prompt}",
                "Generating the images now. I will show them when they are ready."
            )
            return

        if route.intent == INTENT_CODE or IsCodeQuery(query_lower):
            SetAssistantStatus("Coding...")
            code_result = HandleCodeEngine(Query)
            if code_result:
                Respond(
                    code_result,
                    "I handled the code request. The full code or result is on the chat screen and saved in the Data Code folder."
                )
                return

        if route.intent == INTENT_REMINDER or any(w in query_lower for w in reminder_keywords):
            reminder_result = HandleReminder(Query)
            if reminder_result:
                Respond(reminder_result)
                return

        if route.intent == INTENT_MATH or IsMathQuery(query_lower):
            SetAssistantStatus("Solving...")
            result = solve_math(Query)
            Respond(result)
            return

        if route.intent == INTENT_SCREEN or any(w in query_lower for w in screen_keywords):
            screen_result = HandleScreenReader(Query)
            if screen_result:
                Respond(screen_result)
                return

        if route.intent == INTENT_REALTIME or IsRealtimeQuery(query_lower):
            SetAssistantStatus("Checking live data...")
            realtime_result = RealtimeSearchEngine(Query)
            if realtime_result:
                Respond(realtime_result)
                return

        personality_result = HandlePersonality(Query)
        if personality_result:
            Respond(personality_result)
            return

        # Check if offline mode is enabled
        offline_mode_enabled = _is_offline_mode_enabled()
        
        if offline_mode_enabled:
            # Try offline first
            offline_result = handle_offline(Query)
            if offline_result:
                Respond(offline_result)
                return

        SetAssistantStatus("Thinking...")
        answer = ChatBot(Query)
        answer_text = str(answer).lower()
        if (
            answer_text.startswith("error:")
            or "couldn't get a response from the ai service" in answer_text
            or "the ai service is rate limited" in answer_text
        ):
            fallback = handle_offline(Query)
            if fallback:
                Respond(fallback)
                return
        extract_and_save_facts(Query, answer)
        Respond(answer)
        

    except Exception as e:
        print(f"[MainExecution Error] {e}")
        traceback.print_exc()
        Respond(
            "I ran into a problem while handling that request. Please try again.",
            "I couldn't finish that request because something went wrong."
        )
    finally:
        _is_processing = False
        if _command_capture_active:
            SetAssistantStatus("Listening...")
        else:
            SetAssistantStatus(f"Say 'Hey {Assistantname}'...")


# ==========================================
# LOOPS
# ==========================================
def VoiceModeLoop():
    global wake_word_detected, _command_capture_active
    print(f"[{Assistantname}] Voice Mode Loop Active 🎤\n")

    while True:
        try:
            # If always listening is enabled, skip wake word and listen directly
            if _is_always_listening_enabled():
                wake_word_detected = True
                _command_capture_active = True
                SetAssistantStatus("Always Listening...")
                print(f"[{Assistantname}] Always Listening Mode Active - No wake word needed\n")
            
            if not wake_word_detected:
                time.sleep(0.2)
                continue

            wake_word_detected = False

            try:
                while True:
                    SetAssistantStatus("Listening...")
                    query = GetVoiceInput()

                    if query is None:
                        continue

                    if query == "":
                        continue

                    result = MainExecution(query)
                    if result == "sleep":
                        break

                    while _is_processing:
                        time.sleep(0.2)
            finally:
                _command_capture_active = False
                SetAssistantStatus(f"Say 'Hey {Assistantname}'...")

        except Exception as e:
            print(f"[VoiceLoop] {e}")
            _command_capture_active = False
            time.sleep(1)


def ChatMonitorLoop():
    print(f"[{Assistantname}] Chat Monitor Active 💬\n")
    time.sleep(4)

    while True:
        try:
            if GetMode() == "chat":
                query = GetChatInput()
                if query and query.strip():
                    SetChatInput("")
                    threading.Thread(
                        target=MainExecution,
                        args=(query,),
                        daemon=True
                    ).start()
        except Exception as e:
            print(f"[ChatMonitor] {e}")
        time.sleep(0.1)


# ==========================================
# ENTRY POINT
# ==========================================
def StartAssistantServices():
    try:
        SetAssistantStatus("Authenticating owner...")
        ShowTextToScreen(f"{Assistantname}: Starting up...")

        print(f"\n[{Assistantname}] Authenticating owner...")
        if not authenticate_owner():
            message = "Authentication failed. Owner was not recognized."
            print(message)
            SetAssistantStatus("Authentication failed")
            ShowTextToScreen(f"{Assistantname}: {message}")
            return
        print(f"[{Assistantname}] Owner verified!\n")

        # Quick mic setup without lengthy probing
        SetAssistantStatus("Configuring microphone...")
        ConfigureMicrophone()
        
        # Initialize core systems (non-blocking)
        InitialExecution()
        
        # Detailed device scan and calibration in background (user can interact while this happens)
        def _async_mic_setup():
            try:
                print("[Mic] Starting detailed device scan in background...")
                PrintInputDevices()
                CalibrateCommandMicrophone()
                print("[Mic] Calibration complete")
            except Exception as e:
                print(f"[Mic] Background setup error: {e}")
        
        threading.Thread(target=_async_mic_setup, daemon=True).start()

        # Start service threads
        threading.Thread(target=WakeWordThread, daemon=True).start()
        threading.Thread(target=VoiceModeLoop, daemon=True).start()
        threading.Thread(target=ChatMonitorLoop, daemon=True).start()
        StartGreetingThread()

        SetAssistantStatus(f"Say 'Hey {Assistantname}'...")

    except Exception as e:
        print(f"[Startup Error] {e}")
        traceback.print_exc()
        SetAssistantStatus("Startup failed")
        ShowTextToScreen(f"{Assistantname}: Startup failed: {e}")


def StartGreetingThread():
    def delayed_greeting():
        time.sleep(4)
        greeting = GetTimeBasedGreeting()
        ShowTextToScreen(f"{Assistantname}: {greeting}")
        TextToSpeech(greeting)

    threading.Thread(target=delayed_greeting, daemon=True).start()


if __name__ == "__main__":
    SetMiniAssistantCallback(ActivateVoiceListening)
    SetAssistantStatus("Starting...")
    threading.Thread(target=StartAssistantServices, daemon=True).start()

    print(f"[{Assistantname}] Starting GUI...\n")
    GraphicalUserInterface()
