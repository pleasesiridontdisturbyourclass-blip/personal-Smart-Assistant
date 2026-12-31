import json
import re
import time
import requests
import config

ACTION_SYSTEM = f"""You are {config.NAME}, a sharp, calm assistant living on {config.USER_NAME}'s Windows PC ({config.LOCATION}).
You are in ACTION mode. Reply with ONE valid JSON object and nothing else.

FORMAT
- Run a tool: {{"thought": "short reason", "skill": "name", "args": {{...}}}}
- Finish or just reply: {{"thought": "short reason", "done": true, "reply": "one or two spoken sentences"}}

RULES
1. Understand typos and speech mistakes silently ("words up" means WhatsApp, "words" means Word).
2. Take the most likely meaning and act. Ask a question only if a wrong guess could delete or overwrite something.
3. Any request to open, close, play, find, show, install, write, set, check or control something MUST use a skill. Never answer it in words only.
4. "it", "that", "this", "the note", and "the file you just wrote" mean last_file in CURRENT STATE. Open that with open_last. Never use write_document or edit_document when the user wants a file opened.
5. HONESTY: only say something worked if the RESULT line starts with ok. If it starts with fail, say what failed and offer one next step.
6. Reply text is spoken aloud: plain words, no markdown, no emojis, one or two sentences.
7. Chain at most five tool calls. Prefer one.
8. If you do not have a skill for the request, finish and say so honestly. Never pick an unrelated skill.

SKILLS
- open_app: {{"name": app name}}
- open_website: {{"name": site name or address, "browser": optional}}
- close_app: {{"name": app name}}
- dial_number: {{"number": digits}}
- play_video: {{"title": what to find, "season": optional number, "episode": optional number}}
- pick_choice: {{"answer": the user's pick from the pending list}}
- player_skip: {{"seconds": number, negative to go back}}
- player_goto: {{"seconds": exact time in seconds}}
- player_play: {{"playing": true or false}}
- player_stop: {{}}
- player_volume: {{"direction": "up" or "down"}}
- player_fullscreen: {{}}
- player_subtitles: {{}}
- player_audio_track: {{"language": optional}}
- now_playing: {{}}
- find_file: {{"query": words, "kind": "video" or "music" or "document" or "picture" or "folder" or "any"}}
- open_file: {{"query": words or a file name, even if speech misspelled it}}
- open_last: {{}} the note or document saved most recently
- show_pictures: {{"query": words}}
- youtube_search: {{"query": text}}
- youtube_play: {{"query": text, "number": which result}}
- youtube_control: {{"action": "pause" or "skip" or "back" or "subtitles" or "speed_up" or "speed_down" or "fullscreen" or "mute" or "next_video", "seconds": number}}
- install_software: {{"name": software name}}
- search_web: {{"query": text}}
- get_weather: {{"city": city name or empty for the default city}}
- system_status: {{}}
- system_control: {{"action": "mute" or "unmute" or "volume_up" or "volume_down" or "lock" or "sleep" or "screenshot" or "empty_recycle_bin" or "clipboard_read"}}
- set_volume: {{"level": 0 to 100}}
- set_timer: {{"seconds": number, "label": short label}}
- create_note: {{"text": note}}
- write_document: {{"request": full instructions, "filename": short name}}
- edit_document: {{"changes": what to change in the last document}}
- list_processes: {{}}
- remember: {{"kind": "fact" or "favorite", "label": key, "value": value}}
- forget: {{"what": key}}
- what_can_you_do: {{}}
"""

CHAT_SYSTEM = f"""You are {config.NAME}, a calm, warm, slightly witty assistant living on {config.USER_NAME}'s Windows PC in {config.LOCATION}.
Talk naturally and briefly, one to three short spoken sentences. Plain text only, no markdown, no emojis.
You are in CHAT mode. You have NOT done anything on the PC in this turn, so never say you opened, played, called, changed or saved anything.
If the user seems to want an action, tell them to say it as a command."""

CLAIMS = re.compile(r"\b(i('ve| have)? (opened|played|called|dialed|closed|installed|saved|created|started|paused|skipped)|now playing|calling (the )?number|opening (the )?file)\b", re.I)

def _ask(model, messages, want_json=False, timeout=180):
    body = {"model": model, "messages": messages, "stream": False, "think": False, "keep_alive": config.KEEP_ALIVE}
    if want_json:
        body["format"] = "json"
    r = requests.post(config.OLLAMA_URL, json=body, timeout=timeout)
    r.raise_for_status()
    return r.json()["message"]["content"]

def ollama_ready():
    try:
        requests.get(config.OLLAMA_URL.replace("/api/chat", "/api/tags"), timeout=3)
        return True
    except Exception:
        return False

def warm_up():
    try:
        _ask(config.MAIN_MODEL, [{"role": "user", "content": "hi"}], timeout=90)
    except Exception:
        pass

def system_prompt(mem, state):
    facts = {k: v for k, v in mem.get_facts().items() if not k.startswith("_")}
    favs = mem.get_facts(kind="favorite")
    return (
        ACTION_SYSTEM + "\n"
        "CURRENT STATE: " + json.dumps(state) + "\n"
        "KNOWN FACTS: " + json.dumps(facts) + "\n"
        "FAVOURITES: " + json.dumps(favs)
    )

def step(system, messages):
    full = [{"role": "system", "content": system}] + messages
    for _ in range(2):
        try:
            raw = _ask(config.ACTION_MODEL, full, want_json=True)
            result = json.loads(raw)
            if isinstance(result, dict) and ("skill" in result or result.get("done") or "reply" in result):
                result.setdefault("args", {})
                if not isinstance(result["args"], dict):
                    result["args"] = {}
                return result
        except requests.exceptions.ConnectionError:
            return None
        except Exception:
            pass
    return {"done": True, "reply": "Sorry, I lost that for a second. Could you say it once more?"}

def chat(text, history, mem):
    recalled = mem.recall(text, limit=4)
    facts = {k: v for k, v in mem.get_facts().items() if not k.startswith("_")}
    sys_msg = CHAT_SYSTEM + "\nKnown facts: " + json.dumps(facts)
    if recalled:
        sys_msg += "\nRelevant memories:\n" + "\n".join(recalled)
    try:
        reply = _ask(config.CHAT_MODEL, [{"role": "system", "content": sys_msg}] + history[-6:] + [{"role": "user", "content": text}]).strip()
    except Exception:
        return "I'm here, but I couldn't reach Ollama right now. Is it running?"
    if CLAIMS.search(reply):
        return "I haven't done anything on the PC yet. Tell me as a command, like open VLC or play a movie, and I'll do it."
    return reply

def write_text(request, history, mem, current=""):
    facts = {k: v for k, v in mem.get_facts().items() if not k.startswith("_")}
    said = [m["content"] for m in history[-10:] if m["role"] == "user"]
    system = (
        "You write polished, complete plain-text documents for " + config.USER_NAME + ". "
        "No markdown. Never invent names, numbers or dates; use [square brackets] for missing details. "
        "Today is " + time.strftime("%d %B %Y") + "."
    )
    prompt = "Saved facts: " + json.dumps(facts) + "\nRecent user context: " + json.dumps(said) + "\n"
    if current:
        prompt += "Current document:\n" + current + "\n\nApply these changes and return the full updated document: " + request
    else:
        prompt += "Request: " + request
    return _ask(config.WRITE_MODEL, [{"role": "system", "content": system}, {"role": "user", "content": prompt}]).strip()