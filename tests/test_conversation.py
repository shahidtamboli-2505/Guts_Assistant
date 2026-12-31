"""All microphones, provider calls and desktop actions here are doubles."""
from types import SimpleNamespace as N
import json
import pytest

from core import cursor, guard, listen, llm, operator, screen, tools, turn, voice, wake
from modules import intent_router as router


@pytest.fixture
def conversation(monkeypatch):
    commands, states = [], []
    class Mic:
        open = False

        def __enter__(self):
            Mic.open = True
            return self

        def __exit__(self, *exc):
            Mic.open = False

    monkeypatch.setattr(wake, "Mic", Mic)
    monkeypatch.setattr(listen, "_HAS_SR", True)
    monkeypatch.setattr(voice, "is_busy", lambda: False)

    def command(text):
        assert not Mic.open
        commands.append(text)
        return {}

    listener = wake.WakeListener(command, states.append)
    listener.continuous = True

    def play(*clips):
        inputs = iter(clips)
        monkeypatch.setattr(wake, "record_utterance", lambda *a, **kw: next(inputs))
        monkeypatch.setattr(wake, "transcribe", lambda pcm, strict: pcm)
        listener.run()
        assert not Mic.open
    return N(play=play, commands=commands, states=states, listener=listener)


def test_one_click_stays_active_after_silence_and_thanks(conversation):
    c = conversation
    c.play("", "", "hello", "thanks", "", "what else?", "stop listening")
    assert c.commands == ["hello", "thanks", "what else?"]
    assert c.states.count("listening") == 4 and c.states[-1] == "off"


def test_stop_during_transcription_discards_result(conversation, monkeypatch):
    c = conversation
    def transcribe(*a, **kw):
        c.listener.stop()
        return "open chrome"
    monkeypatch.setattr(wake, "record_utterance", lambda *a, **kw: b"pcm")
    monkeypatch.setattr(wake, "transcribe", transcribe)
    c.listener.run()
    assert not c.commands and c.states[-1] == "off"


def test_recorder_cancels_before_read():
    assert listen.record_utterance(None, listen.NoiseFloor(), cancelled=lambda: True) == b""


def test_prompt_rewrite_has_no_tools(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(router, "available", lambda: True)
    def complete(messages, **options):
        assert "tools" not in options
        seen.append(messages[-1]["content"])
        return N(content="Review this proposal.")
    monkeypatch.setattr(llm, "_complete", complete)
    result = router.route("Improve prompt: Shutdown the PC")
    assert seen == ["Shutdown the PC"]
    assert result["action"] == "prompt" and result["reply"] == "Review this proposal."


def fake_call(name, **args):
    return N(function=N(name=name, arguments=json.dumps(args)))


@pytest.mark.parametrize("approve", [False, True])
def test_suggestion_defers_entire_batch_until_explicit_approval(monkeypatch, approve):
    calls = [fake_call("open_app", app="other"),
             fake_call("propose_alternative", goal="Open Notepad", reason="It works offline.")]
    ran = []
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "_complete", lambda *a, **k: N(tool_calls=calls))
    monkeypatch.setattr(router, "available", lambda: True)
    monkeypatch.setattr(tools, "run", lambda name, args: ran.append((name,args)) or tools.Result("ok"))
    result = router.route("What is another approach?", session="mine", spoken=True)
    assert not ran and result["action"] == "confirm"
    cid = result["confirm"]["id"]
    router.resolve_confirm("another", cid, True)
    assert not ran
    router.resolve_confirm("mine", cid, approve)
    router.resolve_confirm("mine", cid, True)
    assert ran == ([("operate_computer", {"goal":"Open Notepad"})] if approve else [])


def test_stop_prevents_late_model_action(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    def complete(*a, **kw):
        turn.stop("mine")
        return N(tool_calls=[fake_call("open_app", app="chrome")])
    monkeypatch.setattr(llm, "_complete", complete)
    monkeypatch.setattr(tools, "run", lambda *a: pytest.fail("late action"))
    with turn.running("mine"):
        assert llm.run_agent("Try it")["reply"] == "Stopped."


def test_read_screen_without_model_is_read_only(monkeypatch):
    monkeypatch.setattr(screen, "HAS_UIA", True)
    monkeypatch.setattr(screen, "front", lambda: 12)
    monkeypatch.setattr(screen, "read", lambda h: screen.Snapshot(h, "Editor", "editor", texts=["A draft"]))
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(operator, "operate", lambda *a: pytest.fail("unexpected input"))
    assert "A draft" in router.route("What is on my screen right now?")["reply"]


def test_chat_navigation_and_literal_case(monkeypatch):
    calls = []
    monkeypatch.setattr(router, "available", lambda: True)
    monkeypatch.setattr(tools, "run", lambda name, args: calls.append((name,args)) or tools.Result("ok"))
    router.route("Open chat with Alex on Teams")
    assert calls[0][0] == "operate_computer" and "Do not draft or send" in calls[0][1]["goal"]
    router.route("Type Hello, Alex!")
    assert calls[-1][1]["text"] == "Hello, Alex!"


def test_manual_mouse_takeover_aborts_before_click(monkeypatch):
    op = operator.Operator("test", "test", operator._think)
    moves = iter([(1,1), (40,40)])
    monkeypatch.setattr(operator.hands, "pyautogui", N(position=lambda: next(moves)))
    with pytest.raises(operator.Stopped):
        op.point(30, 20)


def test_badge_flashes_only_after_click(monkeypatch):
    trace = []
    op = operator.Operator("test", "test", None)
    monkeypatch.setattr(operator.hands, "pyautogui", N(
        moveTo=lambda *a, **kw: trace.append("move"), click=lambda *a, **kw: trace.append("click")))
    monkeypatch.setattr(cursor.Cursor, "flash", lambda self: trace.append("flash"))
    op.point(10, 10)
    assert trace == ["move", "click", "flash"]


def test_mail_and_settings_ask_for_permission():
    assert tools.needs_confirm("type_text", {"text":"Hi", "press_enter":True, "window":"Gmail"})
    snap = screen.Snapshot(1, "Settings", "systemsettings")
    assert guard.ask_before_click(snap, None, "Enable")


def test_web_mic_requires_owner_and_stops_on_disconnect(monkeypatch):
    import app
    started = []
    monkeypatch.setattr(app, "_state", lambda: {"wake":app._wake_info()})
    monkeypatch.setattr(wake.WakeListener, "start", lambda self: started.append(self))
    monkeypatch.setattr(voice, "interrupt", lambda: None)
    ui = app.socketio.test_client(app.app)
    assert not started
    ui.emit("start_voice", {"mode":"conversation"})
    ui.emit("start_voice", {"mode":"conversation"})
    assert len(started) == 1 and started[0].continuous
    ui.disconnect()
    assert started[0]._stop_evt.is_set() and app._listener is None


def test_exploring_options_cannot_silently_execute_an_ordinary_tool(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "_complete", lambda *a, **k: N(model_dump=lambda **kw: {}, tool_calls=[
        fake_call("open_app", app="Notepad")]))
    monkeypatch.setattr(tools, "run", lambda *a: pytest.fail("proposal executed"))
    result = llm.run_agent("Suggest another way to take notes")
    assert result["pending"]["tool"] == "open_app"


def test_approval_cannot_transfer_to_another_window(monkeypatch):
    from modules import desktop_control
    monkeypatch.setattr(desktop_control, "active_title", lambda: "Alex - WhatsApp")
    monkeypatch.setattr(tools, "run", lambda *a: pytest.fail("wrong recipient"))
    result = router.call_tool("mine", "press_keys", {"keys":"enter"})
    monkeypatch.setattr(desktop_control, "active_title", lambda: "Sam - WhatsApp")
    assert router.resolve_confirm("mine", result["confirm"]["id"], True)["action"] == "cancelled"


def test_offline_speech_loop_honors_interrupt(monkeypatch):
    calls = []
    monkeypatch.setattr(voice, "_HAS_SAPI", True)
    monkeypatch.setattr(voice, "_interrupt", N(wait=lambda seconds: True))
    monkeypatch.setattr(voice, "_sapi", N(say=calls.append, startLoop=lambda _: None,
        iterate=lambda: None, isBusy=lambda: True, stop=lambda: calls.append("stop"),
        endLoop=lambda: calls.append("closed")))
    voice._say_sapi("test")
    assert calls == ["test", "stop", "closed"]
