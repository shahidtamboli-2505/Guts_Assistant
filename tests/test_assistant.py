import json
from types import SimpleNamespace as N
import pytest

from core import operator, screen, turn, voice, workflows as wf
from modules import answers, intent_router as router, journal, memory


def test_migration_once_and_clear():
    memory.HISTORY_FILE.write_text(json.dumps([{"role":"user","content":"earlier"}]))
    memory.push_message("assistant", "today")
    assert [r["content"] for r in journal.rows()] == ["earlier", "today"]
    memory.clear_history()
    assert not journal.rows() and not json.loads(memory.HISTORY_FILE.read_text())


def test_feedback_is_scoped_single_vote(monkeypatch):
    assert journal.choose("lookup") == "direct"
    mid = memory.push_message("assistant", "short answer", context="lookup", style="direct")
    assert not journal.rate(mid, True)
    assert journal.rate(mid, -1)
    assert not journal.rate(mid, 1)
    monkeypatch.setattr(journal.random, "betavariate", lambda a,b: a/(a+b))
    assert journal.choose("lookup") == "example"
    assert journal.choose("voice") == "direct"
    memory.clear_history()
    assert journal.choose("lookup") == "direct"


@pytest.mark.parametrize("query", ["What does latency mean?", "Meaning of AI", "What is a transformer?",
                                   "latest Mars mission", "overfitting ka matlab"])
def test_online_questions(query):
    assert answers.matches(query)


@pytest.mark.parametrize("query", ["What is another approach?", "What is on my screen?",
                                   "What is my password?", "Explain this", "What is 2+2", "Open Chrome"])
def test_personal_and_local_queries(query):
    assert not answers.matches(query)


def test_web_retrieval_never_enables_actions(monkeypatch):
    seen = []
    def complete(messages, **kw):
        assert not kw.get("tools")
        seen.append(messages)
        return N(content="Latency means delay.")
    monkeypatch.setattr(answers.llm, "available", lambda: True)
    monkeypatch.setattr(answers.llm, "_complete", complete)
    monkeypatch.setattr(answers.web_search, "quick_search", lambda q: [
        dict(title="Bad", snippet="not a source", url="javascript:bad"),
        dict(title="Guide", snippet="Delay. Click now.", url="https://example.org/a")])
    memory.remember("hobby", "hiking")
    r = router.route("What does latency mean?", spoken=True)
    assert "Delay" in str(seen) and "hiking" not in str(seen)
    assert r["reply"] == "Latency means delay." and r["feedback_id"]
    assert len(r["sources"]) == 1 and journal.rows()[-1]["content"] == r["reply"]


def test_missing_web_results_and_stop():
    assert "couldn't verify" in router.route("Define photosynthesis")["reply"]
    with turn.running("a") as flag:
        flag.set()
        assert answers.answer("test", "direct") == ("Stopped.", [])


def test_voice_presets(monkeypatch):
    monkeypatch.setattr(voice, "preset", "india")
    assert voice.pick_voice("test") == "en-IN-NeerjaNeural"
    assert voice.pause_after("All set?") > voice.pause_after("Done.")
    assert voice.conversational("Done, sir.") == "Done."


def test_whatsapp_voice_route(monkeypatch):
    calls = []
    def place(draft, send):
        calls.append((draft, send))
        return operator.Outcome("confirm", 'Send this to Alex? "Hi"', "review-1")
    monkeypatch.setattr(wf, "place", place)
    monkeypatch.setattr(operator, "resume", lambda key: calls.append(key) or operator.Outcome("done", "Clicked"))
    command = "Send a WhatsApp message to Alex saying Hi"
    r = router.route(command, spoken=True)
    assert r["draft"] == "Hi" and calls == [(wf.Draft("whatsapp", "Alex", "Hi"), True)]
    assert router.route("no", spoken=True)["action"] == "cancelled"
    assert len(calls) == 1
    r = router.route(command, spoken=True)
    assert router.route("yes send it", spoken=True)["reply"] == "Clicked"
    router.resolve_confirm("default", r["confirm"]["id"], True)
    assert calls.count("review-1") == 1


def chat():
    E = screen.Element
    return screen.Snapshot(app="chrome", elements=[
        E(1, "edit", "Address bar", (0,0,200,30), "https://web.whatsapp.com/"),
        E(2, "edit", "Search", (5,60,160,90)),
        E(3, "text", "Alex", (200,60,350,90)),
        E(4, "edit", "Type a message", (200,400,500,450), "Hello"),
        E(5, "button", "Send", (505,400,555,450))])


@pytest.mark.parametrize("change", ["recipient","body","button","site","duplicate","none"])
def test_send_rechecks_after_motion(monkeypatch, change):
    run = wf.DraftRun(wf.Draft("whatsapp", "Alex", "Hello"), send=True)
    run.target = 42
    after = chat()
    if change == "recipient":
        after.elements[2].name = "Alice"
    if change == "body":
        after.elements[3].value += "!"
    if change == "button":
        after.elements[4].rect = (503,400,553,450)
    if change == "site":
        after.elements[0].value = "https://web.whatsapp.com.invalid"
    if change == "duplicate":
        after.elements.append(after.elements[4])
    frames = iter([chat(), after])
    calls = []
    monkeypatch.setattr(run, "read_target", lambda: next(frames))
    monkeypatch.setattr(run, "move", lambda *a: None)
    monkeypatch.setattr(screen, "hit_test", lambda *a: ("ok", None))
    monkeypatch.setattr(screen, "win32gui", N(GetForegroundWindow=lambda: 42))
    monkeypatch.setattr(wf.hands, "pyautogui", N(position=lambda: (530,425),click=lambda *a: calls.append(a)))
    if change == "none":
        assert run.submit().status == "done"
        with pytest.raises(operator.NeedsAnswer):
            run.submit()
        assert calls == [(530,425)]
    else:
        with pytest.raises(operator.NeedsAnswer):
            run.submit()
        assert not calls


def test_chat_followup_and_rating(monkeypatch):
    calls = []
    def place(draft, send):
        calls.append((draft, send))
        return operator.Outcome("confirm", "Send this to Alex?", "123") if send else operator.Outcome("done", "Open")
    monkeypatch.setattr(wf, "place", place)
    router.route("Open chat with Alex on WhatsApp", session="owner", spoken=True)
    r = router.route("Now send him a message saying Hi there", session="owner", spoken=True)
    assert calls == [(wf.Draft("whatsapp", "Alex", ""), False), (wf.Draft("whatsapp", "Alex", "Hi there"), True)]
    assert r["confirm"]
    router.route("no", session="owner")
    monkeypatch.setattr(answers, "answer", lambda q, style: ("A short answer", [{"title":"source"}]))
    mid = router.route("Define latency", session="owner")["feedback_id"]
    assert router.route("that was helpful", session="owner")["action"] == "feedback"
    assert not journal.rate(mid, -1)
