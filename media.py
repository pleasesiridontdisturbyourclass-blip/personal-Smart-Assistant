import os
import re
import subprocess
import time
import urllib.parse
import webbrowser
import pyautogui
import requests
import finder
import safety

HOME = os.path.expanduser("~")

def find_files(query, kind="any"):
    if kind == "any":
        results = []
        for k in ("video", "music", "document", "picture", "folder"):
            results += finder.search(query, k)
    else:
        results = finder.search(query, kind)
    return finder.sort_natural(results)

def spoken_name(path):
    season, episode = finder.season_episode(path)
    raw = short_titles([path])[0]
    raw = re.sub(r"\bs\d+\s*e\d+\b", "", raw, flags=re.I)
    raw = re.sub(r"\s+", " ", raw).strip(" -")
    nice = " ".join(w.capitalize() for w in raw.split()) or os.path.basename(path)
    if season and episode:
        return nice + ", season " + str(season) + ", episode " + str(episode)
    return nice

def short_titles(paths):
    out = []
    for p in paths:
        name = os.path.splitext(os.path.basename(p))[0]
        name = re.split(r"[\. ](?:1080p|720p|2160p|480p|bluray|web-dl|webrip|hdrip|x264|x265)", name, flags=re.I)[0]
        out.append(name.replace(".", " ").strip())
    return out

def pictures_in(query):
    matches = finder.search(query, "picture")
    if matches:
        return matches
    pics = []
    for folder in finder.search(query, "folder")[:3]:
        try:
            for f in os.listdir(folder):
                if f.lower().endswith(finder.KINDS["picture"]):
                    pics.append(os.path.join(folder, f))
        except Exception:
            continue
    return pics

YT_KEYS = {
    "pause": ["k"], "skip": ["l"], "back": ["j"], "subtitles": ["c"],
    "speed_up": ["shift", ">"], "speed_down": ["shift", "<"],
    "fullscreen": ["f"], "mute": ["m"], "next_video": ["shift", "n"],
}

def _focus_youtube():
    try:
        from pywinauto import Desktop
        for w in Desktop(backend="uia").windows():
            if "youtube" in w.window_text().lower():
                w.set_focus()
                time.sleep(0.4)
                return True
    except Exception:
        pass
    return False

def youtube_control(action, seconds=10):
    if action not in YT_KEYS:
        return "fail: I don't know the YouTube action " + str(action) + "."
    if not _focus_youtube():
        return "fail: I can't find a window with YouTube as its active tab."
    keys = YT_KEYS[action]
    if action in ("skip", "back"):
        for _ in range(max(1, round(abs(seconds) / 10))):
            pyautogui.press(keys[0])
            time.sleep(0.05)
    elif len(keys) == 1:
        pyautogui.press(keys[0])
    else:
        pyautogui.hotkey(*keys)
    return "ok: Sent " + action.replace("_", " ") + " to YouTube."

LAST_SEARCH = ""

def youtube_search(query):
    global LAST_SEARCH
    LAST_SEARCH = query
    webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))
    return "ok: Opened YouTube search results for " + query + ". Nothing is playing yet. Say 'play the first video' to start one."

def youtube_play(query="", number=1):
    query = query or LAST_SEARCH
    try:
        number = max(1, int(number or 1))
    except Exception:
        number = 1
    if not query:
        return "fail: I don't know what to play on YouTube."
    try:
        page = requests.get("https://www.youtube.com/results", params={"search_query": query},
                            headers={"Accept-Language": "en"}, cookies={"CONSENT": "YES+1"}, timeout=15).text
        ids = []
        for i in re.findall(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page):
            if i not in ids:
                ids.append(i)
    except Exception:
        ids = []
    if len(ids) < number:
        return "fail: I could only read " + str(len(ids)) + " results for " + query + ", so I couldn't open number " + str(number) + ". I can open the search page instead."
    webbrowser.open("https://www.youtube.com/watch?v=" + ids[number - 1])
    return "ok: Opened result number " + str(number) + " for " + query + "."

def winget_search(name):
    try:
        out = subprocess.run(["winget", "search", name, "--accept-source-agreements"],
                             capture_output=True, encoding="utf-8", errors="replace", timeout=60).stdout
    except Exception:
        return []
    results = []
    for l in out.splitlines():
        if not l.strip() or l.startswith("Name") or set(l.strip()) <= set("-"):
            continue
        parts = re.split(r"\s{2,}", l.strip())
        if len(parts) >= 2:
            results.append({"name": parts[0], "id": parts[1]})
    return results[:5]

def winget_install(app_id):
    try:
        r = subprocess.run(["winget", "install", "--id", app_id, "-e",
                            "--accept-package-agreements", "--accept-source-agreements"],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=1800)
    except Exception as e:
        return "fail: I could not run winget (" + type(e).__name__ + ")."
    low = r.stdout.lower()
    if "already installed" in low or "no available upgrade" in low or "no newer package" in low:
        return "ok: It's already installed. Say 'open it'."
    if r.returncode == 0:
        return "ok: Installed. Say 'open it'."
    return "fail: The installer stopped. Last output: " + r.stdout.strip()[-300:]

def install_software(name, speak_fn=None, log_fn=print):
    results = winget_search(name)
    if not results:
        return "fail: winget found nothing called " + name + "."
    top = results[0]
    others = ", ".join(r["name"] for r in results[1:3])
    log_fn("Vasmi> Best match in the official Windows package list: " + top["name"] + " (" + top["id"] + ")" + (". Others: " + others if others else ""))
    if not safety.confirm("install " + top["name"] + " from the official Windows package list", speak_fn, log_fn):
        return "ok: Cancelled. Nothing was installed."
    log_fn("Vasmi> Installing, this can take a few minutes...")
    return winget_install(top["id"])