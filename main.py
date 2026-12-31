import builtins
import json
import os
import queue
import re
import threading
import time
import brain
import config
import finder
import media
import memory_db
import player
import router
import safety
import skills
import system_ops
import voice

MAX_STEPS = 5
print_lock = threading.Lock()
mem = memory_db.MemoryDB()
state = {"now_playing": None, "last_opened": None, "pending": [], "last_app": None, "last_text": None, "last_file": None, "last_kind": None, "media_started": False}
_saved = mem.get_last_document()
if _saved and os.path.exists(_saved):
    state["last_file"] = _saved
    state["last_kind"] = "file"

def log(msg):
    with print_lock:
        print("\r" + str(msg), flush=True)

def trace(msg):
    try:
        with open(config.LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "  " + str(msg) + "\n")
    except Exception:
        pass

def live_state():
    s = dict(state)
    s["pending_list"] = [os.path.basename(p) for p in state["pending"][:12]]
    del s["pending"]
    s["time"] = time.strftime("%H:%M")
    s["last_document"] = os.path.basename(state.get("last_file") or mem.get_last_document() or "")
    try:
        s["vlc_running"] = player.vlc_available()
    except Exception:
        s["vlc_running"] = False
    return s

def clean(res):
    return res.split(": ", 1)[1] if res.startswith(("ok: ", "fail: ")) else res

def numbered(paths):
    return "; ".join(str(i + 1) + ". " + t for i, t in enumerate(media.short_titles(paths[:12])))

def remember_file(path):
    state["last_file"] = path
    state["last_opened"] = path
    state["last_kind"] = "file"
    mem.set_last_document(path)

def open_saved(path):
    os.startfile(path)
    remember_file(path)
    state["pending"] = []
    return "ok: Opened " + os.path.basename(path) + "."

def open_choice(path):
    state["media_started"] = True
    os.startfile(path)
    state["now_playing"] = os.path.basename(path)
    remember_file(path)
    state["pending"] = []
    return "ok: Opened " + os.path.basename(path) + "."

def pick_pending(text):
    low = text.lower().strip()
    if re.match(r"^(open|skip|pause|close|install|search|set|what|how|who|why)\b", low) or "youtube" in low:
        return None
    chosen = finder.pick(state["pending"], text)
    if chosen:
        return chosen
    wanted = set(finder.words(low)) - {"play", "the", "one", "open", "number"}
    hits = [p for p in state["pending"] if wanted and wanted <= set(finder.words(os.path.basename(p)))]
    hits.sort(key=lambda p: len(finder.words(os.path.basename(p))))
    return hits[0] if hits else None

def play_title(title, season=None, episode=None):
    matches = finder.search(title, "video") or finder.search(title, "music")
    if not matches:
        finder.load_index(rebuild=True)
        matches = finder.search(title, "video") or finder.search(title, "music")
    if not matches:
        return "fail: Nothing called " + title + " is on this PC. I can search YouTube or the web for it."
    matches = finder.sort_natural(matches)
    narrowed = finder.narrow(matches, season, episode)
    if len(narrowed) == 1 or (season and episode and len(narrowed) < len(matches) and len(narrowed) == 1):
        return open_choice(narrowed[0])
    if len(matches) == 1:
        return open_choice(matches[0])
    state["pending"] = narrowed if len(narrowed) < len(matches) else matches
    return "ok: Several matches, nothing is playing yet. Waiting for your choice: " + numbered(state["pending"])

TASK_NOTE = re.compile(r"things i (?:want|wanted|need) to do|which i wanted to do|my (?:tasks|to-?dos?|plans)|todo list|to do list", re.I)
OPEN_INTENT = re.compile(r"\b(open|show)\b", re.I)
WRITE_INTENT = re.compile(r"\b(write|draft|create|prepare|make|edit|change|update)\b", re.I)

def task_note_text():
    lines = []
    for item in mem.recent_history(40):
        if item["role"] != "user":
            continue
        line = item["content"].strip()
        if not line or TASK_NOTE.search(line) or re.search(r"\b(open|note|vasmi|quick ?notes)\b", line, re.I):
            continue
        if re.search(r"\b(i (?:want|wanted|need|have) to|remind me|todo|to do|don't forget)\b", line, re.I):
            lines.append(line)
    for key, value in mem.get_facts().items():
        if key.startswith("_"):
            continue
        if re.search(r"task|todo|want|plan", key, re.I):
            lines.append(key + ": " + value)
    if not lines:
        return "Things you wanted to do:\n\nNothing is saved yet. Tell me a task, then say remember it."
    return "Things you wanted to do:\n" + "\n".join("- " + line for line in lines)

def resolve_files(query):
    query = (query or "").strip()
    if not query:
        return []
    local = finder.close_names(query, finder.notes_folder())
    if local:
        return local
    indexed = media.find_files(query)
    if indexed:
        return indexed
    pool = []
    try:
        for item in finder.load_index():
            pool.append(item["path"])
    except Exception:
        pool = []
    return finder.close_names(query, pool)

def execute(skill, args, user_text):
    args = args if isinstance(args, dict) else {}
    if skill in ("youtube_play", "player_play"):
        state["media_started"] = True
    if skill == "open_app":
        name = args.get("name", "")
        low_name = name.lower().strip()
        if low_name in ("the note", "my note", "the file", "the document") or re.search(r"(note|file|document) you\b", low_name):
            return execute("open_last", {}, user_text)
        if low_name in ("it", "that", "this"):
            if state.get("last_kind") != "file" and state.get("last_app"):
                name = state["last_app"]
            else:
                return execute("open_last", {}, user_text)
        state["last_app"] = name
        state["last_kind"] = "app"
        return skills.open_app(name)
    if skill == "open_website":
        return skills.open_website(args.get("name", ""), args.get("browser", ""))
    if skill == "close_app":
        return skills.close_app(args.get("name", ""))
    if skill == "dial_number":
        return system_ops.dial_number(args.get("number", ""))
    if skill == "system_status":
        return system_ops.system_status()
    if skill == "system_control":
        return system_ops.system_control(args.get("action", ""))
    if skill == "set_volume":
        return system_ops.set_volume(args.get("level", 50))
    if skill == "get_weather":
        return system_ops.get_weather(args.get("city", ""))
    if skill == "set_timer":
        return system_ops.set_timer(args.get("seconds", 60), args.get("label", "Timer"), on_done=voice.speak)
    if skill == "create_note":
        given = str(args.get("text") or user_text)
        body = task_note_text() if TASK_NOTE.search(user_text) or TASK_NOTE.search(given) else given
        res = skills.create_note(body)
        path = os.path.join(skills.DOCS_FOLDER, "quick_notes.txt")
        if res.startswith("ok:") and os.path.exists(path):
            remember_file(path)
        return res
    if skill == "open_last":
        path = state.get("last_file") or mem.get_last_document()
        if path and os.path.exists(path):
            return open_saved(path)
        notes = os.path.join(skills.DOCS_FOLDER, "quick_notes.txt")
        if os.path.exists(notes):
            return open_saved(notes)
        return "fail: I don't have a note to open yet."
    if skill == "play_video":
        state["media_started"] = True
        title = args.get("title") or user_text
        return play_title(title, args.get("season"), args.get("episode"))
    if skill == "pick_choice":
        if state["pending"]:
            c = pick_pending(args.get("answer", user_text))
            if c:
                return open_choice(c)
            return "fail: I couldn't tell which one you meant. Say a number, first, last, or an episode."
        return "fail: There is no list to pick from right now."
    if skill == "player_skip":
        return player.smart_skip(int(args.get("seconds", 0)))
    if skill == "player_goto":
        return player.smart_goto(int(args.get("seconds", 0)))
    if skill == "player_pause":
        return player.smart_pause()
    if skill == "player_play":
        return player.set_state(bool(args.get("playing", True)))
    if skill == "player_stop":
        return player.stop()
    if skill == "player_volume":
        return player.volume(args.get("direction", "up"))
    if skill == "player_fullscreen":
        return player.fullscreen()
    if skill == "player_subtitles":
        return player.vlc_subtitle_cycle()
    if skill == "player_audio_track":
        lang = args.get("language", "")
        return player.audio_language(lang) if lang else player.vlc_audio_cycle()
    if skill == "now_playing":
        if player.vlc_available():
            s = player.vlc_status(wait=2)
            if s:
                return "ok: VLC is " + s["state"] + " at " + player.clock(s["time"]) + ". File: " + str(state["now_playing"])
        return "ok: The last thing I opened was " + str(state["now_playing"])
    if skill == "find_file":
        found = media.find_files(args.get("query", ""), args.get("kind", "any"))
        if not found:
            return "fail: No files matched " + args.get("query", "") + "."
        state["pending"] = found
        return "ok: Found " + str(len(found)) + ". Nothing is open yet. Choose: " + numbered(found)
    if skill == "open_file":
        query = args.get("query", "") or user_text
        found = resolve_files(query)
        if len(found) == 1:
            return open_saved(found[0])
        if not found:
            return "fail: No files matched " + str(query) + "."
        state["pending"] = found
        return "ok: Multiple matches, nothing is open yet. Choose: " + numbered(found)
    if skill == "show_pictures":
        pics = media.pictures_in(args.get("query", ""))
        if not pics:
            return "fail: No pictures matched " + args.get("query", "") + "."
        os.startfile(pics[0])
        state["pending"] = pics
        return "ok: Opened " + os.path.basename(pics[0]) + " out of " + str(len(pics)) + " pictures. Say a number to open another."
    if skill == "youtube_control":
        return media.youtube_control(args.get("action", "pause"), int(args.get("seconds", 10) or 10))
    if skill == "youtube_search":
        return media.youtube_search(args.get("query", user_text))
    if skill == "youtube_play":
        return media.youtube_play(args.get("query", ""), args.get("number", 1))
    if skill == "install_software":
        res = media.install_software(args.get("name", ""), speak_fn=voice.speak, log_fn=log)
        skills.rescan()
        return res
    if skill == "search_web":
        if not system_ops.has_internet():
            return "fail: I'm offline right now, so I can't search the web."
        return skills.search_web(args.get("query", user_text))
    if skill in ("write_document", "edit_document"):
        if skill == "write_document" and OPEN_INTENT.search(user_text) and not WRITE_INTENT.search(user_text):
            named = re.search(r"(?:named|name by|called)\s+([A-Za-z0-9][A-Za-z0-9_. -]{0,80})", user_text, re.I)
            if named:
                return execute("open_file", {"query": named.group(1).strip()}, user_text)
            return execute("open_last", {}, user_text)
        current, update_path = "", None
        detail = str(args.get("request") or args.get("changes") or "").strip()
        name = args.get("filename") or (detail[:40] if detail else "document")
        if skill == "edit_document":
            old = mem.get_last_document()
            if not old or not os.path.exists(old):
                return "fail: There's no recent document to edit."
            if not safety.confirm("change " + os.path.basename(old) + ", replacing its current text", voice.speak, log):
                return "ok: Cancelled. The document was not changed."
            with open(old, encoding="utf-8") as f:
                current = f.read()
            update_path = old
            name = re.sub(r"( \d+)?\.txt$", "", os.path.basename(old))
        text = brain.write_text(user_text + " | " + detail, mem.recent_history(10), mem, current)
        path = skills.write_document(text, name, update_path=update_path)
        if not path or str(path).startswith("fail:"):
            return path if str(path).startswith("fail:") else "fail: I couldn't write that document."
        remember_file(path)
        return "ok: " + ("Updated" if current else "Created") + " and opened " + os.path.basename(path) + "."
    if skill == "list_processes":
        return skills.list_processes()
    if skill == "remember":
        mem.set_fact(args.get("label", "note"), args.get("value", ""), kind=args.get("kind", "fact"))
        return "ok: Remembered " + str(args.get("label")) + " as " + str(args.get("value")) + "."
    if skill == "forget":
        mem.forget(args.get("what", ""))
        return "ok: Forgot " + str(args.get("what", "")) + "."
    if skill == "what_can_you_do":
        return "ok: I can " + skills.CAPABILITIES + ", check system status, take screenshots, set timers, read the clipboard, set the volume, open the dialer, and check live weather when online."
    return "fail: I don't have a skill called " + str(skill) + "."

CHAT_ONLY = re.compile(
    r"^(hi|hello|hey|thanks|thank you|how are you|who are you|what'?s your name|good (morning|evening|night|afternoon)|"
    r"tell me a joke|i love .*|you are .*|you're .*|nice|cool|great|awesome|lol|ok|okay)\b", re.I)
QUESTION = re.compile(r"^(what|why|how|who|when|where|which|is|are|can|do|does|did|will|would|should|explain|tell me about)\b", re.I)
ACTION_WORDS = (
    "open", "launch", "start", "run", "close", "quit", "play", "pause", "resume", "stop", "skip", "rewind",
    "mute", "unmute", "volume", "lock", "sleep", "screenshot", "timer", "weather", "search", "find",
    "show", "write", "edit", "create", "make", "install", "remember", "forget", "call", "dial", "cpu", "ram",
    "gpu", "status", "note", "download", "delete", "empty", "set", "turn", "change", "switch", "go", "jump",
    "subtitle", "subtitles", "audio", "language", "fullscreen", "clipboard", "youtube", "brave", "chrome",
    "steam", "vlc", "whatsapp", "folder", "file", "picture", "pictures", "photo", "photos", "movie", "video",
    "song", "episode", "season", "shut", "restart", "launch", "take", "capture", "read", "list", "increase", "decrease",
)

def is_general_chat(text):
    low = text.lower().strip(" .!?,")
    if CHAT_ONLY.match(low) and not any(re.search(r"\b" + w + r"\b", low) for w in ACTION_WORDS):
        return True
    if any(re.search(r"\b" + w + r"\b", low) for w in ACTION_WORDS):
        return False
    if state["pending"] or len(low.split()) <= 2 and not QUESTION.match(low):
        return False
    return True

def run_agent(fixed):
    system = brain.system_prompt(mem, live_state())
    messages = mem.recent_history(6) + [{"role": "user", "content": fixed}]
    last_result = ""
    seen = set()
    for _ in range(MAX_STEPS):
        step = brain.step(system, messages)
        if step is None:
            return "I couldn't reach Ollama. Make sure it's running and the model is pulled."
        if step.get("done") or "skill" not in step:
            return step.get("reply") or clean(last_result) or "Done."
        skill, args = step.get("skill"), step.get("args") or {}
        key = str(skill) + str(sorted(args.items(), key=lambda kv: kv[0]))
        if key in seen:
            return clean(last_result)
        seen.add(key)
        messages.append({"role": "assistant", "content": json.dumps(step)})
        if not safety.is_known(skill):
            res = "fail: I don't have a skill called " + str(skill) + "."
        elif safety.needs_confirmation(skill, args) and not safety.ask_user(skill, args, speak_fn=voice.speak, log_fn=log):
            return "Okay, cancelled."
        else:
            try:
                res = execute(skill, args, fixed)
            except Exception as e:
                res = "fail: That crashed (" + type(e).__name__ + ")."
        last_result = res
        trace("skill=" + str(skill) + " args=" + json.dumps(args) + " result=" + res)
        log("[action] " + str(skill) + " -> " + clean(res))
        if skill in ("write_document", "edit_document") or (state["pending"] and skill in ("play_video", "find_file", "open_file")):
            return clean(res)
        messages.append({"role": "user", "content": "RESULT: " + res})
    return clean(last_result) or "Completed."

def handle(raw):
    state["media_started"] = False
    m = re.match(r"^(?:no|nope)[,\s]+(?:i meant|i mean)\s+(.+)$", raw.lower().strip())
    if m and state["last_text"]:
        mem.add_correction(state["last_text"], m.group(1).strip())
        return "Got it, I'll remember you meant " + m.group(1).strip() + "."
    fixed = raw
    meant = re.search(r"\bi mean\s+(.+)$", fixed, re.I)
    if meant:
        fixed = meant.group(1).strip()
    for w, r in mem.get_corrections().items():
        if w in fixed.lower():
            fixed = re.sub(re.escape(w), r, fixed, flags=re.I)
    state["last_text"] = raw

    if state["pending"]:
        c = pick_pending(fixed)
        if c:
            trace("picked " + c)
            return clean(open_choice(c))

    plan = router.route(fixed)
    if plan:
        skill, args = plan["skill"], plan["args"]
        if safety.needs_confirmation(skill, args) and not safety.ask_user(skill, args, speak_fn=voice.speak, log_fn=log):
            return "Okay, cancelled."
        res = execute(skill, args, fixed)
        trace("route skill=" + skill + " args=" + json.dumps(args) + " result=" + res)
        return clean(res)

    if is_general_chat(fixed):
        return brain.chat(fixed, mem.recent_history(8), mem)
    return run_agent(fixed)

def main():
    inbox = queue.Queue()
    log("Vasmi " + config.VERSION + " starting...")
    log("  Model:       " + config.MAIN_MODEL)
    log("  Apps found:  " + str(len(skills.APPS)))
    if not brain.ollama_ready():
        log("  WARNING: Ollama is not answering. Start Ollama, then talk to me.")
    brain.warm_up()
    for note in voice.start(lambda t: (log("\nYou (voice)> " + t), inbox.put(t)), log_fn=log):
        log("Vasmi> " + note)
    if voice.starting:
        log("Vasmi> Warming up my ears...")
        voice.ready.wait(180)

    def typed_loop():
        while True:
            try:
                line = builtins.input("You> ")
            except (EOFError, KeyboardInterrupt):
                inbox.put(None)
                return
            inbox.put(line)

    threading.Thread(target=typed_loop, daemon=True).start()
    greeting = "Systems online, " + config.USER_NAME + ". I'm " + config.NAME + ", ready whenever you are."
    log("Vasmi> " + greeting)
    voice.speak(greeting)
    voice.wake()

    def worker(text):
        if voice.is_exit_command(text) or text.lower().strip(" .!") in ("exit", "quit", "goodbye", "bye"):
            log("Vasmi> Going offline. Goodbye.")
            voice.speak("Going offline. Goodbye.")
            os._exit(0)
        mem.add_event("user", text)
        trace("user: " + text)
        try:
            reply = handle(text)
        except Exception as e:
            trace("ERROR " + type(e).__name__ + ": " + str(e))
            reply = "Hit a snag (" + type(e).__name__ + "). Try saying that again."
        mem.add_event("assistant", reply)
        trace("vasmi: " + reply)
        log("Vasmi> " + reply)
        voice.speak(reply)
        voice.sleep() if state.get("media_started") else voice.wake()

    while True:
        text = inbox.get()
        if text is None:
            break
        text = text.strip()
        if not text:
            continue
        # A yes or no question is waiting: this text is the answer, not a new command.
        if safety.offer_answer(text):
            continue
        threading.Thread(target=worker, args=(text,), daemon=True).start()

if __name__ == "__main__":
    main()