"""The screen operator with a fake screen and a scripted LLM: no mouse, no network."""
import json
import threading
from types import SimpleNamespace as N

import pytest

from core import guard, operator as O, screen as S, tools as T
from core.llm import Message
from modules import intent_router as R


def el(i, role, name, **k):
    return S.Element(i, role, name, (i * 10, 0, i * 10 + 8, 8), **k)


def snap(*elements, title="Shop - Google Chrome", app="chrome", texts=()):
    page = el(90, "document", "page")
    return S.Snapshot(1, title, app, (0, 0, 1000, 800), [*elements, page], list(texts))


def call(name, **args):
    return N(id=f"c{id(args)}", extra={}, function=N(name=name, arguments=json.dumps(args)))


@pytest.fixture
def pc(monkeypatch):
    """A fake PC. `pc.screen` is what Guts sees; `pc.log` is what it did."""
    pc = N(screen=snap(el(1, "edit", "Search products"), el(2, "button", "Buy now"), el(3, "button", "Next")),
           log=[], covered=None, focus=True, seen=[])
    monkeypatch.setattr(S, "HAS_UIA", True)
    monkeypatch.setattr(S, "front", lambda: 1)
    monkeypatch.setattr(S, "read", lambda h: pc.screen)
    monkeypatch.setattr(S, "windows", lambda: [])
    monkeypatch.setattr(S, "bring_to_front", lambda h: True)
    monkeypatch.setattr(S, "hit_test", lambda e, x, y: ("covered", pc.covered) if pc.covered else ("ok", None))
    monkeypatch.setattr(S, "take_focus", lambda e: pc.focus)
    monkeypatch.setattr(S, "picture", lambda s: None)
    monkeypatch.setattr(O, "_watch_esc", lambda op, done: None)
    monkeypatch.setattr(O.Operator, "sleep", lambda self, s: self.check_stop())
    monkeypatch.setattr(O.Operator, "settle", lambda self, *a, **k: self.look())
    monkeypatch.setattr(O.hands, "_HAS", True)
    monkeypatch.setattr(O.hands, "pyautogui", N(
        moveTo=lambda *a, **k: None, hotkey=lambda *k: pc.log.append("+".join(k)),
        click=lambda x, y, **k: pc.log.append(f"click {pc.screen.at(x, y).name}"),
        press=lambda k: pc.log.append(k)), raising=False)
    monkeypatch.setattr(O.hands, "paste_text", lambda t: pc.log.append(f"paste {t}"))

    def go(*turns, goal="test", said="test"):
        it = iter(turns)

        def think(messages, tools):
            pc.seen.append(messages)
            t = next(it)
            return t if isinstance(t, Message) else Message("", list(t) if isinstance(t, (list, tuple)) else [t])
        return O.operate(goal, said, think)
    pc.go = go
    yield pc
    O._paused.clear()


DONE = call("done", summary="Done, sir.", success=True)


# ---------------- the loop ----------------
def test_types_searches_and_finishes(pc):
    out = pc.go(call("type", id=1, text="red shoes", submit=True), DONE)
    assert pc.log == ["click Search products", "ctrl+a", "paste red shoes", "enter"]
    assert (out.status, out.text) == ("done", "Done, sir.")


def test_only_the_newest_screen_is_sent(pc):
    pc.go(call("click", id=3), call("scroll", direction="down"), DONE)
    screens = [m for m in pc.seen[-1] if m["role"] == "user" and "CURRENT SCREEN" in str(m["content"])]
    assert len(screens) == 1 and "YOU ALREADY DID: Clicked Next" in screens[0]["content"]


@pytest.mark.parametrize("first", [("click", {"id": 3}), ("type", {"id": 1, "text": "x", "submit": True})])
def test_after_the_screen_changed_old_numbers_are_not_used(pc, monkeypatch, first):
    new = snap(el(2, "button", "Delete account"), el(3, "button", "Pay"))
    look = O.Operator.look

    def changes(self):
        if pc.log:
            pc.screen = new
        return look(self)
    monkeypatch.setattr(O.Operator, "look", changes)
    pc.go([call(first[0], **first[1]), call("click", id=3)], DONE)
    assert "click Pay" not in pc.log and "click Delete account" not in pc.log


def test_keypad_clicks_run_in_one_turn(pc):
    pc.screen = snap(*[el(i, "button", n) for i, n in enumerate(["Four", "Seven", "Equals"], 1)])
    pc.go([call("click", id=i) for i in (1, 2, 3)], DONE)
    assert pc.log == ["click Four", "click Seven", "click Equals"] and len(pc.seen) == 2


def test_same_useless_action_is_refused_the_third_time(pc):
    pc.go(*[call("click", id=3)] * 3, DONE)
    assert pc.log == ["click Next"] * 2


def test_gives_up_after_too_many_steps(pc, monkeypatch):
    monkeypatch.setattr(O, "GUTS_OPERATOR_STEPS", 4)
    out = pc.go(*[call("wait", seconds=1)] * 4)
    assert out.status == "failed"


def test_stop_ends_the_run_before_the_next_action(pc):
    def think(m, t):
        O.cancel()
        return Message("", [call("click", id=3)])
    out = O.operate("x", "x", think)
    assert out.status == "stopped" and pc.log == [] and not O.running()


def test_only_one_run_at_a_time(pc):
    inside, leave = threading.Event(), threading.Event()

    def think(m, t):
        inside.set()
        leave.wait(5)
        return Message("", [DONE])
    th = threading.Thread(target=lambda: O.operate("a", "a", think))
    th.start()
    inside.wait(5)
    assert "still busy" in O.operate("b", "b", think).text
    leave.set()
    th.join()


# ---------------- clicks land where they should ----------------
def test_never_clicks_a_popup_lying_on_top(pc):
    pc.covered = el(9, "button", "Subscribe")
    pc.go(call("type", id=1, text="shoes", submit=True), DONE)
    assert pc.log == []
    assert "Subscribe" in pc.seen[-1][-2]["content"]


def test_types_nothing_when_the_field_has_no_cursor(pc):
    pc.focus = False
    pc.go(call("type", id=1, text="shoes"), DONE)
    assert not any(x.startswith("paste") for x in pc.log)


# ---------------- asking first ----------------
def test_buying_waits_for_a_yes_and_then_continues(pc):
    out = pc.go(call("click", id=2), DONE)
    assert out.status == "confirm" and "Buy now" in out.text and pc.log == []
    assert O.resume(out.run_id).status == "done" and pc.log == ["click Buy now"]


def test_one_yes_allows_one_click_only(pc):
    out = pc.go([call("click", id=2)], [call("click", id=2)], DONE)
    again = O.resume(out.run_id)
    assert again.status == "confirm" and pc.log == ["click Buy now"]


def test_yes_does_not_press_something_else_if_the_page_changed(pc):
    out = pc.go(call("click", id=2), DONE)
    pc.screen = snap(el(2, "button", "Delete account"))
    O.resume(out.run_id)
    assert pc.log == []


def test_the_llm_cannot_resume_or_reuse_a_run(pc):
    out = pc.go(call("click", id=2), DONE)
    assert T.RESUME not in [s["function"]["name"] for s in T.schemas()]
    O.resume(out.run_id)
    assert O.resume(out.run_id).status == "failed"


def test_confirmation_goes_through_the_router(pc, monkeypatch):
    monkeypatch.setattr(O, "operate", lambda goal, said: O._drive(O.Operator(goal, said, think)))
    turns = iter([call("click", id=2), DONE])

    def think(m, t):
        return Message("", [next(turns)])
    out = R.call_tool("s1", "operate_computer", {"goal": "buy it"})
    assert out["action"] == "confirm" and pc.log == []
    out = R.route("haan", session="s1")
    assert out["reply"] == "Done, sir." and pc.log == ["click Buy now"] and out["tools"] == ["operate_computer"]


# ---------------- off limits ----------------
def test_passwords_are_never_typed_or_shown(pc):
    pc.screen = snap(el(1, "edit", "Password", password=True, value=""))
    pc.go(call("type", id=1, text="hunter2"), DONE)
    assert pc.log == [] and "password field" in pc.screen.render()


@pytest.mark.parametrize("app, title", [("windowsterminal", "guts"), ("cmd", "x"), ("explorer", "Run"),
                                        ("regedit", "Registry Editor")])
def test_terminals_are_off_limits(pc, app, title):
    pc.screen = snap(el(1, "edit", "Input"), app=app, title=title)
    pc.go(call("type", id=1, text="del *", submit=True), call("click", id=1), DONE)
    assert pc.log == []


def test_a_web_page_about_powershell_is_fine():
    assert guard.off_limits(snap(title="Learn PowerShell - Google Chrome")) is None


# ---------------- guard rules ----------------
@pytest.mark.parametrize("name, asks", [
    ("Send", True), ("Delete", True), ("Place your order", True), ("Uninstall", True), ("Log out", True),
    ("Next", False), ("Search", False), ("Play", False), ("Settings", False),
])
def test_risky_buttons(name, asks):
    assert bool(guard.ask_before_click(snap(), el(1, "button", name))) is asks


def test_an_article_about_deleting_is_just_a_link():
    assert guard.ask_before_click(snap(), el(1, "link", "How to delete files in Python safely")) is None


def test_the_llm_can_flag_a_click_itself():
    assert guard.ask_before_click(snap(), el(1, "button", "Go"), says_risky=True)


def browser_at(url, title="Page - Google Chrome"):
    return snap(el(5, "edit", "Address and search bar", value=url), title=title)


def test_prompts_to_ai_chats_are_sent_but_messages_to_people_ask():
    send = el(1, "button", "Send")
    assert guard.ask_before_click(browser_at("chatgpt.com/c/1"), send) is None
    assert guard.ask_before_click(browser_at("evil.example", "ChatGPT - Google Chrome"), send)
    box = el(1, "edit", "Type a message")
    wa = browser_at("web.whatsapp.com", "WhatsApp - Google Chrome")
    assert guard.ask_before_enter(wa, box, "hi") == 'Send "hi" on WhatsApp, sir?'
    assert guard.ask_before_enter(wa, el(1, "edit", "Search or start a new chat"), "Ali") is None
    assert guard.ask_before_enter(browser_at("youtube.com"), box, "lofi") is None


def test_enter_on_a_focused_risky_button_asks():
    s = snap(el(1, "button", "Delete", focused=True))
    assert guard.ask_before_key(s, "enter") and guard.ask_before_key(s, "space")


@pytest.mark.parametrize("site, said, asks", [
    ("youtube.com", "gaana chalao", False),
    ("music.youtube.com", "gaana chalao", False),
    ("myntra.com", "myntra pe shoes dhundo", False),
    ("irctc.co.in", "IRCTC kholo", False),
    ("evil.example", "gaana chalao", True),
    ("youtube.com.evil.example", "youtube kholo", True),
    ("notepad", "x", False),
])
def test_unknown_sites_need_a_yes(site, said, asks):
    assert bool(guard.ask_before_site(site, said)) is asks


# ---------------- own window ----------------
@pytest.mark.parametrize("title, own", [("GUTS", True), ("GUTS - Google Chrome", True), ("Guts Test Shop", False)])
def test_guts_does_not_operate_its_own_page(title, own):
    assert S.is_own(title) is own
