"""Small, truthful social responses; emotional and open-ended queries go to the LLM."""

import datetime
import os
from dotenv import load_dotenv

load_dotenv(override=True)
PreferredAddress = os.getenv("PreferredAddress", "Sir")


def GetTimeBasedGreeting():
    hour = datetime.datetime.now().hour
    if 5 <= hour < 12:
        greeting = "Good morning"
    elif 12 <= hour < 17:
        greeting = "Good afternoon"
    elif 17 <= hour < 21:
        greeting = "Good evening"
    else:
        greeting = "Hello"
    return f"{greeting}, {PreferredAddress}. What can I help you with?"


def GetPersonalityResponse(query_type):
    """Retained for compatibility; leave open-ended requests to the model."""
    return None


def AddPersonalityToResponse(response):
    """Retained for compatibility without injecting random filler."""
    return response


def HandlePersonality(query):
    """Handle only brief social turns; let the model respond to feelings and nuance."""
    normalized = " ".join(query.lower().strip().rstrip(".!?").split())

    if normalized in {"how are you", "how are u", "kaisa hai", "kya haal", "what's up", "whats up"}:
        return (
            f"I'm here and ready to help, {PreferredAddress}. I don't experience feelings, "
            "but I can listen and work through whatever is on your mind."
        )

    if normalized in {"thanks", "thank you", "shukriya", "dhanyawad"}:
        return f"You're welcome, {PreferredAddress}."

    if normalized in {"good morning", "good afternoon", "good evening", "hello", "hi", "hey"}:
        return GetTimeBasedGreeting()

    if normalized in {"you're great", "you are great", "good job", "well done", "you're the best", "you are the best"}:
        return f"Thanks, {PreferredAddress}. I'm glad that was useful."

    return None
