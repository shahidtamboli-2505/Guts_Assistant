from types import SimpleNamespace

import pytest

from core import cursor, llm, turn
from modules import memory, research
from modules.intent_router import route, resolve_confirm


def test_retrieval_and_context(monkeypatch):
    memory.push_message("user", "Which architecture for my melanoma classifier?")
    memory.push_message("assistant", "Use EfficientNet.")
    memory.push_message("user", "melanoma password: hidden")
    for i in range(14):
        memory.push_message("user", f"recent chat {i}")
    assert len(memory.retrieve("melanoma")) == 1
    assert "EfficientNet" in route("recall melanoma")["reply"]
    seen = []
    monkeypatch.setattr(llm, "available", lambda: True)
    def complete(messages, **kwargs):
        seen.extend(messages)
        return SimpleNamespace(content="OK", tool_calls=[])
    monkeypatch.setattr(llm, "_complete", complete)
    llm.run_agent("continue melanoma classifier", history=memory.recent_messages())
    assert "EfficientNet" in seen[1]["content"] and "hidden" not in str(seen)
    assert seen[-1]["content"] == "continue melanoma classifier"
    memory.checkpoint("operator", {"goal": "look up melanoma"})
    memory.clear_history()
    assert not memory.retrieve("melanoma") and not memory.progress("operator")


def test_retrieval_forget():
    memory.remember("framework", "PyTorch")
    assert memory.retrieve("pytorch")[0]["source"] == "fact"
    memory.forget("framework")
    assert not memory.retrieve("pytorch")


@pytest.fixture
def papers(monkeypatch, tmp_path):
    trace = []
    monkeypatch.setattr(research, "OUTPUTS_DIR", tmp_path)
    def chunks(url, limit, params=None):
        trace.append(url)
        if params:
            yield b"""<feed xmlns="http://www.w3.org/2005/Atom">
              <entry><id>https://arxiv.org/abs/2301.12345v1</id><title>One</title></entry>
              <entry><id>https://arxiv.org/abs/2302.1234</id><title>Two</title><summary>Deep network pruning</summary></entry>
              <entry><id>bad</id><title>Bad ID</title></entry></feed>"""
        else:
            yield b"%PDF-1.7\n%%EOF"
    monkeypatch.setattr(research, "_chunks", chunks)
    monkeypatch.setattr(research.chrome_profiles, "find_profile", lambda q: ({"dir": "Default"}, []))
    monkeypatch.setattr(research.chrome_profiles, "open_chrome", lambda **kw: trace.append(kw) or "Searching")
    monkeypatch.setattr(research, "_copy_file", lambda p: trace.append(p.name))
    docs = tmp_path / "Documents"
    docs.mkdir()
    monkeypatch.setattr(research.app_manager, "folder_path", lambda name: docs)
    return trace


def test_chain_and_resume(papers, tmp_path):
    r = route("open chrome with my college account and search research papers on deep learning "
              "and download the first one and copy it to Documents")
    assert r["action"] == "confirm" and len(r["papers"]) == 2
    assert papers[0]["profile"] == "college account"
    assert memory.progress("research")["topic"] == "deep learning"
    assert len(papers) == 2
    done = resolve_confirm("default", r["confirm"]["id"], True)
    dest = tmp_path / "Documents" / "arxiv-2301.12345v1.pdf"
    assert dest.exists() and done["files"]
    assert "Files" in route("continue")["reply"]
    assert "untouched" in route("paste it into documents")["reply"]
    route("search deep learning research papers")
    assert len(papers) == 4
    q = route("download the second paper")
    assert "Two" in q["reply"]
    resolve_confirm("default", q["confirm"]["id"], False)
    assert len(papers) == 4


def test_changed_results_and_invalid_pdf(papers, monkeypatch, tmp_path):
    route("find papers on language models")
    q = route("download paper 2")
    memory.checkpoint("research", {})
    assert "changed" in resolve_confirm("default", q["confirm"]["id"], True)["reply"]
    monkeypatch.setattr(research, "_chunks", lambda *a: [b"<html>bad</html>"])
    with pytest.raises(ValueError):
        research.download("2301.1234")
    with pytest.raises(ValueError):
        research.download("../outside")
    assert not list(tmp_path.glob("*.pdf"))


def test_stop_and_ambiguity(papers, monkeypatch):
    monkeypatch.setattr(research.chrome_profiles, "find_profile", lambda q: (None, ["a", "b"]))
    assert "single" in route("open crome with college and search papers on AI")["reply"]
    with turn.running("test") as flag:
        flag.set()
        with pytest.raises(InterruptedError):
            research.download("2301.1234")
    assert not papers


def test_indicator_ownership_and_edges():
    c = cursor.Cursor()
    c.activity("mic", "Listen")
    c.activity("turn", "Think")
    c.activity("operator", "Act")
    assert c.label() == "Act"
    c.activity("operator", "")
    assert c.label() == "Think"
    c.activity("turn", "")
    assert c.label() == "Listen"
    c.activity("mic", "")
    assert not c.label() and not c.thread
    assert cursor.position(-1, 3, (-1920, 0, 0, 1080)) == (-63, 0)


def test_task_resume_requires_approval():
    memory.checkpoint("operator", {"goal": "inspect window", "status": "stopped", "steps": ["Opened editor"]})
    assert "Opened editor" in route("task status")["reply"]
    confirm = route("continue")["confirm"]
    memory.checkpoint("operator", {})
    assert "changed" in resolve_confirm("default", confirm["id"], True)["reply"]

def test_abstract_context_and_clear(papers):
    route("find papers on AI")
    refs = memory.retrieve("compare the papers")
    assert any("pruning" in r["excerpt"] and "2302.1234" in r["excerpt"] for r in refs)
    assert "2 papers" in memory.work_summary()
    memory.clear_history()
    assert not memory.work_summary() and not memory.retrieve("pruning")


def test_approved_download_is_reused(papers):
    q = route("open crome open college account in chrome n search AI research paper and download it")
    resolve_confirm("default", q["confirm"]["id"], True)
    assert "already" in route("download it")["reply"]
    assert len(papers) == 3
    assert "Saved" in route("copy paper to downloads")["reply"]


def test_old_excerpt_cannot_authorize_an_action(monkeypatch):
    memory.remember("architecture", "transformer")
    monkeypatch.setattr(llm, "available", lambda: True)
    call = SimpleNamespace(function=SimpleNamespace(name="chrome", arguments='{"search":"example"}'))
    message = SimpleNamespace(tool_calls=[call], model_dump=lambda **kw: {})
    monkeypatch.setattr(llm, "_complete", lambda *a, **kw: message)
    result = llm.run_agent("transformer architecture", history=[])
    assert result["pending"]["tool"] == "chrome"


def test_missing_destination_keeps_selection_until_approval(papers, tmp_path):
    route("find papers on reasoning")
    r = route("download the second paper and copy it then paste it")
    assert "Where" in r["reply"] and "_destination" not in r
    confirm = route("in my Documents folder")
    assert "Two" in confirm["reply"] and "Documents" in confirm["reply"]
    assert len(papers) == 1
    resolve_confirm("default", confirm["confirm"]["id"], True)
    assert (tmp_path / "Documents" / "arxiv-2302.1234.pdf").exists()
    assert len(papers) == 3
