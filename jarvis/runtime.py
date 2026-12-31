"""Desktop voice sessions. No input device, model or network access on import."""
from collections import deque
import json
import logging
from pathlib import Path
import re
import threading

from config import BASE_DIR, VOICE_SETTINGS, VOSK_MODEL_DIR
from core import listen, operator, turn, voice
from modules import intent_router

LOG = logging.getLogger("guts")
SESSION = "native-flight"
STOP = {"stop", "quiet", "cancel", "jarvis stop", "stop talking"}


def normalise(text):
    """Remove the wake prefix without changing the case of dictated text."""
    text = text.strip()
    return re.sub(r"^(?:jarvis|hey jarvis)[, ]+", "", text, flags=re.I)


class Recognizer:
    def __init__(self):
        self.model = self.whisper = None
        self.checked = False
        self.word = str(VOICE_SETTINGS.get("wake_word") or "jarvis").strip().lower()

    def load(self):
        if self.model is None:
            from vosk import Model
            self.model = Model(str(VOSK_MODEL_DIR))

    def grammar(self):
        from vosk import KaldiRecognizer
        self.load()
        rec = KaldiRecognizer(self.model, listen.RATE,
                              json.dumps([self.word, "stop", "quiet", "cancel", "[unk]"]))
        rec.SetWords(True)
        return rec

    def decode(self, pcm):
        if len(pcm) < 6400:
            return ""
        path = BASE_DIR / str(VOICE_SETTINGS.get("whisper_path") or "models/faster-whisper-small")
        if not self.checked:
            self.checked = True
            if (path / "model.bin").is_file():
                try:
                    from faster_whisper import WhisperModel
                    self.whisper = WhisperModel(str(path), device="cpu", compute_type="int8", local_files_only=True)
                except Exception:
                    LOG.warning("Whisper unavailable, using Vosk")
        if self.whisper is not None:
            try:
                import numpy as np
                samples = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768
                segments, _ = self.whisper.transcribe(samples, beam_size=3, condition_on_previous_text=False)
                return " ".join(s.text.strip() for s in segments).strip()
            except Exception:
                LOG.warning("Local decoding failed, falling back to Vosk")
                self.whisper = None
        from vosk import KaldiRecognizer
        self.load()
        rec = KaldiRecognizer(self.model, listen.RATE)
        words = []
        for i in range(0, len(pcm), 8000):
            if rec.AcceptWaveform(pcm[i:i+8000]):
                words.append(json.loads(rec.Result()).get("text", ""))
        words.append(json.loads(rec.FinalResult()).get("text", ""))
        return " ".join(words).strip()


class Assistant:
    def __init__(self, post):
        self.post = post  # thread-safe queue callback. Never call Tk from this file.
        self.rec = Recognizer()
        self.shutdown = threading.Event()
        self.armed = threading.Event()
        self.held = threading.Event()
        self.busy = threading.Lock()
        self.generation = 0
        self.pending = False
        self.worker = None

    def _spawn(self):
        if not self.worker or not self.worker.is_alive():
            self.worker = threading.Thread(target=self._microphone, daemon=True, name="local-listener")
            self.worker.start()

    def toggle(self):
        if self.armed.is_set():
            self.stop()
        else:
            self.armed.set()
            self.post("state", "starting")
            self._spawn()

    def hold(self, down):
        if down:
            voice.interrupt()
            self.held.set()
            self.post("state", "listening")
            self._spawn()
        else:
            self.held.clear()

    def stop(self):
        self.generation += 1
        self.armed.clear()
        self.held.clear()
        self.pending = False
        turn.stop(SESSION)
        if self.busy.locked():
            operator.cancel()
        intent_router.discard_pending(SESSION)
        voice.interrupt()
        self.post("state", "idle")
        self.post("reply", "Stopped.")

    def close(self):
        self.shutdown.set()
        self.stop()

    def submit(self, text):
        cmd = normalise(text)
        if cmd.lower().strip(" .!?") in STOP:
            self.stop()
            return
        if not cmd or self.shutdown.is_set():
            return
        if not self.busy.acquire(False):
            self.post("reply", "Still working. Press Stop to cancel.")
            return
        self.post("heard", cmd)
        self.post("state", "thinking")
        threading.Thread(target=self._answer, args=(cmd, self.generation),
                         daemon=True, name="jarvis-brain").start()

    def _answer(self, cmd, epoch):
        try:
            with turn.running(SESSION) as flag:
                if epoch != self.generation:
                    return
                result = intent_router.route(cmd, session=SESSION, spoken=True)
                if flag.is_set() or epoch != self.generation:
                    intent_router.discard_pending(SESSION)
                    return
                self.pending = bool(result.get("confirm"))
                reply = result.get("reply", "") or "Ready."
                if self.pending:
                    reply += " Say yes or no."
                self.post("reply", reply)
                voice.speak(reply, force=True)
        except Exception as exc:
            LOG.error("Voice command failed: %s", type(exc).__name__)
            self.post("reply", "I couldn't finish that. Local flight controls are still available.")
        finally:
            self.busy.release()
            self.post("state", "armed" if self.armed.is_set() else "idle")

    def _microphone(self):
        noise = listen.NoiseFloor()
        while not self.shutdown.wait(.04):
            if not (self.armed.is_set() or self.held.is_set()):
                self.shutdown.wait(.12)
                continue
            try:
                with listen.Mic() as mic:
                    self._listen(mic, noise, self.generation)
            except Exception as exc:
                LOG.error("Microphone or local model unavailable: %s", type(exc).__name__)
                self.armed.clear()
                self.held.clear()
                self.post("reply", "Check the microphone and local voice model. You can still type.")
                self.post("state", "idle")

    def _listen(self, mic, noise, epoch):
        rec = None
        recent = deque(maxlen=100)
        def cancelled():
            return self.shutdown.is_set() or self.generation != epoch
        while not cancelled() and (self.armed.is_set() or self.held.is_set()):
            if self.held.is_set():
                data = []
                while self.held.is_set() and not cancelled() and len(data) < 300:
                    chunk = mic.read(.15)
                    if chunk:
                        data.append(chunk)
                if cancelled():
                    return
                self.held.clear()
                self._decode(b"".join(data), epoch)
                recent.clear()
                rec = None
                continue
            if rec is None:
                rec = self.rec.grammar()
                self.post("state", "armed")
            chunk = mic.read(.3)
            if not chunk:
                continue
            recent.append(chunk)
            if not rec.AcceptWaveform(chunk):
                continue
            info = json.loads(rec.Result())
            tokens = [w["word"] for w in info.get("result", []) if w.get("conf", 0) >= .78]
            clip = b"".join(recent)
            recent.clear()
            if cancelled() or self.held.is_set():
                continue
            if any(t in tokens for t in ("stop", "quiet", "cancel")) and (voice.is_busy() or self.busy.locked()):
                voice.interrupt()
                turn.stop(SESSION)
                if self.busy.locked():
                    operator.cancel()
                self.post("reply", "Interrupted.")
                mic.flush()
                continue
            if self.pending and not voice.is_busy() and not self.busy.locked() and not cancelled():
                answer = self.rec.decode(clip).strip().lower().strip(".,!?")
                if answer in {"yes", "no", "cancel"} and not cancelled():
                    self.submit(answer)
                    continue
            if self.rec.word not in tokens or self.busy.locked():
                continue
            was_speaking = voice.is_busy()
            voice.interrupt()
            self.post("state", "listening")
            if not was_speaking:
                line = self.rec.decode(clip)
                after = re.split(r"\b" + re.escape(self.rec.word) + r"\b", line, maxsplit=1, flags=re.I)
                if len(after) == 2 and after[1].strip(" ,.!?"):
                    if not cancelled():
                        self.submit(after[1].strip(" ,"))
                    continue
            mic.flush()
            pcm = listen.record_utterance(mic, noise, start_timeout=6, silence_seconds=1.5,
                                          max_seconds=30, cancelled=lambda: cancelled() or self.held.is_set())
            if not cancelled() and not self.held.is_set():
                self._decode(pcm, epoch)

    def _decode(self, pcm, epoch):
        self.post("state", "thinking")
        line = self.rec.decode(pcm)
        if epoch != self.generation:
            return
        if line:
            self.submit(line)
        else:
            self.post("reply", "I missed that. Try holding Talk while speaking.")
            self.post("state", "armed" if self.armed.is_set() else "idle")
