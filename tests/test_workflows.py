from core import workflows as w, operator
from modules import intent_router as router


def test_draft_review_and_cancel(monkeypatch):
    placed = []
    monkeypatch.setattr(w, "place", lambda d: placed.append(d) or operator.Outcome("done", "ok"))
    text = "Message Aditya Patil on WhatsApp: Hi, I am Alex Doe. Can you help?"
    draft = router.route(text, session="demo")
    assert draft["draft"] == "Hi, I am Alex Doe. Can you help?"
    router.resolve_confirm("demo", draft["confirm"]["id"], False)
    assert not placed
    draft = router.route(text, session="demo")
    router.resolve_confirm("demo", draft["confirm"]["id"], True)
    assert placed == [w.Draft("whatsapp", "Aditya Patil", draft["draft"])]


def test_dev_and_voice():
    assert "baseline" in w.parse("Claude Code: Build a churn model").text
    assert w.parse("Open Chrome browser, open new tab, search WhatsApp Web, then log in into that, then search this contact, search Aditya Patil, and type the message: Hello!").destination == "Aditya Patil"
