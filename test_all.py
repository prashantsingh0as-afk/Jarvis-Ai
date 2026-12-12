"""
test_all.py

Isko apne project ke MAIN folder mein rakho (jahan Main.py hai), phir run karo:
    python test_all.py

Ye har cheez ko step-by-step test karega aur PASS/FAIL bolke batayega ki
kaunsi cheez kaam kar rahi hai aur kaunsi nahi. Agar kuch FAIL ho, wahi
message copy karke bhej dena — seedha samajh aa jayega kya toot raha hai.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def line():
    print("-" * 60)


def step(name):
    print("\n" + "=" * 60)
    print(f"TEST: {name}")
    print("=" * 60)


def ok(msg):
    print(f"  [PASS] {msg}")


def fail(msg):
    print(f"  [FAIL] {msg}")


def warn(msg):
    print(f"  [SKIP] {msg}")


results = {}


# ----------------------------------------------------------
step("1. .env keys check")
# ----------------------------------------------------------
from dotenv import load_dotenv
load_dotenv(override=True)

keys_needed = {
    "GROQ_API_KEY_1": "Chatbot + Whisper ke liye zaroori",
    "WEATHER_API_KEY": "Weather ke liye",
    "ALPHAVANTAGE_API_KEY": "Stock price ke liye",
    "SERPER_API_KEY": "Fast search ke liye",
    "FOURSQUARE_API_KEY": "Restaurant/place data ke liye",
}
for key, why in keys_needed.items():
    value = os.getenv(key)
    if value:
        ok(f"{key} mila")
    else:
        fail(f"{key} .env mein nahi hai — {why}")


# ----------------------------------------------------------
step("2. Files import ho rahi hain ya nahi")
# ----------------------------------------------------------
import_map = {
    "RealtimeSearchEngine": "RealtimeSearchEngine",
    "SpeechToText": "SpeechToText",
    "VoiceEmotion": "VoiceEmotion",
}
modules = {}
for label, filename in import_map.items():
    try:
        mod = __import__(filename)
        modules[label] = mod
        ok(f"{filename}.py sahi se import hui")
    except Exception as e:
        fail(f"{filename}.py import karte waqt error: {e}")
        modules[label] = None


# ----------------------------------------------------------
step("3. Weather check")
# ----------------------------------------------------------
rse = modules.get("RealtimeSearchEngine")
if rse:
    try:
        weather = rse.GetLiveWeather("Lucknow")
        if weather:
            ok("Weather data mil gaya:")
            print(weather)
        else:
            fail("Weather None aaya — WEATHER_API_KEY check karo")
    except Exception as e:
        fail(f"Weather test mein error: {e}")
else:
    warn("RealtimeSearchEngine load nahi hui, weather test skip")


# ----------------------------------------------------------
step("4. Stock check")
# ----------------------------------------------------------
if rse:
    try:
        symbol = rse.GetStockSymbol("reliance ka share price kya hai")
        if symbol:
            stock = rse.GetLiveStock(symbol)
            if stock:
                ok(f"Stock data mil gaya ({symbol}):")
                print(stock)
            else:
                fail("Stock None aaya — ALPHAVANTAGE_API_KEY ya rate-limit check karo (free plan = 25/din)")
        else:
            fail("Symbol match nahi hua test query se")
    except Exception as e:
        fail(f"Stock test mein error: {e}")
else:
    warn("RealtimeSearchEngine load nahi hui, stock test skip")


# ----------------------------------------------------------
step("5. Search backends (Serper / Google / DuckDuckGo)")
# ----------------------------------------------------------
if rse:
    try:
        variants = rse.SearchQueryVariants("current weather in Lucknow")
        sources = rse._multi_source_search(variants[0], variants)
        names = [name for name, _ in sources]
        if sources:
            ok(f"{len(sources)} source(s) se result mila: {names}")
        else:
            fail("Koi bhi search source result nahi de raha — internet/keys check karo")
        note = rse._verification_note(sources)
        print(f"  -> {note}")
    except Exception as e:
        fail(f"Search test mein error: {e}")
else:
    warn("RealtimeSearchEngine load nahi hui, search test skip")


# ----------------------------------------------------------
step("6. Places (Foursquare) check")
# ----------------------------------------------------------
if rse:
    if not os.getenv("FOURSQUARE_API_KEY"):
        warn("FOURSQUARE_API_KEY nahi hai, places test skip")
    else:
        try:
            places = rse._foursquare_places_search("restaurants", lat=26.8467, lon=80.9462)
            if places:
                ok(f"{len(places)} jagah mili:")
                print(rse._format_places_results("restaurants near Lucknow", places))
            else:
                fail("Koi places nahi mile — FOURSQUARE_API_KEY galat ho sakti hai")
        except Exception as e:
            fail(f"Places test mein error: {e}")
else:
    warn("RealtimeSearchEngine load nahi hui, places test skip")


# ----------------------------------------------------------
step("7. Microphone se recording (SpeechToText)")
# ----------------------------------------------------------
stt = modules.get("SpeechToText")
audio_captured = None
if stt:
    try:
        input("  Enter dabao, phir 2-3 second bolo (jaise 'testing one two three')...")
        audio_captured = stt.record_until_silence()
        if audio_captured is not None and len(audio_captured) > 0:
            ok(f"Recording ho gayi ({len(audio_captured)} samples)")
        else:
            fail("Recording khaali aayi — mic device sahi hai check karo")
    except Exception as e:
        fail(f"Recording mein error: {e}")
else:
    warn("SpeechToText load nahi hui, recording test skip")


# ----------------------------------------------------------
step("8. Whisper se transcription (Groq)")
# ----------------------------------------------------------
if stt and audio_captured is not None and len(audio_captured) > 0:
    try:
        text = stt.transcribe(audio_captured)
        if text:
            ok(f"Transcription mila: {text!r}")
        else:
            fail("Transcription khaali aaya — GROQ_API_KEY ya audio quality check karo")
    except Exception as e:
        fail(f"Transcription mein error: {e}")
else:
    warn("Audio nahi mila pichhle step se, transcription test skip")


# ----------------------------------------------------------
step("9. Voice Emotion detection")
# ----------------------------------------------------------
ve = modules.get("VoiceEmotion")
if ve and audio_captured is not None and len(audio_captured) > 0:
    try:
        emotion = ve.analyze_and_store(audio_captured, sample_rate=stt.SAMPLE_RATE)
        ok(f"Emotion detect hua: {emotion}")
        current = ve.get_current_emotion()
        if current == emotion:
            ok("get_current_emotion() bhi sahi value de raha hai — Chatbot isko use kar payega")
        else:
            fail(f"get_current_emotion() ne '{current}' diya, expected '{emotion}' tha")
    except Exception as e:
        fail(f"Emotion test mein error: {e}")
else:
    warn("Audio nahi mila ya VoiceEmotion load nahi hui, emotion test skip")


# ----------------------------------------------------------
step("10. Chatbot (Groq LLM) check")
# ----------------------------------------------------------
try:
    from Backend.Chatbot import ChatBot
except ImportError:
    try:
        from Chatbot import ChatBot
    except ImportError:
        ChatBot = None

if ChatBot:
    try:
        reply = ChatBot("Hi, are you working?")
        if reply and not str(reply).lower().startswith("error"):
            ok(f"Chatbot ne reply diya: {reply[:100]}...")
        else:
            fail(f"Chatbot ne error diya: {reply}")
    except Exception as e:
        fail(f"Chatbot test mein error: {e}")
else:
    fail("Chatbot.py import nahi ho payi — path check karo")


line()
print("\nSAB TEST HO GAYE. Upar jahan jahan [FAIL] dikha, wahi cheez pehle theek karni hai.")
print("Agar sab [PASS] hai, matlab poora pipeline kaam kar raha hai — Main.py chala sakte ho.\n")