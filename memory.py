import json
import os

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory.json")

DEFAULT = {"facts": {}, "favorites": {}, "corrections": {}, "history": []}

def load():
    if os.path.exists(FILE):
        try:
            with open(FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            for key, value in DEFAULT.items():
                data.setdefault(key, type(value)())
            return data
        except Exception:
            pass
    return json.loads(json.dumps(DEFAULT))

def save(data):
    data["history"] = data["history"][-40:]
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def remember_fact(data, key, value):
    data["facts"][key.lower().strip()] = value

def remember_favorite(data, kind, value):
    items = data["favorites"].setdefault(kind.lower().strip(), [])
    if value not in items:
        items.append(value)

def remember_correction(data, wrong, right):
    data["corrections"][wrong.lower().strip()] = right.lower().strip()

def forget(data, what):
    what = what.lower().strip()
    data["facts"].pop(what, None)
    data["favorites"].pop(what, None)
    data["corrections"].pop(what, None)