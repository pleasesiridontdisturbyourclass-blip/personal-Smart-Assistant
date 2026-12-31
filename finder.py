import difflib
import json
import os
import re
import time
import config

INDEX_FILE = config.INDEX_FILE
_cache = None

KINDS = {
    "video": (".mp4", ".mkv", ".avi", ".mov", ".wmv", ".m4v", ".webm"),
    "music": (".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg"),
    "document": (".txt", ".doc", ".docx", ".pdf", ".xlsx", ".pptx", ".csv", ".odt"),
    "picture": (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"),
}

SKIP_FOLDERS = ("windows", "program files", "program files (x86)", "programdata", "appdata",
                "$recycle.bin", "system volume information", "node_modules", ".git", "__pycache__")

FILLER = ("play", "open", "show", "find", "the", "my", "from", "files", "file", "a", "an",
          "movie", "video", "song", "music", "document", "picture", "photo", "folder",
          "last", "first", "latest", "newest", "final", "episode", "of", "in", "on",
          "pc", "computer", "please", "season", "me", "some", "pictures", "photos")

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "first": 1, "second": 2, "third": 3,
                "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}

def _drives():
    return [l + ":\\" for l in "CDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(l + ":\\")]

def _kind_of(name):
    low = name.lower()
    for kind, exts in KINDS.items():
        if low.endswith(exts):
            return kind
    return None

def build_index():
    items = []
    for drive in _drives():
        try:
            for root, dirs, files in os.walk(drive):
                dirs[:] = [d for d in dirs if d.lower() not in SKIP_FOLDERS]
                for d in dirs:
                    items.append({"path": os.path.join(root, d), "kind": "folder"})
                for f in files:
                    kind = _kind_of(f)
                    if kind:
                        items.append({"path": os.path.join(root, f), "kind": kind})
        except Exception:
            continue
    try:
        with open(INDEX_FILE, "w", encoding="utf-8") as f:
            json.dump({"built": time.time(), "items": items}, f)
    except Exception:
        pass
    return items

def load_index(max_age_days=1, rebuild=False):
    global _cache
    if _cache is not None and not rebuild:
        return _cache
    if not rebuild and os.path.exists(INDEX_FILE):
        try:
            with open(INDEX_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if time.time() - data["built"] < max_age_days * 86400:
                _cache = data["items"]
                return _cache
        except Exception:
            pass
    print("Vasmi> Scanning your drives, one moment...")
    _cache = build_index()
    return _cache

def words(text):
    text = text.lower()
    text = re.sub(r"season\s*(\d+)", r"s\1", text)
    text = re.sub(r"(episode|ep)\s*(\d+)", r"e\2", text)
    return re.findall(r"[a-z0-9]+", text)

def _tokens(path):
    name = os.path.splitext(os.path.basename(path))[0]
    out = set(words(name))
    for p in list(out):
        m = re.fullmatch(r"s(\d+)e(\d+)", p)
        if m:
            out.add("s" + str(int(m.group(1))))
            out.add("e" + str(int(m.group(2))))
    return out

def squash(name):
    base = os.path.splitext(os.path.basename(str(name)))[0].lower()
    base = base.replace("nodes", "notes")
    return re.sub(r"[^a-z0-9]", "", base)

def close_names(query, paths, cutoff=0.78):
    q = squash(query)
    if not q or not paths:
        return []
    scored = []
    for p in paths:
        s = squash(p)
        if not s:
            continue
        if q == s or (len(q) > 4 and q in s):
            scored.append((1.0, p))
            continue
        # A short name that merely appears inside a long query is not a match.
        # "c" or "2" must not hit just because the filename contains those letters.
        if len(s) >= 4 and len(s) >= int(len(q) * 0.6) and s in q:
            scored.append((0.95, p))
            continue
        ratio = difflib.SequenceMatcher(None, q, s).ratio()
        if ratio >= cutoff:
            scored.append((ratio, p))
    scored.sort(key=lambda item: (-item[0], len(os.path.basename(item[1]))))
    return [p for _, p in scored]

def notes_folder():
    folder = config.DOCS_FOLDER
    if not os.path.isdir(folder):
        return []
    found = []
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            found.append(path)
    return found

def search(request, kind=None):
    wanted = [w for w in words(request) if w not in FILLER and not re.fullmatch(r"[se]\d+", w)]
    if not wanted:
        return []
    joined = "".join(wanted)
    results = []
    for item in load_index():
        if kind and item["kind"] != kind:
            continue
        tokens = _tokens(item["path"])
        squashed = "".join(words(os.path.splitext(os.path.basename(item["path"]))[0]))
        if all(w in tokens for w in wanted) or (len(joined) > 4 and joined in squashed):
            if os.path.exists(item["path"]):
                results.append(item["path"])
    return results

def season_episode(path):
    name = os.path.basename(path).lower()
    m = re.search(r"s(\d{1,2})\s*[\.\-_]?\s*e(\d{1,2})", name)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None, None

def sort_natural(paths):
    def key(p):
        s, e = season_episode(p)
        if s is not None:
            return (0, s, e, p.lower())
        return (1, 0, 0, p.lower())
    return sorted(paths, key=key)

def narrow(paths, season=None, episode=None):
    out = list(paths)
    if season:
        out = [p for p in out if season_episode(p)[0] == int(season)]
    if episode:
        out = [p for p in out if season_episode(p)[1] == int(episode)]
    return out

def best_copy(paths):
    def score(p):
        m = re.search(r"(2160|1440|1080|720|480)p", os.path.basename(p).lower())
        return (int(m.group(1)) if m else 0, -len(p))
    return sorted(paths, key=score, reverse=True)[0]

def season_phrase(paths):
    nums = sorted({s for s, _e in (season_episode(p) for p in paths) if s})
    if not nums:
        return ""
    if len(nums) == 1:
        return "season " + str(nums[0])
    if len(nums) == 2:
        return "seasons " + str(nums[0]) + " and " + str(nums[1])
    body = ", ".join(str(n) for n in nums[:-1])
    return "seasons " + body + " and " + str(nums[-1])

_SPELL = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")

def _spell_out(match):
    return match.group(1) + " " + str(NUMBER_WORDS[match.group(2)])

def split_show(text):
    """Pull a show name plus season and episode out of a spoken request."""
    low = (text or "").lower()
    low = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r"\1", low)
    low = re.sub(r"\b(season)\s+(" + "|".join(_SPELL) + r")\b", _spell_out, low)
    low = re.sub(r"\b(episode|ep)\s+(" + "|".join(_SPELL) + r")\b", _spell_out, low)
    season = episode = None
    compact = re.search(r"\bs(\d{1,2})\s*[\.\-_]?\s*e(\d{1,2})\b", low)
    if compact:
        season, episode = int(compact.group(1)), int(compact.group(2))
    else:
        sm = re.search(r"\bseason\s*(\d{1,2})\b", low)
        em = re.search(r"\b(?:episode|ep)\s*(\d{1,2})\b", low)
        if sm:
            season = int(sm.group(1))
        if em:
            episode = int(em.group(1))
    cleaned = re.sub(r"\bs\d{1,2}\s*[\.\-_]?\s*e\d{1,2}\b", " ", low)
    cleaned = re.sub(r"\bseason\s*\d{1,2}\b", " ", cleaned)
    cleaned = re.sub(r"\b(?:episode|ep)\s*\d{1,2}\b", " ", cleaned)
    cleaned = re.sub(
        r"\b(from my hard drive|on my hard drive|hard drive|harddrive|in vlc|on vlc|"
        r"from the files i have|from my files|from the files|from my pc|on my pc)\b",
        " ", cleaned)
    tail = re.search(r"\b(?:play|watch|put on)\b\s*(.+)$", cleaned)
    chunk = tail.group(1) if tail else cleaned
    drop = {
        "a", "an", "the", "my", "from", "in", "on", "with", "using", "please", "can", "you",
        "could", "would", "i", "me", "to", "of", "and", "for", "it", "that", "this", "one",
        "some", "movie", "movies", "video", "videos", "file", "files", "just", "was", "were",
        "thinking", "about", "watching", "watch", "play", "want", "wanted", "like", "have",
        "locally", "local", "pc", "computer", "drive", "player", "media",
    }
    title = " ".join(w for w in re.findall(r"[a-z0-9]+", chunk) if w not in drop)
    return title, season, episode

def have_line(query, paths):
    title, _s, _e = split_show(query or "")
    title = " ".join(w.capitalize() for w in (title or "that").split())
    phrase = season_phrase(paths)
    if phrase:
        return "Which episode? I have " + title + ", " + phrase + "."
    return "Which file? I found " + str(len(paths)) + " for " + title + "."

def _number_from(text):
    for w in re.findall(r"[a-z]+|\d+", text):
        if w.isdigit():
            return int(w)
        if w in NUMBER_WORDS:
            return NUMBER_WORDS[w]
    return None

def pick(paths, answer):
    if not paths:
        return None
    answer = re.sub(r"[^a-z0-9 ]", " ", answer.lower()).strip()
    answer = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r"\1", answer)
    answer = re.sub(r"^(?:please |can you |could you )?(?:play|open|watch|start|put on)\s+", "", answer).strip()
    answer = re.sub(r"\s+(?:on vlc|in vlc|from my files|from the files|from my hard drive)$", "", answer).strip()
    ordered = sort_natural(paths)
    season_match = re.search(r"season\s*(\d+)|\bs(\d+)\b", answer)
    if season_match:
        season = int(season_match.group(1) or season_match.group(2))
        in_season = [p for p in ordered if season_episode(p)[0] == season]
        if in_season:
            ordered = in_season
    if re.search(r"\b(last|latest|final|newest)\b", answer):
        return ordered[-1]
    ep = re.search(r"(?:\bep\b|episode|\be)\s*(\d+)", answer)
    if ep:
        number = int(ep.group(1))
        hits = [p for p in ordered if season_episode(p)[1] == number]
        return best_copy(hits) if hits else None
    if re.fullmatch(r"(?:the |that |this )?(?:one|first(?: one)?)", answer) or answer in ("1", "number 1", "number one"):
        return paths[0]
    short = re.fullmatch(r"(?:the |that |this )?(?:number |no )?([a-z0-9]+)(?: one)?", answer)
    if short:
        n = _number_from(short.group(1))
        if n and 1 <= n <= len(paths):
            return paths[n - 1]
    if re.search(r"\b(first|earliest)\b", answer):
        return ordered[0]
    return None