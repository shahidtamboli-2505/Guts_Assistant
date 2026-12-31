from types import SimpleNamespace as N
from jarvis import runtime


def test_ptt_without_device(monkeypatch):
    messages = []
    agent = runtime.Assistant(lambda *a: messages.append(a))
    monkeypatch.setattr(agent.rec, "decode", lambda data: "Jarvis start a jump")
    calls = []
    monkeypatch.setattr(agent, "submit", calls.append)
    agent._decode(b"x", 0)
    assert calls == ["Jarvis start a jump"]
    assert runtime.normalise(calls[0]) == "start a jump"
    agent.generation = 2
    agent._decode(b"x", 0)
    assert len(calls) == 1


def test_voice_approval_spoken(monkeypatch):
    said = []
    agent = runtime.Assistant(lambda *a: None)
    monkeypatch.setattr(runtime.voice, "speak", lambda t, **kw: said.append(t))
    agent.busy.acquire()
    agent._answer("shut down my pc", 0)
    assert agent.pending and "yes or no" in said[-1]
    agent.busy.acquire()
    agent._answer("no", 0)
    assert not agent.pending


def test_interrupt_by_voice(monkeypatch):
    agent = runtime.Assistant(lambda *a: None)
    agent.armed.set()
    rec = N(AcceptWaveform=lambda _:True, Result=lambda:'{"result":[{"word":"stop","conf":1}]}')
    monkeypatch.setattr(agent.rec, "grammar", lambda:rec)
    monkeypatch.setattr(runtime.voice, "is_busy", lambda: True)
    stopped = []
    monkeypatch.setattr(runtime.voice, "interrupt", lambda: stopped.append(True))
    agent._listen(N(read=lambda t:b"audio", flush=agent.armed.clear), None, 0)
    assert stopped
