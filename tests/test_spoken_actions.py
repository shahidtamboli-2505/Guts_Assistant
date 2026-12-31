"""Voice turn boundaries and WhatsApp UI Automation, using only test doubles."""
from types import SimpleNamespace as N

import pytest

from core import listen, operator, screen, voice, wake, workflows as wf
from core.speech_turn import Capture
from modules import intent_router as router


def test_revision_bound_preview():
    previews = []
    capture = Capture(previews.append)
    assert capture.accept("open chrome")[0] == "collect"
    old = previews[-1]["id"]
    assert capture.accept("and search for something")[0] == "collect"
    assert not capture.request(old, "finish")
    assert capture.request(capture.token, "finish")
    assert not capture.request(capture.token, "finish")
    assert capture.accept() == ("commit", "open chrome and search for something")
    assert capture.accept("please type")[0] == "collect"
    assert capture.accept("start over") == ("discard", "")
    assert capture.accept("yes")[0] == "collect"
    assert capture.accept("stop listening")[0] == "stop"
    assert not capture.text


def test_live_chunks_and_silences(monkeypatch):
    events, commands = [], []
    class Mic:
        opened = False
        def __enter__(self):
            Mic.opened = True
            return self
        def __exit__(self, *exc):
            Mic.opened = False
    clips = iter(["Open WhatsApp", "", "", "find the chat with Alex", "and type", "", "Hello",
                  "Guts go ahead", "yes", "do something else", "stop listening"])
    def transcribe(clip, strict):
        assert Mic.opened
        return clip
    def command(text):
        assert not Mic.opened
        commands.append(text)
        return {"confirm":{"id":"review"}} if len(commands) == 1 else {}
    monkeypatch.setattr(wake, "transcribe", transcribe)
    monkeypatch.setattr(wake, "record_utterance", lambda *a, **kw: next(clips))
    monkeypatch.setattr(wake, "Mic", Mic)
    monkeypatch.setattr(listen, "_HAS_SR", True)
    monkeypatch.setattr(voice, "is_busy", lambda: False)
    listener = wake.WakeListener(command)
    listener.continuous = True
    listener.capture = Capture(events.append)
    listener.run()
    assert listener.state == "off"
    assert "Open WhatsApp find the chat with Alex and type" in [e["text"] for e in events]
    assert commands == ["Open WhatsApp find the chat with Alex and type Hello", "yes"]


def test_capture_stop_during_transcribe(monkeypatch):
    listener = wake.WakeListener(lambda t: pytest.fail(t))
    listener.capture = Capture(lambda data: None)
    monkeypatch.setattr(wake, "record_utterance", lambda *a, **kw: b"speech")
    monkeypatch.setattr(wake, "transcribe", lambda *a, **kw: listener.stop() or "delete Guts go ahead")
    monkeypatch.setattr(voice, "is_busy", lambda: False)
    assert listener._capture_turn(None, listen.NoiseFloor()) == ("interrupted", "")


@pytest.mark.parametrize("words", [
    "Open WhatsApp, find the chat with Anna Alex Doe, type hello I am guts I want to tell you something",
    "open WhatsApp and search for Anna Alex Doe then type the message hello I am guts I want to tell you something",
    "WhatsApp Web open the chat with Anna Alex Doe and write hello I am guts I want to tell you something",
])
def test_direct_draft_does_not_go_to_planner(words, monkeypatch):
    calls = []
    def place(draft, send):
        calls.append((draft, send))
        return operator.Outcome("done", "Verified")
    monkeypatch.setattr(wf, "place", place)
    monkeypatch.setattr(router, "run_agent", lambda *a, **kw: pytest.fail("planner"))
    response = router.route(words, spoken=True)
    assert response["reply"] == "Verified"
    assert calls == [(wf.Draft("whatsapp", "Anna Alex Doe", "hello I am guts I want to tell you something"), False)]


def test_empty_body_never_launches_and_followup_is_literal(monkeypatch):
    calls = []
    def place(draft, send):
        calls.append((draft, send))
        return operator.Outcome("done", "Verified")
    monkeypatch.setattr(wf, "place", place)
    r = router.route("Open WhatsApp, find the chat with Anna and type", spoken=True)
    assert r["action"] == "ask" and not calls
    router.route("Hello there", spoken=True)
    assert calls == [(wf.Draft("whatsapp", "Anna", "Hello there"), False)]


@pytest.mark.parametrize("paste_ok", [True, False])
def test_whatsapp_search_select_paste_and_read_back(monkeypatch, paste_ok):
    E = screen.Element
    address = E(1, "edit", "Address and search bar", (0,0,600,40), "https://web.whatsapp.com/")
    search = E(2, "edit", "Search input textbox", (0,60,250,100))
    hit = E(3, "text", "Alex", (20,140,140,180))
    header = E(4, "text", "Alex", (350,60,450,90))
    composer = E(5, "edit", "Type a message to Alex", (300,550,700,590))
    snap = screen.Snapshot(hwnd=42, app="chrome", elements=[address,search])
    clicks, pasted = [], []
    def click(el):
        clicks.append(el.id)
        for e in snap.elements:
            e.focused = e is el
        if el == hit:
            snap.elements.extend([header, composer])
    def paste(text, still_safe):
        assert still_safe()
        pasted.append(text)
        if search.focused:
            search.value = text
            snap.labels.append(hit)
        elif paste_ok:
            composer.value = text
        return True
    run = wf.DraftRun(wf.Draft("whatsapp","Alex","Hello!"))
    run.target = 42
    monkeypatch.setattr(screen, "win32gui", N(GetForegroundWindow=lambda:42))
    monkeypatch.setattr(screen, "bring_to_front", lambda h: True)
    monkeypatch.setattr(screen, "read", lambda h: snap)
    monkeypatch.setattr(run,"click",click)
    monkeypatch.setattr(run,"sleep",lambda _:None)
    monkeypatch.setattr(wf.hands,"paste_text",paste)
    if paste_ok:
        assert run.run().status == "done" and composer.value == "Hello!"
    else:
        with pytest.raises(operator.NeedsAnswer, match="confirm the draft"):
            run.run()
    assert clicks == [2,3,5] and pasted == ["Alex","Hello!"]


def test_owner_only_finish(monkeypatch):
    import app
    started = []
    monkeypatch.setattr(app, "_state", lambda: {"wake":app._wake_info()})
    monkeypatch.setattr(wake.WakeListener,"start",lambda self:started.append(self))
    monkeypatch.setattr(voice,"interrupt",lambda:None)
    ui, other = [app.socketio.test_client(app.app) for _ in range(2)]
    try:
        ui.emit("start_voice", {"mode":"conversation"})
        capture = started[0].capture
        capture.accept("open chrome")
        action = {"choice":"finish", "id":capture.token}
        assert not other.emit("voice_draft", action, callback=True)
        assert ui.emit("voice_draft", action, callback=True)
        assert not ui.emit("voice_draft", action, callback=True)
    finally:
        ui.disconnect()
        other.disconnect()


def test_local_fallback_never_auto_approves(monkeypatch, tmp_path):
    listener = wake.WakeListener(lambda t: pytest.fail(t))
    previews = []
    def show(event):
        previews.append(event)
        if event["text"]:
            assert listener.capture.request(event["id"], "finish")
    listener.capture = Capture(show)
    listener.capture.review = True
    monkeypatch.setattr(voice, "is_busy", lambda: False)
    monkeypatch.setattr(wake, "record_utterance", lambda *a, **kw: b"speech")
    def failed(*a, **kw):
        raise listen.sr.RequestError("offline")
    monkeypatch.setattr(wake, "transcribe", failed)
    monkeypatch.setattr(wake, "_HAS_VOSK", True)
    monkeypatch.setattr(wake, "VOSK_MODEL_DIR", tmp_path)
    (tmp_path / "am").mkdir()
    listener._model = object()
    monkeypatch.setattr(listener, "_hear_offline", lambda pcm: "yes")
    assert listener._capture_turn(None, listen.NoiseFloor()) == ("commit", "yes")
    assert previews[0]["local"] and previews[0]["text"] == "yes"
    capture = Capture(lambda _: None)
    assert capture.accept("open chrome guts go ahead", local=True)[0] == "collect"
    assert capture.accept("go ahead")[0] == "collect"
    assert capture.local


def test_automatic_turn_boundaries_and_strict_override():
    from core.speech_turn import quiet_delay
    assert quiet_delay("Open WhatsApp and type") is None
    assert quiet_delay("Open WhatsApp and type Hello") > quiet_delay("what is AI")
    c = Capture(lambda _: None)
    c.accept("open chrome")
    token = c.token
    c.accept("and search for")
    assert c.after_quiet(token)[0] == c.after_quiet(c.token)[0] == "collect"
    c.accept("transformers")
    assert c.after_quiet(c.token) == ("commit", "open chrome and search for transformers")
    for local, manual in [(True, False), (False, True)]:
        c = Capture(lambda _: None, manual=manual)
        c.accept("open chrome", local=local)
        assert c.after_quiet(c.token)[0] == "collect"


def test_audio_drains_queued_continuation_before_dispatch(monkeypatch):
    import queue
    from array import array
    silent = bytes(listen.CHUNK * 2)
    loud = array("h", [3000] * listen.CHUNK).tobytes()
    frames = queue.Queue()
    for frame in [loud]*5 + [silent]*38 + [loud]*4 + [silent]*52:
        frames.put(frame)
    mic = N(q=frames, read=lambda timeout:frames.get_nowait())
    words = iter(["Open WhatsApp and type Hello", "I am Alex"])
    monkeypatch.setattr(wake, "transcribe", lambda *a, **kw: next(words))
    monkeypatch.setattr(voice, "is_busy", lambda:False)
    listener = wake.WakeListener(lambda _:None)
    listener.capture = Capture(lambda _:None)
    assert listener._capture_turn(mic, listen.NoiseFloor()) == ("commit", "Open WhatsApp and type Hello I am Alex")


def test_direct_chat_wording_no_planner(monkeypatch):
    calls = []
    def place(draft, **options):
        calls.append((draft, options))
        return operator.Outcome("done", "Clicked")
    monkeypatch.setattr(wf, "place", place)
    router.route('Open WhatsApp Web, search for Anna Alex Doe, open her chat, type "hello I am guts I want to tell you something" and send it', spoken=True)
    assert calls == [(wf.Draft("whatsapp", "Anna Alex Doe", "hello I am guts I want to tell you something"),
                      {"send": True})]


@pytest.mark.parametrize("text", ["Don't send it", "I will not send it", '"Please send it"', "Can you send it?"])
def test_not_a_send_instruction(text):
    assert wf.chat_instruction("Open WhatsApp find Alex and type " + text)[1] == "type"


def test_verified_draft_can_be_revised_without_another_navigation(monkeypatch):
    changes = []
    def place(draft, send):
        return operator.Outcome("done", "Draft ready", draft_window=43)
    def revise(old, hwnd, draft, **kw):
        changes.append((old.text, hwnd, draft.text, kw))
        return operator.Outcome("done", "clicked")
    monkeypatch.setattr(wf, "place", place)
    monkeypatch.setattr(wf, "revise", revise)
    router.route("Open WhatsApp find Alex and type Hello", spoken=True)
    assert router.route("send it", session="other")["action"] == "ask"
    result = router.route("type in that I want to know when we are going live send it", spoken=True)
    assert result["reply"] == "clicked" and not result["confirm"]
    assert changes == [("Hello", 43, "I want to know when we are going live", {"send":True})]
    assert router.route("send it", spoken=True)["action"] == "ask"


def test_spoken_send_review(monkeypatch):
    monkeypatch.setattr(wf, "place", lambda draft,send:operator.Outcome(
        "confirm", "Send this to Alex?", "review", draft_window=42))
    resume = []
    monkeypatch.setattr(operator, "resume", lambda key:resume.append(key) or operator.Outcome("done","clicked"))
    r = router.route("Send a WhatsApp message to Alex saying hi", spoken=True)
    assert r["confirm"] and "Send this to Alex?" in r["reply"]
    assert not resume
    router.route("send it", spoken=True)
    router.route("send it", spoken=True)
    assert resume == ["review"]


def test_changed_draft_is_never_replaced(monkeypatch):
    run = wf.DraftRun(wf.Draft("whatsapp","Alex","new"), send=True)
    run.prior = "old"
    run.target = 42
    monkeypatch.setattr(screen, "front", lambda:42)
    monkeypatch.setattr(screen, "bring_to_front", lambda h:True)
    monkeypatch.setattr(run, "read_target", lambda:screen.Snapshot())
    monkeypatch.setattr(run, "paste", lambda *a, **k:pytest.fail("paste"))
    monkeypatch.setattr(run, "submit", lambda:pytest.fail("submit"))
    with pytest.raises(operator.NeedsAnswer, match="draft changed"):
        run.whatsapp()


def test_missing_fragment_blocks_stale_command():
    c = Capture(lambda _: None)
    c.accept("Open Chrome")
    old = c.token
    c.unrecognized()
    assert c.missed and old != c.token
    assert c.after_quiet(c.token)[0] == "collect"
    assert c.accept("go ahead")[0] == "collect"
    c.accept("start over")
    assert not c.text and not c.missed


def test_changed_text_is_preserved_in_original_chat(monkeypatch):
    run = wf.DraftRun(wf.Draft("whatsapp", "Alex", "New draft"), send=True)
    run.prior = "Original"
    run.target = 42
    monkeypatch.setattr(screen, "front", lambda:42)
    monkeypatch.setattr(screen, "bring_to_front", lambda h:True)
    monkeypatch.setattr(run, "read_target", lambda:screen.Snapshot())
    monkeypatch.setattr(wf, "_composer", lambda *a:screen.Element(1,"edit","Message",(1,2,3,4),"Hand edited"))
    monkeypatch.setattr(run, "paste", lambda *a, **k:pytest.fail("paste"))
    monkeypatch.setattr(run, "submit", lambda:pytest.fail("submit"))
    with pytest.raises(operator.NeedsAnswer, match="draft changed"):
        run.whatsapp()
