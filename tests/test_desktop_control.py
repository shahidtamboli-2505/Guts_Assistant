"""Typing, keys, scrolling and windows, with the real keyboard and windows faked out."""
from types import SimpleNamespace

import pytest

from modules import desktop_control as D
from modules import intent_router as R
from modules import chrome_profiles as C
from core import llm
from core import tools as T


class FakeWin:
    def __init__(self, title):
        self.title, self.width, self.height, self.isMinimized = title, 800, 600, False

    def activate(self):
        fake.active = self

    def restore(self):
        self.isMinimized = False

    def minimize(self):
        self.isMinimized = True

    def maximize(self):
        pass


fake = SimpleNamespace(active=None, windows=[], typed=[], keys=[], clip="old clipboard")


@pytest.fixture
def screen(monkeypatch):
    fake.windows = [FakeWin("Untitled - Notepad"), FakeWin("ChatGPT - Google Chrome")]
    fake.active, fake.typed, fake.keys, fake.clip = fake.windows[0], [], [], "old clipboard"
    gw = SimpleNamespace(getAllWindows=lambda: fake.windows, getActiveWindow=lambda: fake.active)

    def hotkey(*keys):
        if keys == ("ctrl", "v"):
            fake.typed.append((fake.active.title, fake.clip))
        else:
            fake.keys.append("+".join(keys))
    held = []

    def press(k):
        if k == "v" and held == ["ctrl"]:
            fake.typed.append((fake.active.title, fake.clip))
        elif k != "shift":                               # shift only wakes up focus
            fake.keys.append(k)
    pag = SimpleNamespace(hotkey=hotkey, press=press, keyDown=held.append, keyUp=held.remove,
                          scroll=lambda n: fake.keys.append(f"scroll {n}"))
    clip = SimpleNamespace(copy=lambda t: setattr(fake, "clip", t), paste=lambda: fake.clip)
    monkeypatch.setattr(D, "gw", gw, raising=False)
    monkeypatch.setattr(D, "pyautogui", pag, raising=False)
    monkeypatch.setattr(D, "pyperclip", clip, raising=False)
    monkeypatch.setattr(D, "_HAS", True)
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    return fake


def test_type_into_a_named_window_and_send(screen):
    reply = D.type_text("hello I am Alex", press_enter=True, window="chatgpt")
    assert screen.typed == [("ChatGPT - Google Chrome", "hello I am Alex")]
    assert "enter" in screen.keys and reply == "Typed it in ChatGPT and sent it, sir."
    assert screen.clip == "old clipboard"                    # user's clipboard put back


def test_type_into_the_window_in_front(screen):
    D.type_text("namaste nahi, assalam walaikum")
    assert screen.typed == [("Untitled - Notepad", "namaste nahi, assalam walaikum")]
    assert "enter" not in screen.keys


def test_missing_window(screen):
    assert "couldn't find a WhatsApp window" in D.type_text("hi", window="WhatsApp")


@pytest.mark.parametrize("title", ["Windows PowerShell", "Command Prompt", "Administrator: cmd.exe", "Run"])
def test_never_types_into_a_terminal(screen, title):
    screen.windows.append(FakeWin(title))
    screen.active = screen.windows[-1]
    assert "For safety" in D.type_text("del /s /q C:\\")
    assert "For safety" in D.press_keys("enter")
    assert screen.typed == [] and screen.keys == []


@pytest.mark.parametrize("keys, pressed", [
    ("enter", "enter"), ("Ctrl + T", "ctrl+t"), ("ctrl plus w", "ctrl+w"), ("page down", "pagedown"),
    ("alt+left", "alt+left"),
])
def test_allowed_keys(screen, keys, pressed):
    assert D.press_keys(keys).startswith("Pressed")
    assert screen.keys == [pressed]


@pytest.mark.parametrize("keys", ["win+r", "alt+f4", "ctrl+alt+delete", "win", "ctrl+shift+esc"])
def test_dangerous_shortcuts_are_refused(screen, keys):
    assert "not allowed" in D.press_keys(keys) and screen.keys == []


def test_scroll_and_switch(screen):
    D.scroll("down", 3)
    assert screen.keys == ["scroll -360"]
    assert D.window_action("switch", "chatgpt").startswith("Switched to ChatGPT")
    assert screen.active.title == "ChatGPT - Google Chrome"


# ---------------- router and agent ----------------
@pytest.mark.parametrize("said, tool, args", [
    ("type hello world", "type_text", {"text": "hello world", "press_enter": False}),
    ("type hello world and send", "type_text", {"text": "hello world", "press_enter": True}),
    ("enter dabao", "press_keys", {"keys": "enter"}),
    ("send it", "press_keys", {"keys": "enter"}),
    ("scroll down", "scroll", {"direction": "down"}),
    ("upar scroll karo", "scroll", {"direction": "up"}),
    ("new tab", "press_keys", {"keys": "ctrl+t"}),
    ("tab band karo", "press_keys", {"keys": "ctrl+w"}),
    ("go back", "press_keys", {"keys": "alt+left"}),
    ("switch to chatgpt", "window", {"action": "switch", "name": "chatgpt"}),
])
def test_keyboard_fast_path(said, tool, args):
    assert R._fast_path(R._norm(said)) == (tool, args)


def test_typing_tools_wait_for_a_yes_after_web_content():
    for name in ("type_text", "press_keys", "window", "scroll"):
        assert T.needs_confirm(name, {"text": "x", "keys": "enter"}, untrusted_context=True)


def _calls(*pairs):
    return SimpleNamespace(content="", model_dump=lambda exclude_none=True: {"role": "assistant"},
                           tool_calls=[SimpleNamespace(id=f"c{i}", function=SimpleNamespace(
                               name=n, arguments=__import__("json").dumps(a))) for i, (n, a) in enumerate(pairs)])


def _text(t):
    return SimpleNamespace(content=t, tool_calls=None)


@pytest.fixture
def agent(monkeypatch):
    ran = []
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(T, "run", lambda n, a=None: ran.append(n) or T.Result(f"{n} done"))

    def script(*replies):
        it = iter(replies)
        monkeypatch.setattr(llm, "_complete", lambda *a, **k: next(it))
    return SimpleNamespace(ran=ran, script=script)


def test_open_and_type_in_one_response_runs_both_once(agent):
    agent.script(_calls(("chrome", {"profile": "alex doe", "site": "chatgpt"}),
                        ("type_text", {"text": "what is RAG", "window": "ChatGPT", "press_enter": True})))
    out = llm.run_agent("open chatgpt in my alex doe profile and ask what is RAG")
    assert agent.ran == ["chrome", "type_text"]               # no second round, nothing repeated
    assert out["reply"] == "chrome done type_text done"


def test_multi_step_asks_the_llm_for_the_next_step(agent):
    agent.script(_calls(("chrome", {"site": "chatgpt"})),
                 _calls(("type_text", {"text": "hello", "window": "ChatGPT", "press_enter": True})),
                 _text("Done, sir. I asked ChatGPT."))
    out = llm.run_agent("chatgpt kholo aur usmein hello likho")
    assert agent.ran == ["chrome", "type_text"] and out["reply"] == "Done, sir. I asked ChatGPT."


def test_single_step_still_needs_one_llm_call(agent):
    agent.script(_calls(("chrome", {"site": "chatgpt"})))       # a 2nd call would raise StopIteration
    assert llm.run_agent("open chatgpt")["reply"] == "chrome done"


# ---------------- spoken email ----------------
@pytest.mark.parametrize("said, email", [
    ("Alex Doe 321 at the rate example.com", "alexdoe321@example.com"),
    ("alexalt321 at the rate example dot com", "alexalt321@example.com"),
    ("demoacct.aitools@example.com", "demoacct.aitools@example.com"),
    ("college account", None),
])
def test_spoken_email(said, email):
    assert C.spoken_email(said) == email


# ---------------- LLM shortened the profile name ----------------
ALEXS = [{"dir": d, "name": "Alex", "gaia": "Alex Doe", "email": e, "label": "Alex"}
           for d, e in [("Profile 2", "alexdoe321@example.com"), ("Profile 15", "alexalt321@example.com")]]


@pytest.mark.parametrize("said, pick", [
    ("open chatgpt in my alex doe profile and type hello", "Profile 2"),
    ("alexalt321 at the rate example dot com wale chrome mein youtube", "Profile 15"),
    ("alex wale profile mein youtube kholo", None),
])
def test_full_sentence_settles_a_shortened_profile(monkeypatch, said, pick):
    monkeypatch.setattr(C, "list_profiles", lambda: ALEXS)
    _, choices = C.find_profile("Alex")
    p = C.refine("Alex", choices, said)
    assert (p["dir"] if p else None) == pick


def test_profile_question_stops_the_agent_and_keeps_emails_local(monkeypatch):
    monkeypatch.setattr(C, "list_profiles", lambda: ALEXS)
    monkeypatch.setattr(C, "_chrome_exe", lambda: "chrome.exe", raising=False)
    T.REQUEST["text"] = "open chrome in alex profile and type hi"
    res = T.run("chrome", {"profile": "Alex", "site": "chatgpt"})
    assert res.text.endswith("Which one?") and res.ok is False


# ---------------- WhatsApp: never send without a yes ----------------
def test_whatsapp_message_needs_a_yes(monkeypatch):
    monkeypatch.setattr(D, "active_title", lambda: "Google Chrome")
    q = T.needs_confirm("type_text", {"text": "kal milte hain", "window": "WhatsApp", "press_enter": True})
    assert q == 'Send "kal milte hain" on WhatsApp, sir?'
    assert T.needs_confirm("type_text", {"text": "draft", "window": "WhatsApp"}) is None   # typing only
    assert T.needs_confirm("type_text", {"text": "hi", "window": "ChatGPT", "press_enter": True}) is None


def test_enter_in_whatsapp_window_needs_a_yes(monkeypatch):
    monkeypatch.setattr(D, "active_title", lambda: "(3) WhatsApp - Google Chrome")
    assert T.needs_confirm("press_keys", {"keys": "enter"}) == "Send this WhatsApp message, sir?"
    assert T.needs_confirm("type_text", {"text": "hi", "press_enter": True}).startswith('Send "hi"')
    assert T.needs_confirm("press_keys", {"keys": "ctrl+t"}) is None
