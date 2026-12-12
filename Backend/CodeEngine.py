import os
import sys
import subprocess
import tempfile
import threading
from groq import Groq
from dotenv import load_dotenv
from Backend.GroqConfig import GROQ_MODEL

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
# Code Generate karo
# ----------------------------
def generate_code(query, language="python"):
    tries = 0
    while tries < len(GROQ_KEYS):
        try:
            client = get_client()
            response = client.chat.completions.create(
                
                model=GROQ_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": f"""You are an expert {language} programmer.
Write clean, working, well-commented code.
Return ONLY the code — no explanation, no markdown, no backticks.
Just pure code that can be directly executed."""
                    },
                    {
                        "role": "user",
                        "content": f"Write {language} code for: {query}"
                    }
                ],
                max_tokens=2048,
                temperature=0.2,
            )
            code = response.choices[0].message.content.strip()
            code = code.replace("```python", "").replace("```", "").strip()
            return code
        except Exception as e:
            error_str = str(e)
            if "rate_limit" in error_str.lower() or "429" in error_str:
                rotate_key()
                tries += 1
            else:
                return f"Error generating code: {e}"
    return "Error: All keys exhausted."


# ----------------------------
# Code Execute karo
# ----------------------------
def execute_code(code, language="python", timeout=10):
    try:
        if language == "python":
            with tempfile.NamedTemporaryFile(
                mode='w',
                suffix='.py',
                delete=False,
                encoding='utf-8'
            ) as f:
                f.write(code)
                temp_file = f.name

            try:
                result = subprocess.run(
                    [sys.executable, temp_file],
                    capture_output=True,
                    text=True,
                    timeout=timeout
                )
                output = result.stdout.strip()
                error = result.stderr.strip()

                if error:
                    return f"Output:\n{output}\n\nError:\n{error}" if output else f"Error:\n{error}"
                return f"Output:\n{output}" if output else "Code executed successfully with no output."

            finally:
                os.unlink(temp_file)

        else:
            return f"Execution for {language} not supported yet."

    except subprocess.TimeoutExpired:
        return "Error: Code execution timed out (10 seconds limit)."
    except Exception as e:
        return f"Execution error: {e}"


# ----------------------------
# Code Debug karo
# ----------------------------
def debug_code(code, error_message):
    tries = 0
    while tries < len(GROQ_KEYS):
        try:
            client = get_client()
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": """You are an expert debugger.
Analyze the code and error, find the bug and fix it.
Return ONLY the fixed code — no explanation, no markdown, no backticks."""
                    },
                    {
                        "role": "user",
                        "content": f"Fix this code:\n{code}\n\nError:\n{error_message}"
                    }
                ],
                max_tokens=2048,
                temperature=0.2,
            )
            fixed = response.choices[0].message.content.strip()
            fixed = fixed.replace("```python", "").replace("```", "").strip()
            return fixed
        except Exception as e:
            error_str = str(e)
            if "rate_limit" in error_str.lower() or "429" in error_str:
                rotate_key()
                tries += 1
            else:
                return None
    return None


# ----------------------------
# Code Explain karo
# ----------------------------
def explain_code(code):
    tries = 0
    while tries < len(GROQ_KEYS):
        try:
            client = get_client()
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": """You are an expert code explainer.
Explain the code clearly and concisely.
Use simple language that a student can understand.
Break it down step by step."""
                    },
                    {
                        "role": "user",
                        "content": f"Explain this code:\n{code}"
                    }
                ],
                max_tokens=1024,
                temperature=0.3,
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            error_str = str(e)
            if "rate_limit" in error_str.lower() or "429" in error_str:
                rotate_key()
                tries += 1
            else:
                return None
    return None


# ----------------------------
# Save code to file
# ----------------------------
def save_code(code, filename=None, language="python"):
    try:
        os.makedirs("Data/Code", exist_ok=True)
        if not filename:
            import time
            extensions = {
                "python": "py",
                "javascript": "js",
                "cpp": "cpp",
                "java": "java",
                "html": "html",
            }
            ext = extensions.get(language, "txt")
            filename = f"code_{int(time.time())}.{ext}"
        filepath = f"Data/Code/{filename}"
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(code)
        print(f"[CodeEngine] Code saved: {filepath}")
        return filepath
    except Exception as e:
        return None


# ----------------------------
# Screen Error Fix
# ----------------------------
def FixScreenError():
    """Screen pe jo error hai use automatically fix karo"""
    try:
        from Backend.ScreenReader import take_screenshot, analyze_screenshot

        print("[CodeEngine] Taking screenshot to find error...")
        path = take_screenshot()

        error_analysis = analyze_screenshot(
            "Look at this screen carefully. If there is any code error, exception, or bug visible, extract the exact error message and the code. Return ONLY the error message and problematic code, nothing else.",
            path
        )

        if not error_analysis or "no error" in error_analysis.lower():
            return "No errors found on screen!"

        print(f"[CodeEngine] Error found: {error_analysis}")

        fixed = debug_code("", error_analysis)
        if fixed:
            filepath = save_code(fixed, f"fixed_code.py")
            if filepath:
                subprocess.Popen(['notepad.exe', filepath])
            return f"Found error on screen!\n\nError:\n{error_analysis}\n\nFixed Code:\n{fixed}"

        return f"Found error:\n{error_analysis}\n\nCould not auto-fix — please check manually."

    except Exception as e:
        return f"Error: {e}"


# ----------------------------
# Query Handler
# ----------------------------
def HandleCodeEngine(query):
    query_lower = query.lower()

    language = "python"
    if "javascript" in query_lower or "js" in query_lower:
        language = "javascript"
    elif "c++" in query_lower or "cpp" in query_lower:
        language = "cpp"
    elif "java " in query_lower:
        language = "java"
    elif "html" in query_lower:
        language = "html"

    # Code likhne ki request
    if any(w in query_lower for w in [
        "write code", "create code", "make code", "code likho",
        "write a program", "create a program", "make a program",
        "write a script", "code banao", "program banao",
        "write a function", "create a function", "make me a program",
        "build a program", "python program", "javascript program"
    ]):
        task = query.strip()
        prefixes = [
            "write code", "create code", "make code", "code likho",
            "write a program", "create a program", "make a program",
            "write a script", "code banao", "program banao",
            "write a function", "create a function", "make me a program",
            "build a program"
        ]
        for prefix in prefixes:
            if task.lower().startswith(prefix):
                task = task[len(prefix):].strip()
                break
        for prefix in [f"in {language}", f"{language} code", f"{language} program", "for", "to"]:
            if task.lower().startswith(prefix):
                task = task[len(prefix):].strip()
        task = task.strip()
        if not task:
            task = query.strip()

        print(f"[CodeEngine] Generating {language} code for: {task}")
        code = generate_code(task, language)

        filepath = save_code(code, language=language)

        if filepath:
            subprocess.Popen(['notepad.exe', filepath])

        return f"Here's the {language} code:\n\n{code}"

    # Code run karne ki request
    if any(w in query_lower for w in [
        "run code", "execute code", "run this", "execute this",
        "code run karo", "chalao code", "execute", "run the code"
    ]):
        inline_code = ""
        for marker in [":", "\n"]:
            if marker in query:
                candidate = query.split(marker, 1)[1].strip()
                if candidate:
                    inline_code = candidate
                    break
        if inline_code:
            result = execute_code(inline_code)
            return f"Code execution result:\n{result}"

        code_dir = "Data/Code"
        if os.path.exists(code_dir):
            runnable_suffixes = {
                "python": (".py",),
                "javascript": (".js",),
                "html": (".html", ".htm"),
                "cpp": (".cpp", ".cc", ".cxx"),
                "java": (".java",),
            }
            suffixes = runnable_suffixes.get(language, (".py",))
            files = sorted(
                (
                    os.path.join(code_dir, f)
                    for f in os.listdir(code_dir)
                    if f.lower().endswith(suffixes)
                ),
                key=os.path.getmtime
            )
            if files:
                latest = files[-1]
                with open(latest, "r", encoding="utf-8") as f:
                    code = f.read()
                print(f"[CodeEngine] Running: {latest}")
                result = execute_code(code)
                return f"Code execution result:\n{result}"
        return "No code found to run. Please write code first!"

    # Code explain karne ki request
    if any(w in query_lower for w in [
        "explain code", "explain this code", "what does this code do",
        "code explain karo", "code samjhao"
    ]):
        code_dir = "Data/Code"
        if os.path.exists(code_dir):
            files = sorted(os.listdir(code_dir))
            if files:
                latest = os.path.join(code_dir, files[-1])
                with open(latest, "r", encoding="utf-8") as f:
                    code = f.read()
                return explain_code(code)
        return "No code found to explain."

    # Screen error fix karo
    if any(w in query_lower for w in [
        "fix screen error", "error fix karo", "screen pe error hai",
        "fix this error", "debug screen", "screen ka error"
    ]):
        return FixScreenError()

    return None
