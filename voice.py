import ctypes
import difflib
import glob
import os
import queue
import re
import site
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
import config
import system_ops

for _folder in site.getsitepackages():
    for _p in glob.glob(os.path.join(_folder, "nvidia", "*", "bin")):
        os.environ["PATH"] = _p + os.pathsep + os.environ.get("PATH", "")

NAMES = {
    "vasmi", "vasmy", "vasme", "vasmee", "wasmi", "wasmy", "wasme", "wasm", "wasam",
    "vazmi", "vaasmi", "vasmie", "vusmi", "basmi", "bazmi", "wasmie", "vaasmy", "vasmin",
    "jarvis", "friday",
}
GREETINGS = {"hey", "hi", "hello", "okay", "ok", "yo", "hay", "hai", "oi", "so"}
NAME_PAIRS = {("watch", "me"), ("was", "me"), ("was", "my"), ("was", "mi"), ("vas", "me"), ("vas", "mi"), ("wash", "me")}
EXIT_WORDS = {"exit", "quit", "goodbye", "bye", "stop wasm", "close wasm", "stop vasmi", "close vasmi"}
JUNK = {"you", "thank you", "thanks for watching", "thanks for watching!"}

speaking = threading.Event()
ready = threading.Event()
listening = False
starting = False
_awake_until = 0.0
_media_mode = False

if os.path.exists(config.EXTRA_WAKE_FILE):
    with open(config.EXTRA_WAKE_FILE, encoding="utf-8") as _f:
        NAMES.update(l.strip().lower() for l in _f if l.strip())

def wake(seconds=config.AWAKE_SECONDS):
    global _awake_until, _media_mode
    _media_mode = False
    _awake_until = time.time() + seconds

def is_awake(at=None):
    return (at or time.time()) < _awake_until

def sleep():
    # Used while a video plays: only the wake word or F8 brings the mic back.
    global _awake_until, _media_mode
    _awake_until = 0.0
    _media_mode = config.SLEEP_WHILE_MEDIA

def is_exit_command(text):
    return (text or "").strip().lower().strip(" .,!?") in EXIT_WORDS

def is_name(word):
    w = word.lower()
    if w in NAMES:
        return True
    return len(w) >= 4 and difflib.SequenceMatcher(None, w, "vasmi").ratio() >= 0.72

def split_wake(text):
    spans = [(m.group(0).lower(), m.end()) for m in re.finditer(r"[A-Za-z']+", text)]
    for i, (word, end) in enumerate(spans[:4]):
        if is_name(word):
            if all(w in GREETINGS for w, _ in spans[:i]):
                return True, text[end:].strip(" ,.!?-")
            break
        if i and i + 1 < len(spans) and (word, spans[i + 1][0]) in NAME_PAIRS:
            if all(w in GREETINGS or w == "he" for w, _ in spans[:i]):
                return True, text[spans[i + 1][1]:].strip(" ,.!?-")
        if word not in GREETINGS and word != "he":
            break
    return False, text

def normalize_asr(text):
    fixes = [
        (r"\bwords\s+up\b", "whatsapp"),
        (r"\bwhat'?s\s+up\s+app\b", "whatsapp"),
        (r"\bopen\s+words\b", "open word"),
        (r"\byou\s+tube\b", "youtube"),
    ]
    out = text
    for pat, rep in fixes:
        out = re.sub(pat, rep, out, flags=re.I)
    return out.strip()

def clean_for_speech(text):
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"[*_#`~|]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 450:
        parts = re.split(r"(?<=[.!?])\s+", text)
        text = " ".join(parts[:3])
    return text

def _sapi(text):
    ps = (
        "[Console]::InputEncoding=[Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Speech; "
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "try{$s.SelectVoice('Microsoft Zira Desktop')}catch{}; "
        "$s.Rate = 0; "
        "$s.Speak([Console]::In.ReadToEnd())"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                   input=text, text=True, encoding="utf-8", capture_output=True, timeout=120)

def _play_mp3_winmm(path):
    try:
        winmm = ctypes.windll.winmm
        alias = "wasm_tts"
        winmm.mciSendStringW("close " + alias, None, 0, 0)
        if winmm.mciSendStringW('open "' + path + '" type mpegvideo alias ' + alias, None, 0, 0) != 0:
            return False
        winmm.mciSendStringW("play " + alias + " wait", None, 0, 0)
        winmm.mciSendStringW("close " + alias, None, 0, 0)
        return True
    except Exception:
        return False

def _edge_tts(text):
    try:
        import asyncio
        import edge_tts
    except ImportError:
        return False
    tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    out = tmp.name
    tmp.close()
    try:
        async def _run():
            await edge_tts.Communicate(text, config.EDGE_VOICE).save(out)
        asyncio.run(_run())
        if os.path.exists(out) and os.path.getsize(out) > 0:
            return _play_mp3_winmm(out)
        return False
    except Exception:
        return False
    finally:
        try:
            os.remove(out)
        except OSError:
            pass

def _piper(text):
    if not os.path.exists(config.PIPER_MODEL):
        return False
    import winsound
    out = os.path.join(tempfile.gettempdir(), "vasmi_voice.wav")
    r = subprocess.run([sys.executable, "-m", "piper", "-m", config.PIPER_MODEL, "-f", out],
                       input=text, text=True, encoding="utf-8", capture_output=True, timeout=120)
    if r.returncode != 0 or not os.path.exists(out):
        return False
    winsound.PlaySound(out, winsound.SND_FILENAME)
    return True

def speak(text):
    text = clean_for_speech(text or "")
    if not text:
        return
    speaking.set()
    try:
        done = False
        try:
            done = _piper(text)
        except Exception:
            done = False
        if not done and config.PREFER_ONLINE_TTS and system_ops.has_internet():
            try:
                done = _edge_tts(text)
            except Exception:
                done = False
        if not done:
            _sapi(text)
    except Exception:
        pass
    finally:
        time.sleep(0.35)
        speaking.clear()

def _load_whisper():
    from faster_whisper import WhisperModel
    last_error = None
    for model_name in (config.WHISPER_MODEL, config.WHISPER_FALLBACK, "small.en"):
        for device, ctype in (("cuda", "float16"), ("cpu", "int8")):
            try:
                return WhisperModel(model_name, device=device, compute_type=ctype), model_name + " (" + device.upper() + ")"
            except Exception as e:
                last_error = e
    raise RuntimeError("No faster-whisper model could be loaded: " + str(last_error))

def _listen(put, log_fn):
    global listening
    import numpy as np
    import sounddevice as sd
    try:
        model, label = _load_whisper()
    except Exception as e:
        log_fn("[voice] Ears could not start: " + str(e)[:150] + ". Typing still works.")
        ready.set()
        return
    log_fn("[voice] Ears ready using " + label)
    rate, block = 16000, 480
    audio_q = queue.Queue()

    def callback(indata, frames, t, status):
        audio_q.put((indata[:, 0].copy(), speaking.is_set()))

    with sd.InputStream(samplerate=rate, channels=1, dtype="float32", blocksize=block, callback=callback):
        noise = [float(np.sqrt(np.mean(audio_q.get()[0] ** 2))) for _ in range(30)]
        threshold = min(0.05, max(0.012, float(np.mean(noise)) * 3.0))
        listening = True
        ready.set()
        pre = deque(maxlen=10)
        chunks, recording, silent, voiced = [], False, 0, 0
        started = time.time()
        while True:
            data, own = audio_q.get()
            if own or speaking.is_set():
                pre.clear()
                chunks, recording = [], False
                continue
            loud = float(np.sqrt(np.mean(data ** 2))) > threshold
            if not recording:
                pre.append(data)
                if loud:
                    recording, chunks, silent, voiced = True, list(pre), 0, 1
                    started = time.time()
                continue
            chunks.append(data)
            if loud:
                silent, voiced = 0, voiced + 1
            else:
                silent += 1
            if silent >= 24 or len(chunks) > 500:
                clip = np.concatenate(chunks)
                recording, chunks = False, []
                pre.clear()
                if voiced < 7:
                    continue
                try:
                    segs, _ = model.transcribe(
                        clip, language="en", beam_size=1, vad_filter=True,
                        condition_on_previous_text=False,
                        hotwords="Vasmi, WhatsApp, Word, Chrome, Brave, VLC, YouTube, Delhi")
                    raw = " ".join(s.text.strip() for s in segs).strip()
                    text = normalize_asr(raw)
                    if not text or text.lower().strip(" .!") in JUNK:
                        continue
                    woke, rest = split_wake(text)
                    if woke:
                        log_fn("[heard] " + text)
                        wake()
                        if rest:
                            put(rest)
                        else:
                            speak("Yes?")
                            wake()
                    elif is_awake(started):
                        log_fn("[heard] " + text)
                        wake()
                        put(text)
                    elif _media_mode:
                        pass
                    else:
                        log_fn("[ignored] Say 'Hey Vasmi' or press F8 first.")
                except Exception as e:
                    log_fn("[voice error] " + type(e).__name__ + ": " + str(e))

def start(put, log_fn=print):
    global starting
    notes = []
    try:
        import numpy
        import sounddevice
        import faster_whisper
        starting = True
        threading.Thread(target=lambda: _listen(put, log_fn), daemon=True).start()
    except Exception as e:
        notes.append("Voice input is off (" + type(e).__name__ + ": " + str(e)[:80] + "). Typing works.")
        return notes
    try:
        import keyboard
        for combo in config.HOTKEYS:
            keyboard.add_hotkey(combo, lambda: (wake(), __import__("winsound").Beep(900, 100)))
    except Exception:
        notes.append("Wake keys are off. Run: py -m pip install keyboard")
    return notes