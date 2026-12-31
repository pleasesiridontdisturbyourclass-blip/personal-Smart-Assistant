import os

VERSION = "3.1"
NAME = "Vasmi"
USER_NAME = os.environ.get("WASM_USER", "Sushant")
LOCATION = os.environ.get("WASM_LOCATION", "Delhi, India")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_EMBED_URL = os.environ.get("OLLAMA_EMBED_URL", "http://localhost:11434/api/embeddings")
MAIN_MODEL = os.environ.get("WASM_MODEL", "qwen3.5:9b")
CHAT_MODEL = os.environ.get("WASM_CHAT_MODEL", MAIN_MODEL)
ACTION_MODEL = os.environ.get("WASM_ACTION_MODEL", MAIN_MODEL)
WRITE_MODEL = os.environ.get("WASM_WRITE_MODEL", MAIN_MODEL)
EMBED_MODEL = os.environ.get("WASM_EMBED_MODEL", "nomic-embed-text")
KEEP_ALIVE = "30m"

WHISPER_MODEL = os.environ.get("WASM_WHISPER_MODEL", "large-v3-turbo")
WHISPER_FALLBACK = "medium.en"
HOTKEYS = ["f8", "ctrl+space"]
AWAKE_SECONDS = 20
SLEEP_WHILE_MEDIA = True

PIPER_MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voices", "en_US-amy-medium.onnx")
EDGE_VOICE = os.environ.get("WASM_TTS_VOICE", "en-US-AvaNeural")
PREFER_ONLINE_TTS = os.environ.get("WASM_ONLINE_TTS", "0") == "1"

VLC_PASSWORD = os.environ.get("WASM_VLC_PASSWORD", "sentinel123")

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS_FOLDER = os.path.join(os.path.expanduser("~"), "Documents", "Vasmi")
MEMORY_DB = os.path.join(HERE, "vasmi_memory.db")
INDEX_FILE = os.path.join(HERE, "file_index.json")
EXTRA_WAKE_FILE = os.path.join(HERE, "wake_words.txt")
LOG_FILE = os.path.join(HERE, "vasmi.log")