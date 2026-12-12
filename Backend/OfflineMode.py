import os
import re
import datetime
import subprocess
import threading
from dotenv import load_dotenv

load_dotenv(override=True)
Assistantname = os.getenv("Assistantname", "Max")
Username      = os.getenv("Username", "User")

# ----------------------------
# Offline QnA Knowledge Base
# ----------------------------
OFFLINE_QNA = {
    # Greetings
    "hello":               f"Hey {Username}! I'm here. What do you need?",
    "hi":                  f"Hi {Username}! How can I help?",
    "how are you":         f"I'm running perfectly! Ready to help you, {Username}.",
    "good morning":        f"Good morning {Username}! Hope you have a great day ahead.",
    "good night":          f"Good night {Username}! Rest well.",
    "bye":                 f"Goodbye {Username}! See you soon.",
    "who are you":         f"I am {Assistantname}, your personal AI assistant made by {Username}.",
    "what is your name":   f"My name is {Assistantname}.",
    "what can you do":     f"I can answer questions, solve math, open apps, set reminders, search the web, and much more!",
    "thank you":           f"You're welcome, {Username}! Always here for you.",
    "thanks":              f"Anytime, {Username}!",

    # General facts
    "what is ai":          "AI stands for Artificial Intelligence — machines that simulate human thinking and learning.",
    "what is python":      "Python is a high-level, easy-to-learn programming language widely used in AI, web development, and automation.",
    "what is machine learning": "Machine Learning is a subset of AI where systems learn from data to make decisions without being explicitly programmed.",
    "what is deep learning": "Deep Learning uses neural networks with many layers to learn complex patterns from large amounts of data.",
    "capital of india":    "The capital of India is New Delhi.",
    "capital of usa":      "The capital of the USA is Washington D.C.",
    "capital of uk":       "The capital of the UK is London.",
    "what is the speed of light": "The speed of light is approximately 3 × 10⁸ meters per second (299,792,458 m/s).",
    "what is gravity":     "Gravity is the force that attracts two masses toward each other. On Earth, g ≈ 9.8 m/s².",
    "who invented computer": "Charles Babbage is considered the father of the computer, having designed the Analytical Engine in the 1830s.",
    "who invented internet": "The internet was developed by ARPANET in the late 1960s. Tim Berners-Lee invented the World Wide Web in 1989.",
    "what is newton first law": "Newton's First Law: An object at rest stays at rest and an object in motion stays in motion unless acted upon by an external force.",
    "what is newton second law": "Newton's Second Law: Force = Mass × Acceleration (F = ma).",
    "what is newton third law": "Newton's Third Law: For every action, there is an equal and opposite reaction.",
    "what is photosynthesis": "Photosynthesis is the process by which plants use sunlight, water, and CO₂ to produce glucose and oxygen.",

    # Time/Date (handled dynamically below)
    "what time is it":     "__TIME__",
    "what is the time":    "__TIME__",
    "what is today date":  "__DATE__",
    "what is the date":    "__DATE__",
    "what day is today":   "__DAY__",
}


def match_offline_qna(query: str) -> str | None:
    """
    Fuzzy match user query against offline QnA.
    Returns answer string or None if no match.
    """
    q = query.lower().strip().rstrip("?.,!")

    # Direct match first
    if q in OFFLINE_QNA:
        answer = OFFLINE_QNA[q]
    else:
        # Partial match — check if query contains a known key
        answer = None
        for key, val in OFFLINE_QNA.items():
            if key in q or q in key:
                answer = val
                break

    if answer is None:
        return None

    # Dynamic replacements
    now = datetime.datetime.now()
    if answer == "__TIME__":
        return f"The current time is {now.strftime('%I:%M %p')}."
    elif answer == "__DATE__":
        return f"Today's date is {now.strftime('%d %B %Y')}."
    elif answer == "__DAY__":
        return f"Today is {now.strftime('%A')}."

    return answer


# ----------------------------
# Offline Math Engine
# ----------------------------
def offline_math(query: str) -> str | None:
    """
    Handles basic arithmetic and simple expressions offline using sympy.
    Returns result string or None.
    """
    try:
        from sympy import sympify, solve, symbols, diff, integrate, simplify, SympifyError
        from sympy.parsing.sympy_parser import parse_expr, standard_transformations, implicit_multiplication_application

        q = query.lower().strip()
        math_triggers = [
            "calculate", "solve", "compute", "evaluate", "simplify",
            "integrate", "differentiate", "derivative", "integral", "factor",
            "expand", "matrix", "determinant", "limit"
        ]
        if not any(trigger in q for trigger in math_triggers) and not re.search(r"\d|[\+\-\*/\^=()]", q):
            return None

        transformations = standard_transformations + (implicit_multiplication_application,)

        # Extract math expression from query
        # Remove natural language words
        stopwords = [
            "calculate", "solve", "what is", "what's", "find", "compute",
            "evaluate", "simplify", "the value of", "answer of", "result of",
            "integrate", "differentiate", "derivative of", "integral of"
        ]
        expr_str = q
        for word in stopwords:
            expr_str = expr_str.replace(word, "")
        expr_str = expr_str.strip()

        if not expr_str:
            return None

        # Differentiation
        if "diff" in q or "derivative" in q or "differentiate" in q:
            x = symbols("x")
            # Extract expression after keyword
            for kw in ["derivative of", "differentiate", "diff of", "diff"]:
                if kw in expr_str:
                    expr_str = expr_str.split(kw)[-1].strip()
                    break
            expr = parse_expr(expr_str, transformations=transformations)
            result = diff(expr, x)
            return f"d/dx ({expr}) = {result}"

        # Integration
        if "integral" in q or "integrate" in q:
            x = symbols("x")
            for kw in ["integral of", "integrate"]:
                if kw in expr_str:
                    expr_str = expr_str.split(kw)[-1].strip()
                    break
            expr = parse_expr(expr_str, transformations=transformations)
            result = integrate(expr, x)
            return f"∫({expr}) dx = {result} + C"

        # Simplification
        if "simplify" in q:
            expr = parse_expr(expr_str, transformations=transformations)
            result = simplify(expr)
            return f"Simplified: {result}"

        # General arithmetic/expression
        expr = parse_expr(expr_str, transformations=transformations)
        result = sympify(expr)
        numeric = float(result.evalf()) if result.is_number else None

        if numeric is not None:
            if numeric == int(numeric):
                return f"Answer: {int(numeric)}"
            else:
                return f"Answer: {numeric:.6f}".rstrip("0").rstrip(".")
        else:
            return f"Result: {result}"

    except Exception as e:
        return None


# ----------------------------
# Offline Automation
# ----------------------------
OFFLINE_APPS = {
    "notepad":     "notepad.exe",
    "calculator":  "calc.exe",
    "paint":       "mspaint.exe",
    "task manager":"taskmgr.exe",
    "file explorer":"explorer.exe",
    "cmd":         "cmd.exe",
    "command prompt": "cmd.exe",
    "browser":     "start chrome",
    "chrome":      "start chrome",
    "edge":        "start msedge",
    "firefox":     "start firefox",
    "vlc":         "vlc",
    "spotify":     "spotify",
    "word":        "winword.exe",
    "excel":       "excel.exe",
    "powerpoint":  "powerpnt.exe",
}

def offline_automation(query: str) -> str | None:
    """
    Handles open/close app commands offline.
    Returns response string or None.
    """
    q = query.lower().strip()

    # OPEN commands
    if any(w in q for w in ["open", "launch", "start", "run"]):
        for app_name, app_cmd in OFFLINE_APPS.items():
            if app_name in q:
                try:
                    subprocess.Popen(app_cmd, shell=True)
                    return f"Opening {app_name.title()} for you, {Username}!"
                except Exception as e:
                    return f"Couldn't open {app_name}: {e}"

    # CLOSE commands
    if any(w in q for w in ["close", "shut", "kill", "exit"]):
        for app_name in OFFLINE_APPS.keys():
            if app_name in q:
                try:
                    # Try taskkill
                    exe = OFFLINE_APPS[app_name].replace("start ", "").replace(".exe", "")
                    subprocess.Popen(f"taskkill /f /im {exe}.exe", shell=True)
                    return f"Closed {app_name.title()}."
                except Exception as e:
                    return f"Couldn't close {app_name}: {e}"

    return None


# ----------------------------
# Offline Reminder Handler
# ----------------------------
def offline_reminder(query: str) -> str | None:
    """
    Detects reminder intent and saves to LongTermMemory.
    Patterns: 'remind me to X at Y' / 'set reminder for X at Y'
    """
    try:
        from Backend.LongTermMemory import add_reminder
    except ImportError:
        try:
            from LongTermMemory import add_reminder
        except ImportError:
            return None

    q = query.lower().strip()

    if not any(w in q for w in ["remind", "reminder", "alert", "notify"]):
        return None

    # Extract task and time using regex
    # Pattern: remind me to <task> at <time>
    patterns = [
        r"remind me to (.+?) at (.+)",
        r"remind me about (.+?) at (.+)",
        r"set reminder for (.+?) at (.+)",
        r"remind me (.+?) at (.+)",
        r"reminder (.+?) at (.+)",
    ]

    for pattern in patterns:
        match = re.search(pattern, q)
        if match:
            task     = match.group(1).strip()
            time_str = match.group(2).strip()

            # Try to parse time
            remind_at = parse_time(time_str)
            add_reminder(task, remind_at)
            return f"Got it! I'll remind you to {task} at {remind_at}, {Username}."

    # No time found — just save with raw string
    if "remind me to" in q:
        task = q.split("remind me to")[-1].strip()
        add_reminder(task, "unspecified")
        return f"Reminder saved: '{task}'. You didn't specify a time though — when should I remind you?"

    return f"I'll set that reminder. Can you tell me the exact time?"


def parse_time(time_str: str) -> str:
    """
    Converts natural time strings to 'YYYY-MM-DD HH:MM' format.
    Handles: '5pm', '17:00', 'tomorrow 9am', 'in 2 hours' etc.
    """
    now = datetime.datetime.now()
    time_str = time_str.lower().strip()

    try:
        # Handle 'in X hours/minutes'
        m = re.search(r"in (\d+) hour", time_str)
        if m:
            dt = now + datetime.timedelta(hours=int(m.group(1)))
            return dt.strftime("%Y-%m-%d %H:%M")

        m = re.search(r"in (\d+) min", time_str)
        if m:
            dt = now + datetime.timedelta(minutes=int(m.group(1)))
            return dt.strftime("%Y-%m-%d %H:%M")

        # Handle 'tomorrow HH:MM' or 'tomorrow Xam/pm'
        date_part = now.date()
        if "tomorrow" in time_str:
            date_part = (now + datetime.timedelta(days=1)).date()
            time_str  = time_str.replace("tomorrow", "").strip()

        # Parse time like '5pm', '5:30pm', '17:00'
        time_str = time_str.replace(" ", "")
        for fmt in ["%I%p", "%I:%M%p", "%H:%M", "%H"]:
            try:
                t = datetime.datetime.strptime(time_str.upper(), fmt)
                dt = datetime.datetime.combine(date_part, t.time())
                return dt.strftime("%Y-%m-%d %H:%M")
            except ValueError:
                continue

    except Exception:
        pass

    return time_str  # Return as-is if can't parse


# ----------------------------
# Reminder Checker (background thread)
# ----------------------------
_reminder_thread_started = False

def start_reminder_checker(tts_callback=None):
    """
    Starts a background thread that checks for due reminders every 30 seconds.
    tts_callback: function(text) to speak the reminder aloud
    """
    global _reminder_thread_started
    if _reminder_thread_started:
        return
    _reminder_thread_started = True

    def _check():
        while True:
            try:
                from Backend.LongTermMemory import get_due_reminders, mark_reminder_done
            except ImportError:
                try:
                    from LongTermMemory import get_due_reminders, mark_reminder_done
                except ImportError:
                    break

            due = get_due_reminders()
            for reminder in due:
                msg = f"Reminder, {Username}: {reminder['task']}"
                print(f"[Reminder] {msg}")
                if tts_callback:
                    tts_callback(msg)
                mark_reminder_done(reminder["id"])

            import time
            time.sleep(30)

    t = threading.Thread(target=_check, daemon=True)
    t.start()
    print("[OfflineMode] Reminder checker started.")


# ----------------------------
# Master Offline Handler
# ----------------------------
def handle_offline(query: str) -> str | None:
    """
    Main entry point. Try each offline handler in order.
    Returns answer string or None (meaning: go online).
    """

    # 1. Automation (open/close apps)
    result = offline_automation(query)
    if result:
        return result

    # 2. Reminders
    result = offline_reminder(query)
    if result:
        return result

    # 3. QnA
    result = match_offline_qna(query)
    if result:
        return result

    # 4. Math
    result = offline_math(query)
    if result:
        return result

    return None


# ----------------------------
# Test
# ----------------------------
if __name__ == "__main__":
    test_queries = [
        "What time is it",
        "Calculate 25 * 48 + 100",
        "Differentiate x**3 + 2x",
        "Open notepad",
        "Remind me to study physics at 5pm",
        "What is photosynthesis",
        "Good morning",
        "Who are you",
    ]
    for q in test_queries:
        result = handle_offline(q)
        print(f"Q: {q}\nA: {result or '(No offline answer — go online)'}\n")
