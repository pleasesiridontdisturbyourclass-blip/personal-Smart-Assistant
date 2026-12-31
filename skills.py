
import os
import re
import difflib
import subprocess
import urllib.parse
import webbrowser
import psutil
from scanner import scan_apps, find_files

APPS = scan_apps()
HOME = os.path.expanduser("~")
DOCS_FOLDER = os.path.join(HOME, "Documents", "Vasmi")
os.makedirs(DOCS_FOLDER, exist_ok=True)

ALIASES = {"chrome": "google chrome", "vlc": "vlc media player", "word": "microsoft word", 
           "words": "microsoft word", "whatsapp": "whatsapp", "words up": "whatsapp", 
           "what's up": "whatsapp", "excel": "microsoft excel", "explorer": "file explorer"}
PROTECTED = {"system", "explorer", "csrss", "wininit", "winlogon", "services", "lsass", "svchost",
             "dwm", "python", "py", "cmd", "conhost", "windowsterminal", "ollama"}
PROCESS_NAMES = {"googlechrome": "chrome", "vlcmediaplayer": "vlc", "microsoftedge": "msedge",
                 "bravebrowser": "brave", "microsoftword": "winword"}

def rescan():
    APPS.clear()
    APPS.update(scan_apps())

def find_app(name):
    name = name.lower().strip()
    name = ALIASES.get(name, name)
    if name in APPS:
        return name
    starts = [a for a in APPS if re.search(r"\b" + re.escape(name), a)] if len(name) > 2 else []
    if starts:
        return min(starts, key=len)
    close = difflib.get_close_matches(name, list(APPS), n=1, cutoff=0.75)
    return close[0] if close else None

def open_app(name):
    found = find_app(name)
    if not found:
        rescan()
        found = find_app(name)
    if not found:
        return "fail: I couldn't find an app called " + name + " on this PC."
    os.startfile(APPS[found])
    return "ok: Asked Windows to open " + found + "."

SITES = {"youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
         "whatsapp web": "https://web.whatsapp.com", "netflix": "https://www.netflix.com", "facebook": "https://www.facebook.com",
         "instagram": "https://www.instagram.com", "twitter": "https://x.com", "x": "https://x.com", "reddit": "https://www.reddit.com",
         "github": "https://github.com", "amazon": "https://www.amazon.in", "wikipedia": "https://www.wikipedia.org",
         "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai", "spotify": "https://open.spotify.com"}

BROWSERS = {"brave": r"BraveSoftware\Brave-Browser\Application\brave.exe",
            "chrome": r"Google\Chrome\Application\chrome.exe",
            "edge": r"Microsoft\Edge\Application\msedge.exe",
            "firefox": r"Mozilla Firefox\firefox.exe"}

def browser_path(name):
    low = name.lower()
    for key, tail in BROWSERS.items():
        if key in low:
            for var in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
                base = os.environ.get(var)
                if base and os.path.exists(os.path.join(base, tail)):
                    return os.path.join(base, tail)
    return None

def open_website(name, browser=""):
    low = name.lower().strip()
    url = SITES.get(low)
    if not url:
        if re.match(r"^(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?$", low):
            url = low if low.startswith("http") else "https://" + low
        else:
            return "fail: I don't know a website called " + name + ". A web search could find it."
    if browser:
        exe = browser_path(browser)
        if not exe:
            return "fail: I couldn't find the " + browser + " program file, so I didn't open " + url + "."
        subprocess.Popen([exe, url])
        return "ok: Opened " + url + " in " + browser + "."
    webbrowser.open(url)
    return "ok: Opened " + url + " in the default browser."

def close_app(name):
    wanted = name.lower().replace(" ", "").replace(".exe", "")
    wanted = PROCESS_NAMES.get(wanted, wanted)
    if len(wanted) < 3 or wanted in PROTECTED:
        return "fail: I won't close " + name + "."
    procs = []
    for p in psutil.process_iter(["name"]):
        pname = (p.info["name"] or "").lower().replace(".exe", "").replace(" ", "")
        if pname in PROTECTED:
            continue
        if pname == wanted or pname.startswith(wanted):
            try:
                p.terminate()
                procs.append(p)
            except Exception:
                pass
    if not procs:
        return "fail: I found nothing running called " + name + "."
    gone, alive = psutil.wait_procs(procs, timeout=3)
    if alive:
        return "fail: I asked " + name + " to close, but part of it is still running."
    return "ok: Closed " + name + "."

def list_processes(limit=12):
    totals = {}
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            n = (p.info["name"] or "unknown").replace(".exe", "")
            totals[n] = totals.get(n, 0) + p.info["memory_info"].rss
        except Exception:
            pass
    top = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    names = [n + " (" + str(round(m / 1048576)) + " MB)" for n, m in top]
    return "ok: Top programs by memory: " + ", ".join(names)

def search_web(query):
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(query))
    return "ok: Opened a web search for " + query + "."

def open_file(name_or_path):
    """
    Tries to open a local file (Video, Music, Doc).
    Falls back to opening as a document if no matching extension found.
    """
    try:
        name = str(name_or_path).lower().strip()
        
        # Clean input path if it looks like a direct file path
        if os.path.exists(name_or_path):
            try:
                os.startfile(name_or_path)
                return "ok: Opened file located at " + name_or_path + "."
            except Exception as e:
                return "fail: Permission denied or invalid file access for " + name_or_path
        
        # It's a query, so we must search
        extensions = [".mp4", ".mkv", ".avi", ".mov", ".mp3", ".wav", ".pdf", 
                      ".docx", ".doc", ".txt", ".jpg", ".png"]
        
        found = find_files(name, extensions, [DOCS_FOLDER], limit=1)
        
        if not found:
             # Search ALL user video/music dirs specifically for media content
             found = find_files(name, ["*"], folders=None, limit=5)
             
        if not found:
            return "fail: I couldn't find any file named '" + name_or_path + "'. Please check the spelling or location."
            
        # Open the first match using Windows API
        try:
            os.startfile(found[0])
            return "ok: Found and opened '" + found[0] + "' in its default app."
        except Exception as e:
            return "fail: Could not open the file after finding it. Error: " + str(e)
    except Exception as e:
        return "fail: I encountered an error while trying to open a file: " + str(e)

def write_document(text, filename=None, update_path=None):
    """
    Writes text to a .txt file. 
    Handles empty text gracefully.
    """
    try:
        # Ensure text is valid string
        if text is None or (isinstance(text, bytes)):
            return "fail: You must provide text in string format."
            
        text = str(text).strip()
        
        if not text or text == "":
            return "fail: You haven't written anything yet. Please provide some text."

        if update_path and os.path.exists(update_path):
            try:
                with open(update_path, "w", encoding="utf-8") as f:
                    f.write(text)
                os.startfile(update_path)
                return update_path
            except Exception:
                return "fail: I couldn't write to the existing file."

        if filename is None or not isinstance(filename, str):
            safe_name = re.sub(r"[^\w-]", "_", text.strip().split(".")[0][:25])
            if not safe_name:
                safe_name = "draft"
        else:
            safe_name = os.path.splitext(filename.strip())[0]
            safe_name = re.sub(r'[<>:"/\\|?*]', "", safe_name).strip(" .")
            if not safe_name:
                safe_name = "document"

        path = os.path.join(DOCS_FOLDER, safe_name + ".txt")
        
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            os.startfile(path)
            return path
        except Exception:
            return "fail: I couldn't create the file. Do you have permission to write here?"
    except Exception as e:
        return "fail: An unexpected error occurred in write_document: " + str(e)

CAPABILITIES = (
    "open and close apps, play videos and music from your PC, skip and jump in videos, "
    "pause and volume, subtitles and audio language, find and open any file or picture, "
    "control YouTube in the browser, search the web, install software with your approval, "
    "write documents, show running programs, and remember your favourites"
)

def create_note(text):
    import time
    os.makedirs(DOCS_FOLDER, exist_ok=True)
    path = os.path.join(DOCS_FOLDER, "quick_notes.txt")
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"[{time.strftime('%Y-%m-%d %H:%M')}] {text}\n")
    return f"ok: Saved note to {path}."
