"""
Microphone input and speech-to-text.

Mic       : 16 kHz mono 16-bit stream from sounddevice (no PyAudio needed).
record_utterance(): waits for speech, stops after a short silence.
transcribe(): Google speech recognition, Hindi + Hinglish by default (hi-IN).
"""
from __future__ import annotations
import array
import math
import queue
import time

from config import GUTS_STT_LANG, MIC_DEVICE

RATE = 16000
CHUNK = 1600                      # 100 ms of audio per block
CHUNK_SEC = CHUNK / RATE

try:
    import sounddevice as sd
    _HAS_SD = True
except Exception:
    _HAS_SD = False

try:
    import speech_recognition as sr
    _HAS_SR = True
except Exception:
    _HAS_SR = False


def mic_available() -> bool:
    if not _HAS_SD:
        return False
    try:
        sd.query_devices(MIC_DEVICE if MIC_DEVICE is not None else sd.default.device[0], "input")
        return True
    except Exception:
        return False


def rms(chunk: bytes) -> float:
    """Loudness of a block of 16-bit samples."""
    samples = array.array("h", chunk)
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


class Mic:
    """Context manager that streams 100 ms blocks of raw PCM into a queue."""

    def __init__(self, device=MIC_DEVICE):
        self.device = device
        self.q: queue.Queue = queue.Queue(maxsize=600)     # ~60 s buffer
        self.stream = None

    def _callback(self, indata, frames, time_info, status):
        try:
            self.q.put_nowait(bytes(indata))
        except queue.Full:
            pass

    def __enter__(self):
        self.stream = sd.RawInputStream(samplerate=RATE, blocksize=CHUNK, dtype="int16",
                                        channels=1, device=self.device, callback=self._callback)
        self.stream.start()
        return self

    def __exit__(self, *exc):
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None

    def read(self, timeout: float = 1.0) -> bytes | None:
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None

    def flush(self) -> None:
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                return


class NoiseFloor:
    """Running estimate of background noise, so speech detection adapts to the room."""

    def __init__(self, level: float = 300.0):
        self.level = level

    def update(self, value: float) -> None:
        # follow quiet levels quickly, loud ones slowly (speech should not raise the floor much)
        k = 0.05 if value < self.level else 0.005
        self.level = max(80.0, (1 - k) * self.level + k * value)

    @property
    def speech(self) -> float:
        return max(self.level * 2.5, 350.0)


def record_utterance(mic: Mic, noise: NoiseFloor, start_timeout: float = 6.0,
                     max_seconds: float = 15.0, silence_seconds: float = 0.75, cancelled=None,
                     on_quiet=None) -> bytes:
    """
    Wait up to `start_timeout` for speech, then record until `silence_seconds`
    of quiet. Returns raw PCM (empty if nobody spoke).
    """
    pre: list[bytes] = []               # keep 300 ms before speech so the first word is not cut
    frames: list[bytes] = []
    started = False
    silent = 0.0
    waited = 0.0
    while True:
        if cancelled and cancelled():
            return b""
        chunk = mic.read(timeout=1.0)
        if chunk is None:
            return b""
        level = rms(chunk)
        if not started:
            waited += CHUNK_SEC
            pre = (pre + [chunk])[-3:]
            if level >= noise.speech:
                started = True
                frames = pre[:]
            else:
                noise.update(level)
                if waited >= start_timeout:
                    if on_quiet:
                        # Audio may have queued while the previous chunk was transcribed.
                        # Read through any backlog before declaring the turn complete.
                        if getattr(mic, "q", None) is not None and not mic.q.empty():
                            continue
                        on_quiet()
                    return b""
            continue
        frames.append(chunk)
        silent = silent + CHUNK_SEC if level < noise.speech * 0.7 else 0.0
        if silent >= silence_seconds or len(frames) * CHUNK_SEC >= max_seconds:
            return b"".join(frames)


def transcribe(pcm: bytes, language: str = GUTS_STT_LANG, *, strict=False) -> str:
    """Speech to text with Google's free recognizer. Returns '' if nothing was understood."""
    if not pcm or not _HAS_SR:
        return ""
    if len(pcm) < RATE * 2 * 0.3:           # under 0.3 s: a click, not a command
        return ""
    audio = sr.AudioData(pcm, RATE, 2)
    try:
        recognizer = sr.Recognizer()
        recognizer.operation_timeout = 10
        return (recognizer.recognize_google(audio, language=language) or "").strip()
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        if strict:
            raise
        print(f"[listen] speech service error: {e}")
        return ""


def listen_once(language: str = GUTS_STT_LANG) -> str:
    """One command from the mic (used by text/voice console mode without wake word)."""
    if not _HAS_SD:
        print("[listen] sounddevice is not installed: pip install sounddevice")
        return ""
    try:
        with Mic() as mic:
            noise = NoiseFloor()
            t_end = time.time() + 0.5                  # half a second to learn the room noise
            while time.time() < t_end:
                c = mic.read(0.5)
                if c:
                    noise.update(rms(c))
            print("[listen] Listening...")
            text = transcribe(record_utterance(mic, noise), language)
    except Exception as e:
        print(f"[listen] Mic error: {e}")
        return ""
    if text:
        print(f"[listen] You: {text}")
    return text


def get_input(mode: str = "voice") -> str:
    if mode == "voice":
        return listen_once()
    return input("Enter your command: ").strip()
