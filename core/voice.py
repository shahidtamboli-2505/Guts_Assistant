"""
Text-to-speech.

- Natural neural voices through edge-tts: a Hindi voice for Devanagari text,
  an Indian English voice for English and Roman Hinglish. Needs internet.
- Falls back to the offline Windows voice (pyttsx3) if edge-tts fails.
- Replies are spoken sentence by sentence: the next sentence is fetched while the current one
  plays, and SpeechStream starts talking while the LLM is still writing.
- One background worker plays everything in order, so overlapping speak()
  calls never crash, and the wake-word listener can ask is_busy() to avoid
  hearing Guts's own voice.
"""
from __future__ import annotations
import asyncio
import atexit
import ctypes
import hashlib
import os
import queue
import re
import tempfile
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from core import events
from config import (DATA_DIR, GUTS_VOICE_RATE, GUTS_TTS, GUTS_VOICE_HI, GUTS_VOICE_EN, GUTS_EDGE_RATE)

try:
    import pyttsx3
    _HAS_SAPI = True
except Exception:
    _HAS_SAPI = False

try:
    import edge_tts
    _HAS_EDGE = True
except Exception:
    _HAS_EDGE = False

_queue: queue.Queue = queue.Queue()          # (sentence, Future of its audio | None)
_fetchers = ThreadPoolExecutor(3, thread_name_prefix="guts-tts")
_thread = None
_stop = threading.Event()
_interrupt = threading.Event()
_busy_lock = threading.Lock()
_busy_count = 0
_last_done = 0.0
_sapi = None
enabled = True            # toggled from the UI (spoken replies on/off)

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def _clean(text: str, max_chars: int = 400) -> str:
    """Drop markdown, links and emoji so TTS reads naturally; keep it short."""
    text = re.sub(r"```.*?```", " code block. ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_`#>|]", "", text)
    # keep letters, digits, Devanagari (including vowel signs) and basic punctuation
    text = re.sub(r"[^\w\sऀ-ॿ.,!?'\-:%°₹]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_chars:
        cut = text[:max_chars]
        end = max(cut.rfind("."), cut.rfind("।"), cut.rfind("?"), cut.rfind("!"))
        text = cut[: end + 1] if end > 0 else cut
    return text


PRESETS = {
    "configured": (GUTS_VOICE_EN, GUTS_VOICE_HI, GUTS_EDGE_RATE),
    "warm": ("en-US-JennyNeural", "hi-IN-SwaraNeural", "-4%"),
    "india": ("en-IN-NeerjaNeural", "hi-IN-SwaraNeural", "-3%"),
    "deep": ("en-US-GuyNeural", "hi-IN-MadhurNeural", "-5%"),
    "classic": ("en-IN-PrabhatNeural", "hi-IN-MadhurNeural", "+5%"),
}
preset = "configured"


def pick_voice(text: str) -> str:
    en, hi, _ = PRESETS[preset]
    return hi if _DEVANAGARI.search(text) else en


def pause_after(text):
    if text.endswith(("?", "!")):
        return .21
    return .14 if len(text) > 48 else .09


def conversational(text):
    """Soften stock acknowledgements without changing quoted drafts or streamed text."""
    if '"' in text or "\n" in text or "?" in text:
        return text
    return re.sub(r", sir([.!])$", r"\1", text, flags=re.I)


# ---------------- playback ----------------
def _mci(cmd: str) -> str:
    buf = ctypes.create_unicode_buffer(128)
    ctypes.windll.winmm.mciSendStringW(cmd, buf, 127, 0)
    return buf.value


def _play_mp3(path: str) -> None:
    """Play an mp3 with the Windows MCI player; stops early on interrupt()."""
    alias = "guts_tts"
    _mci(f"close {alias}")
    _mci(f'open "{path}" type mpegvideo alias {alias}')
    _mci(f"play {alias}")
    time.sleep(0.1)
    deadline = time.time() + 120
    while time.time() < deadline and not _interrupt.is_set():
        if _mci(f"status {alias} mode") != "playing":
            break
        time.sleep(0.05)
    _mci(f"stop {alias}")
    _mci(f"close {alias}")


_CACHE_DIR = DATA_DIR / "tts_cache"
_CACHE_MAX_CHARS = 120


def _cache_path(text: str) -> Path | None:
    """Short phrases ("Yes sir?", "Opening Chrome, sir.") are kept as mp3 so they play instantly."""
    if len(text) > _CACHE_MAX_CHARS:
        return None
    key = hashlib.sha1(f"{pick_voice(text)}|{PRESETS[preset][2]}|{text}".encode("utf-8")).hexdigest()[:20]
    return _CACHE_DIR / f"{key}.mp3"


def _synthesize(text: str, path: str) -> bool:
    comm = edge_tts.Communicate(text, pick_voice(text), rate=PRESETS[preset][2])
    asyncio.run(asyncio.wait_for(comm.save(path), timeout=15))
    return os.path.getsize(path) > 0


def _fetch(text: str) -> tuple[str, bool] | None:
    """Get the audio for a sentence: (mp3 path, delete it after playing), or None if that failed."""
    if not _HAS_EDGE:
        return None
    cached = _cache_path(text)
    if cached and cached.exists():
        return str(cached), False
    # write next to the cache file: os.replace cannot move a file between drives (C: temp -> D:)
    folder = cached.parent if cached else Path(tempfile.gettempdir())
    folder.mkdir(parents=True, exist_ok=True)
    fd, path = tempfile.mkstemp(prefix="guts_tts_", suffix=".mp3", dir=folder)
    os.close(fd)
    try:
        ok = _synthesize(text, path)
    except Exception as e:
        print(f"[voice] edge-tts failed, using offline voice: {str(e)[:120]}")
        ok = False
    if not ok:
        _remove(path)
        return None
    if cached:
        try:
            os.replace(path, cached)
            return str(cached), False
        except OSError:
            pass
    return path, True


def _say_edge(text: str, audio: Future | None = None) -> bool:
    """Speak with the neural voice. `audio` is a _fetch() that is already on its way."""
    got = audio.result() if audio else _fetch(text)
    if not got:
        return False
    path, temporary = got
    # from here on the sentence has been spoken: never fall back and say it twice
    try:
        if not _interrupt.is_set():
            _play_mp3(path)
    except Exception as e:
        print(f"[voice] playback error: {str(e)[:120]}")
    if temporary:
        _remove(path)
    return True


def _remove(path) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def prewarm(phrases) -> None:
    """Synthesize common short replies in the background so they play with no delay."""
    if not _HAS_EDGE or GUTS_TTS == "offline":
        return

    def work():
        for text in phrases:
            spoken = _clean(text)
            cached = _cache_path(spoken)
            if not cached or cached.exists():
                continue
            try:
                cached.parent.mkdir(exist_ok=True)
                tmp = f"{cached}.part"
                if _synthesize(spoken, tmp):
                    os.replace(tmp, cached)
            except Exception as e:
                print(f"[voice] prewarm skipped: {str(e)[:80]}")
                return
    threading.Thread(target=work, daemon=True, name="guts-tts-prewarm").start()


def _say_sapi(text: str) -> None:
    global _sapi
    if not _HAS_SAPI:
        return
    if _sapi is None:
        _sapi = pyttsx3.init()
        _sapi.setProperty("rate", GUTS_VOICE_RATE)
        try:
            for v in _sapi.getProperty("voices"):
                name = (v.name or "").lower()
                if "david" in name or "mark" in name or "male" in name:
                    _sapi.setProperty("voice", v.id)
                    break
        except Exception:
            pass
    _sapi.say(text)
    _sapi.startLoop(False)
    try:
        _sapi.iterate()
        while _sapi.isBusy():
            if _interrupt.wait(0.02):
                _sapi.stop()
                break
            _sapi.iterate()
    finally:
        _sapi.endLoop()


def _worker():
    global _busy_count, _last_done
    while not _stop.is_set():
        try:
            item = _queue.get(timeout=0.5)
        except queue.Empty:
            continue
        if item is None:
            break
        text, audio = item
        events.publish("audio_state", active=True)
        try:
            if not _interrupt.is_set():
                if GUTS_TTS == "offline" or not _say_edge(text, audio):
                    if not _interrupt.is_set():
                        _say_sapi(text)
            else:
                _drop(audio)
            if not _queue.empty():
                _interrupt.wait(pause_after(text))
        except Exception as e:
            print(f"[voice] TTS error: {e}")
        finally:
            with _busy_lock:
                _busy_count -= 1
                _last_done = time.time()
                if _busy_count <= 0:
                    _busy_count = 0
                    _interrupt.clear()
            events.publish("audio_state", active=is_busy(tail=0))


def _ensure_thread():
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_worker, daemon=True, name="guts-voice")
        _thread.start()


# ---------------- public API ----------------
def available() -> bool:
    return _HAS_EDGE or _HAS_SAPI


def _drop(audio: Future | None) -> None:
    """Throw away audio nobody will hear, including one that is still being fetched."""
    def clean(f: Future):
        got = None if f.cancelled() or f.exception() else f.result()
        if got and got[1]:
            _remove(got[0])
    if audio and not audio.cancel():
        audio.add_done_callback(clean)


_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")


def sentences(text: str) -> list[str]:
    """Split into sentences; very short ones join the next, so speech doesn't stutter."""
    out: list[str] = []
    for part in _SENTENCE_END.split(text.strip()):
        if out and len(out[-1]) < 14:
            out[-1] += " " + part
        elif part:
            out.append(part)
    return out


def _enqueue(cleaned: str) -> None:
    global _busy_count
    _ensure_thread()
    for part in sentences(conversational(cleaned)):
        audio = None if GUTS_TTS == "offline" else _fetchers.submit(_fetch, part)
        with _busy_lock:
            _busy_count += 1
        _queue.put((part, audio))


def speak(text: str, force: bool = False) -> None:
    """Queue text to be spoken. `force` speaks even when replies are muted in the UI."""
    if not text:
        return
    print(f"Guts: {text}")
    if not available() or not (enabled or force):
        return
    spoken = _clean(text)
    if spoken:
        _enqueue(spoken)


class SpeechStream:
    """
    Speaks a reply while the LLM is still writing it. feed() takes the pieces, finish() takes
    the final reply and says only what has not been said yet.
    """
    LIMIT = 400                                  # same length cap as _clean()

    def __init__(self, force: bool = False):
        self.on = available() and (enabled or force)
        self.raw = ""                            # everything received
        self.done = 0                            # how much of it is already on its way to the speaker
        self.said = 0
        self.closed = False

    def feed(self, piece: str | None) -> None:
        if piece is None:                        # a model died halfway: the reply starts over
            if self.done:
                interrupt()
            self.raw, self.done, self.said, self.closed = "", 0, 0, False
            return
        self.raw += piece
        if not self.on or self.closed:
            return
        rest = self.raw[self.done:]
        if "```" in rest or re.search(r"(^|\n)\s*([-*#|]|\d+[.)])\s", rest):
            self.closed = True                   # code and lists are for the eyes
            return
        cut = max((m.end() for m in _SENTENCE_END.finditer(rest)), default=0)
        if cut >= 14:
            self._say(rest[:cut])

    def _say(self, part: str) -> None:
        self.done += len(part)
        spoken = _clean(part, max(40, self.LIMIT - self.said))
        if spoken and self.said < self.LIMIT:
            self.said += len(spoken)
            _enqueue(spoken)

    def finish(self, reply: str) -> None:
        if not reply:
            return
        if not self.on:
            print(f"Guts: {reply}")
            return
        already = self.raw[:self.done].strip()
        if not already:
            speak(reply, force=True)
        elif reply.startswith(already):
            print(f"Guts: {reply}")
            rest = reply[len(already):]
            if rest.strip() and not self.closed:
                self._say(rest)
        else:                                    # "Sure, sir." and then a tool's own result
            speak(reply, force=True)


def is_busy(tail: float = 0.4) -> bool:
    """True while Guts is speaking, or has just finished (echo can linger)."""
    with _busy_lock:
        return _busy_count > 0 or time.time() - _last_done < tail


def wait_idle(timeout: float = 60) -> None:
    end = time.time() + timeout
    while is_busy(tail=0) and time.time() < end:
        time.sleep(0.05)


def interrupt() -> None:
    """Stop the current sentence and drop anything still queued."""
    global _busy_count
    _interrupt.set()
    while True:
        try:
            item = _queue.get_nowait()
        except queue.Empty:
            break
        if item is None:                 # keep a pending shutdown signal
            _queue.put(None)
            break
        _drop(item[1])
        with _busy_lock:
            _busy_count -= 1
    with _busy_lock:
        if _busy_count <= 0:
            _busy_count = 0
            _interrupt.clear()


def shutdown():
    _stop.set()
    _queue.put(None)


atexit.register(shutdown)
