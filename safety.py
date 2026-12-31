import queue
import re
import threading
import time

SAFE = {
    "open_app", "open_website", "dial_number", "play_video", "pick_choice",
    "player_skip", "player_goto", "player_pause", "player_play", "player_stop",
    "player_volume", "player_fullscreen", "player_subtitles", "player_audio_track",
    "now_playing", "search_web", "get_weather", "system_status", "system_control",
    "set_volume", "set_timer", "create_note", "find_file", "open_file", "show_pictures",
    "youtube_control", "youtube_search", "youtube_play", "remember", "forget",
    "what_can_you_do", "list_processes", "write_document", "edit_document", "chat",
    "open_last",
}

RISKY = {
    "close_app": "close",
    "install_software": "install",
    "dial_number": "call",
}

RISKY_CONTROLS = {
    "sleep": "put the PC to sleep",
    "lock": "lock the PC",
    "empty_recycle_bin": "empty the recycle bin",
}

YES = {"yes", "y", "yeah", "yep", "yup", "ok", "okay", "sure", "go ahead", "do it", "confirm", "proceed", "please do"}
NO = {"no", "n", "nope", "cancel", "stop", "dont", "don't", "never mind", "nevermind", "abort"}

_answers = queue.Queue()
_waiting = threading.Event()

def is_known(skill):
    return skill in SAFE or skill in RISKY

def needs_confirmation(skill, args=None):
    if skill in RISKY:
        return True
    if skill == "system_control" and (args or {}).get("action") in RISKY_CONTROLS:
        return True
    return False

def describe(skill, args):
    if skill == "system_control":
        return RISKY_CONTROLS.get(args.get("action"), "change the system")
    verb = RISKY.get(skill, skill)
    target = args.get("name") or args.get("number") or ""
    return (verb + " " + str(target)).strip()

def waiting_for_answer():
    return _waiting.is_set()

def offer_answer(text):
    # Called by the main loop. Returns True if the text was taken as the answer.
    if not _waiting.is_set():
        return False
    _answers.put(text)
    return True

def parse_answer(text):
    low = re.sub(r"[^a-z' ]", "", (text or "").lower()).strip()
    if low in YES or low.startswith(("yes ", "yeah ", "yep ", "sure ")):
        return True
    if low in NO or low.startswith(("no ", "nope ", "dont ", "don't ")):
        return False
    return None

def ask_user(skill, args, speak_fn=None, log_fn=print, timeout=45):
    prompt = "I'm about to " + describe(skill, args) + ". Shall I go ahead? Say yes or no."
    log_fn("Vasmi> " + prompt)
    if speak_fn:
        speak_fn(prompt)
    while not _answers.empty():
        _answers.get_nowait()
    _waiting.set()
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                text = _answers.get(timeout=1)
            except queue.Empty:
                continue
            verdict = parse_answer(text)
            if verdict is not None:
                return verdict
            log_fn("Vasmi> Please answer yes or no.")
        return False
    finally:
        _waiting.clear()

def confirm(question, speak_fn=None, log_fn=print, timeout=45):
    prompt = "Shall I " + question + "? Say yes or no."
    log_fn("Vasmi> " + prompt)
    if speak_fn:
        speak_fn(prompt)
    while not _answers.empty():
        _answers.get_nowait()
    _waiting.set()
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                text = _answers.get(timeout=1)
            except queue.Empty:
                continue
            verdict = parse_answer(text)
            if verdict is not None:
                return verdict
            log_fn("Vasmi> Please answer yes or no.")
        return False
    finally:
        _waiting.clear()