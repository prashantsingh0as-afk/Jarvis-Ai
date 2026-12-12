import os
import sqlite3
import json
import datetime
import re
from dotenv import load_dotenv

load_dotenv(override=True)
Assistantname = os.getenv("Assistantname", "Max")
Username      = os.getenv("Username", "User")
PreferredAddress = os.getenv("PreferredAddress", "Sir")

DB_PATH = os.path.join("Data", "MaxMemory.db")


# ----------------------------
# DB Setup
# ----------------------------
def get_connection():
    os.makedirs("Data", exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_connection()
    c = conn.cursor()

    # User facts: name, age, school, hobbies, preferences etc.
    c.execute("""
        CREATE TABLE IF NOT EXISTS user_facts (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            key       TEXT UNIQUE NOT NULL,
            value     TEXT NOT NULL,
            updated   TEXT NOT NULL
        )
    """)

    # Reminders
    c.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            task        TEXT NOT NULL,
            remind_at   TEXT NOT NULL,
            done        INTEGER DEFAULT 0,
            created     TEXT NOT NULL
        )
    """)

    # Topics user frequently asks about (interests)
    c.execute("""
        CREATE TABLE IF NOT EXISTS interests (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            topic   TEXT UNIQUE NOT NULL,
            count   INTEGER DEFAULT 1,
            last    TEXT NOT NULL
        )
    """)

    # Important events / notes
    c.execute("""
        CREATE TABLE IF NOT EXISTS notes (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            title   TEXT NOT NULL,
            content TEXT NOT NULL,
            created TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()
    print(f"[Memory] Database ready at {DB_PATH}")


# ----------------------------
# User Facts
# ----------------------------
def save_fact(key: str, value: str):
    """Save or update a fact about the user. e.g. save_fact('favorite_subject', 'physics')"""
    conn = get_connection()
    now  = datetime.datetime.now().isoformat()
    conn.execute("""
        INSERT INTO user_facts (key, value, updated)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated
    """, (key.lower().strip(), value.strip(), now))
    conn.commit()
    conn.close()
    print(f"[Memory] Saved fact: {key} = {value}")


def get_fact(key: str) -> str | None:
    """Get a stored fact about the user."""
    conn = get_connection()
    row  = conn.execute(
        "SELECT value FROM user_facts WHERE key = ?", (key.lower().strip(),)
    ).fetchone()
    conn.close()
    return row["value"] if row else None


def get_all_facts() -> dict:
    """Get all stored user facts as a dict."""
    conn  = get_connection()
    rows  = conn.execute("SELECT key, value FROM user_facts").fetchall()
    conn.close()
    return {row["key"]: row["value"] for row in rows}


def delete_fact(key: str):
    conn = get_connection()
    conn.execute("DELETE FROM user_facts WHERE key = ?", (key.lower().strip(),))
    conn.commit()
    conn.close()


def seed_core_memory():
    """Keep the owner's identity and strongest preferences pinned in memory."""
    bad_age = get_fact("age")
    if bad_age and not str(bad_age).strip().isdigit():
        delete_fact("age")

    core_facts = {
        "name": Username,
        "preferred_address": PreferredAddress,
        "creator_owner": Username,
        "owner_name": Username,
        "identity_rule": f"{Assistantname} was made by {Username}, not Dell.",
        "address_rule": f"Call the user {PreferredAddress} only unless asked otherwise.",
        "greeting_rule": (
            "When asked to greet someone, greet that person respectfully with English "
            "respect words and do not add the user's name to the greeting."
        ),
        "language_rule": "Do not use Hindi words unless the user or the other person asks for Hindi.",
    }
    for key, value in core_facts.items():
        save_fact(key, value)


# ----------------------------
# Reminders
# ----------------------------
def add_reminder(task: str, remind_at: str):
    """
    Add a reminder.
    remind_at format: 'YYYY-MM-DD HH:MM' or natural string stored as-is
    """
    conn = get_connection()
    now  = datetime.datetime.now().isoformat()
    conn.execute(
        "INSERT INTO reminders (task, remind_at, created) VALUES (?, ?, ?)",
        (task.strip(), remind_at.strip(), now)
    )
    conn.commit()
    conn.close()
    print(f"[Memory] Reminder added: '{task}' at {remind_at}")


def get_pending_reminders() -> list:
    """Returns all reminders not yet done."""
    conn  = get_connection()
    rows  = conn.execute(
        "SELECT * FROM reminders WHERE done = 0 ORDER BY remind_at"
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_due_reminders() -> list:
    """Returns reminders whose time has passed and are not done."""
    now   = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    conn  = get_connection()
    rows  = conn.execute(
        "SELECT * FROM reminders WHERE done = 0 AND remind_at <= ?", (now,)
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def mark_reminder_done(reminder_id: int):
    conn = get_connection()
    conn.execute("UPDATE reminders SET done = 1 WHERE id = ?", (reminder_id,))
    conn.commit()
    conn.close()


def delete_reminder(reminder_id: int):
    conn = get_connection()
    conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
    conn.commit()
    conn.close()


# ----------------------------
# Interests Tracker
# ----------------------------
def track_interest(topic: str):
    """Call this with keywords from user queries to track what they ask about most."""
    topic = topic.lower().strip()
    conn  = get_connection()
    now   = datetime.datetime.now().isoformat()
    conn.execute("""
        INSERT INTO interests (topic, count, last)
        VALUES (?, 1, ?)
        ON CONFLICT(topic) DO UPDATE SET count = count + 1, last = excluded.last
    """, (topic, now))
    conn.commit()
    conn.close()


def get_top_interests(limit: int = 5) -> list:
    """Returns user's most frequent topics."""
    conn  = get_connection()
    rows  = conn.execute(
        "SELECT topic, count FROM interests ORDER BY count DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


# ----------------------------
# Notes
# ----------------------------
def save_note(title: str, content: str):
    conn = get_connection()
    now  = datetime.datetime.now().isoformat()
    conn.execute(
        "INSERT INTO notes (title, content, created) VALUES (?, ?, ?)",
        (title.strip(), content.strip(), now)
    )
    conn.commit()
    conn.close()
    print(f"[Memory] Note saved: {title}")


def get_notes() -> list:
    conn  = get_connection()
    rows  = conn.execute("SELECT * FROM notes ORDER BY created DESC").fetchall()
    conn.close()
    return [dict(row) for row in rows]


def delete_note(note_id: int):
    conn = get_connection()
    conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    conn.commit()
    conn.close()


# ----------------------------
# Memory Summary for Chatbot
# ----------------------------
def get_memory_context() -> str:
    """
    Returns a formatted string of user facts + interests
    to inject into the chatbot system prompt.
    """
    facts     = get_all_facts()
    interests = get_top_interests(5)
    reminders = get_pending_reminders()

    lines = [f"Long-term memory about {Username}:"]

    if facts:
        lines.append("\nKnown facts:")
        for k, v in facts.items():
            lines.append(f"  - {k.replace('_', ' ').title()}: {v}")

    if interests:
        lines.append("\nFrequent topics of interest:")
        for i in interests:
            lines.append(f"  - {i['topic']} (asked {i['count']} times)")

    if reminders:
        lines.append("\nPending reminders:")
        for r in reminders:
            lines.append(f"  - {r['task']} at {r['remind_at']}")

    return "\n".join(lines) if len(lines) > 1 else ""


# ----------------------------
# Auto-extract facts from conversation
# ----------------------------
def extract_and_save_facts(query: str, answer: str):
    """
    Simple rule-based fact extractor.
    Looks for personal corrections without confusing "I am Dell" with age.
    Call this after every ChatBot response.
    """
    q = query.strip()
    q_lower = q.lower()

    if "dell" in q_lower and any(word in q_lower for word in ["not", "never", "prashant", "name"]):
        save_fact("name", Username)
        save_fact("creator_owner", Username)
        save_fact("owner_name", Username)
        save_fact("identity_rule", f"{Assistantname} was made by {Username}, not Dell.")

    if any(phrase in q_lower for phrase in ["say me sir", "call me sir", "say sir only", "sir only"]):
        save_fact("preferred_address", "Sir")
        save_fact("address_rule", "Call the user Sir only unless asked otherwise.")

    name_match = re.search(
        r"\b(?:my name is|i am called|call me)\s+(.+?)(?:\s+but\b|\s+and\b|[,.!?]|$)",
        q,
        flags=re.IGNORECASE,
    )
    if name_match:
        name = name_match.group(1).strip()
        name = re.sub(r"^(mr\.?|mrs\.?|ms\.?|sir)\s+", "", name, flags=re.IGNORECASE).strip()
        if name and len(name) < 40 and not any(bad in name.lower() for bad in ["dell", "sir only"]):
            save_fact("name", name.title())

    age_match = re.search(r"\b(?:i am|i'm)\s+(\d{1,3})\s*(?:years?\s*old)?\b", q_lower)
    if age_match:
        save_fact("age", age_match.group(1))

    fact_patterns = {
        "favorite_subject": r"\b(?:favorite subject|favourite subject|i love studying|i like studying)\s+(.+?)(?:[,.!?]|$)",
        "hobby": r"\b(?:my hobby is|i love to|i enjoy|i like to)\s+(.+?)(?:[,.!?]|$)",
        "city": r"\b(?:i live in|i am from|i stay in)\s+(.+?)(?:[,.!?]|$)",
        "class": r"\b(?:i am in class|i'm in class|my class is)\s+(.+?)(?:[,.!?]|$)",
    }
    for fact_key, pattern in fact_patterns.items():
        match = re.search(pattern, q, flags=re.IGNORECASE)
        if match:
            value = match.group(1).strip()
            if value and len(value) < 60:
                save_fact(fact_key, value)


# Initialize on import
init_db()
seed_core_memory()


# ----------------------------
# Test
# ----------------------------
if __name__ == "__main__":
    save_fact("favorite_subject", "Physics")
    save_fact("city", "Varanasi")

    add_reminder("Submit science project", "2025-06-01 09:00")
    add_reminder("Physics test revision", "2025-05-20 17:00")

    track_interest("python")
    track_interest("python")
    track_interest("ai")

    print("\n--- Memory Context ---")
    print(get_memory_context())

    print("\n--- All Facts ---")
    print(get_all_facts())

    print("\n--- Pending Reminders ---")
    print(get_pending_reminders())
