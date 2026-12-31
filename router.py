import re

FILLER_START = ("please", "can you", "could you", "would you", "hey", "vasmi", "just", "ok", "okay", "so")
FILLER_END = ("please", "for me", "now", "then", "thanks", "thank you")

def clean(text):
    low = re.sub(r"\s+", " ", text.lower().strip().rstrip(".!?,"))
    changed = True
    while changed:
        changed = False
        for f in FILLER_START:
            if low.startswith(f + " "):
                low = low[len(f) + 1:]
                changed = True
        for f in FILLER_END:
            if low.endswith(" " + f):
                low = low[:-len(f) - 1]
                changed = True
    return low.strip()

def seconds_from(text):
    text = text.lower()
    clock = re.search(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b", text)
    if clock:
        a, b, c = clock.group(1), clock.group(2), clock.group(3)
        if c is not None:
            return int(a) * 3600 + int(b) * 60 + int(c)
        return int(a) * 60 + int(b)
    total = 0
    hours = re.search(r"(\d+)\s*(?:hour|hours|hr|hrs|h)\b", text)
    mins = re.search(r"(\d+)\s*(?:min|mins|minute|minutes|mis|m)\b", text)
    secs = re.search(r"(\d+)\s*(?:sec|secs|second|seconds|s)\b", text)
    if hours:
        total += int(hours.group(1)) * 3600
    if mins:
        total += int(mins.group(1)) * 60
    if secs:
        total += int(secs.group(1))
    if total == 0:
        bare = re.search(r"(\d+)", text)
        if bare:
            total = int(bare.group(1)) * 60
    return total

PAUSE = ("pause", "pause it", "pause the video", "pause the movie", "pause the song", "hold on", "wait")
PLAY = ("resume", "play", "unpause", "continue", "play it", "resume it", "play the video", "play the movie")
STOP = ("stop", "stop it", "stop the video", "stop the movie")
CLOSE_PLAYER = ("close the movie", "close the video", "close movie", "close video", "close the player")
FULL = ("fullscreen", "full screen", "exit fullscreen", "exit full screen", "make it fullscreen")
UP = ("louder", "volume up", "turn it up", "increase volume", "raise the volume", "too quiet")
DOWN = ("quieter", "volume down", "turn it down", "lower the volume", "decrease volume", "too loud")
NOW = ("what is playing", "whats playing", "what's playing", "what is this", "what am i watching")
HELP = ("what can you do", "help", "commands", "what are your skills")
SUBS = ("subtitles", "subtitle", "turn on subtitles", "turn off subtitles", "change subtitles", "next subtitle")
AUDIO = ("change language", "change audio", "audio track", "next audio", "change the language")
PROCS = ("what is running", "whats running", "what's running", "running programs", "background tasks",
         "what tasks are running", "show running programs")

def route(text):
    low = clean(text)
    if low in PAUSE:
        return {"skill": "player_play", "args": {"playing": False}}
    if low in PLAY:
        return {"skill": "player_play", "args": {"playing": True}}
    if low in STOP:
        return {"skill": "player_stop", "args": {}}
    if low in CLOSE_PLAYER:
        return {"skill": "close_app", "args": {"name": "vlc"}}
    if low in FULL:
        return {"skill": "player_fullscreen", "args": {}}
    if low in UP:
        return {"skill": "player_volume", "args": {"direction": "up"}}
    if low in DOWN:
        return {"skill": "player_volume", "args": {"direction": "down"}}
    if low in NOW:
        return {"skill": "now_playing", "args": {}}
    if low in HELP:
        return {"skill": "what_can_you_do", "args": {}}
    if low in SUBS:
        return {"skill": "player_subtitles", "args": {}}
    if low in AUDIO:
        return {"skill": "player_audio_track", "args": {}}
    if low in PROCS:
        return {"skill": "list_processes", "args": {}}

    m = re.match(r"^(?:change|switch|set)(?: the)? (?:audio|language)(?: track)?(?: to)? ([a-z]+)$", low)
    if m and m.group(1) not in ("track", "it", "next"):
        return {"skill": "player_audio_track", "args": {"language": m.group(1)}}
    if low.startswith(("skip to ", "go to ", "jump to ", "seek to ")) and re.search(r"\d", low):
        seconds = seconds_from(low)
        if seconds:
            return {"skill": "player_goto", "args": {"seconds": seconds}}
    m = re.match(r"^(skip|forward|jump|fast forward|go forward|skip forward)\b(.*)$", low)
    if m and re.search(r"\d", m.group(2)):
        return {"skill": "player_skip", "args": {"seconds": seconds_from(m.group(2))}}
    m = re.match(r"^(back|rewind|go back|skip back|jump back|backward)\b(.*)$", low)
    if m and re.search(r"\d", m.group(2)):
        return {"skill": "player_skip", "args": {"seconds": -seconds_from(m.group(2))}}

    if any(k in low for k in ("system status", "pc status", "cpu usage", "ram usage", "gpu status", "diagnostics")):
        return {"skill": "system_status", "args": {}}
    if low in ("mute", "mute pc", "mute volume", "mute the pc"):
        return {"skill": "system_control", "args": {"action": "mute"}}
    if low in ("unmute", "unmute pc", "unmute volume"):
        return {"skill": "system_control", "args": {"action": "unmute"}}
    if low in ("take screenshot", "screenshot", "take a screenshot", "capture the screen"):
        return {"skill": "system_control", "args": {"action": "screenshot"}}
    if low in ("lock pc", "lock computer", "lock screen", "lock the pc", "lock the computer"):
        return {"skill": "system_control", "args": {"action": "lock"}}
    if low in ("read clipboard", "what's in my clipboard", "whats in my clipboard"):
        return {"skill": "system_control", "args": {"action": "clipboard_read"}}
    m = re.match(r"^(?:set )?(?:the )?(?:system |pc )?volume to (\d{1,3})(?: percent|%)?$", low)
    if m:
        return {"skill": "set_volume", "args": {"level": min(100, int(m.group(1)))}}
    m = re.match(r"^(?:what'?s|what is|check|tell me)?\s*(?:the )?weather(?: in| at| for)\s+([a-z ]{2,40})$", low)
    if m:
        return {"skill": "get_weather", "args": {"city": m.group(1).strip()}}
    if low in ("weather", "the weather", "weather today", "whats the weather", "what's the weather", "what's the weather like", "how is the weather"):
        return {"skill": "get_weather", "args": {"city": ""}}
    m = re.match(r"^(?:set a |set )?timer(?: for)?\s+(\d+\s*(?:sec|secs|second|seconds|min|mins|minute|minutes|hour|hours|hr|hrs).*)$", low)
    if m:
        secs = seconds_from(m.group(1))
        if secs:
            return {"skill": "set_timer", "args": {"seconds": secs, "label": "Timer"}}
    named = re.search(r"(?:named|name by|called)\s+([a-z0-9][a-z0-9_. -]{0,80})", low)
    if not named:
        named = re.search(r"\b([a-z0-9][a-z0-9_-]*\.(?:txt|pdf|docx?|xlsx))\b", low)
    if named and re.search(r"\b(open|show)\b", low):
        return {"skill": "open_file", "args": {"query": named.group(1).strip()}}
    if re.match(
        r"^(?:open|show)\s+(?:that|it|this|the note|my note|the file|the document|my document|"
        r"(?:the )?(?:note|file|document) (?:you |that you )?(?:have |just )*(?:wrote|written|created|made|saved).*)$",
        low,
    ):
        return {"skill": "open_last", "args": {}}
    m = re.match(r"^(?:open|launch|start|run)\s+(.+)$", low)
    target = m.group(1).strip() if m else ""
    if m and target in ("that", "it", "this", "the note", "my note", "the file", "the document"):
        return {"skill": "open_last", "args": {}}
    if m and not re.search(r"\b(video|movie|song|file|note|picture|photo|folder|youtube|episode|document|season)\b", target):
        return {"skill": "open_app", "args": {"name": target}}
    return None