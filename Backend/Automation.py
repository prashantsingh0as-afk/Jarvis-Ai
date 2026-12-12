from webbrowser import open as webopen
from pywhatkit import search, playonyt
from dotenv import load_dotenv
from bs4 import BeautifulSoup
from rich import print
from groq import Groq
from Backend.GroqConfig import GROQ_MODEL
from Backend.RealtimeSearchEngine import (
    BuildDocumentSearchQuery,
    GoogleSearch as RealtimeGoogleSearch,
    SearchDocumentResults,
)
from Backend.AppControl import parse_app_control_command, AppController
import webbrowser
import subprocess
import requests
import keyboard
import asyncio
import os
import re
import socket
import tempfile
import ipaddress
from urllib.parse import quote, quote_plus, unquote, urljoin, urlsplit

load_dotenv(override=True)

Username = os.getenv("Username", "User")
Assistantname = os.getenv("Assistantname", "Max")

# Multiple Groq keys for rotation
GROQ_KEYS = [
    os.getenv("GROQ_API_KEY_1"),
    os.getenv("GROQ_API_KEY_2"),
    os.getenv("GROQ_API_KEY_3"),
    os.getenv("GROQ_API_KEY_4"),
]
GROQ_KEYS = [k for k in GROQ_KEYS if k]

_pending_document_candidates = []
_pending_document_query = ""

if not GROQ_KEYS:
    raise ValueError("No GROQ_API_KEY found in .env file.")

current_key_index = 0

def get_client():
    return Groq(api_key=GROQ_KEYS[current_key_index])

def rotate_key():
    global current_key_index
    current_key_index = (current_key_index + 1) % len(GROQ_KEYS)

useragent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/100.0.4896.75 Safari/537.36'


def GoogleSearch(Topic):
    try:
        result = RealtimeGoogleSearch(Topic)
        return result or f"Searched Google for {Topic}."
    except Exception as e:
        try:
            search(Topic)
            return f"Searched Google for {Topic} in browser."
        except Exception:
            return f"Google search failed: {e}"


def Content(Topic):
    def OpenNotepad(File):
        subprocess.Popen(['notepad.exe', File])

    def ContentWriterAI(prompt):
        tries = 0
        while tries < len(GROQ_KEYS):
            try:
                client = get_client()
                response = client.chat.completions.create(
                    model=GROQ_MODEL,
                    messages=[
                        {"role": "system", "content": f"You are {Assistantname}, a professional content writer for {Username}. Write clear, professional content."},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=2048,
                    temperature=0.7
                )
                return response.choices[0].message.content.strip()
            except Exception as e:
                if "rate_limit" in str(e).lower() or "429" in str(e):
                    rotate_key()
                    tries += 1
                else:
                    return f"Error: {e}"
        return "Error: All keys exhausted."

    Topic = Topic.replace("Content ", "")
    ContentByAI = ContentWriterAI(Topic)

    file_path = rf"Data\{Topic.lower().replace(' ', '')}.txt"
    with open(file_path, "w", encoding="utf-8") as file:
        file.write(ContentByAI)

    OpenNotepad(file_path)
    return True


def YouTubeSearch(Topic):
    Url4Search = f"https://www.youtube.com/results?search_query={Topic}"
    webbrowser.open(Url4Search)
    return True


def PlayYoutube(query):
    playonyt(query)
    return True


def SearchLocalDocuments(query):
    query = str(query).strip()
    if not query:
        return "Please say what document to search for."

    user_folder = os.path.expanduser("~")
    if not os.path.isdir(user_folder):
        return f"Could not find your Windows user folder: {user_folder}"

    encoded_query = quote(f"{query} kind:document", safe="")
    encoded_location = quote(user_folder, safe="")
    search_uri = f"search-ms:query={encoded_query}&crumb=location:{encoded_location}"
    subprocess.Popen(["explorer.exe", search_uri], shell=False)
    return f"Searching your files for {query} in File Explorer."


def SearchDocumentsBoth(query):
    global _pending_document_candidates, _pending_document_query
    query = str(query).strip()
    if not query:
        return "Please say what document to search for."

    _pending_document_query = query
    _pending_document_candidates = []
    web_query = quote_plus(BuildDocumentSearchQuery(query))
    web_url = f"https://www.google.com/search?q={web_query}"
    try:
        browser_opened = webbrowser.open(web_url, new=2)
    except OSError as error:
        browser_opened = False
        browser_error = str(error)
    else:
        browser_error = ""

    try:
        local_result = SearchLocalDocuments(query)
    except OSError as error:
        local_result = f"Local document search failed: {error}"

    if not browser_opened:
        detail = f": {browser_error}" if browser_error else "."
        return f"{local_result} Web search could not be opened in your default browser{detail}"

    try:
        candidates = SearchDocumentResults(query, limit=5)
    except Exception as error:
        return f"{local_result} Opened web search results; automatic document search failed: {error}"

    if not candidates:
        return f"{local_result} Opened web search results. No direct document result was found to download."

    inspected_candidates = []
    inspection_errors = []
    for candidate in candidates[:4]:
        inspection = _InspectDocumentCandidate(candidate["url"])
        if inspection["valid"]:
            assessed = dict(candidate)
            assessed["source_url"] = inspection.get("source_url", candidate["url"])
            assessed["download_url"] = inspection.get("download_url")
            assessed["title"] = inspection.get("title") or candidate.get("title") or "Untitled document"
            assessed["score"] = _DocumentCandidateScore(
                query,
                assessed,
                inspection.get("document_title", ""),
            )
            inspected_candidates.append(assessed)
        else:
            inspection_errors.append(inspection["error"])

    if not inspected_candidates:
        detail = inspection_errors[-1] if inspection_errors else "No valid document resources were found."
        return f"{local_result} Opened web search results, but found no downloadable document: {detail}"

    inspected_candidates.sort(key=lambda item: item["score"], reverse=True)
    _pending_document_candidates = inspected_candidates
    opened_count = 0
    open_errors = []
    for candidate in inspected_candidates:
        try:
            if webbrowser.open(candidate["source_url"], new=2):
                opened_count += 1
        except OSError as error:
            open_errors.append(str(error))

    choices = []
    for index, candidate in enumerate(inspected_candidates, start=1):
        source_host = urlsplit(candidate["source_url"]).hostname or "website"
        download_status = "direct download verified" if candidate["download_url"] else "review page"
        choices.append(
            f"{index}. {candidate['title']} ({source_host}; {download_status})"
        )

    result = (
        f"{local_result} Opened {opened_count} document source(s) in your browser. "
        "Review the numbered options, then say 'download option 2' or 'download the best one'. "
        "Options: " + " | ".join(choices)
    )
    if open_errors:
        result += f" Some pages could not be opened: {open_errors[-1]}"
    return result


def DownloadSelectedDocument(selection):
    if not _pending_document_candidates:
        return "Search for a document first, then choose an option to download."

    if str(selection).strip().lower() in {"best", "the best", "best one"}:
        candidate = next(
            (item for item in _pending_document_candidates if item.get("download_url")),
            None,
        )
    else:
        try:
            index = int(selection) - 1
        except (TypeError, ValueError):
            return "Say 'download option 1', 'download option 2', or 'download the best one'."
        if index < 0 or index >= len(_pending_document_candidates):
            return f"Choose an option from 1 to {len(_pending_document_candidates)}."
        candidate = _pending_document_candidates[index]

    if candidate is None:
        return "None of the opened results has a verified direct document file to download."
    if not candidate.get("download_url"):
        return (
            f"{candidate.get('title', 'That page')} is a document website, not a direct file link. "
            "Choose an option marked 'direct download verified'."
        )

    download_result = DownloadDocument(candidate["download_url"])
    if download_result.startswith("Downloaded the document to "):
        return f"Downloaded option: {candidate.get('title', 'document')}. {download_result}"
    return download_result


def _DocumentCandidateScore(query, candidate, pdf_title=""):
    query_terms = {
        term.lower()
        for term in re.findall(r"[a-z0-9]{2,}", query)
        if term.lower() not in {
            "find", "search", "document", "documents", "file", "files",
            "pdf", "doc", "docx", "odt", "ppt", "pptx", "rtf", "txt",
            "xls", "xlsx", "csv", "filetype",
        }
    }
    if not query_terms:
        return 0.0

    title = " ".join(
        str(value or "")
        for value in (candidate.get("title"), candidate.get("description"), pdf_title, candidate.get("url"))
    ).lower()
    title_terms = set(re.findall(r"[a-z0-9]{2,}", title))
    score = len(query_terms & title_terms) / len(query_terms)
    if query.lower() in title:
        score += 0.5

    hostname = (urlsplit(candidate.get("url", "")).hostname or "").lower()
    if hostname.endswith((".gov", ".gov.in", ".edu", ".edu.in", ".ac.uk")):
        score += 0.25
    return score


def _InspectDocumentCandidate(url):
    parsed_url = urlsplit(str(url).strip())
    if parsed_url.scheme.lower() != "https" or not parsed_url.hostname:
        return {"valid": False, "error": "Only public HTTPS document resources are considered."}
    if parsed_url.username or parsed_url.password:
        return {"valid": False, "error": "A candidate URL contains embedded credentials."}

    response = None
    try:
        response = _get_public_https_response(
            url,
            headers={"Range": "bytes=0-65535"},
            stream=True,
            timeout=(8, 15),
        )
        final_url = urlsplit(response.url)
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        chunk = next(response.iter_content(chunk_size=64 * 1024), b"")
        extension = os.path.splitext(final_url.path.lower())[1]
        if extension not in {
            ".csv", ".doc", ".docx", ".odt", ".pdf", ".ppt", ".pptx",
            ".rtf", ".txt", ".xls", ".xlsx",
        }:
            if content_type not in {"text/html", "application/xhtml+xml"}:
                return {"valid": False, "error": "The search result is not a document page or file."}
            page = BeautifulSoup(chunk, "html.parser")
            title = page.title.get_text(" ", strip=True) if page.title else ""
            return {
                "valid": True,
                "source_url": response.url,
                "download_url": None,
                "title": title,
                "document_title": "",
            }

        if extension not in {
            ".csv", ".doc", ".docx", ".odt", ".pdf", ".ppt", ".pptx",
            ".rtf", ".txt", ".xls", ".xlsx",
        }:
            return {"valid": False, "error": "The resource is not a supported document format."}
        if content_type in {"text/html", "application/xhtml+xml"} or chunk.lstrip().lower().startswith(
            (b"<!doctype html", b"<html")
        ):
            return {"valid": False, "error": "A search result returned a web page, not a document."}

        if extension == ".pdf" and b"%PDF-" not in chunk[:1024]:
            return {"valid": False, "error": "A search result was not a valid PDF file."}
        if extension in {".docx", ".xlsx", ".pptx"} and not chunk.startswith(b"PK\x03\x04"):
            return {"valid": False, "error": "The resource did not match its Office document format."}
        if extension in {".doc", ".xls", ".ppt"} and not chunk.startswith(
            b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        ):
            return {"valid": False, "error": "The resource did not match its Office document format."}
        if extension == ".rtf" and not chunk.lstrip().startswith(b"{\\rtf"):
            return {"valid": False, "error": "The resource did not match the RTF document format."}

        title_match = re.search(rb"/Title\s*\(([^)]{1,200})\)", chunk)
        document_title = title_match.group(1).decode("latin-1", errors="replace") if title_match else ""
        return {
            "valid": True,
            "source_url": str(url),
            "download_url": response.url,
            "title": "",
            "document_title": document_title,
        }
    except (OSError, requests.RequestException, ValueError) as error:
        return {"valid": False, "error": f"Could not verify a candidate document: {error}"}
    finally:
        if response is not None:
            response.close()


def _get_public_https_response(url, **request_kwargs):
    current_url = str(url).strip()
    for redirect_count in range(6):
        parsed_url = urlsplit(current_url)
        if (
            parsed_url.scheme.lower() != "https"
            or not parsed_url.hostname
            or parsed_url.username
            or parsed_url.password
        ):
            raise ValueError("Only public HTTPS document URLs are supported.")

        addresses = {
            entry[4][0]
            for entry in socket.getaddrinfo(
                parsed_url.hostname,
                parsed_url.port or 443,
                type=socket.SOCK_STREAM,
            )
        }
        if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
            raise ValueError("The document URL resolved to a non-public network address.")

        response = requests.get(
            current_url,
            allow_redirects=False,
            **request_kwargs,
        )
        if response.status_code not in {301, 302, 303, 307, 308}:
            response.raise_for_status()
            return response

        location = response.headers.get("Location")
        response.close()
        if not location:
            raise requests.RequestException("Document server returned a redirect without a target.")
        if redirect_count == 5:
            raise requests.TooManyRedirects("Document server redirected too many times.")
        current_url = urljoin(current_url, location)

    raise requests.TooManyRedirects("Document server redirected too many times.")


def DownloadDocument(url):
    parsed_url = urlsplit(str(url).strip())
    if parsed_url.scheme.lower() != "https" or not parsed_url.hostname:
        return "For safety, provide a direct HTTPS link to a document."
    if parsed_url.username or parsed_url.password:
        return "Links containing embedded usernames or passwords are not supported."

    supported_extensions = {
        ".csv", ".doc", ".docx", ".odt", ".pdf", ".rtf", ".txt",
        ".xls", ".xlsx", ".ppt", ".pptx",
    }
    response = None
    temp_path = None
    try:
        response = _get_public_https_response(url, stream=True, timeout=(10, 60))
        final_url = urlsplit(response.url)
        if final_url.scheme.lower() != "https" or not final_url.hostname:
            return "The download redirected to a non-HTTPS address; it was not saved."

        disposition = response.headers.get("Content-Disposition", "")
        filename_match = re.search(
            r"""filename\*?=(?:UTF-8''|")?([^";]+)""",
            disposition,
            flags=re.IGNORECASE,
        )
        filename = os.path.basename(
            unquote(filename_match.group(1).strip().strip('"')) if filename_match else ""
        )
        if not filename:
            filename = os.path.basename(final_url.path)
        filename = os.path.basename(filename.replace("\\", "/"))
        extension = os.path.splitext(filename)[1].lower()
        if extension not in supported_extensions:
            return "That link does not appear to be a supported document file."

        content_length = response.headers.get("Content-Length")
        max_bytes = 1_000_000_000
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    return "The document is larger than the 1 GB download limit."
            except ValueError:
                pass

        download_dir = os.path.join(os.path.expanduser("~"), "Downloads")
        os.makedirs(download_dir, exist_ok=True)
        stem, suffix = os.path.splitext(filename)
        destination = os.path.join(download_dir, filename)
        index = 1
        while os.path.exists(destination):
            destination = os.path.join(download_dir, f"{stem} ({index}){suffix}")
            index += 1

        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=".jarvis-download-", suffix=".part",
            dir=download_dir, delete=False
        ) as temp_file:
            temp_path = temp_file.name
            downloaded_bytes = 0
            first_chunk = True
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                if first_chunk:
                    first_chunk = False
                    content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                    if content_type in {"text/html", "application/xhtml+xml"}:
                        return "The link returned a web page instead of a document; nothing was saved."
                    if extension == ".pdf" and not chunk.startswith(b"%PDF-"):
                        return "The link was labelled as a PDF but did not contain a valid PDF header."
                    if extension in {".docx", ".xlsx", ".pptx"} and not chunk.startswith(b"PK\x03\x04"):
                        return "The link did not contain the expected Office document format."
                    if extension in {".doc", ".xls", ".ppt"} and not chunk.startswith(
                        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
                    ):
                        return "The link did not contain the expected Office document format."
                    if extension == ".rtf" and not chunk.lstrip().startswith(b"{\\rtf"):
                        return "The link did not contain a valid RTF document."
                downloaded_bytes += len(chunk)
                if downloaded_bytes > max_bytes:
                    return "The document exceeded the 1 GB download limit; it was not saved."
                temp_file.write(chunk)

        if downloaded_bytes == 0:
            return "The document download was empty; no file was saved."

        os.replace(temp_path, destination)
        temp_path = None
        return f"Downloaded the document to {destination}."
    except requests.RequestException as error:
        return f"Document download failed: {error}"
    except OSError as error:
        return f"Could not save the document: {error}"
    finally:
        if response is not None:
            response.close()
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def OpenApp(app, sess=requests.session()):
    app = app.strip().lower()
    for filler in ("the ", "app ", "application "):
        if app.startswith(filler):
            app = app[len(filler):].strip()

    common_sites = {
        "youtube": "https://www.youtube.com",
        "google": "https://www.google.com",
        "gmail": "https://mail.google.com",
        "chatgpt": "https://chatgpt.com",
    }
    if app in common_sites:
        webopen(common_sites[app])
        return True
    return AppController.open_app(app)


def CloseApp(app):
    app = app.strip().lower()
    for filler in ("the ", "app ", "application "):
        if app.startswith(filler):
            app = app[len(filler):].strip()

    return AppController.close_app(app)


async def TranslateAndExecute(command):
    original = str(command).strip()
    normalized = original.lower()

    if normalized.startswith("media "):
        action = normalized[6:].strip()
        media_keys = {
            "pause": "play/pause media",
            "resume": "play/pause media",
            "next": "next track",
            "previous": "previous track",
            "stop": "stop media",
        }
        key = media_keys.get(action)
        if key is None:
            return f"I did not understand the media command: {action}"
        keyboard.press_and_release(key)
        return {
            "pause": "Paused media playback.",
            "resume": "Resumed media playback.",
            "next": "Skipped to the next track.",
            "previous": "Went back to the previous track.",
            "stop": "Stopped media playback.",
        }[action]
    elif normalized.startswith("document search "):
        return SearchDocumentsBoth(original[len("document search "):])
    elif normalized.startswith("document download "):
        selection = original[len("document download "):].strip()
        return DownloadSelectedDocument(selection)
    elif normalized.startswith("download "):
        target = original[len("download "):].strip()
        if urlsplit(target).scheme.lower() not in {"http", "https"}:
            return SearchDocumentsBoth(target)
        return DownloadDocument(target)
    elif normalized.startswith("open "):
        target = original[5:].strip()
        return f"Opened {target}." if OpenApp(target) else f"I could not open {target}."
    elif normalized.startswith("close "):
        target = original[6:].strip()
        return f"Closed {target}." if CloseApp(target) else f"I could not close {target}."
    elif normalized.startswith("play "):
        target = original[5:].strip()
        PlayYoutube(target)
        return f"Playing {target} on YouTube."
    elif normalized.startswith("content "):
        target = original[8:].strip()
        Content(target)
        return f"I wrote the content for {target} and opened it in Notepad."
    elif normalized.startswith("google search "):
        target = original[14:].strip()
        return GoogleSearch(target)
    elif normalized.startswith("youtube search "):
        target = original[15:].strip()
        YouTubeSearch(target)
        return f"Searched YouTube for {target}."
    elif normalized.startswith("system "):
        fun = normalized.replace("system ", "", 1)
        if "mute" in fun:
            keyboard.press_and_release("volume mute")
            return "Muted system audio."
        elif "unmute" in fun:
            keyboard.press_and_release("volume mute")
            return "Unmuted system audio."
        elif "volume up" in fun:
            keyboard.press_and_release("volume up")
            return "Turned volume up."
        elif "volume down" in fun:
            keyboard.press_and_release("volume down")
            return "Turned volume down."
    
    # Try app control commands
    elif any(cmd in normalized for cmd in ["type ", "write ", "enter ", "click", "scroll", "press ", "key ", "screenshot", "calculator", "notepad", "task manager", "file explorer", "minimize"]):
        return parse_app_control_command(original)
    
    return f"I did not understand the automation command: {original}"


def Automation(command):
    results = []
    if isinstance(command, list):
        for cmd in command:
            results.append(asyncio.run(TranslateAndExecute(cmd)))
    else:
        results.append(asyncio.run(TranslateAndExecute(command)))
    return "\n".join(result for result in results if result)
