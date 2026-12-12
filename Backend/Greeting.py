import re


GREETING_PREFIXES = [
    r"greet\s+(?:to\s+)?",
    r"say\s+(?:hi|hello|hey|good\s+morning|good\s+afternoon|good\s+evening)\s+to\s+",
    r"wish\s+(?:good\s+morning|good\s+afternoon|good\s+evening|happy\s+birthday)\s+to\s+",
    r"send\s+(?:my\s+)?(?:greetings|regards|wishes)\s+to\s+",
]

HINGLISH_GREETING_PATTERNS = [
    r"(.+?)\s+ko\s+(?:hi|hello|hey)\s+(?:bolo|bol\s+do|keh\s+do|kaho)$",
    r"(.+?)\s+ko\s+greet\s+(?:karo|kar\s+do)$",
    r"(.+?)\s+ke\s+liye\s+greeting\s+(?:bolo|bol\s+do|kaho)$",
]

BAD_TARGETS = {"me", "myself", "you", "yourself", "max", "jarvis", "assistant"}


def _clean_target_name(name):
    name = str(name or "").strip()
    name = re.sub(r"[.?!]+$", "", name).strip()
    name = re.sub(r"\s+", " ", name)
    name = re.sub(r"^(mr|mrs|ms|miss|sir|madam|maam)\.?\s+", "", name, flags=re.IGNORECASE)
    return name


def _title_name(name):
    words = []
    for word in name.split():
        if word.isupper() and len(word) <= 4:
            words.append(word)
        else:
            words.append(word[:1].upper() + word[1:].lower())
    return " ".join(words)


def extract_greeting_target(query):
    text = str(query or "").strip()
    normalized = re.sub(r"\s+", " ", text)
    normalized = re.sub(
        r"^(please\s+|can you\s+|could you\s+|would you\s+|hey\s+max\s+|hi\s+max\s+|hello\s+max\s+|max\s+|jarvis\s+)",
        "",
        normalized,
        flags=re.IGNORECASE,
    ).strip()

    for prefix in GREETING_PREFIXES:
        match = re.match(prefix + r"(.+)$", normalized, flags=re.IGNORECASE)
        if not match:
            continue
        target = _clean_target_name(match.group(1))
        if not target:
            return None
        if target.lower() in BAD_TARGETS:
            return None
        return _title_name(target)

    for pattern in HINGLISH_GREETING_PATTERNS:
        match = re.match(pattern, normalized, flags=re.IGNORECASE)
        if not match:
            continue
        target = _clean_target_name(match.group(1))
        if not target:
            return None
        if target.lower() in BAD_TARGETS:
            return None
        return _title_name(target)

    return None


def IsTargetedGreetingQuery(query):
    return extract_greeting_target(query) is not None


def HandleTargetedGreeting(query):
    target = extract_greeting_target(query)
    if not target:
        return None

    return (
        f"Hello respected {target}, I would like to extend my warm and sincere greetings to you. "
        "I hope you are doing well and in excellent spirits. "
        "I wish you a wonderful day filled with happiness, confidence, success, and good health."
    )
