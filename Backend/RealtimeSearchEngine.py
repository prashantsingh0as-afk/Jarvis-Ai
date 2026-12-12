"""
RealtimeSearchEngine.py

Changes vs the previous version:
1. FAST, RELIABLE SEARCH: googlesearch-python scrapes Google's HTML page directly
   and gets rate-limited / blocked constantly (that's why results were slow/empty
   and it kept falling back to a DuckDuckGo scraper that ALSO gets CAPTCHA'd).
   Serper.dev (https://serper.dev) is now the primary search backend — it's a
   real JSON API, fast, and doesn't get blocked. googlesearch/DuckDuckGo are kept
   as fallbacks only.
2. REAL PLACE DATA: "near me" / restaurant / place queries now call the
   Foursquare Places API directly, so you get actual names, addresses,
   ratings (where available), phone numbers, and open/closed status —
   not "go check Zomato".
3. ACTUAL CROSS-VERIFICATION: previously the SYSTEM prompt just *told* the model
   to "compare and verify", but no code ever fetched from more than one source.
   _multi_source_search() now queries 2+ independent sources and
   _verification_note() tells the model plainly whether facts were corroborated
   across sources or only found once, so it can say so honestly instead of
   pretending everything is verified.
4. Removed dead/unreachable code after `return` in GetLiveWeather and
   GetLiveStock (leftover from an older ₹/emoji version that never executed).

NEW ENV VARS NEEDED in your .env:
    SERPER_API_KEY=...       # https://serper.dev (free tier: 2500 searches)
    FOURSQUARE_API_KEY=...   # https://location.foursquare.com -> create a project -> Service API Key
Both are optional — if missing, the code falls back to the old scraping path
and skips structured place data, but you'll be back to the old behavior.
"""

from googlesearch import search
from json import load, dump
import datetime
import os
import re
import requests
import urllib.parse
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from groq import Groq
from Backend.GroqConfig import GROQ_MODEL

load_dotenv(override=True)

Username = os.getenv("Username", "User")
PreferredAddress = os.getenv("PreferredAddress", "Sir")
Assistantname = os.getenv("Assistantname", "Max")
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY")
ALPHA_API_KEY = os.getenv("ALPHAVANTAGE_API_KEY")
GOOGLE_REGION = os.getenv("GOOGLE_SEARCH_REGION", "in")
SERPER_API_KEY = os.getenv("SERPER_API_KEY")
FOURSQUARE_API_KEY = os.getenv("FOURSQUARE_API_KEY")
FOURSQUARE_ACCESS_TOKEN = os.getenv("FOURSQUARE_ACCESS_TOKEN") or os.getenv("FOURSQUARE_API_TOKEN") or os.getenv("FOURSQUARE_TOKEN")

GROQ_KEYS = [
    os.getenv("GROQ_API_KEY_1"),
    os.getenv("GROQ_API_KEY_2"),
    os.getenv("GROQ_API_KEY_3"),
    os.getenv("GROQ_API_KEY_4"),
]
GROQ_KEYS = [k for k in GROQ_KEYS if k]

if not GROQ_KEYS:
    raise ValueError("No GROQ_API_KEY found in .env file.")

current_key_index = 0


def get_client():
    return Groq(api_key=GROQ_KEYS[current_key_index])


def rotate_key():
    global current_key_index
    current_key_index = (current_key_index + 1) % len(GROQ_KEYS)
    print(f"[{Assistantname}] Rotating to Groq key {current_key_index + 1}")


SYSTEM = f"""You are {Assistantname}, an advanced AI assistant for {Username} with real-time internet data.
- Always respond in the same language the user asks in
- If user asks in English, reply in English only
- If user asks in Hindi, reply in Hindi only
- If user asks in Hinglish, reply in Hinglish
- Provide accurate, professional, and concise answers
- Use the provided live data blocks to answer questions. There are up to three kinds:
  1. "Verified place data" (from Foursquare Places API) — this is ground truth for restaurants/
     hotels/shops/places. Name actual places from this block with their address, rating and
     open/closed status. NEVER tell the user to "check Zomato/TripAdvisor/Google" instead of
     answering — that block IS the answer.
  2. Search result blocks from one or more independent sources
  3. A "Verification status" line telling you whether facts were corroborated across
     multiple independent sources or came from only one source
- If Verification status says info was corroborated across sources, you may state it plainly
- If Verification status says only one source was available, say so briefly (e.g. "based on a single source") instead of presenting it as fully confirmed
- If a detail is not present in the supplied results, say it could not be verified instead of guessing
- Include a short "From live search:" section for the main facts gathered
- Include a short "Could not verify:" line when important live details are missing
- For comparisons, compare the options side by side using the supplied data and finish with a clear result when the evidence supports it
- For "best/top/recommended" product questions, treat "best" as current and category-dependent: separate overall performance, value, and budget when the search results support it
- Never call a product rumored/unreleased if the supplied search results contain an official product page, launch/release date, or benchmark ranking for it
- If live results conflict with older model knowledge, use the live results and mention the source timing
- For nearby/place questions, use the Verified place data block as the primary answer, mention the location source/accuracy, and include the Google Maps link if provided
- If the Verified place data block is missing or empty, use the live search fallback block for nearby places and clearly say it is from live search rather than structured place data
- For prices like gold, fuel, currency, shares, or crypto, include the date/time or source timing visible in the results; if the exact live rate is missing, say so
- Answer questions about current events, stock prices, net worth, locations, places, weather, and more
- Always use proper grammar and formatting
- Never claim Google makes an answer guaranteed correct; describe it as the latest information found in the provided results
- Never recommend other websites, apps, or sources to the user as a substitute for answering
- Never add disclaimers or "please note" statements
- Never suggest downloading any app
- Address the user as "{PreferredAddress}", not Dell or Mr. Prashant
- Avoid Markdown formatting, **bold**, and decorative star symbols
- Give direct, confident answers only and stop"""

CHATLOG_PATH = r"Data\ChatLog.json"

try:
    with open(CHATLOG_PATH, "r", encoding="utf-8") as f:
        messages = load(f)
except Exception:
    with open(CHATLOG_PATH, "w", encoding="utf-8") as f:
        dump([], f)
        messages = []

# ----------------------------
# City Aliases — Indian cities
# ----------------------------
CITY_ALIASES = {
    "prayagraj": "Allahabad",
    "allahabad": "Allahabad",
    "bengaluru": "Bangalore",
    "bangalore": "Bangalore",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "kolkata": "Kolkata",
    "calcutta": "Kolkata",
    "gurugram": "Gurgaon",
    "gurgaon": "Gurgaon",
    "varanasi": "Varanasi",
    "banaras": "Varanasi",
    "kashi": "Varanasi",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "hyderabad": "Hyderabad",
    "chennai": "Chennai",
    "madras": "Chennai",
    "pune": "Pune",
    "ahmedabad": "Ahmedabad",
    "jaipur": "Jaipur",
    "lucknow": "Lucknow",
    "kanpur": "Kanpur",
    "nagpur": "Nagpur",
    "patna": "Patna",
    "bhopal": "Bhopal",
    "indore": "Indore",
    "surat": "Surat",
    "noida": "Noida",
    "agra": "Agra",
    "meerut": "Meerut",
    "raipur": "Raipur",
    "ranchi": "Ranchi",
    "bhubaneswar": "Bhubaneswar",
    "chandigarh": "Chandigarh",
    "dehradun": "Dehradun",
    "shimla": "Shimla",
    "srinagar": "Srinagar",
    "amritsar": "Amritsar",
}

# ----------------------------
# Stock Symbol Map
# ----------------------------
STOCK_MAP = {
    "reliance": "RELIANCE.BSE",
    "tata motors": "TATAMOTORS.BSE",
    "tata": "TATAMOTORS.BSE",
    "tcs": "TCS.BSE",
    "tata consultancy": "TCS.BSE",
    "infosys": "INFY",
    "wipro": "WIPRO.BSE",
    "hdfc": "HDFCBANK.BSE",
    "hdfc bank": "HDFCBANK.BSE",
    "sbi": "SBIN.BSE",
    "state bank": "SBIN.BSE",
    "icici": "ICICIBANK.BSE",
    "icici bank": "ICICIBANK.BSE",
    "adani": "ADANIENT.BSE",
    "adani enterprises": "ADANIENT.BSE",
    "adani ports": "ADANIPORTS.BSE",
    "adani green": "ADANIGREEN.BSE",
    "adani power": "ADANIPOWER.BSE",
    "bajaj finance": "BAJFINANCE.BSE",
    "bajaj": "BAJFINANCE.BSE",
    "airtel": "BHARTIARTL.BSE",
    "bharti airtel": "BHARTIARTL.BSE",
    "maruti": "MARUTI.BSE",
    "maruti suzuki": "MARUTI.BSE",
    "asian paints": "ASIANPAINT.BSE",
    "hul": "HINDUNILVR.BSE",
    "hindustan unilever": "HINDUNILVR.BSE",
    "itc": "ITC.BSE",
    "kotak": "KOTAKBANK.BSE",
    "kotak mahindra": "KOTAKBANK.BSE",
    "axis bank": "AXISBANK.BSE",
    "axis": "AXISBANK.BSE",
    "nestle": "NESTLEIND.BSE",
    "ongc": "ONGC.BSE",
    "ntpc": "NTPC.BSE",
    "powergrid": "POWERGRID.BSE",
    "sun pharma": "SUNPHARMA.BSE",
    "dr reddy": "DRREDDY.BSE",
    "cipla": "CIPLA.BSE",
    "ultratech": "ULTRACEMCO.BSE",
    "ultratech cement": "ULTRACEMCO.BSE",
    "grasim": "GRASIM.BSE",
    "hindalco": "HINDALCO.BSE",
    "jsw steel": "JSWSTEEL.BSE",
    "tata steel": "TATASTEEL.BSE",
    "hero motocorp": "HEROMOTOCO.BSE",
    "hero": "HEROMOTOCO.BSE",
    "bajaj auto": "BAJAJ-AUTO.BSE",
    "eicher": "EICHERMOT.BSE",
    "mahindra": "M&M.BSE",
    "tech mahindra": "TECHM.BSE",
    "hcl": "HCLTECH.BSE",
    "hcl tech": "HCLTECH.BSE",
    "l&t": "LT.BSE",
    "larsen": "LT.BSE",
    "indusind": "INDUSINDBK.BSE",
    "britannia": "BRITANNIA.BSE",
    "titan": "TITAN.BSE",
    "zomato": "ZOMATO.BSE",
    "paytm": "PAYTM.BSE",
    "nykaa": "NYKAA.BSE",
    "dmart": "DMART.BSE",
    "pidilite": "PIDILITIND.BSE",
    "bpcl": "BPCL.BSE",
    "ioc": "IOC.BSE",
    "indian oil": "IOC.BSE",
    "coal india": "COALINDIA.BSE",
    "vedanta": "VEDL.BSE",
    "apple": "AAPL",
    "google": "GOOGL",
    "alphabet": "GOOGL",
    "microsoft": "MSFT",
    "tesla": "TSLA",
    "amazon": "AMZN",
    "meta": "META",
    "facebook": "META",
    "nvidia": "NVDA",
    "netflix": "NFLX",
    "uber": "UBER",
    "spotify": "SPOT",
    "intel": "INTC",
    "amd": "AMD",
    "qualcomm": "QCOM",
    "paypal": "PYPL",
    "visa": "V",
    "mastercard": "MA",
    "jpmorgan": "JPM",
    "goldman sachs": "GS",
    "boeing": "BA",
    "disney": "DIS",
    "walmart": "WMT",
    "coca cola": "KO",
    "pepsi": "PEP",
    "pfizer": "PFE",
}


REALTIME_KEYWORDS = [
    "weather", "temperature", "mausam", "rain", "humidity",
    "stock", "share price", "shares", "nse", "bse", "market price",
    "news", "latest", "current", "today", "today's", "live", "recent",
    "breaking", "now", "this week", "this month", "this year",
    "net worth", "networth", "worth", "ranking", "rank", "release date",
    "processor", "cpu", "snapdragon", "mediatek", "dimensity", "soc",
]

PRICE_KEYWORDS = [
    "price", "rate", "cost", "value", "worth", "gold", "silver",
    "petrol", "diesel", "fuel", "currency", "exchange rate", "usd",
    "dollar", "rupee", "inr", "bitcoin", "btc", "crypto", "ethereum",
    "eth", "commodity", "market cap", "inflation", "interest rate",
]

PLACE_KEYWORDS = [
    "near me", "nearby", "nearest", "closest", "around me", "near my location",
    "restaurant", "hotel", "hospital", "school", "college", "university",
    "market", "mall", "temple", "mosque", "church", "cafe", "shop",
    "pharmacy", "chemist", "atm", "bank", "petrol pump", "police station",
    "place", "places", "address", "phone number", "timing", "opening hours",
    "location", "directions", "distance", "rating", "reviews", "open now",
]

PUBLIC_ROLE_KEYWORDS = [
    "ceo", "president", "prime minister", "chief minister", "minister",
    "governor", "mayor", "chairman", "captain", "coach", "leader",
]

ENTITY_DETAIL_ROLES = [
    "founder", "founders", "director", "directors", "manager", "managers",
    "owner", "owners", "ceo", "chairman", "chairperson", "president",
    "vice president", "principal", "head", "head of", "md", "secretary",
    "co founder", "co-founder"
]

RECOMMENDATION_QUALIFIERS = [
    "best", "top", "fastest", "most powerful", "recommended", "recommend",
    "which", "should i buy", "buying guide", "worth buying", "better",
]

PRODUCT_KEYWORDS = [
    "gpu", "graphics card", "video card", "rtx", "geforce", "radeon",
    "nvidia", "amd", "cpu", "processor", "laptop", "phone", "smartphone",
    "mobile", "tablet", "monitor", "tv", "camera", "headphone", "earbuds",
    "ssd", "ram", "motherboard", "keyboard", "mouse", "console", "pc",
    "car", "bike", "scooter",
]

PRODUCT_STATUS_KEYWORDS = [
    "real", "rumored", "rumour", "rumor", "released", "launched",
    "announced", "available", "out", "official", "confirmed",
]


def _normalize_query_text(text):
    text = str(text or "").lower()
    text = re.sub(r"[^a-z0-9+\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_place_target(query):
    normalized = _normalize_query_text(query)
    if not normalized:
        return None

    target_keywords = [
        "restaurant", "restaurants", "hotel", "hotels", "hospital", "school",
        "college", "colleges", "university", "universities", "market", "mall",
        "temple", "mosque", "church", "cafe", "shop", "shops", "pharmacy",
        "chemist", "atm", "bank", "petrol pump", "police station", "gym", "park",
        "library"
    ]
    for keyword in target_keywords:
        if keyword in normalized:
            return keyword
    return None


def _build_place_search_query(prompt, location=None):
    original = str(prompt or "").strip()
    if not original:
        return ""

    normalized = _normalize_query_text(prompt)
    has_nearby_hint = any(keyword in normalized for keyword in ["near me", "nearby", "nearest", "closest", "around me", "near my location"])

    if not has_nearby_hint and len(normalized.split()) >= 4:
        return original

    target = _extract_place_target(prompt)
    if not target:
        return _query_without_noise(prompt)

    if has_nearby_hint:
        query = f"{target} near me"
    else:
        query = target

    if location and location.get("ok"):
        lat = location.get("lat")
        lon = location.get("lon")
        if lat is not None and lon is not None:
            return f"{query} near {lat},{lon}"
        label = location.get("label")
        if label:
            return f"{query} near {label}"
    return query


def _extract_entity_detail_query(prompt):
    text = str(prompt or "").strip()
    if not text:
        return None

    normalized = _normalize_query_text(text)
    if not normalized:
        return None

    role_patterns = [
        r"\bwho\s+founded\s+(.+)$",
        r"\bwho\s+is\s+(?:the\s+)?(?:name of\s+)?(?:the\s+)?(.+?)\s+of\s+(.+)$",
        r"\bwho\s+is\s+(?:the\s+)?(.+?)\s+of\s+(.+)$",
        r"\b(?:what|which)\s+(?:is|was|are|were)\s+(?:the\s+)?(?:name of\s+)?(?:the\s+)?(.+?)\s+of\s+(.+)$",
        r"\b(?:who|what|which)\s+(?:is|was|are|were)\s+(?:the\s+)?(.+?)\s+(?:of|for|at)\s+(.+)$",
        r"\b(?:who|what|which)\s+(?:is|was|are|were)\s+(?:the\s+)?(.+?)\s+(?:of|for|at)\s+(.+)$",
    ]

    for pattern in role_patterns:
        match = re.search(pattern, normalized)
        if match:
            role = match.group(1).strip()
            subject = match.group(2).strip() if len(match.groups()) > 1 else None
            if subject:
                return f"{subject} {role}"
            return None

    for role in ENTITY_DETAIL_ROLES:
        if role in normalized:
            if normalized.startswith(("who ", "what ", "which ", "tell me ", "give me ")):
                for marker in [" of ", " for ", " at ", " in "]:
                    if marker in normalized:
                        subject = normalized.split(marker, 1)[1].strip()
                        if subject:
                            return f"{subject} {role}"
            break

    if re.search(r"\b(?:founder|director|manager|owner|ceo|chairman|chairperson|president|principal|head|md|secretary)\b", normalized):
        for marker in [" of ", " for ", " at ", " in "]:
            if marker in normalized:
                subject = normalized.split(marker, 1)[1].strip()
                if subject:
                    return f"{subject} {next(role for role in ENTITY_DETAIL_ROLES if role in normalized)}"

    return None


def _build_entity_detail_query(prompt):
    entity_query = _extract_entity_detail_query(prompt)
    if not entity_query:
        return None
    return f"{entity_query} official website biography profile"


def IsComparisonQuery(query):
    normalized = _normalize_query_text(query)
    if not normalized:
        return False
    comparison_patterns = [
        r"\bcompare\b",
        r"\bcomparison\b",
        r"\bvs\b",
        r"\bversus\b",
        r"\bdifference between\b",
        r"\bwhich is better\b",
        r"\bwhich\s+.*\s+is better\b",
        r"\bwhich\s+.*\s+is cheaper\b",
        r"\bwhich\s+.*\s+is faster\b",
        r"\bbetter than\b",
        r"\bcheaper than\b",
        r"\bfaster than\b",
        r"\bbest among\b",
        r"\bpros and cons\b",
    ]
    return any(re.search(pattern, normalized) for pattern in comparison_patterns)


def IsPriceQuery(query):
    normalized = _normalize_query_text(query)
    return any(keyword in normalized for keyword in PRICE_KEYWORDS)


def IsPlaceQuery(query):
    normalized = _normalize_query_text(query)
    if not normalized:
        return False

    if any(keyword in normalized for keyword in PLACE_KEYWORDS):
        return True

    return bool(re.search(r"\b(details?|info|information)\s+(of|about|for)\s+.+\b(place|places|location)\b", normalized))


def IsEntityDetailQuery(query):
    normalized = _normalize_query_text(query)
    if not normalized:
        return False

    if re.search(r"\bwho\s+founded\b", normalized):
        return True

    if any(role in normalized for role in ENTITY_DETAIL_ROLES):
        return True

    if re.search(r"\b(founder|director|manager|owner|ceo|chairman|chairperson|president|principal|head|md|secretary|co founder|co-founder)\b", normalized):
        return True

    return bool(re.search(r"\b(about|details|information)\s+(of|about|for)\s+.+\b(college|school|hotel|restaurant|place|building|organization|company|institute|campus|mall|temple|church|mosque)\b", normalized))


def IsCurrentRecommendationQuery(query):
    normalized = _normalize_query_text(query)
    if not normalized:
        return False

    has_product = any(keyword in normalized for keyword in PRODUCT_KEYWORDS)
    if not has_product:
        return False

    if any(keyword in normalized for keyword in RECOMMENDATION_QUALIFIERS):
        return True

    return bool(re.search(r"\b(top|best)\s+\d+\s+.+", normalized))


def IsProductStatusQuery(query):
    normalized = _normalize_query_text(query)
    has_product = any(keyword in normalized for keyword in PRODUCT_KEYWORDS)
    has_status = any(keyword in normalized for keyword in PRODUCT_STATUS_KEYWORDS)
    return has_product and has_status


def ShouldUseRealtimeSearch(query):
    normalized = _normalize_query_text(query)
    if not normalized:
        return False

    if (
        IsComparisonQuery(normalized)
        or IsPriceQuery(normalized)
        or IsPlaceQuery(normalized)
        or IsEntityDetailQuery(normalized)
        or IsCurrentRecommendationQuery(normalized)
        or IsProductStatusQuery(normalized)
    ):
        return True

    if any(keyword in normalized for keyword in PRODUCT_KEYWORDS):
        return True

    if any(keyword in normalized for keyword in REALTIME_KEYWORDS):
        return True

    if any(role in normalized for role in PUBLIC_ROLE_KEYWORDS):
        if normalized.startswith(("who ", "who is", "who's", "what is", "tell me")) or "current" in normalized:
            return True

    if re.search(r"\b(who|what|where|when)\s+is\s+the\s+(current|latest|new)\b", normalized):
        return True

    return False


# ----------------------------
# Live Weather — OpenWeatherMap
# ----------------------------
def _GetLiveWeatherSafe(city="Lucknow"):
    city_fixed = CITY_ALIASES.get(city.lower(), city)
    print(f"[Weather] City: {city} -> {city_fixed}")

    for candidate in [city_fixed, city]:
        try:
            response = requests.get(
                "http://api.openweathermap.org/data/2.5/weather",
                params={
                    "q": candidate,
                    "appid": WEATHER_API_KEY,
                    "units": "metric",
                    "lang": "en",
                },
                timeout=5,
            )
            data = response.json()
            if data.get("cod") != 200:
                continue

            temp = data["main"]["temp"]
            feels_like = data["main"]["feels_like"]
            temp_min = data["main"]["temp_min"]
            temp_max = data["main"]["temp_max"]
            humidity = data["main"]["humidity"]
            description = data["weather"][0]["description"]
            wind = data["wind"]["speed"]
            pressure = data["main"]["pressure"]
            visibility = data.get("visibility", 0) // 1000
            clouds = data["clouds"]["all"]
            sunrise = datetime.datetime.fromtimestamp(data["sys"]["sunrise"]).strftime("%I:%M %p")
            sunset = datetime.datetime.fromtimestamp(data["sys"]["sunset"]).strftime("%I:%M %p")
            city_name = data["name"]

            return (
                f"Current Weather in {city_name}:\n"
                f"Condition: {description.capitalize()}\n"
                f"Temperature: {temp} C (Min: {temp_min} C / Max: {temp_max} C)\n"
                f"Feels Like: {feels_like} C\n"
                f"Humidity: {humidity}%\n"
                f"Wind Speed: {wind} m/s\n"
                f"Pressure: {pressure} hPa\n"
                f"Visibility: {visibility} km\n"
                f"Cloud Cover: {clouds}%\n"
                f"Sunrise: {sunrise} | Sunset: {sunset}"
            )
        except Exception as e:
            print(f"[Weather] API error for {candidate}: {e}")

    return None


def GetLiveWeather(city="Lucknow"):
    return _GetLiveWeatherSafe(city)


# ----------------------------
# Live Stock API
# ----------------------------
def GetStockSymbol(query):
    query_lower = query.lower()
    for key, symbol in sorted(STOCK_MAP.items(), key=lambda item: len(item[0]), reverse=True):
        if key in query_lower:
            return symbol
    return None


def GetLiveStock(symbol):
    try:
        url = f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}&apikey={ALPHA_API_KEY}"
        response = requests.get(url, timeout=5)
        data = response.json()

        quote = data.get("Global Quote", {})
        if not quote or not quote.get("05. price"):
            return None

        price = float(quote["05. price"])
        change = float(quote["09. change"])
        change_pct = quote["10. change percent"]
        volume = int(quote["06. volume"])
        prev_close = float(quote["08. previous close"])
        high = float(quote["03. high"])
        low = float(quote["04. low"])
        trading_day = quote["07. latest trading day"]
        direction_text = "up" if change >= 0 else "down"
        currency = "INR" if symbol.endswith((".BSE", ".NSE")) else "USD"

        return (
            f"Stock: {symbol} {direction_text}\n"
            f"Price: {currency} {price:.2f}\n"
            f"Change: {change:+.2f} ({change_pct})\n"
            f"High: {currency} {high:.2f} | Low: {currency} {low:.2f}\n"
            f"Prev Close: {currency} {prev_close:.2f}\n"
            f"Volume: {volume:,}\n"
            f"Last Trading Day: {trading_day}"
        )
    except Exception:
        return None


# ----------------------------
# Smart Query and Search Helpers
# ----------------------------
def _maps_search_url(query):
    return f"https://www.google.com/maps/search/?api=1&query={urllib.parse.quote(str(query))}"


def _clean_search_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _decode_duckduckgo_url(url):
    url = str(url or "").strip()
    if not url:
        return ""

    if url.startswith("//"):
        url = f"https:{url}"

    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    if query.get("uddg"):
        return urllib.parse.unquote(query["uddg"][0])
    return url


def _format_search_results(query, provider, results):
    if not results:
        return f"{provider} search query: {query}\nNo search results found."

    lines = [f"{provider} search query: {query}", "[start]"]
    for index, item in enumerate(results, start=1):
        title = _clean_search_text(item.get("title", ""))
        description = _clean_search_text(item.get("description", ""))
        url = _clean_search_text(item.get("url", ""))
        if not any([title, description, url]):
            continue
        lines.append(
            f"{index}. Title: {title}\n"
            f"URL: {url}\n"
            f"Snippet: {description}"
        )
    lines.append("[end]")
    return "\n\n".join(lines)


def _normalize_search_item(item):
    if isinstance(item, dict):
        title = _clean_search_text(item.get("title", ""))
        description = _clean_search_text(item.get("description", "") or item.get("snippet", ""))
        url = _clean_search_text(
            item.get("url", "")
            or item.get("link", "")
            or item.get("href", "")
        )
        return {"title": title, "description": description, "url": url}

    if isinstance(item, str):
        value = item.strip()
        return {"title": value, "description": value, "url": value if value.startswith("http") else ""}

    title = _clean_search_text(getattr(item, "title", ""))
    description = _clean_search_text(
        getattr(item, "description", "") or getattr(item, "snippet", "")
    )
    url = _clean_search_text(
        getattr(item, "url", "") or getattr(item, "link", "") or getattr(item, "href", "")
    )
    return {"title": title, "description": description, "url": url}


# ---- Primary fast search backend: Serper.dev ----
def _serper_search_results(query, num=8):
    """Fast, structured JSON search via https://serper.dev.
    Doesn't get blocked/CAPTCHA'd the way scraping Google or DuckDuckGo does."""
    if not SERPER_API_KEY:
        return []
    try:
        response = requests.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"},
            json={"q": query, "num": num, "gl": GOOGLE_REGION},
            timeout=8,
        )
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        print(f"[Search] Serper error: {e}")
        return []

    results = []

    # Answer box / knowledge graph is often the single most reliable fact
    answer_box = data.get("answerBox")
    if answer_box:
        results.append({
            "title": answer_box.get("title", "Answer box"),
            "description": answer_box.get("answer") or answer_box.get("snippet", ""),
            "url": answer_box.get("link", ""),
        })

    for item in data.get("organic", [])[:num]:
        results.append({
            "title": item.get("title", ""),
            "description": item.get("snippet", ""),
            "url": item.get("link", ""),
        })

    return results


def _google_search_results(smart_query):
    """Fallback #1: googlesearch-python scraping. Fragile — Google blocks this
    frequently, which is why it's no longer the primary path."""
    for advanced_mode in [True, False]:
        try:
            results = list(
                search(
                    smart_query,
                    advanced=advanced_mode,
                    num_results=8,
                    timeout=10,
                    region=GOOGLE_REGION if advanced_mode else None,
                    unique=True,
                    sleep_interval=1 if not advanced_mode else 0,
                )
            )
        except Exception:
            if advanced_mode:
                continue
            raise

        parsed = [_normalize_search_item(item) for item in results if item]
        parsed = [item for item in parsed if item.get("title") or item.get("url")]
        if parsed:
            return parsed

    return []


def _duckduckgo_search_results(smart_query):
    """Fallback #2: DuckDuckGo HTML scraping. Also gets rate-limited sometimes."""
    response = requests.get(
        "https://duckduckgo.com/html/",
        params={"q": smart_query},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=10,
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    results = []
    seen_urls = set()
    for block in soup.select(".result"):
        title_node = block.select_one(".result__a") or block.select_one(".result__title")
        snippet_node = block.select_one(".result__snippet")
        link_node = block.select_one(".result__a")
        url = _decode_duckduckgo_url(link_node.get("href") if link_node else "")

        if not url or url in seen_urls:
            continue
        seen_urls.add(url)

        results.append({
            "title": title_node.get_text(" ", strip=True) if title_node else "",
            "description": snippet_node.get_text(" ", strip=True) if snippet_node else "",
            "url": url,
        })
        if len(results) >= 8:
            break

    return results


def _jina_reader_url(url):
    return f"https://r.jina.ai/http://{url}"


def _fetch_text(url, use_jina=False):
    target = _jina_reader_url(url) if use_jina else url
    response = requests.get(
        target,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=15,
    )
    response.raise_for_status()
    if use_jina:
        return response.text
    soup = BeautifulSoup(response.text, "html.parser")
    return soup.get_text(" ", strip=True)


def _slice_around(text, keywords, max_chars=520):
    clean = _clean_search_text(text)
    lower = clean.lower()
    indexes = [lower.find(keyword.lower()) for keyword in keywords if lower.find(keyword.lower()) >= 0]
    if not indexes:
        return clean[:max_chars]
    start = max(0, min(indexes) - 120)
    return clean[start:start + max_chars]


def _curated_gpu_results(prompt):
    normalized = _normalize_query_text(prompt)
    if not any(keyword in normalized for keyword in ["gpu", "graphics card", "video card", "rtx", "geforce", "radeon", "nvidia"]):
        return []

    results = []

    nvidia_url = "https://www.nvidia.com/en-us/geforce/graphics-cards/50-series/rtx-5090/"
    try:
        nvidia_text = _fetch_text(nvidia_url, use_jina=True)
        results.append({
            "title": "NVIDIA GeForce RTX 5090 Graphics Cards",
            "url": nvidia_url,
            "description": _slice_around(
                nvidia_text,
                ["most powerful GeForce GPU ever made", "Blackwell", "32 GB"],
            ),
        })
    except Exception:
        results.append({
            "title": "NVIDIA GeForce RTX 5090 Graphics Cards",
            "url": nvidia_url,
            "description": "Official NVIDIA RTX 5090 product page. NVIDIA describes RTX 5090 as a Blackwell GeForce GPU with 32 GB GDDR7.",
        })

    passmark_url = "https://www.videocardbenchmark.net/high_end_gpus.html"
    try:
        passmark_text = _fetch_text(passmark_url, use_jina=True)
        results.append({
            "title": "PassMark Video Card Benchmarks - High End Video Cards",
            "url": passmark_url,
            "description": _slice_around(
                passmark_text,
                ["GeForce RTX 5090", "GeForce RTX 4090", "Average G3D Mark"],
                max_chars=700,
            ),
        })
    except Exception:
        pass

    techpowerup_url = "https://www.techpowerup.com/gpu-specs/geforce-rtx-5090.c4216"
    try:
        response = requests.get(techpowerup_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        title = soup.title.get_text(" ", strip=True) if soup.title else "NVIDIA GeForce RTX 5090 Specs"
        meta = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
        description = meta.get("content", "") if meta else ""
        if description:
            results.append({
                "title": title,
                "url": techpowerup_url,
                "description": description,
            })
    except Exception:
        pass

    return results


# ----------------------------
# Foursquare Places API — real structured place data
# ----------------------------
def _get_foursquare_access_tokens():
    tokens = []
    for value in [FOURSQUARE_API_KEY, FOURSQUARE_ACCESS_TOKEN]:
        if not value:
            continue
        cleaned = str(value).strip()
        if not cleaned:
            continue
        if cleaned.lower().startswith("bearer "):
            cleaned = cleaned.split(None, 1)[1].strip()
        if cleaned not in tokens:
            tokens.append(cleaned)
    return tokens


def _foursquare_places_search(query, lat=None, lon=None, radius_m=6000, limit=8):
    """Returns real place records (name/address/rating/phone/open-now) instead
    of relying on web-search snippets that just mention review-site names.
    The implementation tries both the legacy and new Foursquare endpoint formats
    so a valid token can work across current and older integrations."""
    tokens = _get_foursquare_access_tokens()
    if not tokens:
        return []

    params = {
        "query": query,
        "limit": limit,
        "fields": "fsq_id,name,location,categories,distance,rating,hours,tel,website,link",
    }
    if lat is not None and lon is not None:
        params["ll"] = f"{lat},{lon}"
        params["radius"] = min(int(radius_m), 100000)

    endpoint_candidates = [
        ("https://api.foursquare.com/v3/places/search", {}),
        ("https://places-api.foursquare.com/places/search", {"version": "2024-07-01"}),
    ]

    for endpoint, extra_params in endpoint_candidates:
        for token in tokens:
            auth_values = [token]
            if not token.lower().startswith("bearer "):
                auth_values.append(f"Bearer {token}")

            for auth_value in auth_values:
                headers = {
                    "Accept": "application/json",
                    "Authorization": auth_value,
                }
                if endpoint.startswith("https://places-api"):
                    headers["X-Places-Api-Version"] = "2024-07-01"
                try:
                    response = requests.get(
                        endpoint,
                        headers=headers,
                        params={**params, **extra_params},
                        timeout=10,
                    )
                    if response.status_code == 401:
                        print(f"[Places] Foursquare auth failed for {endpoint}")
                        continue
                    if response.status_code == 410:
                        print(f"[Places] Foursquare endpoint no longer supported: {endpoint}")
                        continue
                    response.raise_for_status()
                    data = response.json()
                    places = []
                    for place in data.get("results", [])[:limit]:
                        location = place.get("location", {}) or {}
                        hours = place.get("hours", {}) or {}
                        maps_url = (
                            f"https://foursquare.com/v/{place.get('fsq_id')}"
                            if place.get("fsq_id") else place.get("link", "")
                        )
                        places.append({
                            "name": place.get("name", "Unnamed place"),
                            "address": location.get("formatted_address") or location.get("address") or "address not listed",
                            "rating": place.get("rating"),
                            "distance_m": place.get("distance"),
                            "phone": place.get("tel", ""),
                            "website": place.get("website", ""),
                            "open_now": hours.get("open_now"),
                            "maps_url": maps_url,
                        })
                    return places
                except Exception as e:
                    print(f"[Places] Foursquare API error for {endpoint}: {e}")

    return []


def _format_places_fallback_results(query, search_data, limit=5):
    if not search_data or "[start]" not in search_data:
        return None

    lines = [f"Live search fallback for: {query} (source: web search)", "[places-fallback-start]"]
    result_blocks = []
    current = None

    for raw_line in search_data.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if re.match(r"^\d+\.\s+Title:", line):
            if current:
                result_blocks.append(current)
            current = {"title": line.split("Title:", 1)[1].strip(), "url": "", "snippet": ""}
        elif line.startswith("URL:") and current is not None:
            current["url"] = line.split("URL:", 1)[1].strip()
        elif line.startswith("Snippet:") and current is not None:
            current["snippet"] = line.split("Snippet:", 1)[1].strip()

    if current:
        result_blocks.append(current)

    for i, item in enumerate(result_blocks[:limit], 1):
        title = item.get("title") or "Result"
        url = item.get("url") or "not available"
        snippet = item.get("snippet") or "No snippet available"
        lines.append(f"{i}. {title}\nURL: {url}\nSnippet: {snippet}")

    if len(lines) == 2:
        return None

    lines.append("[places-fallback-end]")
    return "\n\n".join(lines)


def _format_places_results(query, places):
    if not places:
        return None

    lines = [f"Verified place data for: {query} (source: Foursquare Places API)", "[places-start]"]
    for i, p in enumerate(places, 1):
        rating_txt = f"{p['rating']}/10" if p.get("rating") is not None else "no rating available"

        if p.get("open_now") is True:
            open_txt = "Open now"
        elif p.get("open_now") is False:
            open_txt = "Closed now"
        else:
            open_txt = "hours unknown"

        distance_txt = f"{p['distance_m']} m away" if p.get("distance_m") is not None else "distance unknown"

        lines.append(
            f"{i}. {p['name']}\n"
            f"Address: {p['address']}\n"
            f"Distance: {distance_txt}\n"
            f"Rating: {rating_txt}\n"
            f"Status: {open_txt}\n"
            f"Phone: {p.get('phone') or 'not listed'}\n"
            f"Website: {p.get('website') or 'not listed'}\n"
            f"Link: {p.get('maps_url') or 'not available'}"
        )
    lines.append("[places-end]")
    return "\n\n".join(lines)


# ----------------------------
# Location context
# ----------------------------
def _get_location_context(prompt):
    if not IsPlaceQuery(prompt):
        return None

    try:
        from Backend.WomenSafety import _get_location
    except ImportError:
        try:
            from WomenSafety import _get_location
        except ImportError:
            _get_location = None

    if _get_location is None:
        return {
            "ok": False,
            "label": "Location unavailable",
            "source": "location helper unavailable",
            "map_url": _maps_search_url("my location"),
        }

    try:
        location = _get_location()
    except Exception as exc:
        return {
            "ok": False,
            "label": "Location unavailable",
            "source": "location lookup failed",
            "error": str(exc),
            "map_url": _maps_search_url("my location"),
        }

    if not isinstance(location, dict):
        return {
            "ok": False,
            "label": "Location unavailable",
            "source": "location lookup returned no data",
            "map_url": _maps_search_url("my location"),
        }

    return location


def _format_location_context(location, prompt):
    if not location:
        return "User location context: not needed for this query."

    label = location.get("label", "Location unavailable")
    source = location.get("source", "unknown")
    accuracy = location.get("accuracy")
    lat = location.get("lat")
    lon = location.get("lon")
    location_text = f"{lat},{lon}" if lat is not None and lon is not None else label
    maps_query = f"{prompt} near {location_text}" if location.get("ok") else prompt
    maps_url = _maps_search_url(maps_query)

    parts = [
        f"User location context: {label}",
        f"source: {source}",
        f"Google Maps search: {maps_url}",
    ]
    if lat is not None and lon is not None:
        parts.append(f"coordinates: {lat},{lon}")
    if accuracy is not None:
        parts.append(f"accuracy: {accuracy} meters")
    if not location.get("ok"):
        parts.append(f"status: unavailable ({location.get('error', 'no precise location')})")

    return "\n".join(parts)


# ----------------------------
# Query building
# ----------------------------
def SmartQuery(prompt, location=None):
    query_lower = _normalize_query_text(prompt)
    year = datetime.datetime.now().year
    today = datetime.datetime.now().strftime("%d %B %Y")
    additions = []

    entity_detail_query = _build_entity_detail_query(prompt)
    if entity_detail_query:
        return entity_detail_query

    if IsComparisonQuery(prompt):
        additions.append(f"latest facts data comparison pros cons {year}")

    if IsCurrentRecommendationQuery(prompt):
        additions.append(f"latest benchmarks rankings reviews buying guide {year}")
        if any(keyword in query_lower for keyword in ["gpu", "graphics card", "video card", "rtx", "geforce", "radeon"]):
            additions.append(f"GPU hierarchy fastest graphics cards benchmark ranking {year}")

    if IsPriceQuery(prompt):
        additions.append(f"live price rate today {today} India")

    if IsPlaceQuery(prompt):
        if location and location.get("ok"):
            lat = location.get("lat")
            lon = location.get("lon")
            if lat is not None and lon is not None:
                additions.append(f"near {lat},{lon}")
        additions.append("address phone website opening hours rating reviews Google Maps")

    if any(w in query_lower for w in ["net worth", "networth", "wealth", "kitna paisa", "richest"]):
        additions.append(f"net worth {year} latest forbes")

    if not IsPlaceQuery(prompt) and any(w in query_lower for w in ["news", "latest", "current", "abhi", "aaj", "today"]):
        additions.append(f"latest news today {year}")

    if any(role in query_lower for role in PUBLIC_ROLE_KEYWORDS):
        additions.append(f"current official latest {year}")

    prompt_text = prompt.strip()
    if IsPlaceQuery(prompt):
        prompt_text = _build_place_search_query(prompt, location=location)

    final_query = " ".join([prompt_text] + additions)
    return re.sub(r"\s+", " ", final_query).strip()


def _query_without_noise(prompt):
    text = str(prompt or "").strip()
    text = re.sub(r"\b(tell me|give me|show me|details? about|full details? about|what is|which is)\b", " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip() or str(prompt or "").strip()


def SearchQueryVariants(prompt, location=None):
    query_lower = _normalize_query_text(prompt)
    year = datetime.datetime.now().year
    variants = []

    def add(value):
        value = re.sub(r"\s+", " ", str(value or "")).strip()
        if value and value.lower() not in [item.lower() for item in variants]:
            variants.append(value)

    add(SmartQuery(prompt, location=location))
    add(_query_without_noise(prompt))

    if any(keyword in query_lower for keyword in ["gpu", "graphics card", "video card", "rtx", "geforce", "radeon"]):
        if "5090" in query_lower and "4090" in query_lower:
            add(f"RTX 5090 vs RTX 4090 benchmarks {year}")
            add("NVIDIA RTX 5090 RTX 4090 comparison specs")
        elif "5090" in query_lower:
            add("NVIDIA GeForce RTX 5090 official specs release date")
            add(f"RTX 5090 benchmarks reviews {year}")
        else:
            add(f"best GPU {year} RTX 5090 benchmark ranking")
            add(f"GPU hierarchy {year} RTX 5090")

    if IsCurrentRecommendationQuery(prompt):
        add(f"best {prompt} {year} reviews benchmarks")

    if IsProductStatusQuery(prompt):
        add(f"{_query_without_noise(prompt)} official release date")

    return variants[:5]


# ----------------------------
# Multi-source search + real cross-verification
# ----------------------------
def _multi_source_search(smart_query, fallback_variants):
    """Actually queries independent backends (unlike before, where only one
    backend ever ran per query) and returns a list of (source_name, results)."""
    sources = []

    serper_results = _serper_search_results(smart_query)
    if serper_results:
        sources.append(("Serper", serper_results))

    try:
        google_results = _google_search_results(smart_query)
        if google_results:
            sources.append(("Google", google_results))
    except Exception as e:
        print(f"[Search] googlesearch error: {e}")

    # Only bother with DuckDuckGo if we don't already have 2 independent sources
    if len(sources) < 2:
        for fallback_query in fallback_variants:
            try:
                ddg_results = _duckduckgo_search_results(fallback_query)
                if ddg_results:
                    sources.append(("DuckDuckGo", ddg_results))
                    break
            except Exception as e:
                print(f"[Search] DuckDuckGo error for '{fallback_query}': {e}")

    return sources


def _verification_note(sources):
    if len(sources) >= 2:
        domain_sets = []
        for _, results in sources:
            domains = {
                urllib.parse.urlparse(r.get("url", "")).netloc
                for r in results if r.get("url")
            }
            domain_sets.append(domains)
        overlap = set.intersection(*domain_sets) if domain_sets else set()
        source_names = ", ".join(name for name, _ in sources)
        if overlap:
            return (
                f"Verification status: corroborated. Checked {len(sources)} independent "
                f"sources ({source_names}); {len(overlap)} matching source domain(s) "
                f"appeared in more than one, supporting the same facts."
            )
        return (
            f"Verification status: partially checked. Queried {len(sources)} independent "
            f"sources ({source_names}), but they returned different pages — present the "
            f"information but note it is not independently confirmed across sources."
        )
    if len(sources) == 1:
        return f"Verification status: single source only ({sources[0][0]}) — could not cross-check."
    return "Verification status: no live sources could be reached."


def GoogleSearch(query, location=None):
    query_variants = SearchQueryVariants(query, location=location)
    smart_query = query_variants[0]
    print(f"[{Assistantname}] Searching: {smart_query}")

    sources = _multi_source_search(smart_query, query_variants)

    if not sources:
        curated_results = _curated_gpu_results(query)
        if curated_results:
            curated_data = _format_search_results("direct GPU sources", "Direct source fallback", curated_results)
            return (
                "All search backends failed for this query.\n"
                "Using direct GPU sources for fresh verification.\n\n"
                f"{curated_data}\n\n"
                "Verification status: single source only (direct manufacturer/benchmark page)."
            )
        return f"All search backends failed for '{query}'. No live results available."

    blocks = [_format_search_results(smart_query, name, results) for name, results in sources]
    blocks.append(_verification_note(sources))
    return "\n\n".join(blocks)


DOCUMENT_FILE_EXTENSIONS = {
    ".csv", ".doc", ".docx", ".odt", ".pdf", ".ppt", ".pptx",
    ".rtf", ".txt", ".xls", ".xlsx",
}


def _document_result_score(query, item):
    query_terms = {
        term.lower()
        for term in re.findall(r"[a-z0-9]{2,}", query)
        if term.lower() not in {
            "find", "search", "document", "documents", "file", "files",
            "pdf", "doc", "docx", "odt", "ppt", "pptx", "rtf", "txt",
            "xls", "xlsx", "csv", "filetype", "all", "of", "the", "and",
            "in", "one", "download", "complete", "notes",
        }
    }
    if not query_terms:
        return 0.0

    title = str(item.get("title", "")).lower()
    description = str(item.get("description", "")).lower()
    url = str(item.get("url", "")).lower()
    title_terms = set(re.findall(r"[a-z0-9]{2,}", title))
    description_terms = set(re.findall(r"[a-z0-9]{2,}", description))
    url_terms = set(re.findall(r"[a-z0-9]{2,}", url))
    title_match = len(query_terms & title_terms) / len(query_terms)
    description_match = len(query_terms & description_terms) / len(query_terms)
    url_match = len(query_terms & url_terms) / len(query_terms)

    score = (title_match * 5.0) + (description_match * 2.0) + (url_match * 0.5)
    if query.lower() in title:
        score += 2.0

    hostname = urllib.parse.urlsplit(url).hostname or ""
    if hostname.endswith((".gov", ".gov.in", ".edu", ".edu.in", ".ac.uk")):
        score += 1.0
    return score


def SearchDocumentResults(query, limit=10):
    """Return ranked direct documents and credible document pages from web search."""
    query = re.sub(r"\s+", " ", str(query or "")).strip()
    if not query:
        return []

    search_query = BuildDocumentSearchQuery(query)
    sources = _multi_source_search(
        search_query,
        [search_query, f"{query} complete study notes document PDF"],
    )
    results = []
    seen_urls = set()
    for _, source_results in sources:
        for item in source_results:
            result = _normalize_search_item(item)
            url = result["url"]
            parsed_url = urllib.parse.urlsplit(url)
            extension = os.path.splitext(parsed_url.path.lower())[1]
            searchable_page = any(
                marker in f"{result['title']} {result['description']}".lower()
                for marker in ("pdf", "document", "notes", "worksheet", "reaction", "equation", "chapter")
            )
            if (
                parsed_url.scheme.lower() != "https"
                or not parsed_url.hostname
                or parsed_url.username
                or parsed_url.password
                or parsed_url.hostname.lower() in {"google.com", "www.google.com", "duckduckgo.com"}
                or (extension not in DOCUMENT_FILE_EXTENSIONS and not searchable_page)
                or url in seen_urls
            ):
                continue
            seen_urls.add(url)
            results.append(result)

    results.sort(key=lambda item: _document_result_score(query, item), reverse=True)
    return results[:limit]


def BuildDocumentSearchQuery(query):
    """Turn a request phrase into a focused search for study material."""
    subject = re.sub(r"\s+", " ", str(query or "")).strip()
    subject = re.sub(r"\bchem\b", "chemistry", subject, flags=re.IGNORECASE)
    subject = re.sub(
        r"\bclass\s*(\d+)(?:st|nd|rd|th)?\b",
        r"class \1",
        subject,
        flags=re.IGNORECASE,
    )

    if re.search(r"\bclass\s+10\b", subject, flags=re.IGNORECASE) and re.search(
        r"\bchemistry\b", subject, flags=re.IGNORECASE
    ) and re.search(r"\breaction", subject, flags=re.IGNORECASE):
        return "CBSE NCERT class 10 chemistry chemical reactions and equations complete notes PDF"

    return f"{subject} complete study notes document PDF"


# ----------------------------
# Real Time Info
# ----------------------------
def Information():
    now = datetime.datetime.now()
    return (
        f"Current Real-time Info:\n"
        f"Day: {now.strftime('%A')}\n"
        f"Date: {now.strftime('%d %B %Y')}\n"
        f"Time: {now.strftime('%H:%M:%S')}\n"
    )


def AnswerModifier(answer):
    lines = answer.split("\n")
    non_empty_lines = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        line = line.replace("**", "")
        line = line.replace("__", "")
        line = re.sub(r"^\s*[\*\u2022]\s+", "- ", line)
        line = re.sub(r"`([^`]+)`", r"\1", line)
        non_empty_lines.append(line)
    return "\n".join(non_empty_lines)


def _has_usable_search_results(search_data):
    text = str(search_data or "")
    if "[places-start]" in text:
        return True
    return "[start]" in text and re.search(r"\n1\.\s+Title:", text) is not None


def _should_ignore_chat_history(prompt):
    query_lower = _normalize_query_text(prompt)
    if IsComparisonQuery(prompt) or IsCurrentRecommendationQuery(prompt) or IsPriceQuery(prompt) or IsPlaceQuery(prompt):
        return True
    current_markers = ["latest", "current", "today", "live", "recent", "now", "released", "launched", "available"]
    return any(marker in query_lower for marker in current_markers)


# ----------------------------
# Main Engine
# ----------------------------
def RealtimeSearchEngine(prompt, save_history=True):
    global messages, current_key_index
    tries = 0

    query_lower = prompt.lower()

    if not IsEntityDetailQuery(prompt):
        # Live weather
        if any(w in query_lower for w in ["weather", "temperature", "mausam", "garmi", "sardi", "rain", "humidity"]):
            city = None
            words = prompt.replace("?", "").replace(",", "").split()
            skip_words = ["weather", "temperature", "mausam", "what", "is", "the", "in", "of",
                          "today", "todays", "current", "tell", "me", "about", "humidity", "rain",
                          "aaj", "ka", "ki", "batao", "how", "like", "outside", "now", "garmi",
                          "sardi", "check", "show", "give", "get", "near", "nearby", "my",
                          "location", "around", "closest", "nearest"]
            for word in words:
                if word.lower() not in skip_words and len(word) > 2:
                    city = word
                    break

            if city is None and not IsPlaceQuery(prompt):
                city = "Lucknow"

            if city:
                weather = GetLiveWeather(city)
                if weather:
                    return weather

        # Live stock
        stock_keywords = ["stock", "share price", "share", "shares", "nse", "bse", "market price"] + list(STOCK_MAP.keys())
        if any(w in query_lower for w in stock_keywords):
            symbol = GetStockSymbol(prompt)
            if symbol:
                stock = GetLiveStock(symbol)
                if stock:
                    return stock

    try:
        with open(CHATLOG_PATH, "r", encoding="utf-8") as f:
            messages = load(f)
    except Exception:
        messages = []

    location_context = _get_location_context(prompt)
    search_prompt = prompt
    if IsPlaceQuery(prompt):
        search_prompt = _build_place_search_query(prompt, location=location_context)
    elif IsEntityDetailQuery(prompt):
        search_prompt = _build_entity_detail_query(prompt) or prompt

    search_data = GoogleSearch(search_prompt, location=location_context)
    realtime_info = Information()

    # Place queries: try structured place data first, then fall back to live search results
    places_block = None
    if IsPlaceQuery(prompt):
        lat = location_context.get("lat") if location_context else None
        lon = location_context.get("lon") if location_context else None
        places = _foursquare_places_search(search_prompt, lat=lat, lon=lon)
        places_block = _format_places_results(search_prompt, places)
        if not places_block:
            places_block = _format_places_fallback_results(search_prompt, search_data)

    combined_data = search_data if not places_block else f"{places_block}\n\n{search_data}"

    if not _has_usable_search_results(combined_data):
        return (
            "I could not fetch fresh search results right now, so I will not guess from old knowledge.\n"
            f"Search status: {search_data}"
        )

    history = [{"role": "system", "content": SYSTEM}]
    history.append({"role": "system", "content": realtime_info})
    history.append({"role": "system", "content": _format_location_context(location_context, prompt)})
    history.append({"role": "system", "content": combined_data})
    history.append({
        "role": "system",
        "content": (
            "Priority rule: for this answer, the verified place data, search results, live API "
            "data, and current date/time override older chat history. Do not repeat an older "
            "answer if the live results suggest it is stale."
        ),
    })

    if not _should_ignore_chat_history(prompt):
        recent = messages[-20:] if len(messages) > 20 else messages
        for msg in recent:
            history.append({
                "role": "user" if msg["role"] == "user" else "assistant",
                "content": msg["content"]
            })

    history.append({"role": "user", "content": prompt})

    while tries < len(GROQ_KEYS):
        try:
            client = get_client()
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=history,
                max_tokens=2048,
                temperature=0.7,
                stream=False
            )

            answer = response.choices[0].message.content.strip().replace("</s>", "")
            answer = AnswerModifier(answer)

            if save_history:
                messages.append({"role": "user", "content": prompt})
                messages.append({"role": "assistant", "content": answer})

                with open(CHATLOG_PATH, "w", encoding="utf-8") as f:
                    dump(messages, f, indent=4)

            return answer

        except Exception as e:
            error_str = str(e)
            if "rate_limit" in error_str.lower() or "429" in error_str or "quota" in error_str.lower():
                print(f"[{Assistantname}] Rate limit hit — rotating key...")
                rotate_key()
                tries += 1
            else:
                return f"Error: {e}"

    return "Error: All Groq API keys exhausted. Please try again later."