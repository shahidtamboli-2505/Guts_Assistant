import pytest

from core import tools as T
from modules import intent_router as R
from modules import memory


@pytest.mark.parametrize("cmd, tool, args", [
    ("time", "get_time_date", {}),
    ("volume up", "volume", {"action": "up"}),
    ("next song", "media", {"action": "next"}),
    ("brightness 40", "brightness", {"action": "set", "level": 40}),
    ("shutdown the pc", "power", {"action": "shutdown"}),
    ("restart laptop", "power", {"action": "restart"}),
    ("weather in pune", "get_weather", {"city": "pune"}),
    ("open chrome", "open_app", {"app": "chrome"}),
    ("open vs code", "open_app", {"app": "vs code"}),
    ("open example.com", "open_website", {"site": "example.com"}),
    ("close notepad", "close_app", {"app": "notepad"}),
    ("10-5", "calculate", {"expression": "10-5"}),
    ("calculate 25*4", "calculate", {"expression": "25*4"}),
])
def test_fast_path_matches(cmd, tool, args):
    assert R._fast_path(R._norm(cmd)) == (tool, args)


@pytest.mark.parametrize("cmd", [
    "how do i shutdown pc",          # a question, not an order
    "what is the weather like",
    "2026-12-14",                    # a date, not 2026 minus 12 minus 14
    "14/12/2026",
    "open my secret folder",         # not in the allowlist
])
def test_fast_path_leaves_the_rest_to_the_llm(cmd):
    assert R._fast_path(R._norm(cmd)) is None


def test_reminder_units():
    name, args = R._fast_path("remind me to drink water in 30 minutes")
    assert name == "set_reminder" and args["task"] == "drink water" and args["minutes"] == 30
    name, args = R._fast_path("remind me in 2 hours to call mom")
    assert args["task"] == "call mom" and args["minutes"] == 120


# ---------------- confirmations ----------------
def _fake_run(monkeypatch):
    calls = []

    def run(name, args=None):
        calls.append((name, args))
        return T.Result(f"{name} done")
    monkeypatch.setattr(T, "run", run)
    return calls


def test_risky_tool_waits_for_confirmation(monkeypatch):
    calls = _fake_run(monkeypatch)
    out = R.call_tool("s1", "power", {"action": "shutdown"})
    assert out["action"] == "confirm" and calls == []

    out = R.resolve_confirm("s1", out["confirm"]["id"], True)
    assert calls == [("power", {"action": "shutdown"})]
    assert out["reply"] == "power done"


def test_wrong_confirm_id_is_rejected(monkeypatch):
    calls = _fake_run(monkeypatch)
    R.call_tool("s1", "power", {"action": "restart"})
    out = R.resolve_confirm("s1", "not-the-id", True)
    assert out["action"] == "noop" and calls == []


def test_confirmation_is_per_session(monkeypatch):
    calls = _fake_run(monkeypatch)
    out = R.call_tool("s1", "power", {"action": "restart"})
    R.resolve_confirm("someone-else", out["confirm"]["id"], True)
    assert calls == []


def test_saying_haan_confirms_and_nahi_cancels(monkeypatch):
    calls = _fake_run(monkeypatch)
    R.call_tool("s1", "close_app", {"app": "notepad"})
    assert R.route("haan", session="s1")["reply"] == "close_app done"

    R.call_tool("s1", "close_app", {"app": "notepad"})
    assert R.route("nahi", session="s1")["action"] == "cancelled"
    assert len(calls) == 1


def test_agent_confirmation_is_recorded_in_history(monkeypatch):
    _fake_run(monkeypatch)
    memory.push_message("user", "pc band kar do")
    out = R._ask_confirm("s1", "power", {"action": "shutdown"}, "PC shutdown kar doon?", from_agent=True)
    R.resolve_confirm("s1", out["confirm"]["id"], False)
    last = memory.recent_messages()[-1]
    assert last["role"] == "assistant" and "cancelled by the user" in last["content"]


def test_fast_path_confirmation_does_not_touch_history(monkeypatch):
    _fake_run(monkeypatch)
    out = R.call_tool("s1", "power", {"action": "sleep"})
    R.resolve_confirm("s1", out["confirm"]["id"], True)
    assert memory.recent_messages() == []
