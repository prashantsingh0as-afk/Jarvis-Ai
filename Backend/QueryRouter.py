import os
import re
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass

from dotenv import load_dotenv

try:
    from Backend.RealtimeSearchEngine import (
        IsComparisonQuery,
        IsCurrentRecommendationQuery,
        IsPlaceQuery,
        IsPriceQuery,
        IsProductStatusQuery,
        ShouldUseRealtimeSearch,
    )
except ImportError:
    from RealtimeSearchEngine import (
        IsComparisonQuery,
        IsCurrentRecommendationQuery,
        IsPlaceQuery,
        IsPriceQuery,
        IsProductStatusQuery,
        ShouldUseRealtimeSearch,
    )


load_dotenv(override=True)

INTENT_AUTOMATION = "automation"
INTENT_IMAGE = "image"
INTENT_CODE = "code"
INTENT_REALTIME = "realtime"
INTENT_REMINDER = "reminder"
INTENT_MATH = "math"
INTENT_SCREEN = "screen"
INTENT_GENERAL = "general"

COHERE_ROUTER_ENABLED = os.getenv("COHERE_ROUTER_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")
COHERE_ROUTER_MODE = os.getenv("COHERE_ROUTER_MODE", "auto").strip().lower()
COHERE_ROUTER_TIMEOUT = float(os.getenv("COHERE_ROUTER_TIMEOUT", "4"))
COHERE_ROUTER_MODEL = os.getenv("COHERE_ROUTER_MODEL", "command-r-plus-08-2024")
COHERE_API_KEY = os.getenv("CohereAPIKey") or os.getenv("COHERE_API_KEY")


@dataclass(frozen=True)
class QueryRoute:
    intent: str
    confidence: float
    reason: str


def _normalize(text):
    text = str(text or "").lower()
    text = re.sub(r"[^\w+*/^=().,\s-]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def _has_any(text, keywords):
    return any(
        re.search(r"(?<!\w)" + re.escape(keyword).replace(r"\ ", r"\s+") + r"(?!\w)", text)
        is not None
        for keyword in keywords
    )


def _starts_with_any(text, prefixes):
    return any(text.startswith(prefix) for prefix in prefixes)


def _looks_like_arithmetic(text):
    if re.search(r"\d+\s*[\+\-\*/\^]\s*\d+", text):
        return True
    if re.search(
        r"\b\d+(?:\.\d+)?\s*(?:plus|minus|times|multiplied by|divided by|over)\s*\d+(?:\.\d+)?\b",
        text,
    ):
        return True
    if re.search(r"\b\d+(?:\.\d+)?\s*(?:x|×|by)\s*\d+(?:\.\d+)?\b", text):
        return True
    if re.search(r"\b\d+\s+(?:to the power of|squared|cubed)\s+\d*\b", text):
        return True
    if re.search(r"\b\d+\s*(percent|percentage|%)\s+of\s+\d+", text):
        return True
    return False


def _looks_like_entity_question(original, normalized):
    if not _starts_with_any(normalized, ("who is ", "who are ", "what is ", "tell me about ")):
        return False

    general_topics = [
        "python", "java", "math", "science", "history", "geography", "photosynthesis",
        "gravity", "democracy", "computer", "internet", "ai", "machine learning",
        "coding", "programming", "love", "friendship", "motivation",
    ]
    if any(topic == normalized.replace("what is ", "").strip() for topic in general_topics):
        return False

    tail = re.sub(r"^(who is|who are|what is|tell me about)\s+", "", original.strip(), flags=re.IGNORECASE)
    words = re.findall(r"[A-Za-z][A-Za-z0-9+.-]*", tail)
    capitalized = [word for word in words if word[:1].isupper() or any(ch.isdigit() for ch in word)]
    brand_words = [
        "rtx", "geforce", "radeon", "iphone", "galaxy", "tesla", "google",
        "microsoft", "apple", "nvidia", "amd", "intel", "openai",
    ]

    return len(capitalized) >= 1 or _has_any(normalized, brand_words)


def _detect_automation(normalized):
    system_actions = ["mute", "unmute", "volume up", "volume down"]
    if any(action in normalized for action in system_actions):
        return QueryRoute(INTENT_AUTOMATION, 0.92, "system automation command")

    if re.match(r"^(open|launch|start|close|play)\s+.+", normalized):
        return QueryRoute(INTENT_AUTOMATION, 0.9, "app or media automation command")

    if re.match(r"^(google search|search google|search on google|youtube search|search youtube|search on youtube)\s+.+", normalized):
        return QueryRoute(INTENT_AUTOMATION, 0.88, "explicit web/youtube search command")

    if re.match(r"^(type|press|click|double click|right click|scroll)\b", normalized):
        return QueryRoute(INTENT_AUTOMATION, 0.88, "direct keyboard or mouse action")

    if re.match(
        r"^(write|enter)\s+.+\s+(?:in|into)\s+(notepad|word|excel|powerpoint|"
        r"chrome|edge|vscode|visual studio code|calculator|paint)\b",
        normalized,
    ):
        return QueryRoute(INTENT_AUTOMATION, 0.88, "text entry into a named app")

    return None


def _detect_image(normalized):
    image_nouns = ["image", "picture", "photo", "wallpaper", "poster", "art"]
    image_verbs = ["generate", "create", "make", "draw"]
    if _has_any(normalized, image_nouns) and _has_any(normalized, image_verbs):
        return QueryRoute(INTENT_IMAGE, 0.92, "image generation request")
    if re.match(r"^(generate|create|make|draw)\s+.+\s+(image|picture|photo|wallpaper|poster|art)", normalized):
        return QueryRoute(INTENT_IMAGE, 0.9, "image generation pattern")
    return None


def _detect_code(normalized):
    direct = [
        "write code", "create code", "make code", "code likho", "run code",
        "execute code", "explain code", "debug code", "fix this error",
        "fix screen error", "code run karo", "write a program", "create a program",
        "make a program", "write a script", "create a function", "write a function",
        "build a website", "make a website", "create a website", "build an app",
        "make an app", "create an app", "build a game", "make a game",
    ]
    if _has_any(normalized, direct):
        return QueryRoute(INTENT_CODE, 0.93, "direct coding request")

    languages = [
        "python", "javascript", "typescript", "html", "css", "java", "c++",
        "cpp", "c#", "react", "node", "php", "sql",
    ]
    code_nouns = ["code", "program", "script", "function", "class", "app", "website", "game", "api"]
    code_verbs = ["write", "create", "make", "build", "develop", "debug", "fix", "run", "execute", "explain"]
    if _has_any(normalized, languages) and (_has_any(normalized, code_nouns) or _has_any(normalized, code_verbs)):
        return QueryRoute(INTENT_CODE, 0.86, "language plus coding task")

    return None


def _detect_reminder(normalized):
    reminder_words = [
        "remind me", "set reminder", "set a reminder", "add reminder",
        "alert me", "alarm", "yaad dila", "yaad dilana",
    ]
    if _has_any(normalized, reminder_words):
        return QueryRoute(INTENT_REMINDER, 0.9, "reminder request")
    return None


def _detect_math(normalized):
    math_words = [
        "differentiate", "integrate", "derivative", "integral", "simplify",
        "expand", "factor", "factorize", "factorise", "matrix", "determinant", "standard deviation", "variance",
        "equation", "roots", "zeroes", "zeros", "sqrt", "square root", "cube root", "sine", "cosine", "tangent",
        "logarithm", "trigonometry",
    ]
    if _has_any(normalized, math_words) or _looks_like_arithmetic(normalized):
        return QueryRoute(INTENT_MATH, 0.9, "math expression or math keyword")

    if _has_any(normalized, ["solve", "plot", "graph", "limit", "mean", "median", "sin", "cos", "tan", "log", "ln", "calculate", "compute", "evaluate"]):
        math_context = [
            "equation", "function", "derivative", "integral", "statistics", "average",
            "x^", "x ^", "for x", "of x", "data set", "numbers", "polynomial", "interest",
            "degrees", "radians", "base", "trigonometric",
        ]
        if _has_any(normalized, math_context) or re.search(r"\d.*[=^*/+-].*\d", normalized):
            return QueryRoute(INTENT_MATH, 0.88, "math operation with mathematical context")

    return None


def _detect_screen(normalized):
    screen_words = [
        "screen", "screenshot", "look at my screen", "what's on my screen",
        "what is on my screen", "what do you see", "read my screen",
    ]
    if _has_any(normalized, screen_words):
        return QueryRoute(INTENT_SCREEN, 0.85, "screen analysis request")
    return None


def _detect_realtime(original, normalized):
    lookup_match = re.match(r"^(search for|look up|lookup|find)\s+(.+)", original.strip(), flags=re.IGNORECASE)
    if lookup_match:
        target = lookup_match.group(2).strip()
        if target and _detect_realtime(target, _normalize(target)):
            return QueryRoute(INTENT_REALTIME, 0.82, "lookup target needs realtime data")

    if ShouldUseRealtimeSearch(original):
        if IsCurrentRecommendationQuery(original):
            return QueryRoute(INTENT_REALTIME, 0.94, "current product recommendation")
        if IsProductStatusQuery(original):
            return QueryRoute(INTENT_REALTIME, 0.91, "current product status")
        if IsComparisonQuery(original):
            return QueryRoute(INTENT_REALTIME, 0.92, "comparison needs fresh data")
        if IsPriceQuery(original):
            return QueryRoute(INTENT_REALTIME, 0.92, "price/rate query")
        if IsPlaceQuery(original):
            return QueryRoute(INTENT_REALTIME, 0.92, "place or nearby query")
        return QueryRoute(INTENT_REALTIME, 0.88, "realtime keyword")

    fresh_words = [
        "latest", "recent", "today", "today's", "current", "live", "now",
        "breaking", "news", "update", "updates", "released", "launch",
        "launched", "available", "schedule", "score", "result", "standings",
        "election",
    ]
    if _has_any(normalized, fresh_words):
        return QueryRoute(INTENT_REALTIME, 0.84, "fresh/current information keyword")

    if _has_any(normalized, ["current date", "today's date", "what is the date", "what date is it"]):
        return QueryRoute(INTENT_REALTIME, 0.88, "current date query")

    if re.search(r"\b(is|are)\s+.+\s+(down|available|released|launched|open)\b", normalized):
        return QueryRoute(INTENT_REALTIME, 0.82, "status/availability query")

    if re.match(
        r"^(who is|who's|who are) (the )?(president|prime minister|ceo|mayor|governor|"
        r"leader|chairman|head of state)( of| in)\b",
        normalized,
    ):
        return QueryRoute(INTENT_REALTIME, 0.86, "question asks for a current office holder")

    return None


def _classify_local(query):
    original = str(query or "").strip()
    normalized = _normalize(original)
    if not normalized:
        return QueryRoute(INTENT_GENERAL, 0.0, "empty query")

    detectors = [
        _detect_automation,
        _detect_image,
        _detect_code,
        _detect_reminder,
        _detect_screen,
    ]

    for detector in detectors:
        route = detector(normalized)
        if route:
            return route

    realtime = _detect_realtime(original, normalized)
    if realtime:
        return realtime

    math = _detect_math(normalized)
    if math:
        return math

    return QueryRoute(INTENT_GENERAL, 0.6, "default chatbot route")


COHERE_PREAMBLE = f"""
You are the online second-opinion intent router for {os.getenv("Assistantname", "Max")}.
Do not answer the user. Classify the query into exactly one route.

Allowed routes:
- automation: open/close/play apps, YouTube, Google browser search, volume/system actions
- image: generate/create/draw image/photo/picture
- code: write/debug/run/explain code, build app/website/game/script/function
- realtime: latest/current/live data, news, prices/rates, product recommendations, comparisons, places near user, public figures, schedules, availability, laws/rules that may change
- reminder: reminders/alarms/alerts for later
- math: calculations, algebra, calculus, graphs, statistics
- screen: read/analyze/look at the user's screen
- general: stable knowledge, conversation, advice, jokes, explanations that do not need current/live data

Important:
- "best/top/fastest/latest product" queries are realtime.
- "gold price", fuel price, stock/share/crypto/currency rates are realtime.
- "near me/nearest/nearby/place details/address/timing/rating" are realtime.
- "compare A vs B" is realtime if A or B can change in specs, price, rankings, or public opinion.
- Return only: route | confidence | short reason
Example: realtime | 0.92 | current product recommendation
"""


def _parse_confidence(value, default=0.7):
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, number))


def _parse_cohere_route(text):
    cleaned = re.sub(r"\s+", " ", str(text or "").strip().lower())
    if not cleaned:
        return None

    parts = [part.strip() for part in cleaned.split("|")]
    head = parts[0] if parts else cleaned
    intent = head.split()[0] if head else ""

    aliases = {
        "open": INTENT_AUTOMATION,
        "close": INTENT_AUTOMATION,
        "play": INTENT_AUTOMATION,
        "system": INTENT_AUTOMATION,
        "google": INTENT_AUTOMATION,
        "youtube": INTENT_AUTOMATION,
        "generate": INTENT_IMAGE,
        "image": INTENT_IMAGE,
        "content": INTENT_CODE,
        "coding": INTENT_CODE,
        "code": INTENT_CODE,
        "realtime": INTENT_REALTIME,
        "real-time": INTENT_REALTIME,
        "real": INTENT_REALTIME,
        "reminder": INTENT_REMINDER,
        "alarm": INTENT_REMINDER,
        "math": INTENT_MATH,
        "calculate": INTENT_MATH,
        "screen": INTENT_SCREEN,
        "general": INTENT_GENERAL,
        "chat": INTENT_GENERAL,
    }
    mapped = aliases.get(intent)
    if not mapped:
        return None

    confidence = _parse_confidence(parts[1], 0.72) if len(parts) > 1 else 0.72
    reason = parts[2] if len(parts) > 2 else "cohere second opinion"
    return QueryRoute(mapped, confidence, f"cohere: {reason}")


def _call_cohere_router(query):
    if not COHERE_API_KEY:
        return None

    def _request():
        import cohere

        client = cohere.Client(api_key=COHERE_API_KEY)
        try:
            response = client.chat(
                model=COHERE_ROUTER_MODEL,
                message=str(query),
                temperature=0,
                preamble=COHERE_PREAMBLE,
                chat_history=[],
                connectors=[],
            )
            return getattr(response, "text", "")
        except Exception:
            response = ""
            stream = client.chat_stream(
                model=COHERE_ROUTER_MODEL,
                message=str(query),
                temperature=0,
                chat_history=[],
                prompt_truncation="OFF",
                connectors=[],
                preamble=COHERE_PREAMBLE,
            )
            for event in stream:
                if getattr(event, "event_type", "") == "text-generation":
                    response += getattr(event, "text", "")
            return response

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_request)
    try:
        return _parse_cohere_route(future.result(timeout=COHERE_ROUTER_TIMEOUT))
    except TimeoutError:
        return None
    except Exception:
        return None
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _should_ask_cohere(query, local_route):
    if not COHERE_ROUTER_ENABLED or not COHERE_API_KEY:
        return False
    if COHERE_ROUTER_MODE == "off":
        return False
    if COHERE_ROUTER_MODE == "always":
        return True

    # General questions are deliberately local-routed: a second model call here
    # adds noticeable latency without improving a clear conversational intent.
    # Auto mode stays local for every intent. Set COHERE_ROUTER_MODE=always to
    # explicitly pay for a second online opinion.
    return False


def _merge_routes(local_route, cohere_route):
    if not cohere_route:
        return local_route

    if cohere_route.intent == local_route.intent:
        confidence = max(local_route.confidence, cohere_route.confidence)
        return QueryRoute(local_route.intent, confidence, f"{local_route.reason}; {cohere_route.reason}")

    protected_local = {INTENT_AUTOMATION, INTENT_IMAGE, INTENT_CODE, INTENT_REMINDER, INTENT_SCREEN}
    if local_route.intent in protected_local and local_route.confidence >= 0.82:
        return local_route

    if cohere_route.intent == INTENT_REALTIME and cohere_route.confidence >= 0.68:
        return QueryRoute(cohere_route.intent, cohere_route.confidence, cohere_route.reason)

    if cohere_route.confidence >= local_route.confidence + 0.15:
        return cohere_route

    return local_route


def ClassifyQuery(query):
    local_route = _classify_local(query)
    if not _should_ask_cohere(query, local_route):
        return local_route

    cohere_route = _call_cohere_router(query)
    return _merge_routes(local_route, cohere_route)


def ClassifyQueryOffline(query):
    return _classify_local(query)


def ShouldRouteToRealtime(query):
    return ClassifyQuery(query).intent == INTENT_REALTIME
