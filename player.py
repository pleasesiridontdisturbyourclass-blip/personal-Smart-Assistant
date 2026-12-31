import os
import pathlib
import subprocess
import time
import pyautogui
import requests
from pywinauto import Desktop
import config

pyautogui.FAILSAFE = True

PLAYERS = {
    "vlc": {"small_fwd": ("alt", "right"), "small_back": ("alt", "left"), "small_sec": 10,
            "big_fwd": ("ctrl", "right"), "big_back": ("ctrl", "left"), "big_sec": 60},
    "media player": {"small_fwd": ("right",), "small_back": ("left",), "small_sec": 5,
                     "big_fwd": ("ctrl", "right"), "big_back": ("ctrl", "left"), "big_sec": 30},
    "default": {"small_fwd": ("right",), "small_back": ("left",), "small_sec": 5,
                "big_fwd": ("right",), "big_back": ("left",), "big_sec": 5},
}

VLC_URL = "http://localhost:8080/requests/status.json"

def find_player():
    for w in Desktop(backend="uia").windows():
        try:
            title = w.window_text().lower()
        except Exception:
            continue
        if not title:
            continue
        for key in PLAYERS:
            if key != "default" and key in title:
                return key, w
        if any(t in title for t in (".mkv", ".mp4", ".avi", ".mov")):
            return "default", w
    return None, None

def _focus(window):
    try:
        window.set_focus()
        time.sleep(0.4)
        return True
    except Exception:
        return False

def _press(keys, times):
    for _ in range(times):
        pyautogui.hotkey(*keys)
        time.sleep(0.05)

def clock(s):
    s = int(s)
    return "%d:%02d:%02d" % (s // 3600, s % 3600 // 60, s % 60)

def _need_player():
    key, window = find_player()
    if window is None:
        return None, None, "fail: I can't find a video player window."
    if not _focus(window):
        return None, None, "fail: I couldn't bring the player to the front."
    return key, window, ""

def skip(seconds):
    key, window, err = _need_player()
    if err:
        return err
    info = PLAYERS[key]
    forward = seconds > 0
    amount = abs(seconds)
    big_keys = info["big_fwd"] if forward else info["big_back"]
    small_keys = info["small_fwd"] if forward else info["small_back"]
    big_times = amount // info["big_sec"]
    rest = amount - big_times * info["big_sec"]
    small_times = round(rest / info["small_sec"])
    if info["big_sec"] == info["small_sec"]:
        small_times, big_times = round(amount / info["small_sec"]), 0
    _press(big_keys, big_times)
    _press(small_keys, small_times)
    return "ok: Sent a skip " + ("forward" if forward else "back") + " to " + key + ". I can't confirm the exact position in this player."

def pause_toggle():
    key, window, err = _need_player()
    if err:
        return err
    pyautogui.press("space")
    return "ok: Pressed pause or play in " + key + "."

def volume(direction, steps=5):
    key, window, err = _need_player()
    if err:
        return err
    for _ in range(steps):
        pyautogui.press("up" if direction == "up" else "down")
    return "ok: Turned the player volume " + direction + "."

def fullscreen():
    key, window, err = _need_player()
    if err:
        return err
    pyautogui.press("f")
    return "ok: Toggled fullscreen."

def vlc_subtitle_cycle():
    key, window, err = _need_player()
    if err:
        return err
    pyautogui.press("v")
    return "ok: Pressed the next-subtitle key. If nothing appeared, the file may have no subtitles."

def vlc_audio_cycle():
    key, window, err = _need_player()
    if err:
        return err
    pyautogui.press("b")
    return "ok: Pressed the next-audio key. If nothing changed, the file may have one audio track."

def _vlc(params=None):
    r = requests.get(VLC_URL, params=params, auth=("", config.VLC_PASSWORD), timeout=3)
    r.raise_for_status()
    return r.json()

def vlc_available():
    try:
        _vlc()
        return True
    except Exception:
        return False

def vlc_status(wait=6):
    deadline = time.time() + wait
    status = {}
    while time.time() < deadline:
        try:
            status = _vlc()
        except Exception:
            return None
        if status.get("length", 0) > 0:
            break
        time.sleep(0.7)
    return {"time": status.get("time", 0), "length": status.get("length", 0), "state": status.get("state", "")}

def _seek(value):
    _vlc({"command": "seek", "val": value})
    time.sleep(1.0)
    s = vlc_status(wait=1)
    return s["time"] if s else 0

def smart_skip(seconds):
    if not vlc_available():
        return skip(seconds)
    s = vlc_status()
    if s is None:
        return skip(seconds)
    if s["length"] > 0 and s["time"] + seconds >= s["length"]:
        return "fail: Only " + clock(s["length"] - s["time"]) + " left, so that skip is too long."
    before = s["time"]
    after = _seek("%+d" % seconds)
    if (seconds > 0 and after <= before) or (seconds < 0 and before > 0 and after >= before):
        return "fail: I sent the skip, but VLC didn't move."
    return "ok: Now at " + clock(after) + "."

def smart_goto(seconds):
    if not vlc_available():
        return "fail: Exact jumps need VLC's web interface, which isn't answering. Check that VLC is open."
    s = vlc_status()
    if s and s["length"] > 0 and seconds >= s["length"]:
        return "fail: The video is only " + clock(s["length"]) + " long."
    after = _seek(str(int(seconds)))
    if abs(after - seconds) > 15:
        return "fail: I sent the jump, but VLC is at " + clock(after) + "."
    return "ok: Now at " + clock(after) + "."

def set_state(playing):
    if not vlc_available():
        return pause_toggle()
    _vlc({"command": "pl_forceresume" if playing else "pl_forcepause"})
    return "ok: Playing." if playing else "ok: Paused."

def stop():
    if not vlc_available():
        return "fail: I need VLC's web interface for that."
    _vlc({"command": "pl_stop"})
    return "ok: Stopped."

def smart_pause():
    if vlc_available():
        _vlc({"command": "pl_pause"})
        return "ok: Toggled pause."
    return pause_toggle()

def audio_tracks():
    info = _vlc().get("information", {}).get("category", {})
    tracks = []
    for key, value in info.items():
        number = key.split()[-1]
        if number.isdigit() and value.get("Type") == "Audio":
            tracks.append((int(number), value.get("Language") or value.get("Description") or "unnamed"))
    return sorted(tracks)

def _vlc_exe():
    roots = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
    for root in roots:
        cand = os.path.join(root, "VideoLAN", "VLC", "vlc.exe")
        if os.path.exists(cand):
            return cand
    return None

def play_file(path):
    path = os.path.abspath(path)
    if vlc_available():
        try:
            _vlc({"command": "in_play", "input": pathlib.Path(path).as_uri()})
            return "ok: Playing in VLC."
        except Exception:
            pass
    exe = _vlc_exe()
    if not exe:
        os.startfile(path)
        return "ok: Opened it in the default player."
    subprocess.Popen(
        [exe, "--extraintf", "http", "--http-password", config.VLC_PASSWORD, "--http-port", "8080", path],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "ok: Playing in VLC."

def audio_language(language):
    if not vlc_available():
        return "fail: Choosing a language needs VLC's web interface."
    tracks = audio_tracks()
    for number, name in tracks:
        if language.lower() in name.lower():
            _vlc({"command": "audio_track", "val": number})
            return "ok: Asked VLC for the " + name + " audio track. Tell me if you don't hear it."
    names = ", ".join(name for n, name in tracks) or "none that it names"
    return "fail: No " + language + " track found. VLC lists: " + names + "."