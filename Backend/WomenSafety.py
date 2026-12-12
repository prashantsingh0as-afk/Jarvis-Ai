import json
import os
import re
import subprocess
import time
import urllib.parse
import webbrowser
from datetime import datetime

import requests
from dotenv import load_dotenv


load_dotenv(override=True)

Username = os.getenv("Username", "User")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "Data")
CONFIG_PATH = os.path.join(DATA_DIR, "WomenSafetyConfig.json")
LOG_PATH = os.path.join(DATA_DIR, "WomenSafetyLog.jsonl")

DEFAULT_CONFIG = {
    "emergency_contacts": [
        {"name": "Emergency Services", "phone": "112"}
    ],
    "default_country_code": os.getenv("WOMEN_SAFETY_COUNTRY_CODE", "+91"),
    "default_route_destination": "nearest police station",
    "open_whatsapp_alerts": True,
    "open_phone_dialer": True,
    "open_safe_route": True,
}

SOS_PHRASES = {
    "help",
    "help me",
    "sos",
    "emergency",
    "bachao",
    "mujhe bachao",
    "save me",
    "i am in danger",
    "danger",
    "women safety help",
    "safety help",
}


def _ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def _normalize_query(text):
    text = str(text or "").lower()
    text = re.sub(r"[^a-z0-9+\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _clean_phone(raw_phone):
    raw_phone = str(raw_phone or "").strip()
    has_plus = raw_phone.startswith("+")
    digits = re.sub(r"\D", "", raw_phone)
    if not digits:
        return ""
    if has_plus:
        return f"+{digits}"
    return digits


def _dedupe_contacts(contacts):
    deduped = []
    seen = set()
    for index, contact in enumerate(contacts, start=1):
        if isinstance(contact, dict):
            phone = _clean_phone(contact.get("phone", ""))
            name = str(contact.get("name", "")).strip() or f"Emergency Contact {index}"
        else:
            phone = _clean_phone(contact)
            name = f"Emergency Contact {index}"

        if not phone or phone in seen:
            continue
        seen.add(phone)
        deduped.append({"name": name, "phone": phone})
    return deduped


def load_config():
    _ensure_data_dir()
    if not os.path.exists(CONFIG_PATH):
        save_config(DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as file:
            config = json.load(file)
    except (json.JSONDecodeError, OSError):
        config = {}

    merged = dict(DEFAULT_CONFIG)
    merged.update(config if isinstance(config, dict) else {})
    merged["emergency_contacts"] = _dedupe_contacts(
        merged.get("emergency_contacts") or DEFAULT_CONFIG["emergency_contacts"]
    )
    return merged


def save_config(config):
    _ensure_data_dir()
    safe_config = dict(DEFAULT_CONFIG)
    safe_config.update(config if isinstance(config, dict) else {})
    safe_config["emergency_contacts"] = _dedupe_contacts(
        safe_config.get("emergency_contacts") or []
    )
    with open(CONFIG_PATH, "w", encoding="utf-8") as file:
        json.dump(safe_config, file, indent=2)
    return safe_config


def extract_phone_numbers(text):
    numbers = []
    for match in re.findall(r"\+?\d[\d\s().-]{1,}\d|\b\d{3}\b", str(text or "")):
        phone = _clean_phone(match)
        if phone and phone not in numbers:
            numbers.append(phone)
    return numbers


def save_contact_settings(numbers_text, default_route_destination=None, default_country_code=None):
    config = load_config()
    numbers = extract_phone_numbers(numbers_text)
    if not numbers:
        return False, "Please enter at least one emergency number."

    contacts = [
        {"name": f"Emergency Contact {index}", "phone": phone}
        for index, phone in enumerate(numbers, start=1)
    ]
    config["emergency_contacts"] = contacts

    if default_route_destination is not None:
        destination = str(default_route_destination).strip()
        if destination:
            config["default_route_destination"] = destination

    if default_country_code is not None:
        country_code = _clean_phone(default_country_code)
        if country_code and not country_code.startswith("+"):
            country_code = f"+{country_code}"
        if country_code:
            config["default_country_code"] = country_code

    save_config(config)
    return True, f"Saved {len(contacts)} emergency contact(s)."


def _format_contacts(contacts):
    if not contacts:
        return "No emergency contacts are saved yet."
    lines = ["Emergency contacts:"]
    for index, contact in enumerate(contacts, start=1):
        lines.append(f"{index}. {contact['name']} - {contact['phone']}")
    return "\n".join(lines)


def _phone_for_whatsapp(phone, default_country_code):
    phone = _clean_phone(phone)
    if not phone:
        return ""

    digits = re.sub(r"\D", "", phone)
    if len(digits) <= 5:
        return ""

    if phone.startswith("+"):
        return digits

    default_digits = re.sub(r"\D", "", default_country_code or "")
    if len(digits) == 10 and default_digits:
        return f"{default_digits}{digits}"
    return digits


def _maps_search_url(query):
    return f"https://www.google.com/maps/search/?api=1&query={urllib.parse.quote(str(query))}"


def _extract_lat_lon(text):
    match = re.search(r"(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)", str(text or ""))
    if not match:
        return None, None
    return match.group(1), match.group(2)


def _manual_location_from_config(config):
    manual = (config or {}).get("manual_location")
    if not isinstance(manual, dict):
        return None

    label = str(manual.get("label") or "").strip()
    map_url = str(manual.get("map_url") or "").strip()
    lat = manual.get("lat")
    lon = manual.get("lon")

    if not label and not map_url:
        return None

    if not map_url:
        map_url = _maps_search_url(label)

    location = {
        "ok": True,
        "source": "manual",
        "label": label or "Manual safety location",
        "map_url": map_url,
    }
    if lat and lon:
        location["lat"] = lat
        location["lon"] = lon
    return location


def _get_windows_location():
    if os.name != "nt":
        return None

    script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Devices.Geolocation.Geolocator,Windows.Devices.Geolocation,ContentType=WindowsRuntime]
$null = [Windows.Devices.Geolocation.Geoposition,Windows.Devices.Geolocation,ContentType=WindowsRuntime]
$null = [Windows.Foundation.IAsyncOperation`1,Windows.Foundation,ContentType=WindowsRuntime]
$geolocator = [Windows.Devices.Geolocation.Geolocator]::new()
$geolocator.DesiredAccuracy = [Windows.Devices.Geolocation.PositionAccuracy]::High
$op = $geolocator.GetGeopositionAsync()
$method = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 } |
    Select-Object -First 1
$task = $method.MakeGenericMethod([Windows.Devices.Geolocation.Geoposition]).Invoke($null, @($op))
if (-not $task.Wait(10000)) { throw 'Timed out waiting for Windows location.' }
$pos = $task.Result
$coord = $pos.Coordinate.Point.Position
if ($null -eq $coord.Latitude -or $null -eq $coord.Longitude) {
    throw 'Windows returned empty coordinates. Enable Location Services and allow desktop apps.'
}
[pscustomobject]@{
    latitude = $coord.Latitude
    longitude = $coord.Longitude
    accuracy = $pos.Coordinate.Accuracy
    source = 'windows'
} | ConvertTo-Json -Compress
"""
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            timeout=14,
            creationflags=creationflags,
        )
        if result.returncode != 0:
            return None

        output = result.stdout.strip().splitlines()
        if not output:
            return None
        data = json.loads(output[-1])
        lat = data.get("latitude")
        lon = data.get("longitude")
        if lat is None or lon is None:
            return None

        accuracy = data.get("accuracy")
        label = "Current Windows location"
        if accuracy is not None:
            try:
                label = f"Current Windows location, accuracy about {int(float(accuracy))} meters"
            except (TypeError, ValueError):
                pass

        query = f"{lat},{lon}"
        return {
            "ok": True,
            "source": "windows",
            "lat": lat,
            "lon": lon,
            "accuracy": accuracy,
            "label": label,
            "map_url": _maps_search_url(query),
        }
    except Exception:
        return None


def _get_location(config=None):
    windows_location = _get_windows_location()
    if windows_location:
        return windows_location

    try:
        response = requests.get("https://ipapi.co/json/", timeout=4)
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        return {
            "ok": False,
            "source": "ip",
            "label": "Location unavailable",
            "map_url": "https://www.google.com/maps/search/?api=1&query=my+location",
            "error": str(exc),
        }

    lat = data.get("latitude")
    lon = data.get("longitude")
    city = data.get("city") or ""
    region = data.get("region") or ""
    country = data.get("country_name") or data.get("country") or ""
    parts = [part for part in (city, region, country) if part]
    label = ", ".join(parts) if parts else "Approximate location"

    if lat is None or lon is None:
        return {
            "ok": False,
            "source": "ip",
            "label": label,
            "map_url": "https://www.google.com/maps/search/?api=1&query=my+location",
            "error": "Coordinates missing from location provider.",
        }

    query = f"{lat},{lon}"
    return {
        "ok": True,
        "source": "ip",
        "lat": lat,
        "lon": lon,
        "label": label,
        "map_url": _maps_search_url(query),
    }


def _build_alert_message(location):
    now = datetime.now().strftime("%d %b %Y, %I:%M %p")
    map_url = location.get("map_url", "")
    location_text = location.get("label", "Location unavailable")
    return (
        f"EMERGENCY SOS from {Username}. I need help now.\n"
        f"Time: {now}\n"
        f"Last known location: {location_text}\n"
        f"Map: {map_url}"
    )


def build_safe_route_url(destination=None, location=None):
    destination = (destination or load_config().get("default_route_destination") or "nearest police station").strip()
    params = {
        "api": "1",
        "destination": destination,
        "travelmode": "walking",
    }
    if location and location.get("ok"):
        if location.get("lat") and location.get("lon"):
            params["origin"] = f"{location.get('lat')},{location.get('lon')}"
        elif location.get("label"):
            params["origin"] = location.get("label")
    url_params = urllib.parse.urlencode(params)
    return f"https://www.google.com/maps/dir/?{url_params}"


def open_safe_route(destination=None):
    location = _get_location()
    url = build_safe_route_url(destination=destination, location=location)
    webbrowser.open(url)
    place = destination or load_config().get("default_route_destination") or "nearest police station"
    return f"Opened a walking route to {place}."


def _write_log(event):
    try:
        _ensure_data_dir()
        event = dict(event)
        event["logged_at"] = datetime.now().isoformat(timespec="seconds")
        with open(LOG_PATH, "a", encoding="utf-8") as file:
            file.write(json.dumps(event) + "\n")
    except Exception:
        pass


def trigger_sos():
    config = load_config()
    contacts = config.get("emergency_contacts") or []
    if not contacts:
        return "No emergency contacts are saved. Say: set emergency number 9876543210."

    location = _get_location()
    message = _build_alert_message(location)
    encoded_message = urllib.parse.quote(message)

    opened_whatsapp = 0
    skipped_whatsapp = 0
    for contact in contacts:
        whatsapp_phone = _phone_for_whatsapp(
            contact.get("phone", ""),
            config.get("default_country_code", "+91"),
        )
        if not whatsapp_phone:
            skipped_whatsapp += 1
            continue
        if config.get("open_whatsapp_alerts", True):
            webbrowser.open_new_tab(f"https://wa.me/{whatsapp_phone}?text={encoded_message}")
            opened_whatsapp += 1
            time.sleep(0.25)

    dialed_phone = ""
    if config.get("open_phone_dialer", True) and contacts:
        dialed_phone = contacts[0].get("phone", "")
        if dialed_phone:
            webbrowser.open(f"tel:{urllib.parse.quote(dialed_phone)}")

    route_message = ""
    if config.get("open_safe_route", True):
        route_url = build_safe_route_url(
            config.get("default_route_destination", "nearest police station"),
            location,
        )
        webbrowser.open_new_tab(route_url)
        route_message = " Safe route opened in Maps."

    _write_log({
        "type": "sos",
        "contacts": contacts,
        "location_ok": location.get("ok", False),
        "map_url": location.get("map_url"),
        "opened_whatsapp": opened_whatsapp,
        "dialed_phone": dialed_phone,
    })

    parts = [
        "SOS activated.",
        f"WhatsApp alert drafts opened for {opened_whatsapp} contact(s).",
    ]
    if skipped_whatsapp:
        parts.append(f"{skipped_whatsapp} short emergency number(s) were kept for dialer only.")
    if dialed_phone:
        parts.append(f"Dialer opened for {dialed_phone}.")
    if route_message:
        parts.append(route_message.strip())
    parts.append("On Android this can send SMS/call directly after permissions are granted.")
    return " ".join(parts)


def preview_sos():
    config = load_config()
    contacts = config.get("emergency_contacts") or []
    location = _get_location()
    route_url = build_safe_route_url(
        config.get("default_route_destination", "nearest police station"),
        location,
    )
    message = _build_alert_message(location)
    source = location.get("source", "unknown")
    if source == "windows":
        location_status = "live Windows location"
    elif source == "ip":
        location_status = "approximate IP location"
    else:
        location_status = "approx/unavailable"
    if location.get("accuracy") is not None:
        try:
            location_status += f" ({int(float(location.get('accuracy')))}m accuracy)"
        except (TypeError, ValueError):
            pass
    return (
        "SOS test only. Nothing was called or sent.\n"
        f"{_format_contacts(contacts)}\n"
        f"Location status: {location_status}\n"
        f"Safe route: {route_url}\n"
        f"Alert message preview:\n{message}"
    )


def _replace_contacts_from_query(query):
    numbers = extract_phone_numbers(query)
    if not numbers:
        return "Please give the emergency number. Example: set emergency number 9876543210."

    config = load_config()
    config["emergency_contacts"] = [
        {"name": f"Emergency Contact {index}", "phone": phone}
        for index, phone in enumerate(numbers, start=1)
    ]
    save_config(config)
    return f"Emergency contact list updated.\n{_format_contacts(config['emergency_contacts'])}"


def _add_contacts_from_query(query):
    numbers = extract_phone_numbers(query)
    if not numbers:
        return "Please give the number to add. Example: add emergency number 9876543210."

    config = load_config()
    contacts = config.get("emergency_contacts") or []
    existing = {contact["phone"] for contact in contacts}
    for phone in numbers:
        if phone not in existing:
            contacts.append({"name": f"Emergency Contact {len(contacts) + 1}", "phone": phone})
            existing.add(phone)
    config["emergency_contacts"] = contacts
    save_config(config)
    return f"Emergency contact added.\n{_format_contacts(contacts)}"


def _remove_contacts_from_query(query):
    numbers = extract_phone_numbers(query)
    if not numbers:
        return "Please give the number to remove. Example: remove emergency number 9876543210."

    config = load_config()
    contacts = [
        contact for contact in config.get("emergency_contacts", [])
        if contact.get("phone") not in numbers
    ]
    config["emergency_contacts"] = contacts
    save_config(config)
    return f"Emergency contact removed.\n{_format_contacts(contacts)}"


def _destination_from_query(query):
    text = str(query or "").strip()
    match = re.search(r"\b(?:to|towards|for)\s+(.+)$", text, re.IGNORECASE)
    if match:
        destination = match.group(1).strip(" .?!")
        if destination:
            return destination
    return None


def _is_sos_trigger(query):
    normalized = _normalize_query(query)
    return normalized in SOS_PHRASES


def IsWomenSafetyQuery(query):
    normalized = _normalize_query(query)
    if not normalized:
        return False
    if _is_sos_trigger(normalized):
        return True
    safety_keywords = [
        "test sos",
        "sos test",
        "dry run sos",
        "test emergency",
        "women safety",
        "emergency number",
        "emergency contact",
        "sos contact",
        "safe route",
        "safety route",
        "nearest police station",
    ]
    return any(keyword in normalized for keyword in safety_keywords)


def HandleWomenSafety(query):
    normalized = _normalize_query(query)

    if any(keyword in normalized for keyword in ["test sos", "sos test", "dry run sos", "test emergency"]):
        return preview_sos()

    if any(keyword in normalized for keyword in ["set emergency", "change emergency", "update emergency"]):
        return _replace_contacts_from_query(query)

    if "add emergency" in normalized or "add sos" in normalized:
        return _add_contacts_from_query(query)

    if "remove emergency" in normalized or "delete emergency" in normalized:
        return _remove_contacts_from_query(query)

    if any(keyword in normalized for keyword in ["show emergency", "list emergency", "emergency contacts"]):
        return _format_contacts(load_config().get("emergency_contacts") or [])

    if "safe route" in normalized or "safety route" in normalized or "nearest police station" in normalized:
        return open_safe_route(_destination_from_query(query))

    if _is_sos_trigger(query):
        return trigger_sos()

    if "women safety" in normalized:
        return (
            "Women safety is ready. Say 'help' or 'SOS' to trigger alerts. "
            "Say 'set emergency number 9876543210' to change contacts, "
            "or 'safe route to nearest police station' for Maps."
        )

    return None
