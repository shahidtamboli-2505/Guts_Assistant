"""
Lightweight persistent memory.
Facts the user asks Guts to remember, plus rolling chat history
so the LLM has continuity across sessions.
"""
import datetime
import math
import re
from collections import Counter
import json
import os
import threading

from config import MEMORY_FILE, HISTORY_FILE
from modules import journal

_lock = threading.Lock()
_ERROR_PREFIXES = ("LLM error", "No LLM key", "Bhai, LLM key", "Bhai, koi bhi LLM key")


def _load(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save(path, data):
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


# ---- Facts ----
def remember(key: str, value: str) -> str:
    key = key.strip().lower()
    with _lock:
        mem = _load(MEMORY_FILE, {})
        mem[key] = {"value": value.strip(),
                    "ts": datetime.datetime.now().isoformat(timespec="microseconds")}
        _save(MEMORY_FILE, mem)
    return f"Got it, sir. I'll remember that {key} is {value.strip()}."


def recall(key: str) -> str:
    item = _load(MEMORY_FILE, {}).get(key.strip().lower())
    if not item:
        return f"I don't have anything saved about {key}, sir."
    return f"{key}: {item['value']}"


def forget(key: str) -> str:
    key = key.strip().lower()
    with _lock:
        mem = _load(MEMORY_FILE, {})
        if key in mem:
            del mem[key]
            _save(MEMORY_FILE, mem)
            return f"Forgot {key}, sir."
    return f"I had nothing saved as {key}, sir."


def all_memory() -> dict:
    return _load(MEMORY_FILE, {})


def facts_for_prompt(limit: int = 40) -> str:
    mem = all_memory()
    if not mem:
        return ""
    items = sorted(mem.items(), key=lambda kv: kv[1].get("ts", ""))[-limit:]
    return "\n".join(f"- {k}: {v.get('value', '')}" for k, v in items
                     if not _PRIVATE.search(f"{k}: {v.get('value', '')}"))


# ---- Conversation history ----
def push_message(role: str, content: str, limit: int = 2000, **metadata):
    if role == "assistant" and content.startswith(_ERROR_PREFIXES):
        return                              # never feed errors back to the LLM
    with _lock:
        return journal.append(role, content, limit, **metadata)


def recent_messages(n: int = 12) -> list[dict]:
    hist = [m for m in journal.rows()
            if not (m.get("role") == "assistant" and m.get("content", "").startswith(_ERROR_PREFIXES))]
    out = [{"role": m["role"], "content": m["content"]} for m in hist[-n:]]
    while out and out[0]["role"] != "user":   # history must start with a user turn
        out.pop(0)
    return out


def clear_history() -> str:
    with _lock:
        journal.clear()
        if HISTORY_FILE.exists():
            _save(HISTORY_FILE, [])
        _save(_state_path(), {})
    return "Chat history cleared, sir."


# The active project and the search index are local to this Windows user.
# The index is rebuilt from the bounded journal, so clearing it leaves no orphan vectors.
def _state_path():
    return HISTORY_FILE.with_name("work_state.json")


def progress(key):
    return _load(_state_path(), {}).get(key, {})


def checkpoint(key, data):
    with _lock:
        state = _load(_state_path(), {})
        if data:
            state[key] = {**data, "updated": datetime.datetime.now().isoformat(timespec="microseconds")}
        else:
            state.pop(key, None)
        _save(_state_path(), state)


_STOP = set("a an the my your about from what we did do that those it this i me to with of in for "
            "and on or is are was were how tell can could you please remember recall earlier again "
            "our previous last discussed discuss chat guts sir".split())
_PRIVATE = re.compile(r"\b(password|passcode|otp|api[ _-]?key|secret|bearer|access token|pin code)\b|"
                      r"[\w.+-]+@[\w.-]+\.\w+|\b\d{12,}\b|^(?:type|likho|paste|remember that|forget) ", re.I)


def _terms(text):
    return [w for w in re.findall(r"[^\W_]+", text.casefold()) if len(w) > 1 and w not in _STOP]


def retrieve(query, limit=4, recent=12):
    """Rank prior turns and facts using BM25. Return only bounded, relevant excerpts."""
    terms = set(_terms(query))
    if not terms:
        return []
    rows = journal.rows()
    if recent:
        rows = rows[:-recent]
    docs = []
    for i, item in enumerate(rows):
        if item.get("role") != "user":
            continue
        body = item.get("content", "")
        if i + 1 < len(rows) and rows[i+1].get("role") == "assistant":
            body += "\nReply: " + rows[i+1].get("content", "")
        if not _PRIVATE.search(body):
            docs.append(("chat", item.get("ts", ""), body[:700]))
    for key, item in all_memory().items():
        body = f"{key}: {item.get('value', '')}"
        if not _PRIVATE.search(body):
            docs.append(("fact", item.get("ts", ""), body[:450]))
    task = progress("research")
    if task.get("papers"):
        for i, paper in enumerate(task["papers"], 1):
            body = (f"{task['topic']} paper {i} (arXiv {paper['id']}): {paper['title']}\n"
                    + paper.get("abstract", ""))
            if not _PRIVATE.search(body):
                docs.append(("arXiv abstract", task.get("updated", ""), body[:2050]))
    if not docs:
        return []
    counts = [Counter(_terms(body)) for _, _, body in docs]
    papers = re.search(r"\b(papers?|abstracts?|arxiv|studies)\b", query, re.I)
    if papers:
        terms.add("paper")
    avg = max(1, sum(sum(c.values()) for c in counts)/len(counts))
    df = Counter(w for c in counts for w in c if w in terms)
    scores = []
    for i, c in enumerate(counts):
        length = sum(c.values())
        score = sum(math.log(1 + (len(docs) - df[w] + .5)/(df[w] + .5)) *
                    (2.2*c[w])/(c[w] + 1.2*(.25 + .75*length/avg)) for w in terms.intersection(c))
        if papers and docs[i][0] == "arXiv abstract":
            score += 2
        if score:
            scores.append((score, docs[i][1], i))
    results, seen = [], set()
    for _, _, i in sorted(scores, reverse=True):
        kind, date, body = docs[i]
        if body.casefold() not in seen:
            seen.add(body.casefold())
            results.append({"source": kind, "date": date[:10], "excerpt": body})
        if len(results) >= limit:
            break
    return results


def work_summary():
    """Compact local drawer summary. No prompt text or profile addresses."""
    data = _load(_state_path(), {})
    research = data.get("research", {})
    operator = data.get("operator", {})
    if operator and operator.get("updated", "") > research.get("updated", ""):
        return f"Desktop task {operator['status']} \u00b7 {len(operator['steps'])} saved steps"
    if research:
        count = len(research.get("papers", []))
        saved = research.get("saved")
        stage = f"Last saved PDF {saved}" if saved else f"{count} papers found"
        return f"{research['topic']} \u00b7 {stage}"
    return ""
