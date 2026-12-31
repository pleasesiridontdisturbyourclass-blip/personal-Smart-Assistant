import os
import subprocess
import threading
import time
import urllib.parse
import requests
import psutil
import config

def has_internet(timeout=2.0):
    try:
        import socket
        s = socket.create_connection(("8.8.8.8", 53), timeout=timeout)
        s.close()
        return True
    except Exception:
        return False

def system_status():
    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory()
    parts = [
        "CPU " + str(round(cpu)) + " percent",
        "RAM " + str(round(ram.percent)) + " percent, " + str(ram.used // (1024 ** 3)) + " of " + str(ram.total // (1024 ** 3)) + " GB",
    ]
    try:
        disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        parts.append("disk " + str(round(disk.percent)) + " percent used")
    except Exception:
        pass
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3)
        if out.returncode == 0 and out.stdout.strip():
            u, mu, mt, temp = [x.strip() for x in out.stdout.strip().split(",")[:4]]
            parts.append("GPU " + u + " percent, video memory " + mu + " of " + mt + " MB, " + temp + " degrees")
    except Exception:
        pass
    return "ok: " + ", ".join(parts)

def _keys(key, times=1):
    import pyautogui
    for _ in range(times):
        pyautogui.press(key)

def _master_volume():
    try:
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        speakers = AudioUtilities.GetSpeakers()
        iface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(iface, POINTER(IAudioEndpointVolume))
    except Exception:
        return None

def set_volume(level):
    try:
        level = max(0, min(100, int(level)))
    except Exception:
        return "fail: I need a volume between 0 and 100."
    vol = _master_volume()
    if vol is not None:
        vol.SetMasterVolumeLevelScalar(level / 100.0, None)
        return "ok: System volume set to " + str(level) + " percent."
    _keys("volumedown", 50)
    _keys("volumeup", round(level / 2))
    return "ok: System volume set to about " + str(level) + " percent."

def system_control(action):
    import pyautogui
    act = (action or "").lower().strip()
    if act in ("mute", "unmute"):
        vol = _master_volume()
        if vol is not None:
            vol.SetMute(1 if act == "mute" else 0, None)
            return "ok: System sound is " + ("muted." if act == "mute" else "unmuted.")
        pyautogui.press("volumemute")
        return "ok: Toggled system mute, since I can't read its current state."
    if act == "volume_up":
        _keys("volumeup", 5)
        return "ok: Turned system volume up."
    if act == "volume_down":
        _keys("volumedown", 5)
        return "ok: Turned system volume down."
    if act == "lock":
        subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"])
        return "ok: Locked the PC."
    if act == "screenshot":
        os.makedirs(config.DOCS_FOLDER, exist_ok=True)
        path = os.path.join(config.DOCS_FOLDER, "screenshot_" + time.strftime("%Y%m%d_%H%M%S") + ".png")
        pyautogui.screenshot().save(path)
        os.startfile(path)
        return "ok: Saved a screenshot to " + path + "."
    if act == "clipboard_read":
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
                           capture_output=True, text=True, timeout=5)
        txt = (r.stdout or "").strip()
        return "ok: Clipboard says: " + txt[:300] if txt else "ok: The clipboard is empty."
    if act == "sleep":
        subprocess.run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return "ok: Putting the PC to sleep."
    if act == "empty_recycle_bin":
        subprocess.run(["powershell", "-NoProfile", "-Command", "Clear-RecycleBin -Force -ErrorAction SilentlyContinue"])
        return "ok: Emptied the recycle bin."
    return "fail: I don't know the system action " + str(action) + "."

def _paste(text):
    import pyautogui
    safe = str(text).replace("'", "''")
    subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value '" + safe + "'"],
                   capture_output=True, timeout=8)
    pyautogui.hotkey("ctrl", "v")

def use_desktop(action, text="", keys="", x=None, y=None):
    import pyautogui
    act = (action or "").lower().strip()
    text = "" if text is None else str(text)
    keys = "" if keys is None else str(keys)
    if act == "windows_search":
        if not text.strip():
            return "fail: I need something to search for in the Start menu."
        pyautogui.press("win")
        time.sleep(0.45)
        _paste(text.strip())
        time.sleep(0.35)
        pyautogui.press("enter")
        return "ok: Opened " + text.strip() + "."
    if act == "type":
        if not text:
            return "fail: There's nothing to type."
        _paste(text)
        return "ok: Typed it."
    if act == "hotkey":
        parts = [p.strip() for p in keys.lower().replace("-", "+").split("+") if p.strip()]
        if not parts:
            return "fail: I need the keys, like ctrl+s."
        pyautogui.hotkey(*parts)
        return "ok: Done."
    if act == "press":
        key = (keys or text).strip().lower()
        if not key:
            return "fail: I need a key to press."
        pyautogui.press(key)
        return "ok: Done."
    if act == "click":
        try:
            x, y = int(x), int(y)
        except Exception:
            return "fail: I need a spot on the screen to click."
        w, h = pyautogui.size()
        if not (0 <= x < w and 0 <= y < h):
            return "fail: That spot is off the screen."
        pyautogui.click(x, y)
        return "ok: Clicked."
    return "fail: I don't know the desktop action " + str(action) + "."

def set_timer(seconds, label="Timer", on_done=None):
    try:
        seconds = max(1, int(seconds))
    except Exception:
        return "fail: I need the timer length in seconds or minutes."
    def _run():
        time.sleep(seconds)
        msg = label + " is up!"
        print("\n[TIMER] " + msg)
        if on_done:
            on_done(msg)
    threading.Thread(target=_run, daemon=True).start()
    mins, secs = divmod(seconds, 60)
    span = (str(mins) + " minutes " + str(secs) + " seconds") if mins else (str(secs) + " seconds")
    return "ok: Timer " + label + " set for " + span + ". It only works while Vasmi stays running."

def get_weather(city=""):
    city = (city or "").strip() or config.LOCATION.split(",")[0]
    if not has_internet():
        return "fail: I'm offline, so I can't fetch live weather."
    try:
        q = urllib.parse.quote(city)
        r = requests.get("https://wttr.in/" + q + "?format=%l:+%C,+%t,+humidity+%h,+wind+%w", timeout=8)
        if r.status_code == 200 and r.text.strip() and "unknown location" not in r.text.lower():
            return "ok: " + r.text.strip()
    except Exception:
        pass
    return "fail: I couldn't fetch live weather for " + city + "."

def dial_number(number):
    digits = "".join(c for c in str(number) if c.isdigit() or c == "+")
    if len(digits) < 5:
        return "fail: That doesn't look like a full phone number."
    try:
        os.startfile("tel:" + digits)
        return "ok: Opened the dialer for " + digits + ". The call itself still needs your tap in Phone Link."
    except Exception as e:
        return "fail: I couldn't open the dialer (" + type(e).__name__ + ")."