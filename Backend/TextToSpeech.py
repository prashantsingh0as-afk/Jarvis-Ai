import pygame
import random
import asyncio
import edge_tts
import os
import re
import requests
import shutil
import subprocess
import tempfile
import base64
from dotenv import dotenv_values

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_DIR, "Data")
SPEECH_FILE_PATH = os.path.join(DATA_DIR, "speech.mp3")
env_path = os.path.join(PROJECT_DIR, ".env")
env_vars = {**dotenv_values(env_path), **os.environ}
AssistantVoice = env_vars.get("AssistantVoice", "en-IN-NeerjaNeural")
TTS_PROVIDER = env_vars.get("TTS_PROVIDER", "edge").strip().lower()
WINDOWS_TTS_VOICE = env_vars.get("WINDOWS_TTS_VOICE", "Microsoft Zira Desktop").strip()
ELEVENLABS_API_KEY = env_vars.get("ELEVENLABS_API_KEY", "").strip()
ELEVENLABS_VOICE_ID = env_vars.get("ELEVENLABS_VOICE_ID", "").strip()
ELEVENLABS_MODEL = env_vars.get("ELEVENLABS_MODEL", "eleven_flash_v2_5").strip()
ELEVENLABS_OUTPUT_FORMAT = env_vars.get("ELEVENLABS_OUTPUT_FORMAT", "mp3_44100_128").strip()
ELEVENLABS_STABILITY = float(env_vars.get("ELEVENLABS_STABILITY", "0.45"))
ELEVENLABS_SIMILARITY = float(env_vars.get("ELEVENLABS_SIMILARITY", "0.85"))
ELEVENLABS_STYLE = float(env_vars.get("ELEVENLABS_STYLE", "0.35"))
ELEVENLABS_SPEAKER_BOOST = env_vars.get("ELEVENLABS_SPEAKER_BOOST", "true").strip().lower() not in ("0", "false", "no")
DEEPGRAM_API_KEY = env_vars.get("DEEPGRAM_API_KEY", "").strip()
DEEPGRAM_TTS_MODEL = env_vars.get("DEEPGRAM_TTS_MODEL", "aura-2-thalia-en").strip()
try:
    DEEPGRAM_TTS_SPEED = max(0.7, min(1.5, float(env_vars.get("DEEPGRAM_TTS_SPEED", "1.2"))))
except (TypeError, ValueError):
    DEEPGRAM_TTS_SPEED = 1.2
_elevenlabs_unavailable = False
_edge_tts_unavailable = False
_deepgram_unavailable = False
_tts_http = requests.Session()


async def TextToAudioFile(text) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    temp_path = None
    communicate = edge_tts.Communicate(text, AssistantVoice, pitch='+5Hz', rate='+22%')
    try:
        with tempfile.NamedTemporaryFile(
            suffix=".mp3", prefix=".speech-", dir=DATA_DIR, delete=False
        ) as temp_file:
            temp_path = temp_file.name
        await communicate.save(temp_path)
        if os.path.getsize(temp_path) == 0:
            raise RuntimeError("Edge TTS generated an empty audio file.")
        os.replace(temp_path, SPEECH_FILE_PATH)
        temp_path = None
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def ElevenLabsTextToAudioFile(text) -> bool:
    if not ELEVENLABS_API_KEY or not ELEVENLABS_VOICE_ID:
        print("[TTS] ElevenLabs is selected, but ELEVENLABS_API_KEY or ELEVENLABS_VOICE_ID is missing. Falling back to Edge TTS.")
        return False

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
    response = _tts_http.post(
        url,
        headers={
            "xi-api-key": ELEVENLABS_API_KEY,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        params={"output_format": ELEVENLABS_OUTPUT_FORMAT},
        json={
            "text": text,
            "model_id": ELEVENLABS_MODEL,
            "voice_settings": {
                "stability": ELEVENLABS_STABILITY,
                "similarity_boost": ELEVENLABS_SIMILARITY,
                "style": ELEVENLABS_STYLE,
                "use_speaker_boost": ELEVENLABS_SPEAKER_BOOST,
            },
        },
        timeout=30,
    )
    response.raise_for_status()

    if not response.content:
        raise RuntimeError("ElevenLabs returned an empty audio response.")
    os.makedirs(DATA_DIR, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", suffix=".mp3", prefix=".speech-", dir=DATA_DIR, delete=False
    ) as audio_file:
        temp_path = audio_file.name
        audio_file.write(response.content)
    try:
        os.replace(temp_path, SPEECH_FILE_PATH)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
    return True


def DeepgramTextToAudioFile(text) -> bool:
    if not DEEPGRAM_API_KEY:
        print("[TTS] Deepgram is selected, but DEEPGRAM_API_KEY is missing.")
        return False

    response = _tts_http.post(
        "https://api.deepgram.com/v1/speak",
        headers={
            "Authorization": f"Token {DEEPGRAM_API_KEY}",
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        params={"model": DEEPGRAM_TTS_MODEL, "speed": DEEPGRAM_TTS_SPEED},
        json={"text": text},
        timeout=60,
    )
    response.raise_for_status()
    if not response.content:
        raise RuntimeError("Deepgram returned an empty audio response.")
    if not response.headers.get("Content-Type", "").lower().startswith("audio/"):
        raise RuntimeError("Deepgram returned a non-audio response.")

    os.makedirs(DATA_DIR, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", suffix=".mp3", prefix=".speech-", dir=DATA_DIR, delete=False
    ) as audio_file:
        temp_path = audio_file.name
        audio_file.write(response.content)
    try:
        os.replace(temp_path, SPEECH_FILE_PATH)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
    return True


def WindowsSystemSpeech(text) -> None:
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell:
        raise RuntimeError("Windows PowerShell is unavailable for offline speech fallback.")

    encoded_text = base64.b64encode(text.encode("utf-8")).decode("ascii")
    script = (
        "$ErrorActionPreference = 'Stop'; "
        "Add-Type -AssemblyName System.Speech; "
        "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$voices = @($synth.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }); "
        "if ($voices.Count -eq 0) { throw 'No Windows speech voices are installed.' }; "
        "$requested = $env:JARVIS_WINDOWS_TTS_VOICE; "
        "if ($voices -contains $requested) { $synth.SelectVoice($requested) }; "
        "$text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:JARVIS_SPEECH_TEXT)); "
        "$synth.Speak($text); "
        "$synth.Dispose()"
    )
    process_env = os.environ.copy()
    process_env["JARVIS_WINDOWS_TTS_VOICE"] = WINDOWS_TTS_VOICE
    process_env["JARVIS_SPEECH_TEXT"] = encoded_text
    completed = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=process_env,
        timeout=max(30, min(300, len(text) // 8)),
        check=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(f"Windows speech failed: {detail}")


async def GenerateSpeechFile(text) -> str:
    global _deepgram_unavailable, _elevenlabs_unavailable, _edge_tts_unavailable
    if TTS_PROVIDER in ("deepgram", "aura") and not _deepgram_unavailable:
        print(f"[TTS] Provider selected: Deepgram Aura ({DEEPGRAM_TTS_MODEL}).")
        try:
            if DeepgramTextToAudioFile(text):
                return "file"
        except Exception as e:
            print(f"[TTS] Deepgram Aura failed: {e}. Falling back to other speech providers.")
            if isinstance(e, requests.HTTPError) and e.response is not None and e.response.status_code in (401, 402, 403, 404):
                _deepgram_unavailable = True

    if TTS_PROVIDER in ("elevenlabs", "eleven", "11labs") and not _elevenlabs_unavailable:
        print(f"[TTS] Provider selected: {TTS_PROVIDER}. Using ElevenLabs voice: {ELEVENLABS_VOICE_ID}")
        try:
            if ElevenLabsTextToAudioFile(text):
                return "file"
        except Exception as e:
            print(f"[TTS] ElevenLabs failed: {e}. Falling back to Edge TTS.")
            if isinstance(e, requests.HTTPError) and e.response is not None and e.response.status_code in (401, 402, 403, 404):
                _elevenlabs_unavailable = True

    if not _edge_tts_unavailable:
        print(f"[TTS] Using Edge TTS voice: {AssistantVoice}")
        try:
            await TextToAudioFile(text)
            return "file"
        except Exception as edge_error:
            print(f"[TTS] Edge TTS failed: {edge_error}. Falling back to Windows speech.")
            if "403" in str(edge_error) or "401" in str(edge_error):
                _edge_tts_unavailable = True

    if os.name == "nt":
        WindowsSystemSpeech(text)
        print(f"[TTS] Spoke using Windows voice: {WINDOWS_TTS_VOICE}")
        return "system"
    raise RuntimeError("No speech provider is available on this platform.")


def TTS(Text, func=lambda r=None: True):
    while True:
        try:
            if pygame.mixer.get_init():
                pygame.mixer.music.stop()
                try:
                    pygame.mixer.music.unload()
                except Exception:
                    pass
            output_type = asyncio.run(GenerateSpeechFile(Text))
            if output_type == "system":
                return True

            if not pygame.mixer.get_init():
                pygame.mixer.pre_init(44100, -16, 2, 512)
                pygame.mixer.init()

            pygame.mixer.music.load(SPEECH_FILE_PATH)
            pygame.mixer.music.play()

            while pygame.mixer.music.get_busy():
                if func() == False:
                    break
                pygame.time.Clock().tick(10)

            return True

        except Exception as e:
            print(f"Error in TTS: {e}")
            return False

        finally:
            try:
                should_continue = func(False)
                if should_continue is False and pygame.mixer.get_init():
                    pygame.mixer.music.stop()
            except Exception as e:
                print(f"Error in finally block: {e}")


def _split_text_for_speech(text, max_chars=900):
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks = []
    current = ""

    for sentence in sentences:
        if not sentence:
            continue
        if len(sentence) > max_chars:
            if current:
                chunks.append(current.strip())
                current = ""
            for i in range(0, len(sentence), max_chars):
                chunks.append(sentence[i:i + max_chars].strip())
            continue
        if len(current) + len(sentence) + 1 > max_chars:
            chunks.append(current.strip())
            current = sentence
        else:
            current = f"{current} {sentence}".strip()

    if current:
        chunks.append(current.strip())
    return chunks


def _clean_text_for_speech(text):
    text = str(text).strip()
    text = text.replace("```", "")
    text = re.sub(r"\s+", " ", text)
    return text


def TextToSpeech(Text, func=lambda r=None: True):
    text = _clean_text_for_speech(Text)
    if not text:
        return True

    max_total_chars = int(os.getenv("TTS_MAX_CHARS", "1200"))
    if len(text) > max_total_chars:
        text = text[:max_total_chars].rsplit(" ", 1)[0]
        text += ". The complete answer is visible on the chat screen."

    for chunk in _split_text_for_speech(text):
        if not TTS(chunk, func):
            return False

    return True


if __name__ == "__main__":
    while True:
        user_input = input("Enter the text: ")
        if user_input.lower() in ['exit', 'quit']:
            break
        TextToSpeech(user_input)
