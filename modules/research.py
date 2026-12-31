"""A resumable arXiv search. Never download from arbitrary model-supplied URLs."""
from __future__ import annotations
import os
import re
import struct
import tempfile
import threading
from pathlib import Path
from xml.etree import ElementTree

import requests

from config import OUTPUTS_DIR
from core import turn
from modules import app_manager, chrome_profiles, memory

_ID = re.compile(r"\d{4}\.\d{4,5}(?:v\d+)?")
_LIMIT = 40 * 1024 * 1024
_lock = threading.RLock()
_INDEX = {"first": 0, "second": 1, "third": 2, "one": 0, "two": 1, "three": 2,
          "1": 0, "2": 1, "3": 2}
_FOLDERS = ("downloads", "documents", "desktop")


def _check():
    if turn.cancelled():
        raise InterruptedError("Stopped")


def _chunks(url, ceiling, params=None):
    _check()
    with requests.Session() as client:
        client.trust_env = False
        with client.get(url, params=params, timeout=(5, 15), stream=True,
                        allow_redirects=False, headers={"User-Agent": "GutsDesktop/1.0"}) as response:
            if response.status_code != 200:
                raise ValueError(f"arXiv returned HTTP {response.status_code}")
            size = 0
            for chunk in response.iter_content(65536):
                _check()
                size += len(chunk)
                if size > ceiling:
                    raise ValueError("response exceeded the size limit")
                yield chunk


def search(topic):
    raw = b"".join(_chunks("https://export.arxiv.org/api/query", 2_000_000,
                          {"search_query": "all:" + topic, "max_results": 5, "sortBy": "relevance"}))
    if b"<!DOCTYPE" in raw.upper():
        raise ValueError("unexpected response")
    papers = []
    for entry in ElementTree.fromstring(raw).findall("{http://www.w3.org/2005/Atom}entry"):
        paper_id = entry.findtext("{*}id", "").strip().split("/")[-1]
        title = " ".join(entry.findtext("{*}title", "").split())[:200]
        if _ID.fullmatch(paper_id) and title:
            abstract = " ".join(entry.findtext("{*}summary", "").split())[:1800]
            papers.append({"id": paper_id, "title": title, "abstract": abstract})
    return papers[:3]


def _path(pid):
    if not _ID.fullmatch(pid):
        raise ValueError("invalid paper identifier")
    return OUTPUTS_DIR / f"arxiv-{pid}.pdf"


def _valid(path):
    if path.is_symlink() or not path.is_file() or not 10 <= path.stat().st_size <= _LIMIT:
        return False
    with path.open("rb") as f:
        if f.read(5) != b"%PDF-":
            return False
        f.seek(max(0, path.stat().st_size - 2048))
        return b"%%EOF" in f.read()


def download(pid):
    _check()
    path = _path(pid)
    if _valid(path):
        return path
    if path.exists() or path.is_symlink():
        raise FileExistsError
    # Stage outside the public outputs folder. Publish only a complete PDF.
    with tempfile.TemporaryDirectory(dir=OUTPUTS_DIR.parent) as tmp:
        part = Path(tmp) / "pending.pdf"
        with part.open("xb") as f:
            for block in _chunks(f"https://arxiv.org/pdf/{pid}", _LIMIT):
                f.write(block)
        if not _valid(part):
            raise ValueError("not a complete PDF")
        _check()
        os.link(part, path)  # exclusive, even if another process created the destination
    return path


def _copy_file(path):
    import win32clipboard as cb
    # CF_HDROP makes the file itself pasteable in Explorer.
    payload = struct.pack("<IiiII", 20, 0, 0, 0, 1) + (str(path.resolve()) + "\0\0").encode("utf-16le")
    cb.OpenClipboard()
    try:
        cb.EmptyClipboard()
        cb.SetClipboardData(cb.CF_HDROP, payload)
    finally:
        cb.CloseClipboard()


def _paste_file(path, folder):
    if folder not in _FOLDERS:
        raise ValueError("unknown destination")
    root = app_manager.folder_path(folder)
    if not root:
        raise ValueError("folder unavailable")
    dest = root / path.name
    with path.open("rb") as src, dest.open("xb") as out:
        try:
            while block := src.read(65536):
                _check()
                out.write(block)
            out.flush()
        except BaseException:
            out.close()
            dest.unlink(missing_ok=True)
            raise
    return dest


def _result(text, path=None):
    return {"reply": text, "action": "research", "tools": ["research"],
            "files": [str(path)] if path else []}


def _listing(state):
    lines = [f"{i}. {p['title']} [arXiv](https://arxiv.org/abs/{p['id']})"
             for i, p in enumerate(state["papers"], 1)]
    return _result(f"Results for {state['topic']}\n\n" + "\n".join(lines)
                   + "\n\nSay 'download paper 1' or choose another number.")


def _parse(text):
    text = re.sub(r"^(?:please |guts[, ]+)", "", text.strip(" .!?"), flags=re.I)
    prefix = re.match(r"^(?:open |launch |start )?(?:google )?ch?rome(?: browser)?"
                      r"(?:[, ]+(?:with|using|in|on|open|use|switch to) (?:my )?(.+?)(?: in chrome)?)?"
                      r"[, ]+(?:and then |and |then |n )?(?=search|find|look up|research)", text, re.I)
    profile = prefix[1] if prefix else ""
    text = text[prefix.end():] if prefix else text
    if not re.match(r"^(?:search|find|look up|research)\b", text, re.I):
        return None
    if not re.search(r"\b(?:research papers?|papers?|arxiv)\b", text, re.I):
        return None
    parts = re.split(r"[, ]+(?:and then |and |then |n )?(?=download\b|copy (?:it|the)|paste (?:it|the))", text, maxsplit=1, flags=re.I)
    topic = re.sub(r"^(?:search(?: for)?|find|look up)\s+", "", parts[0], flags=re.I)
    topic = re.sub(r"^(?:some |a |the )?(?:arxiv |research )?papers?(?: on| about| for| related to)?\s+|^arxiv(?: for)?\s+", "", topic, flags=re.I)
    topic = re.sub(r"\s+(?:research |arxiv )?papers?$", "", topic, flags=re.I).strip(" ,")
    return topic, profile or "", parts[1].lower() if len(parts) > 1 else "", bool(prefix)


def _save(state):
    _check()
    memory.checkpoint("research", state)


def _next(state, operations, ask):
    papers = state["papers"]
    index = state.get("selected", 0)
    pick = re.search(r"\b(first|second|third|one|two|three|\d+)\b", operations)
    if pick:
        index = _INDEX.get(pick[1], -1)
    if not 0 <= index < len(papers):
        return _result("Choose a paper number from the current results.")
    paper = papers[index]
    pid = paper["id"]
    path = _path(pid)
    if operations.startswith("download"):
        if state.get("saved") == pid and _valid(path) and not re.search(r"\b(copy|paste|desktop|downloads|documents)\b", operations):
            return _result("That paper is already in Files.", path)
        folder = re.search(r"\b(downloads|desktop|documents)\b", operations)
        args = {"pid": pid, "topic": state["topic"], "copy": bool(re.search(r"\bcopy\b", operations)),
                "folder": folder[1] if folder else ""}
        if not folder and re.search(r"\b(?:paste|in|to|into)\b", operations):
            question = _result(f"Where should I put {paper['title']}? Choose Desktop, Documents or Downloads.")
            question["_destination"] = args
            return question
        return confirm_download(args, ask)
    if operations.startswith("open"):
        _check()
        profile = memory.progress("chrome")
        if profile:
            match, _ = chrome_profiles.find_profile(profile["query"])
            if not match or match["dir"] != profile["dir"]:
                return _result("Your saved Chrome profile changed. Select it again first.")
        report = chrome_profiles.open_chrome(profile=profile.get("query", ""),
                                             site="https://arxiv.org/abs/" + pid)
        if report.startswith("Opening"):
            state["selected"] = index
            _save(state)
        return _result(report)
    if operations.startswith("copy") and "link" in operations:
        import pyperclip
        pyperclip.copy("https://arxiv.org/abs/" + pid)
        return _result("Copied the paper link.")
    if not _valid(path) or pid not in state.get("downloads", [state.get("saved")]):
        return _result(f"Paper {index+1} hasn't been downloaded. Say 'download paper {index+1}'.")
    if operations.startswith("copy") and operations.split()[-1] not in _FOLDERS:
        _copy_file(path)
        return _result("Copied the PDF. Paste it in Explorer with Ctrl+V.", path)
    return _place(state, path, operations.split()[-1])


def _place(state, path, folder):
    dest = _paste_file(path, folder)
    state["folder"] = folder
    _save(state)
    return _result(f"Saved a copy in {dest.parent.name}.", path)


def confirm_download(args, ask):
    state = memory.progress("research")
    papers = state.get("papers", [])
    for index, paper in enumerate(papers, 1):
        if state["topic"] == args["topic"] and paper["id"] == args["pid"]:
            extras = " and copy it to the clipboard" if args["copy"] else ""
            if args["folder"]:
                extras += " and save a copy in " + args["folder"].title()
            return ask(args, f"Download paper {index}, {paper['title']} ({paper['id']}), as a PDF{extras}?")
    return _result("Those results changed. Please select a paper again.")


def approve(pid, topic, copy=False, folder=""):
    with _lock:
        state = memory.progress("research")
        ids = [p["id"] for p in state.get("papers", [])]
        if topic != state.get("topic") or pid not in ids:
            return _result("Those results changed. Please select a paper again.")
        try:
            _check()
            path = download(pid)
            state["downloads"] = sorted(set(state.get("downloads", [])) | {pid})
            state.update(saved=pid, selected=ids.index(pid), folder="")
            _save(state)
        except (OSError, ValueError, requests.RequestException) as error:
            return _failure(error)
        try:
            if copy:
                _check()
                _copy_file(path)
            if folder:
                _check()
                return _place(state, path, folder)
        except Exception:
            return _result("The PDF is in Files, but the copy step didn't finish. No files were overwritten.", path)
        return _result("Saved the paper in Files." + (" Copied the PDF to your clipboard." if copy else ""), path)


def _failure(error):
    if isinstance(error, InterruptedError):
        return _result("Stopped.")
    if isinstance(error, FileExistsError):
        return _result("That file already exists. I left it untouched.")
    return _result("I couldn't complete that research step. Check the connection, file or destination and try again.")


def handle(text, ask):
    cmd = text.strip(" .!?").lower()
    plan = _parse(text)
    follow = re.fullmatch(r"(?:open|download|copy)(?: the)?(?: (?:first|second|third))? "
                          r"(?:paper|pdf|it|paper link|research paper|one)(?: (?:one|two|three|\d+))?"
                          r"(?:,? (?:and |then )?(?:copy|paste) (?:it|the pdf)){0,2}"
                          r"(?: (?:in|to|into) (?:downloads|desktop|documents))?|"
                          r"paste(?: the)? (?:it|paper|pdf) (?:in|into|to) (?:downloads|desktop|documents)", cmd)
    if cmd in {"download one", "open one", "copy one"}:
        return None
    if cmd in {"copy it", "open it", "download it"} and (not memory.progress("research") or
            memory.progress("operator").get("updated", "") > memory.progress("research").get("updated", "")):
        return None
    if not plan and not follow and cmd not in {"research status", "continue research", "show papers", "show results"}:
        return None
    with _lock:
        try:
            _check()
            state = memory.progress("research")
            if plan:
                topic, profile, operations, chrome = plan
                if not topic or len(topic) > 240 or topic.lower() in {"papers", "research papers", "research paper"}:
                    return _result("What topic should I search for?")
                saved = memory.progress("chrome")
                if not profile and saved:
                    profile = saved["query"]
                    chrome = True
                if profile:
                    found, choices = chrome_profiles.find_profile(profile)
                    if not found or choices or (profile == saved.get("query") and found["dir"] != saved["dir"]):
                        return _result("I couldn't identify a single Chrome profile. Repeat the request with its exact name.")
                if chrome and (not state.get("launched") or state.get("profile") != profile or _norm_topic(topic) != _norm_topic(state["topic"])):
                    report = chrome_profiles.open_chrome(profile=profile, search=topic + " research papers site:arxiv.org")
                    if report.startswith("Searching") and profile:
                        memory.checkpoint("chrome", {"query":profile, "dir":found["dir"]})
                    if not report.startswith("Searching"):
                        return _result(report)
                if _norm_topic(topic) != _norm_topic(state.get("topic", "")) or not state.get("papers"):
                    state = {"topic": topic, "profile": profile, "launched": chrome, "papers": []}
                    _save(state)
                    state["papers"] = search(topic)
                    _save(state)
                elif chrome:
                    state.update(profile=profile, launched=True)
                    _save(state)
                if not state["papers"]:
                    return _result("No matching arXiv papers found. Try a different topic.")
                if operations.startswith("download"):
                    result = _next(state, operations, ask)
                    if result.get("confirm") or "_destination" in result:
                        result["papers"] = [{"title": p["title"]} for p in state["papers"]]
                    return result
                return _listing(state)
            if not state.get("papers"):
                if follow and cmd in {"copy it", "open it", "download it"}:
                    return None
                if state.get("topic") and not follow:
                    return _result(f"No results saved yet. Retry with 'find papers on {state['topic']}'.")
                return _result("No saved results yet. Try 'find research papers on computer vision'.")
            if follow:
                return _next(state, cmd, ask)
            if cmd != "show papers" and cmd != "show results" and state.get("saved") and _valid(_path(state["saved"])):
                path = _path(state["saved"])
                note = " A copy was saved in " + state["folder"].title() + "." if state.get("folder") else ""
                return _result(f"Your PDF for {state['topic']} is in Files.{note} Say 'copy paper' to copy it.", path)
            return _listing(state)
        except Exception as error:
            return _failure(error)


def _norm_topic(text):
    return " ".join(text.casefold().split())
