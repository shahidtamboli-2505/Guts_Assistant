"""Model racing, streamed messages, live speech and the wake/greeting rules."""
import threading
import time
from types import SimpleNamespace as N

import pytest

from core import llm, voice, wake
from core.racing import Lost, ModelPool
from modules import app_manager, installed_apps, intent_router as R


# ---------------- racing ----------------
def test_slow_model_is_overtaken():
    gate = threading.Event()

    def attempt(model, claim):
        if model == "slow":
            gate.wait(5)
        if not claim():
            raise Lost()
        return model
    pool = ModelPool()
    assert pool.race(["slow", "fast"], attempt, hedge_after=0.02) == "fast"
    gate.set()


def test_failed_model_rests_and_the_next_one_answers():
    tried = []

    def attempt(model, claim):
        tried.append(model)
        if model == "a":
            raise RuntimeError("503")
        claim()
        return model
    pool = ModelPool()
    assert pool.race(["a", "b"], attempt, 5) == "b"
    assert pool.race(["a", "b"], attempt, 5) == "b" and tried == ["a", "b", "b"]


def test_quicker_model_goes_first_next_time():
    pool = ModelPool()
    pool.record("a", 4.0)
    pool.record("b", 0.8)
    assert pool.order(["a", "b"]) == ["b", "a"]


def test_wrong_key_does_not_try_every_model():
    tried = []

    def attempt(model, claim):
        tried.append(model)
        raise RuntimeError("401 bad key")
    with pytest.raises(RuntimeError, match="401"):
        ModelPool().race(["a", "b", "c"], attempt, 5, retryable=lambda e: None)
    assert tried == ["a"]


def test_a_model_that_dies_halfway_lets_another_finish():
    def attempt(model, claim):
        assert claim()
        if model == "a":
            raise RuntimeError("503 in the middle")
        return model
    assert ModelPool().race(["a", "b"], attempt, 5) == "b"


def _delta(id=None, name=None, args="", **extra):
    return N(id=id, function=N(name=name, arguments=args), model_extra=extra)


def test_gemini_calls_that_share_an_index_stay_apart_and_keep_their_signature():
    calls = []
    llm._add_call_delta(calls, _delta("1", "open", '{"a":1}', extra_content={"sig": "x"}))
    llm._add_call_delta(calls, _delta("2", "click", '{"id":2}'))
    dumped = llm.Message("", calls).model_dump()["tool_calls"]
    assert [c["function"]["name"] for c in dumped] == ["open", "click"]
    assert dumped[0]["extra_content"] == {"sig": "x"}


def test_openai_style_pieces_are_joined():
    calls = []
    for d in (_delta("1", "click", ""), _delta(None, None, '{"id"'), _delta(None, None, ": 4}")):
        llm._add_call_delta(calls, d)
    assert len(calls) == 1 and calls[0].function.arguments == '{"id": 4}'


# ---------------- speaking while the LLM writes ----------------
@pytest.fixture
def said(monkeypatch):
    out = []
    monkeypatch.setattr(voice, "available", lambda: True)
    monkeypatch.setattr(voice, "_enqueue", out.append)
    monkeypatch.setattr(voice, "interrupt", lambda: out.append("<cut>"))
    return out


def stream(text, final=None):
    s = voice.SpeechStream(force=True)
    for i in range(0, len(text), 5):
        s.feed(text[i:i + 5])
    s.finish(text if final is None else final)


def test_everything_is_said_exactly_once(said):
    text = "RAG looks things up first. Then it writes the answer. That keeps it honest, sir."
    stream(text)
    assert len(said) > 1 and " ".join(said) == text


def test_code_is_not_read_aloud(said):
    stream("Here is the function, sir. Take a look.\n```python\nprint('x')\n```")
    assert "print" not in " ".join(said)


def test_a_tool_result_that_differs_is_still_spoken(said):
    stream("Right away, sir. One moment.", final="Opening Chrome, sir.")
    assert said[-1] == "Opening Chrome, sir."


def test_restart_cuts_off_the_first_version(said):
    s = voice.SpeechStream(force=True)
    s.feed("The first version starts. Then")
    s.feed(None)
    s.feed("Second one.")
    s.finish("Second one.")
    assert said == ["The first version starts.", "<cut>", "Second one."]


def test_sentences_keep_short_openers_together():
    assert voice.sentences("Done, sir. The song is playing. Enjoy it.") == ["Done, sir. The song is playing.", "Enjoy it."]


# ---------------- "Guts" ----------------
def test_introduces_itself_once_then_yes_sir(monkeypatch):
    monkeypatch.setattr(R, "_met", False)
    assert R.route("Guts")["reply"] == R.INTRO
    assert R.route("hey guts")["reply"] == R.ACK
    assert R.route("wake up Guts!")["reply"] == R.ACK


@pytest.mark.parametrize("heard, called", [
    ("guts", True), ("hey guards", True), ("guts open chrome", True),
    ("cuts", False), ("gets", False), ("it's good", False), ("i have no guts to do it", False), ("", False),
])
def test_bare_name_second_check(heard, called):
    assert wake.called_by_name(heard) is called


def test_strip_name():
    assert wake.strip_name("Guts, open Chrome") == "open Chrome" and wake.strip_name("Guts") == ""


def test_stop_reaches_a_running_task(monkeypatch):
    stopped = []
    monkeypatch.setattr(R.operator, "cancel", lambda: stopped.append(1) or True)
    assert R.route("stop")["action"] == "stopping" and stopped


# ---------------- installed apps ----------------
@pytest.fixture
def apps(monkeypatch):
    opened = []
    monkeypatch.setattr(installed_apps, "_apps", {installed_apps._norm(n): (n, f"id.{n}") for n in
                                                  ("Telegram Desktop", "OBS Studio", "Calculator", "Camera")})
    monkeypatch.setattr(installed_apps.os, "startfile", opened.append, raising=False)
    return opened


@pytest.mark.parametrize("said_name, real", [("telegram", "Telegram Desktop"), ("obs", "OBS Studio"),
                                             ("calculater", "Calculator"), ("camera app", "Camera")])
def test_opens_any_installed_app(apps, said_name, real):
    assert app_manager.open_app(said_name) == (f"Opening {real}, sir.")
    if real != "Calculator":
        assert apps == [f"shell:AppsFolder\\id.{real}"]


@pytest.mark.parametrize("bad", ["format c:", "..\\..\\evil.exe", "xyzzy", "C:\\Windows\\System32\\cmd.exe /c del"])
def test_free_text_never_becomes_a_path(apps, bad):
    assert "couldn't find" in app_manager.open_app(bad) and apps == []
