"""
Always-on wake word, built to feel like talking to a person.

- Say "wake up Guts, open Chrome" in one breath: the command after the wake
  phrase is picked up straight away. Or say "wake up Guts" (or just "Guts"),
  hear "Hello sir, I'm Guts" the first time and "Yes sir?" after that, then talk.
- While Guts is working on the screen, "stop" stops it.
- After Guts answers it keeps listening, so you just carry on talking
  ("now search python", "change the song") without the wake word. It goes
  back to sleep after a quiet spell, or when you say "that's all" / "bas".

Privacy: while asleep, Vosk listens OFFLINE with a grammar of only the wake
phrases. The bare name is easy to mishear ("cuts", "gets"), so it is checked a
second time, also offline, against the full vocabulary. Audio goes to Google speech-to-text only after the wake phrase.
While Guts is speaking the mic input is ignored, so it never hears itself.
"""
from __future__ import annotations
import json
import re
import threading
from typing import Callable

from config import GUTS_WAKE_PHRASES, GUTS_WAKE_CONF, GUTS_WAKE_NAME, VOSK_MODEL_DIR
from core import operator, voice, turn
from core.speech_turn import quiet_delay
from core.listen import (CHUNK_SEC, Mic, NoiseFloor, RATE, mic_available, record_utterance,
                         rms, transcribe)

try:
    import vosk
    vosk.SetLogLevel(-1)
    _HAS_VOSK = True
except Exception:
    _HAS_VOSK = False

CONVERSATION_SECONDS = 20       # stay awake this long after the last thing said
FIRST_COMMAND_SECONDS = 8
MAX_WAKE_UTTERANCE = 15         # seconds of audio kept while asleep
ON_IT = "On it, sir."
NOT_HEARD = "Sorry sir, I didn't catch that."
GOING_QUIET = "Alright sir, I'm here if you need me."
SLEEP_WORDS = {
    "so jao", "so ja", "sleep", "go to sleep", "bas", "bas karo", "bas kar", "stop listening",
    "thank you", "thanks", "thank you guts", "thanks guts", "shukriya", "dhanyavaad",
    "that's all", "thats all", "that is all", "nothing", "nothing else", "kuch nahi", "no thanks",
    "सो जाओ", "सो जा", "बस", "बस करो", "शुक्रिया", "धन्यवाद", "थैंक यू",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s'ऀ-ॿ]", " ", (text or "").lower())).strip()


def matches_wake(text: str, phrases=GUTS_WAKE_PHRASES) -> bool:
    t = f" {_norm(text)} "
    return any(f" {p} " in t for p in phrases)


def _phrase_span(words: list[str], phrases) -> tuple[int, int] | None:
    for p in phrases:
        n = len(p.split())
        for i in range(len(words) - n + 1):
            if " ".join(words[i:i + n]) == p:
                return i, i + n
    return None


def wake_confidence(result: dict, phrases=GUTS_WAKE_PHRASES) -> float:
    """
    Confidence (0-1) that a final Vosk result contains a wake phrase: the lowest
    word confidence among the phrase's words. 0 if no phrase was heard.
    Partial results are not used: they wake up on "I wake up early" too.
    """
    if not matches_wake(result.get("text", ""), phrases):
        return 0.0
    words = result.get("result") or []
    if not words:
        return 1.0
    span = _phrase_span([w.get("word") for w in words], phrases)
    if not span:
        return 0.0
    return min(w.get("conf", 0.0) for w in words[span[0]:span[1]])


def speech_after_wake(result: dict, phrases=GUTS_WAKE_PHRASES) -> bool:
    """True when the user kept talking after the wake phrase ("wake up guts open chrome")."""
    words = [w.get("word") for w in (result.get("result") or [])]
    span = _phrase_span(words, phrases)
    return bool(span and span[1] < len(words))


_WAKE_STRIP = re.compile(
    r"^.*?\bwake\s*up\b[\s,.!]*(?:guts?|guys|gats|gaats|cuts|gets|gas|goods|god|got)?\b[\s,.!]*",
    re.IGNORECASE)


def strip_wake(text: str) -> str:
    """'Wake up Guts, open Chrome' -> 'open Chrome'."""
    if re.search(r"\bwake\s*up\b", text or "", re.IGNORECASE):
        return _WAKE_STRIP.sub("", text, count=1).strip(" ,.!?")
    return (text or "").strip()


NAME_PHRASES = ["guts", "hey guts", "hello guts"]
STOP_PHRASES = ["stop", "stop guts", "guts stop", "cancel"]
# how the full-vocabulary model writes "Guts"; it has to be the first word, so "I have no guts" is out
_NAME_FIRST = re.compile(r"^(?:(?:hey|hello|hi|ok|okay)\s+)?(?:guts|gutts|guards|gats)\b")
_NAME_STRIP = re.compile(r"^(?:(?:hey|hello|hi|ok|okay)\s+)?(?:guts|guards|gats|gutsy|cuts|gets|gods|goods|kats)\b[\s,.!]*", re.I)


def called_by_name(heard: str) -> bool:
    return bool(_NAME_FIRST.match(_norm(heard)))


def strip_name(text: str) -> str:
    """'Guts, open Chrome' -> 'open Chrome' (after the bare name woke us)."""
    return _NAME_STRIP.sub("", (text or "").strip(), count=1).strip(" ,.!?")


def is_sleep_command(text: str) -> bool:
    t = _norm(text)
    t = re.sub(r"\s+(sir|guts|bhai)$", "", t)
    return t in SLEEP_WORDS


def status() -> str:
    """ready | no_vosk | no_model | no_mic"""
    if not _HAS_VOSK:
        return "no_vosk"
    if not (VOSK_MODEL_DIR / "am").exists() and not (VOSK_MODEL_DIR / "conf").exists():
        return "no_model"
    if not mic_available():
        return "no_mic"
    return "ready"


class WakeListener(threading.Thread):
    """
    on_command(text) -> result dict from the router (it should speak the reply).
    on_state(state) is told: sleeping | listening | thinking | error
    """

    def __init__(self, on_command: Callable[[str], dict],
                 on_state: Callable[[str], None] | None = None, phrases=None):
        super().__init__(daemon=True, name="guts-wake")
        self.on_command = on_command
        self.on_state = on_state or (lambda s: None)
        self.phrases = [p.lower() for p in (phrases or GUTS_WAKE_PHRASES)]
        self.state = "off"
        self._stop_evt = threading.Event()
        self._model = None
        self.continuous = False
        self.capture = None

    def stop(self):
        self._stop_evt.set()

    def _set_state(self, s: str):
        if s != self.state:
            self.state = s
            try:
                self.on_state(s)
            except Exception as e:
                print(f"[wake] state callback error: {e}")

    def run(self):
        if self.continuous:
            self._run_manual()
            return
        from modules.intent_router import ACK, INTRO
        voice.prewarm([INTRO, ACK, ON_IT, NOT_HEARD, GOING_QUIET, "Stopped, sir.",
                       "Walaikum assalam, sir! How can I help?"])
        try:
            self._run()
        except Exception as e:
            print(f"[wake] listener stopped: {e}")
            self._set_state("error")

    def _capture_turn(self, mic, noise, first="", wake=False):
        """The mic queue keeps recording while Google transcribes each fragment."""
        from core import listen
        capture = self.capture
        def interrupted():
            return self._stop_evt.is_set() or voice.is_busy() or turn.busy() or operator.running()
        while not interrupted():
            local = False
            if first:
                fragment, first = first, ""
            elif capture.choice:
                fragment = ""
            else:
                self._set_state("collecting" if capture.text else "listening")
                token = capture.token
                delay = quiet_delay(capture.text) if token and not (capture.local or capture.manual or capture.missed) else None
                quiet = threading.Event()
                pcm = record_utterance(mic, noise, start_timeout=delay or (CONVERSATION_SECONDS if wake else 2),
                                       max_seconds=30, silence_seconds=.95,
                                       on_quiet=quiet.set if delay else None,
                                       cancelled=lambda: interrupted() or bool(capture.choice))
                if interrupted():
                    break
                if not pcm and not capture.choice:
                    if quiet.is_set():
                        event, text = capture.after_quiet(token)
                        if event == "commit":
                            return event, text
                    if wake and not capture.text:
                        return "sleep", ""
                    continue
                fragment = ""
                if pcm and not capture.choice:
                    self._set_state("transcribing")
                    try:
                        fragment = transcribe(pcm, strict=True)
                    except (listen.sr.RequestError, OSError):
                        if interrupted():
                            break
                        if not _HAS_VOSK or not (VOSK_MODEL_DIR / "am").is_dir():
                            raise
                        if self._model is None:
                            self._model = vosk.Model(str(VOSK_MODEL_DIR))
                        fragment = self._hear_offline(pcm)
                        local = True
                    if interrupted():
                        break
                    if not capture.text:
                        fragment = strip_wake(fragment)
                    if not fragment and not capture.choice:
                        capture.unrecognized()
                        self._set_state("unheard")
                        continue
            event, text = capture.accept(fragment, local=local)
            if event != "collect":
                return event, text
        capture.reset()
        return "interrupted", ""

    def _guided_manual(self, noise):
        while not self._stop_evt.is_set():
            if voice.is_busy() or operator.running() or turn.busy():
                self._set_state("waiting")
                self._stop_evt.wait(.1)
                continue
            with Mic() as mic:
                event, text = self._capture_turn(mic, noise)
            if self._stop_evt.is_set() or event == "stop":
                return
            if event == "commit" and not (turn.busy() or voice.is_busy() or operator.running()):
                self._set_state("thinking")
                result = self.on_command(text) or {}
                self.capture.review = bool(result.get("confirm"))
                if result.get("action") == "exit":
                    return

    def _run_manual(self):
        """Explicit mic session. Silence never ends it. No wake model required."""
        from core import listen
        try:
            if not listen._HAS_SR:
                raise RuntimeError("SpeechRecognition unavailable")
            noise = NoiseFloor()
            if self.capture:
                self._guided_manual(noise)
                self._set_state("off")
                return
            while not self._stop_evt.is_set():
                while voice.is_busy() or operator.running() or turn.busy():
                    self._set_state("waiting")
                    if self._stop_evt.wait(0.1):
                        return
                # Release the device during transcription, tool work and playback.
                with Mic() as mic:
                    self._set_state("listening")
                    pcm = b""
                    while not (pcm or self._stop_evt.is_set() or voice.is_busy() or operator.running() or turn.busy()):
                        pcm = record_utterance(mic, noise, start_timeout=2,
                                               max_seconds=35, silence_seconds=1.15,
                                               cancelled=lambda: self._stop_evt.is_set() or voice.is_busy()
                                               or operator.running() or turn.busy())
                if self._stop_evt.is_set():
                    break
                if not pcm or voice.is_busy() or operator.running() or turn.busy():
                    continue
                self._set_state("transcribing")
                text = strip_wake(transcribe(pcm, strict=True))
                if self._stop_evt.is_set():
                    break
                if turn.busy() or voice.is_busy():
                    continue
                if not text:
                    self._set_state("unheard")
                    self._stop_evt.wait(0.6)
                    continue
                if _norm(text) in {"stop", "stop listening", "end conversation", "stop conversation",
                                   "stop guts", "go to sleep", "that's all", "thats all", "bas karo"}:
                    break
                self._set_state("thinking")
                result = self.on_command(text) or {}
                if result.get("action") == "exit":
                    break
        except Exception as exc:
            if not self._stop_evt.is_set():
                print(f"[voice] session ended: {type(exc).__name__}")
                self._set_state("error")
                return
        self._set_state("off")

    def _run(self):
        self._model = model = vosk.Model(str(VOSK_MODEL_DIR))
        names = NAME_PHRASES if GUTS_WAKE_NAME else []
        rec = vosk.KaldiRecognizer(model, RATE, json.dumps(self.phrases + names + ["[unk]"]))
        rec.SetWords(True)
        noise = NoiseFloor()
        utterance: list[bytes] = []                  # audio since Vosk's last end-of-speech
        max_chunks = int(MAX_WAKE_UTTERANCE / CHUNK_SEC)
        print(f"[wake] Listening for: {', '.join(self.phrases)}")
        if self._stop_evt.is_set():
            return
        with Mic() as mic:
            self._set_state("sleeping")
            while not self._stop_evt.is_set():
                chunk = mic.read(1.0)
                if chunk is None:
                    continue
                if voice.is_busy():                  # never wake on our own voice
                    rec.Reset()
                    utterance.clear()
                    continue
                noise.update(rms(chunk))
                utterance = (utterance + [chunk])[-max_chunks:]
                if not rec.AcceptWaveform(chunk):
                    continue                          # wait for the end of the phrase
                result = json.loads(rec.Result())
                audio = b"".join(utterance)
                utterance.clear()
                conf = wake_confidence(result, self.phrases)
                by_name = False
                if conf < GUTS_WAKE_CONF:
                    by_name = bool(names) and wake_confidence(result, names) >= 0.9 \
                        and called_by_name(self._hear_offline(audio))
                    if not by_name:
                        continue
                print(f"[wake] Woke up ({result.get('text')!r}, conf {conf:.2f})")
                first = ""
                if speech_after_wake(result, names if by_name else self.phrases):
                    self._set_state("thinking")
                    first = (strip_name if by_name else strip_wake)(transcribe(audio))
                self._conversation(mic, noise, first)
                mic.flush()
                rec.Reset()
                self._set_state("sleeping")

    def _hear_offline(self, audio: bytes) -> str:
        """Second opinion from the full vocabulary, still on this PC."""
        full = vosk.KaldiRecognizer(self._model, RATE)
        full.AcceptWaveform(audio)
        return json.loads(full.FinalResult()).get("text", "")

    # ---------------- awake: talk like a person ----------------
    def _do(self, text: str, mic: Mic) -> dict:
        """Run a command, and keep an ear open for "stop" while Guts operates the screen."""
        box: dict = {}
        finished = threading.Event()

        def work():
            try:
                box["result"] = self.on_command(text) or {}
            except Exception as e:
                print(f"[wake] command failed: {e}")
            finally:
                finished.set()
        threading.Thread(target=work, daemon=True, name="guts-command").start()
        rec = None
        while not finished.wait(0.02):
            if not (self._model and operator.running()):
                finished.wait(0.1)
                continue
            if rec is None:
                rec = vosk.KaldiRecognizer(self._model, RATE, json.dumps(STOP_PHRASES + ["[unk]"]))
                rec.SetWords(True)
                mic.flush()
            chunk = mic.read(0.2)
            if chunk is None or voice.is_busy():
                continue
            if rec.AcceptWaveform(chunk) and wake_confidence(json.loads(rec.Result()), STOP_PHRASES) >= 0.8:
                operator.cancel()
        return box.get("result", {})

    def _say(self, text: str, mic: Mic):
        voice.speak(text, force=True)
        voice.wait_idle()
        mic.flush()

    def _conversation(self, mic: Mic, noise: NoiseFloor, first: str = ""):
        from modules.intent_router import call_reply
        if self._stop_evt.is_set():
            return
        if not first:
            self._say(call_reply(), mic)
        if self.capture:
            while not self._stop_evt.is_set():
                event, text = self._capture_turn(mic, noise, first, wake=True)
                first = ""
                if event == "discard":
                    continue
                if self._stop_evt.is_set() or event != "commit":
                    self.capture.reset()
                    return
                self._set_state("thinking")
                result = self._do(text, mic)
                self.capture.review = bool(result.get("confirm"))
                voice.wait_idle()
                mic.flush()
                if result.get("action") == "exit":
                    return
            return
        wait = FIRST_COMMAND_SECONDS
        asked_again = False
        while not self._stop_evt.is_set():
            if first:
                text, first = first, ""
            else:
                self._set_state("listening")
                pcm = record_utterance(mic, noise, start_timeout=wait, cancelled=self._stop_evt.is_set)
                if self._stop_evt.is_set() or not pcm:
                    return                            # quiet for a while: back to sleep
                self._set_state("thinking")
                text = transcribe(pcm)
                if not text:
                    # a cough or a door: only ask again if we were clearly expecting a command
                    if not asked_again and wait == FIRST_COMMAND_SECONDS:
                        self._say(NOT_HEARD, mic)
                        asked_again = True
                    continue
                text = strip_wake(text)               # "wake up guts" said again mid-chat
                if not text:
                    self._say(call_reply(), mic)
                    continue
            if self._stop_evt.is_set():
                return
            print(f"[wake] You: {text}")
            if is_sleep_command(text):
                self._say(GOING_QUIET, mic)
                return
            result = self._do(text, mic)
            voice.wait_idle()
            mic.flush()                               # anything heard while we talked
            if result.get("action") == "exit":
                return
            wait = CONVERSATION_SECONDS
