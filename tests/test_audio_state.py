"""Verify actual worker events without opening audio devices or using a provider."""
import queue
import threading

from core import voice


def test_worker_reports_audio_until_last_sentence_even_on_failure(monkeypatch):
    pending = queue.Queue()
    for item in [("first", None), ("last", None), None]:
        pending.put(item)
    updates = []
    monkeypatch.setattr(voice, "_queue", pending)
    monkeypatch.setattr(voice, "_busy_count", 2)
    monkeypatch.setattr(voice, "_last_done", 0)
    monkeypatch.setattr(voice, "_interrupt", threading.Event())
    monkeypatch.setattr(voice, "GUTS_TTS", "offline")

    def play(text):
        assert updates[-1] is True
        if text == "last":
            raise RuntimeError("simulated playback failure")

    monkeypatch.setattr(voice, "_say_sapi", play)
    monkeypatch.setattr(voice.events, "publish", lambda kind, active: updates.append(active))
    voice._worker()
    assert updates[0] and all(updates[:-1])
    assert updates[-1] is False
    assert not voice.is_busy(tail=0)
