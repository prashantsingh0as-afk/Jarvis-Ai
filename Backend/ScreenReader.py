import os
import base64
import threading
import time
from PIL import ImageGrab
from dotenv import load_dotenv
from groq import Groq

load_dotenv(override=True)

Username = os.getenv("Username", "User")
Assistantname = os.getenv("Assistantname", "Max")

GROQ_KEYS = [
    os.getenv("GROQ_API_KEY_1"),
    os.getenv("GROQ_API_KEY_2"),
    os.getenv("GROQ_API_KEY_3"),
    os.getenv("GROQ_API_KEY_4"),
]
GROQ_KEYS = [k for k in GROQ_KEYS if k]
current_key_index = 0

def get_client():
    return Groq(api_key=GROQ_KEYS[current_key_index])

def rotate_key():
    global current_key_index
    current_key_index = (current_key_index + 1) % len(GROQ_KEYS)


# ----------------------------
# Screenshot le aur save karo
# ----------------------------
def take_screenshot(path="Data/screenshot.png"):
    try:
        os.makedirs("Data", exist_ok=True)
        screenshot = ImageGrab.grab()
        screenshot.save(path)
        print(f"[ScreenReader] Screenshot saved: {path}")
        return path
    except Exception as e:
        print(f"[ScreenReader] Screenshot error: {e}")
        return None


# ----------------------------
# Image ko base64 mein convert karo
# ----------------------------
def image_to_base64(image_path):
    try:
        with open(image_path, "rb") as f:
            return base64.b64encode(f.read()).decode("utf-8")
    except Exception as e:
        print(f"[ScreenReader] Base64 error: {e}")
        return None


# ----------------------------
# Screenshot analyze karo — Groq Vision
# ----------------------------
def analyze_screenshot(query="What do you see on my screen?", screenshot_path=None):
    try:
        if not screenshot_path:
            screenshot_path = take_screenshot()

        if not screenshot_path:
            return "Could not take screenshot."

        image_data = image_to_base64(screenshot_path)
        if not image_data:
            return "Could not process screenshot."

        tries = 0
        while tries < len(GROQ_KEYS):
            try:
                client = get_client()
                response = client.chat.completions.create(
                    model="meta-llama/llama-4-scout-17b-16e-instruct",
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:image/png;base64,{image_data}"
                                    }
                                },
                                {
                                    "type": "text",
                                    "text": f"{query}"
                                }
                            ]
                        }
                    ],
                    max_tokens=1024,
                )
                return response.choices[0].message.content.strip()
            except Exception as e:
                error_str = str(e)
                if "rate_limit" in error_str.lower() or "429" in error_str:
                    rotate_key()
                    tries += 1
                else:
                    print(f"[ScreenReader] Groq error: {e}")
                    return f"Error analyzing screen: {e}"

        return "Error: All keys exhausted."

    except Exception as e:
        print(f"[ScreenReader] Error: {e}")
        return f"Error: {e}"


# ----------------------------
# Live Screen Monitor
# ----------------------------
live_monitoring = False
live_thread = None
last_analysis = ""


def live_screen_loop(callback=None, interval=10):
    """Har interval seconds mein screen analyze karo"""
    global live_monitoring, last_analysis

    print("[ScreenReader] Live monitoring started!")
    while live_monitoring:
        try:
            path = take_screenshot()
            if path:
                analysis = analyze_screenshot(
                    "Briefly describe what's happening on screen in one sentence.",
                    path
                )
                if analysis and analysis != last_analysis:
                    last_analysis = analysis
                    print(f"[ScreenReader] Screen: {analysis}")
                    if callback:
                        callback(analysis)
        except Exception as e:
            print(f"[ScreenReader] Live error: {e}")

        time.sleep(interval)

    print("[ScreenReader] Live monitoring stopped!")


def start_live_monitoring(callback=None, interval=10):
    global live_monitoring, live_thread
    if not live_monitoring:
        live_monitoring = True
        live_thread = threading.Thread(
            target=live_screen_loop,
            args=(callback, interval),
            daemon=True
        )
        live_thread.start()


def stop_live_monitoring():
    global live_monitoring
    live_monitoring = False


# ----------------------------
# Query Handler
# ----------------------------
def HandleScreenReader(query):
    query_lower = query.lower()

    # Screenshot leke analyze karo
    if any(w in query_lower for w in [
        "what's on my screen", "what is on my screen",
        "read my screen", "look at my screen",
        "screen pe kya hai", "screen dekho",
        "what do you see", "analyze my screen",
        "screen mein kya hai", "check my screen",
        "what's this", "explain this", "what is this error",
        "help me with this", "screen read karo"
    ]):
        print("[ScreenReader] Taking screenshot...")
        path = take_screenshot()
        if path:
            # Query ko screen context ke saath pass karo
            screen_query = f"{Username} is asking: {query}. Please analyze the screen and help them."
            result = analyze_screenshot(screen_query, path)
            return result
        return "Could not take screenshot."

    # Live monitoring start
    if any(w in query_lower for w in [
        "start monitoring", "live screen", "watch my screen",
        "screen monitor karo", "screen watch karo"
    ]):
        start_live_monitoring()
        return "Live screen monitoring started! I'll keep an eye on your screen."

    # Live monitoring stop
    if any(w in query_lower for w in [
        "stop monitoring", "stop watching", "band karo monitoring",
        "screen monitor band"
    ]):
        stop_live_monitoring()
        return "Live screen monitoring stopped!"

    return None


if __name__ == "__main__":
    print("Testing ScreenReader...")
    result = analyze_screenshot("What do you see on my screen?")
    print(f"Result: {result}")
