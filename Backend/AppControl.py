"""
AppControl.py

Advanced application control with mouse, keyboard, and window management.
Allows opening apps and performing automated tasks within them.
"""

import subprocess
import time
import keyboard
import pyautogui
import psutil
import json
import sys
import threading
import re
import os
from pathlib import Path


_appopener_lock = threading.Lock()
_appopener_functions = None


def _appopener_data_dirs():
    """Return likely AppOpener data locations without importing the package."""
    locations = []
    prefixes = (sys.prefix, getattr(sys, "base_prefix", sys.prefix))
    for prefix in prefixes:
        locations.append(Path(prefix) / "Lib" / "site-packages" / "AppOpener" / "Data")

    try:
        from importlib.metadata import distribution

        package_root = Path(distribution("AppOpener").locate_file("AppOpener"))
        locations.append(package_root / "Data")
    except Exception:
        pass

    unique_locations = []
    for location in locations:
        if location not in unique_locations:
            unique_locations.append(location)
    return unique_locations


def _repair_appopener_cache():
    """Repair AppOpener's cache files before its import-time initialization."""
    for data_dir in _appopener_data_dirs():
        if not data_dir.is_dir():
            continue
        for filename in ("app_names_temp.json", "app_names.json", "data.json"):
            cache_file = data_dir / filename
            if not cache_file.is_file():
                continue
            try:
                with cache_file.open("r", encoding="utf-8") as handle:
                    json.load(handle)
            except (json.JSONDecodeError, UnicodeDecodeError, OSError):
                # These are generated caches; an empty object lets AppOpener
                # rebuild or use its normal fallback behavior on the next step.
                try:
                    cache_file.write_text("{}", encoding="utf-8")
                    print(f"[AppControl] Repaired AppOpener cache: {cache_file}")
                except OSError as error:
                    print(f"[AppControl] Could not repair AppOpener cache: {error}")


def _load_appopener():
    """Load AppOpener lazily so a bad optional cache cannot block GUI startup."""
    global _appopener_functions
    if _appopener_functions is not None:
        return _appopener_functions

    with _appopener_lock:
        if _appopener_functions is not None:
            return _appopener_functions
        _repair_appopener_cache()
        try:
            from AppOpener import close as appclose, open as appopen
        except Exception as error:
            print(f"[AppControl] AppOpener unavailable: {error}")
            _appopener_functions = (None, None)
        else:
            _appopener_functions = (appopen, appclose)
    return _appopener_functions


def _fallback_open_app(app_name: str) -> bool:
    """Open common Windows apps when AppOpener cannot be loaded."""
    commands = {
        "notepad": ["notepad.exe"],
        "calculator": ["calc.exe"],
        "file explorer": ["explorer.exe"],
        "explorer": ["explorer.exe"],
        "task manager": ["taskmgr.exe"],
        "paint": ["mspaint.exe"],
        "command prompt": ["cmd.exe"],
        "cmd": ["cmd.exe"],
        "powershell": ["powershell.exe"],
    }
    command = commands.get(app_name.strip().lower())
    if not command:
        return False
    try:
        subprocess.Popen(command)
        return True
    except OSError as error:
        print(f"[AppControl] Fallback could not open {app_name}: {error}")
        return False


def _fallback_close_app(app_name: str) -> bool:
    """Close common Windows apps when AppOpener cannot be loaded."""
    executables = {
        "notepad": "notepad.exe",
        "calculator": "CalculatorApp.exe",
        "file explorer": "explorer.exe",
        "explorer": "explorer.exe",
        "task manager": "Taskmgr.exe",
        "paint": "mspaint.exe",
        "command prompt": "cmd.exe",
        "cmd": "cmd.exe",
        "powershell": "powershell.exe",
    }
    executable = executables.get(app_name.strip().lower())
    if not executable:
        return False
    try:
        result = subprocess.run(
            ["taskkill", "/IM", executable, "/F"],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode == 0
    except OSError as error:
        print(f"[AppControl] Fallback could not close {app_name}: {error}")
        return False

# Enable fail-safe (move mouse to corner to stop)
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.1  # Small pause between commands to prevent errors


class AppController:
    """Control applications with mouse, keyboard, and window management"""
    
    @staticmethod
    def open_app(app_name: str) -> bool:
        """Open an application by name"""
        try:
            app_name = app_name.strip().lower()
            appopen, _ = _load_appopener()
            if appopen is None:
                return _fallback_open_app(app_name)
            appopen(app_name, match_closest=True, output=True, throw_error=True)
            return True
        except Exception as e:
            print(f"[AppControl] Failed to open {app_name}: {e}")
            return False
    
    @staticmethod
    def close_app(app_name: str) -> bool:
        """Close an application by name"""
        try:
            app_name = app_name.strip().lower()
            _, appclose = _load_appopener()
            if appclose is None:
                return _fallback_close_app(app_name)
            appclose(app_name, match_closest=True, output=True, throw_error=True)
            return True
        except Exception as e:
            print(f"[AppControl] Failed to close {app_name}: {e}")
            return False

    @staticmethod
    def focus_app(app_name: str, timeout: float = 2.5) -> bool:
        """Bring a matching visible window to the foreground on Windows."""
        if os.name != "nt" or not app_name.strip():
            return False
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            target = app_name.lower().strip()
            aliases = {
                "notepad": ("notepad",),
                "calculator": ("calculator",),
                "file explorer": ("file explorer", "explorer"),
                "chrome": ("chrome",),
                "edge": ("edge",),
                "word": ("word",),
                "excel": ("excel",),
                "powerpoint": ("powerpoint",),
                "visual studio code": ("visual studio code", "visual studio code -"),
                "vscode": ("visual studio code", "visual studio code -"),
            }
            needles = aliases.get(target, (target,))
            callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

            def find_window():
                matches = []

                @callback_type
                def enum_callback(hwnd, _):
                    if not user32.IsWindowVisible(hwnd):
                        return True
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length <= 0:
                        return True
                    title_buffer = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, title_buffer, length + 1)
                    title = title_buffer.value.lower()
                    if any(needle in title for needle in needles):
                        matches.append(hwnd)
                        return False
                    return True

                user32.EnumWindows(enum_callback, 0)
                return matches[0] if matches else None

            deadline = time.monotonic() + max(0.0, timeout)
            hwnd = None
            while time.monotonic() <= deadline:
                hwnd = find_window()
                if hwnd:
                    break
                time.sleep(0.08)
            if not hwnd:
                return False
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
            return True
        except Exception as e:
            print(f"[AppControl] Could not focus {app_name}: {e}")
            return False
    
    @staticmethod
    def type_text(text: str, delay: float = 0.0, app_name: str = None) -> bool:
        """Type text into the active or named app using Unicode keyboard input."""
        try:
            if app_name and not AppController.focus_app(app_name):
                return False
            keyboard.write(str(text), delay=max(0.0, delay))
            return True
        except Exception as e:
            print(f"[AppControl] Failed to type text: {e}")
            return False
    
    @staticmethod
    def write_text(text: str, delay: float = 0.0, app_name: str = None) -> bool:
        """Write text using keyboard (supports special characters)"""
        try:
            if app_name and not AppController.focus_app(app_name):
                return False
            keyboard.write(str(text), delay=max(0.0, delay))
            return True
        except Exception as e:
            print(f"[AppControl] Failed to write text: {e}")
            return False
    
    @staticmethod
    def press_key(key: str) -> bool:
        """Press a single key"""
        try:
            keyboard.press_and_release(key)
            return True
        except Exception as e:
            print(f"[AppControl] Failed to press key {key}: {e}")
            return False
    
    @staticmethod
    def press_keys(key_combination: str) -> bool:
        """Press multiple keys together (e.g., 'ctrl+c', 'alt+tab')"""
        try:
            keyboard.press_and_release(key_combination)
            return True
        except Exception as e:
            print(f"[AppControl] Failed to press keys {key_combination}: {e}")
            return False
    
    @staticmethod
    def click(x: int = None, y: int = None, button: str = "left") -> bool:
        """Click at coordinates or at current position"""
        try:
            if x is not None and y is not None:
                pyautogui.click(x, y, button=button)
            else:
                pyautogui.click(button=button)
            return True
        except Exception as e:
            print(f"[AppControl] Failed to click: {e}")
            return False
    
    @staticmethod
    def double_click(x: int = None, y: int = None) -> bool:
        """Double-click at coordinates"""
        try:
            if x is not None and y is not None:
                pyautogui.doubleClick(x, y)
            else:
                pyautogui.doubleClick()
            return True
        except Exception as e:
            print(f"[AppControl] Failed to double-click: {e}")
            return False
    
    @staticmethod
    def right_click(x: int = None, y: int = None) -> bool:
        """Right-click at coordinates"""
        try:
            if x is not None and y is not None:
                pyautogui.rightClick(x, y)
            else:
                pyautogui.rightClick()
            return True
        except Exception as e:
            print(f"[AppControl] Failed to right-click: {e}")
            return False
    
    @staticmethod
    def move_mouse(x: int, y: int, duration: float = 0.5) -> None:
        """Move mouse to coordinates"""
        try:
            pyautogui.moveTo(x, y, duration=duration)
        except Exception as e:
            print(f"[AppControl] Failed to move mouse: {e}")
    
    @staticmethod
    def scroll(direction: str = "down", amount: int = 5) -> None:
        """Scroll the page or window"""
        try:
            if direction.lower() in ["down", "d"]:
                pyautogui.scroll(-amount)
            elif direction.lower() in ["up", "u"]:
                pyautogui.scroll(amount)
        except Exception as e:
            print(f"[AppControl] Failed to scroll: {e}")
    
    @staticmethod
    def get_screen_size() -> tuple:
        """Get screen resolution"""
        return pyautogui.size()
    
    @staticmethod
    def get_mouse_position() -> tuple:
        """Get current mouse position"""
        return pyautogui.position()
    
    @staticmethod
    def is_app_running(app_name: str) -> bool:
        """Check if an application is currently running"""
        try:
            for proc in psutil.process_iter(['name']):
                process_name = str(proc.info.get('name') or '').lower()
                if app_name.lower() in process_name:
                    return True
            return False
        except Exception as e:
            print(f"[AppControl] Failed to check app status: {e}")
            return False
    
    @staticmethod
    def wait(seconds: float = 1) -> None:
        """Wait for specified seconds"""
        time.sleep(seconds)
    
    @staticmethod
    def send_keystroke_sequence(keystrokes: list) -> None:
        """Send a sequence of keystrokes"""
        try:
            for keystroke in keystrokes:
                keyboard.press_and_release(keystroke)
                time.sleep(0.2)
        except Exception as e:
            print(f"[AppControl] Failed to send keystroke sequence: {e}")


# Common task templates
class CommonTasks:
    """Pre-built tasks for common applications"""
    
    @staticmethod
    def open_notepad_with_text(text: str) -> str:
        """Open Notepad and write text"""
        try:
            if AppController.open_app("notepad"):
                time.sleep(1)
                AppController.write_text(text)
                return "Opened Notepad and typed the text."
            return "Failed to open Notepad."
        except Exception as e:
            return f"Error: {e}"
    
    @staticmethod
    def open_calculator() -> str:
        """Open Windows Calculator"""
        try:
            if AppController.open_app("calculator"):
                return "Calculator opened."
            return "Failed to open Calculator."
        except Exception as e:
            return f"Error: {e}"
    
    @staticmethod
    def open_file_explorer(path: str = None) -> str:
        """Open File Explorer"""
        try:
            if path:
                subprocess.Popen(f'explorer "{path}"')
            else:
                AppController.open_app("file explorer")
            time.sleep(1)
            return "File Explorer opened."
        except Exception as e:
            return f"Error: {e}"
    
    @staticmethod
    def open_task_manager() -> str:
        """Open Task Manager"""
        try:
            subprocess.Popen("taskmgr.exe")
            return "Task Manager opened."
        except Exception as e:
            return f"Error: {e}"
    
    @staticmethod
    def minimize_all_windows() -> str:
        """Minimize all windows"""
        try:
            AppController.press_keys("win+m")
            return "All windows minimized."
        except Exception as e:
            return f"Error: {e}"
    
    @staticmethod
    def take_screenshot(filename: str = "screenshot.png") -> str:
        """Take a screenshot"""
        try:
            screenshot = pyautogui.screenshot()
            screenshot.save(filename)
            return f"Screenshot saved as {filename}."
        except Exception as e:
            return f"Error: {e}"
    
    @staticmethod
    def toggle_fullscreen() -> str:
        """Toggle fullscreen in many applications"""
        try:
            AppController.press_key("f11")
            return "Toggled fullscreen."
        except Exception as e:
            return f"Error: {e}"


def parse_app_control_command(command: str) -> str:
    """Parse and execute app control commands"""
    cmd_lower = command.lower().strip()
    
    # App opening/closing
    if cmd_lower.startswith("open "):
        app = command[5:].strip()
        return "Opened " + app if AppController.open_app(app) else f"Failed to open {app}"
    
    elif cmd_lower.startswith("close "):
        app = command[6:].strip()
        return "Closed " + app if AppController.close_app(app) else f"Failed to close {app}"
    
    # Keyboard control
    elif cmd_lower.startswith(("type ", "write ", "enter ")):
        match = re.match(r"^(?:type|write|enter)\s+(.+)$", command.strip(), re.IGNORECASE)
        payload = match.group(1).strip() if match else ""
        target_match = re.match(r"^(.*?)\s+(?:in|into)\s+(.+)$", payload, re.IGNORECASE)
        app_name = target_match.group(2).strip() if target_match else None
        if app_name and app_name.lower() in {"active window", "active app"}:
            app_name = None
        text = target_match.group(1).strip() if target_match else payload
        if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
            text = text[1:-1]
        success = AppController.write_text(text, app_name=app_name)
        if not success:
            return f"I could not type into {app_name or 'the active window'}."
        return f"Typed the requested text into {app_name}." if app_name else "Typed the requested text."
    
    elif cmd_lower.startswith("press "):
        key = command[6:].strip()
        AppController.press_key(key)
        return f"Pressed: {key}"
    
    elif cmd_lower.startswith("key "):
        keys = command[4:].strip()
        AppController.press_keys(keys)
        return f"Pressed: {keys}"
    
    # Mouse control
    elif cmd_lower.startswith("double click"):
        coordinates = re.search(r"double click(?:\s+at)?\s+(\d{1,5})\s*[, ]\s*(\d{1,5})\b", command, re.IGNORECASE)
        success = AppController.double_click(int(coordinates.group(1)), int(coordinates.group(2))) if coordinates else AppController.double_click()
        return "Double-clicked." if success else "I could not double-click."

    elif cmd_lower.startswith("right click"):
        coordinates = re.search(r"right click(?:\s+at)?\s+(\d{1,5})\s*[, ]\s*(\d{1,5})\b", command, re.IGNORECASE)
        success = AppController.right_click(int(coordinates.group(1)), int(coordinates.group(2))) if coordinates else AppController.right_click()
        return "Right-clicked." if success else "I could not right-click."

    elif cmd_lower.startswith("click"):
        coordinates = re.search(r"click(?:\s+at)?\s+(\d{1,5})\s*[, ]\s*(\d{1,5})\b", command, re.IGNORECASE)
        success = AppController.click(int(coordinates.group(1)), int(coordinates.group(2))) if coordinates else AppController.click()
        return "Clicked." if success else "I could not click."
    
    elif cmd_lower.startswith("scroll "):
        parts = command[7:].strip().lower().split()
        direction = parts[0] if parts else "down"
        amount = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 5
        AppController.scroll(direction, amount)
        return f"Scrolled {direction}."
    
    # Common tasks
    elif cmd_lower == "open calculator" or cmd_lower == "calculator":
        return CommonTasks.open_calculator()
    
    elif cmd_lower == "open notepad" or cmd_lower == "notepad":
        return CommonTasks.open_notepad_with_text("") if AppController.open_app("notepad") else "Failed"
    
    elif cmd_lower.startswith("open file explorer") or cmd_lower == "file explorer":
        path = command.replace("open file explorer", "").replace("file explorer", "").strip()
        return CommonTasks.open_file_explorer(path if path else None)
    
    elif cmd_lower == "task manager" or cmd_lower == "open task manager":
        return CommonTasks.open_task_manager()
    
    elif cmd_lower == "minimize all" or cmd_lower == "minimize windows":
        return CommonTasks.minimize_all_windows()
    
    elif cmd_lower == "screenshot" or cmd_lower == "take screenshot":
        return CommonTasks.take_screenshot()
    
    elif cmd_lower == "fullscreen" or cmd_lower == "toggle fullscreen":
        return CommonTasks.toggle_fullscreen()
    
    else:
        return f"Unknown app control command: {command}"


def plan_app_task(query: str):
    """Turn an explicit open-and-type request into safe, reviewable app steps."""
    text = str(query or "").strip()
    compound = re.match(
        r"^(?:open|launch|start)\s+(.+?)\s+(?:and|then)\s+(?:type|write|enter)\s+(.+)$",
        text,
        re.IGNORECASE,
    )
    if compound:
        app_name, content = compound.groups()
        app_name, content = app_name.strip(), content.strip()
        if app_name and content:
            return [f"open {app_name}", f'type "{content}" in {app_name}']

    targeted = re.match(
        r"^(?:type|write|enter)\s+(.+?)\s+(?:in|into)\s+(?:the\s+)?"
        r"(notepad|word|excel|powerpoint|chrome|edge|vscode|visual studio code|"
        r"calculator|paint|active window|active app)\b$",
        text,
        re.IGNORECASE,
    )
    if targeted:
        content, app_name = targeted.groups()
        return [f'type "{content.strip()}" in {app_name.strip()}']
    return None


if __name__ == "__main__":
    # Test examples
    print(parse_app_control_command("open notepad"))
    time.sleep(1)
    print(parse_app_control_command("type Hello World"))
    time.sleep(2)
    print(parse_app_control_command("close notepad"))
