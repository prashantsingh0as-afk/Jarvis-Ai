import os
import re
import datetime
import threading
import time
from dotenv import load_dotenv

load_dotenv(override=True)

Username = os.getenv("Username", "User")
Assistantname = os.getenv("Assistantname", "Max")

# ----------------------------
# Time Parser
# ----------------------------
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

    return time_str


# ----------------------------
# Parse Reminder Query
# ----------------------------
def parse_reminder_query(query: str) -> tuple | None:
    """
    Extract task and time from reminder query.
    Returns: (task, time_str) or None
    """
    q = query.lower().strip()

    patterns = [
        r"remind me to (.+?) at (.+)",
        r"remind me about (.+?) at (.+)",
        r"set reminder for (.+?) at (.+)",
        r"remind me (.+?) at (.+)",
        r"reminder (.+?) at (.+)",
        r"याद दिलाओ (.+?) को (.+)",  # Hindi
        r"याद दिलाना (.+?) पर (.+)",
    ]

    for pattern in patterns:
        match = re.search(pattern, q)
        if match:
            task     = match.group(1).strip()
            time_str = match.group(2).strip()
            return (task, time_str)

    return None


# ----------------------------
# Reminder Handler
# ----------------------------
def HandleReminder(query: str) -> str | None:
    """
    Detects reminder intent and saves to LongTermMemory.
    Returns response string or None.
    """
    try:
        from Backend.LongTermMemory import add_reminder
    except ImportError:
        try:
            from LongTermMemory import add_reminder
        except ImportError:
            return None

    q = query.lower().strip()

    if not any(w in q for w in ["remind", "reminder", "alert", "alert me", "याद दिलाओ"]):
        return None

    # Try to extract task and time
    parsed = parse_reminder_query(query)

    if parsed:
        task, time_str = parsed
        remind_at = parse_time(time_str)
        add_reminder(task, remind_at)
        return f"Got it! I'll remind you to {task} at {remind_at}, {Username}. 📌"

    # No time found — ask user
    if any(w in q for w in ["remind me to", "remind me about"]):
        task_start = q.find("remind me to") + len("remind me to")
        task = query[task_start:].strip()
        if task:
            return f"Sure! I can remind you to {task}. What time should I remind you?"

    return f"I'll set a reminder for you. Tell me what to remind you about and at what time."


# ----------------------------
# Background Reminder Checker
# ----------------------------
_reminder_thread_started = False
_reminder_thread = None

def start_reminder_checker(tts_callback=None):
    """
    Starts background thread that checks reminders every 30 seconds.
    tts_callback: function(text) to speak reminder
    """
    global _reminder_thread_started, _reminder_thread

    if _reminder_thread_started:
        return

    _reminder_thread_started = True

    def _check_loop():
        while _reminder_thread_started:
            try:
                from Backend.LongTermMemory import get_due_reminders, mark_reminder_done
            except ImportError:
                try:
                    from LongTermMemory import get_due_reminders, mark_reminder_done
                except ImportError:
                    time.sleep(30)
                    continue

            try:
                due = get_due_reminders()
                for reminder in due:
                    msg = f"Reminder {Username}: {reminder['task']}"
                    print(f"[Reminder] 🔔 {msg}")

                    if tts_callback:
                        tts_callback(msg)

                    mark_reminder_done(reminder["id"])

            except Exception as e:
                print(f"[Reminder] Check error: {e}")

            time.sleep(30)

    _reminder_thread = threading.Thread(target=_check_loop, daemon=True)
    _reminder_thread.start()
    print(f"[Reminder] Checker started — checking every 30 seconds")


def stop_reminder_checker():
    """Stop the background reminder checker"""
    global _reminder_thread_started
    _reminder_thread_started = False
    print("[Reminder] Checker stopped.")


# ----------------------------
# Get All Pending Reminders
# ----------------------------
def get_all_pending_reminders() -> list:
    """Returns all pending reminders"""
    try:
        from Backend.LongTermMemory import get_pending_reminders
    except ImportError:
        try:
            from LongTermMemory import get_pending_reminders
        except ImportError:
            return []

    return get_pending_reminders()


# ----------------------------
# Delete Reminder
# ----------------------------
def delete_reminder_by_task(task_name: str) -> bool:
    """Delete reminder by task name"""
    try:
        from Backend.LongTermMemory import get_pending_reminders, delete_reminder
    except ImportError:
        try:
            from LongTermMemory import get_pending_reminders, delete_reminder
        except ImportError:
            return False

    reminders = get_pending_reminders()
    for r in reminders:
        if task_name.lower() in r['task'].lower():
            delete_reminder(r['id'])
            return True

    return False
