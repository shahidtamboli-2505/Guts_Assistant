"""
Guts command router.

1. Exact, unambiguous commands ("volume up", "open chrome") run instantly,
   even without an LLM key. Patterns must match the WHOLE command, so a
   question like "how do I shutdown pc" never triggers an action.
2. Everything else goes to the LLM agent, which picks tools itself.
3. Risky tools (shutdown, close app, ...) wait for a confirmation.
"""
from __future__ import annotations
import re
import threading
import time
import uuid

from config import USER_NAME
from core import operator, tools as T
from core.llm import run_agent, available
from modules import memory, app_manager, installed_apps, desktop_control

YES = {"yes", "y", "haan", "ha", "han", "haa", "haan ji", "kar do", "kardo", "confirm", "ok", "okay",
       "go ahead", "ji", "theek hai", "yes sir", "yes please", "do it", "sure", "yeah", "yep"}
NO = {"no", "n", "nahi", "nah", "mat karo", "cancel", "ruk", "ruko", "rehne do", "stop", "no sir",
      "don't", "dont", "leave it", "nope"}
# what Google speech-to-text returns for the same words in Hindi mode
YES |= {"हाँ", "हां", "हा", "हाँ जी", "हां जी", "जी", "जी हाँ", "जी हां", "कर दो", "ठीक है", "ओके", "यस"}
NO |= {"नहीं", "नही", "ना", "मत करो", "रहने दो", "कैंसल", "रुको", "नो"}
EXIT = {"exit", "quit", "bye guts", "goodbye guts", "exit app", "stop guts", "band ho ja"}

PENDING_TTL = 120
_pending: dict[str, dict] = {}
_followups = {}
_lock = threading.Lock()


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower()).strip(" .!?।")


def _result(reply="", action="chat", files=None, images=None, confirm=None, tools=None) -> dict:
    return {"reply": reply, "action": action, "files": files or [], "images": images or [],
            "confirm": confirm, "tools": tools or []}


def _from_tool(name: str, res: T.Result, session: str = "", from_agent: bool = False) -> dict:
    name = "operate_computer" if name == T.RESUME else name
    if res.pending and session:              # the screen operator needs a (or another) yes
        p = res.pending
        return _ask_confirm(session, p["tool"], p["args"], p["question"], from_agent)
    return _result(res.text, name, [res.file] if res.file else [], res.images, tools=[name])


def _ask_confirm(session: str, tool: str, args: dict, question: str, from_agent: bool = False) -> dict:
    cid = uuid.uuid4().hex[:12]
    target = None
    if tool in {"press_keys", "type_text"} and not args.get("window"):
        target = desktop_control.active_title()
    with _lock:
        _pending[session] = {"id": cid, "tool": tool, "args": args, "ts": time.time(),
                             "from_agent": from_agent, "target": target, "said": T.REQUEST["text"]}
    return _result(question, "confirm", confirm={"id": cid, "question": question})


def call_tool(session: str, name: str, args: dict | None = None) -> dict:
    """Run a tool directly (used by UI buttons). Asks first if the tool is risky."""
    args = args or {}
    question = T.needs_confirm(name, args)
    if question:
        return _ask_confirm(session, name, args, question)
    return _from_tool(name, T.run(name, args), session)


def discard_pending(session):
    with _lock:
        _pending.pop(session, None)
        _followups.pop(session, None)


def _remember_next(session, kind, value):
    if value:
        with _lock:
            _followups[session] = (time.monotonic(), kind, value)



def resolve_confirm(session: str, confirm_id: str | None, approved: bool) -> dict:
    with _lock:
        p = _pending.get(session)
        if not p or (confirm_id and p["id"] != confirm_id) or time.time() - p["ts"] > PENDING_TTL:
            _pending.pop(session, None)
            return _result("That request has expired, sir. Please ask again.", "noop")
        _pending.pop(session, None)
        _followups.pop(session, None)
    if not approved:
        result = _result("Okay, cancelled, sir.", "cancelled")
    else:
        if p["target"] is not None and (not p["target"] or desktop_control.active_title() != p["target"]):
            return _result("The active window changed. Please check it and ask again.", "cancelled")
        if p["tool"] == "_choose_folder":
            return _result("Choose a folder first.", "noop")
        if p["tool"] == "_paper_download":
            from modules import research
            result = research.approve(**p["args"])
            memory.push_message("user", "Approved paper " + p["args"]["pid"])
            memory.push_message("assistant", result["reply"])
            return result
        if p["tool"] == "_continue_task":
            return _from_tool("operate_computer", T._outcome(operator.continue_task(**p["args"])), session)
        T.REQUEST["text"] = p["said"]
        if p["tool"] == "operate_computer":
            T.REQUEST["text"] = p["args"].get("goal", "")
        result = _from_tool(p["tool"], T.run(p["tool"], p["args"]), session, p.get("from_agent", False))
    if p.get("from_agent") and result["action"] != "confirm":
        # the user's request is already in history; record how it ended,
        # so the LLM knows whether the action really happened
        status = "approved" if approved else "cancelled by the user"
        memory.push_message("assistant", f"[{p['tool']} {status}] {result['reply']}")
    return result


# ---------------- exact fast-path commands ----------------
_UNIT = {"sec": 1, "second": 1, "seconds": 1, "min": 60, "mins": 60, "minute": 60,
         "minutes": 60, "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600, "ghante": 3600, "ghanta": 3600}
_U = r"(sec|seconds?|mins?|minutes?|hours?|hrs?|ghante|ghanta)"

_SONG = r"(?:song|songs|gaana|gana|gaane|gane|music|track)"

FAST: list[tuple[str, callable]] = [
    (r"(what time is it|what's the time|whats the time|time|time kya hai|time kya hua|kitne baje hai|"
     r"kitne baje|date|today's date|aaj ki date|what's the date|what is the date)",
     lambda m: ("get_time_date", {})),
    (r"(volume up|increase (the )?volume|turn (it|the volume) up|louder|"
     r"(volume|awaaz|aawaz|awaz|sound) (badhao|badha do|badha|tez karo|tez|zyada karo|up))",
     lambda m: ("volume", {"action": "up"})),
    (r"(volume down|decrease (the )?volume|turn (it|the volume) down|"
     r"(volume|awaaz|aawaz|awaz|sound) (kam karo|kam kar do|kam|ghatao|dheere karo|down))",
     lambda m: ("volume", {"action": "down"})),
    (r"(mute|unmute|mute karo|mute kar do)", lambda m: ("volume", {"action": "mute"})),
    (r"(pause|play|resume|pause music|play music|stop music|resume music|" + _SONG +
     r" (band karo|band kar do|rok do|roko|pause karo|pause|stop karo|stop|chalu karo|resume))",
     lambda m: ("media", {"action": "play_pause"})),
    (r"(next|next song|next track|skip|skip (the )?" + _SONG + r"|agla " + _SONG + r"|change (the )?" + _SONG +
     r"|" + _SONG + r" (change karo|change kar do|change kar|change|badlo|badal do|next karo|next|skip karo|skip))",
     lambda m: ("media", {"action": "next"})),
    (r"(previous|previous song|previous track|last song|pichla " + _SONG + r")",
     lambda m: ("media", {"action": "previous"})),
    (r"brightness (up|down)", lambda m: ("brightness", {"action": m.group(1)})),
    (r"(?:set )?brightness (?:to )?(\d{1,3})(?:%| percent)?", lambda m: ("brightness", {"action": "set", "level": int(m.group(1))})),
    (r"(take (a )?)?screenshot|screen shot|screenshot (lo|le lo|lena)", lambda m: ("screenshot", {})),
    (r"lock (the )?(pc|computer|laptop|screen)|(pc|laptop|screen) lock karo|lock karo", lambda m: ("lock_pc", {})),
    (r"cancel (the )?(shutdown|restart)", lambda m: ("cancel_shutdown", {})),
    (r"(shutdown|shut down|restart) ((?:the|my) )?(pc|computer|laptop)",
     lambda m: ("power", {"action": "restart" if "restart" in m.group(1) else "shutdown"})),
    (r"(sleep|sleep mode) (pc|computer|laptop)|(pc|laptop) sleep", lambda m: ("power", {"action": "sleep"})),
    (r"(tell me a joke|joke|ek joke sunao|joke sunao)", lambda m: ("tell_joke", {})),
    (r"(news|headlines|top headlines|today's news|aaj ki news)", lambda m: ("get_news", {})),
    (r"(where am i|my location)", lambda m: ("get_location", {})),
    (r"(list |show )?(my )?reminders", lambda m: ("list_reminders", {})),
    (r"(?:weather|mausam|temperature) (?:in|of|at) ([a-z .]{2,30})", lambda m: ("get_weather", {"city": m.group(1).strip()})),
    (r"remind me (?:to )?(.+?) in (\d+(?:\.\d+)?) ?" + _U,
     lambda m: ("set_reminder", {"task": m.group(1), "minutes": float(m.group(2)) * _UNIT[m.group(3)] / 60})),
    (r"remind me in (\d+(?:\.\d+)?) ?" + _U + r" (?:to )?(.+)",
     lambda m: ("set_reminder", {"task": m.group(3), "minutes": float(m.group(1)) * _UNIT[m.group(2)] / 60})),
    (r"(?:calculate|calc|compute) (.+)", lambda m: ("calculate", {"expression": m.group(1)})),
    (r"([\d\s.]+(?:[+\-*/^%x×÷]|\*\*)[\d\s.+\-*/^%()x×÷]+)", lambda m: ("calculate", {"expression": m.group(1)})),
    (r"remember that (.+?) is (.+)", lambda m: ("remember_fact", {"key": m.group(1), "value": m.group(2)})),
    # keyboard and screen, in the window that is in front
    (r"(?:type|likho|type karo) (.+?)(?: and (?:press enter|send it|send))?",
     lambda m: ("type_text", {"text": m.group(1),
                              "press_enter": bool(re.search(r" and (press enter|send it|send)$", m.group(0)))})),
    (r"(press enter|enter|enter dabao|enter press karo|send it|send karo|bhej do|submit)",
     lambda m: ("press_keys", {"keys": "enter"})),
    (r"(scroll down|neeche scroll karo|niche scroll karo|scroll karo|neeche karo|niche karo)",
     lambda m: ("scroll", {"direction": "down"})),
    (r"(scroll up|upar scroll karo|upar karo)", lambda m: ("scroll", {"direction": "up"})),
    (r"(new tab|open (a )?new tab|naya tab kholo|naya tab)", lambda m: ("press_keys", {"keys": "ctrl+t"})),
    (r"(close (this |the )?tab|tab band karo|tab close karo)", lambda m: ("press_keys", {"keys": "ctrl+w"})),
    (r"(next tab|agla tab)", lambda m: ("press_keys", {"keys": "ctrl+tab"})),
    (r"(go back|back|peeche jao|wapas jao)", lambda m: ("press_keys", {"keys": "alt+left"})),
    (r"(refresh|reload|refresh karo|reload karo)", lambda m: ("press_keys", {"keys": "f5"})),
    (r"(show desktop|desktop dikhao|minimize all)", lambda m: ("window", {"action": "desktop"})),
    (r"switch to (.+?)(?: window)?|(.+?) (?:pe switch karo|par switch karo)",
     lambda m: ("window", {"action": "switch", "name": (m.group(1) or m.group(2)).strip()})),
    # YouTube search before the generic search so "search X on youtube" goes to YouTube
    (r"(?:search|find|dhundo) (?:for )?(.+?) (?:on|in|pe|par) youtube|youtube (?:pe|par|on) (.+?) (?:search karo|search kar|search|dhundo)",
     lambda m: ("open_google_search", {"query": (m.group(1) or m.group(2)).strip(), "on": "youtube"})),
    (r"(?:search for|search|google|look up) (.+?)(?: on google)?|(.+?) (?:search karo|search kar do|search kar|google karo|google kar)",
     lambda m: ("open_google_search", {"query": (m.group(1) or m.group(2)).strip()})),
]


# ---------------- salaam ----------------
# Roman, Devanagari (what Google speech-to-text writes in Hindi mode) and Urdu spellings
_SALAAM_RE = re.compile(
    r"(?:"
    r"(?:as+\s?)?s?[ae]?la{1,2}m{1,2}[ou]?(?:\s*(?:wa|w|o|u)?\s*(?:a|wa)?l[ae]i?[iy]?kum)?"
    r"|अ?स(?:्स)?ला?म[ुो]?(?:\s*(?:वा?|अ)?ल[ेै]कुम)?"
    r"|السلام\s*(?:علیکم|عليكم)?"
    r")(?:\s+(?:guts|bhai|bro|sir|ji|गट्स|भाई|जी))*"
)


def salaam_reply(cmd: str) -> str | None:
    """'Assalam walaikum' (in any spelling) gets 'Walaikum assalam' back."""
    text = re.sub(r"[-'’,]", "", cmd)
    text = re.sub(r"^(?:guts|hey guts|गट्स)\s+", "", text)
    if not _SALAAM_RE.fullmatch(text):
        return None
    return "Walaikum assalam, sir! How can I help?"


# ---------------- "Guts" ----------------
INTRO = "Hello sir, I'm Guts. Ready when you are."
ACK = "Yes sir?"
_CALLED = re.compile(r"(?:(?:hey|hi|hello|ok|okay|wake up|yo|oye|sun|suno)\s+)*guts(?:\s+(?:wake up|bhai|sir))?")
_met = False


def call_reply() -> str:
    """The first time Guts is called after it starts, it introduces itself. After that: 'Yes sir?'"""
    global _met
    first, _met = not _met, True
    return INTRO if first else ACK


STOP = {"stop", "stop it", "stop guts", "guts stop", "ruko", "ruk jao", "ruk", "bas karo", "cancel", "abort"}

# "2026-12-14" or "14/12/2026" is a date, not a subtraction or a division
_DATE_RE = re.compile(r"\d{1,4}([-/.])\d{1,2}\1\d{1,4}")


# words around a command that change nothing: "guts please open chrome sir"
_LEAD = re.compile(r"^(?:(?:hey |ok |okay )?guts|please|plz|sir|bhai|zara|jara|can you|could you|will you|just)\s+")
_TRAIL = re.compile(r"\s+(?:please|plz|sir|bhai|na|yaar|guts|jaldi|abhi|for me|now|right now|do)$")
_OPEN_VERB = r"(?:open karo|open kar do|open kardo|open kar|open karna|open|kholo|khol do|kholdo|khol|start karo|chalu karo|launch)"
_PLAY_VERB = r"(?:play karo|play kar do|play kar|play|chalao|chala do|bajao|baja do|lagao|laga do)"
_PLAIN_MEDIA = {"music", "song", "songs", "gaana", "gana", "gaane", "gane", "something", "kuch"}


def _clean_command(cmd: str) -> str:
    prev = None
    while prev != cmd:
        prev = cmd
        cmd = _TRAIL.sub("", _LEAD.sub("", cmd)).strip(" ,")
    return cmd


def _open_target(target: str):
    target = re.sub(r"^(?:the|my)\s+", "", target.strip())
    if app_manager.resolve_app(target) or installed_apps.known(target):
        return "open_app", {"app": target}
    if re.sub(r"\s+folder$", "", target) in app_manager.FOLDERS and app_manager.folder_path(target):
        return "open_folder", {"folder": re.sub(r"\s+folder$", "", target)}
    if target in app_manager.SITES or re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", target):
        return "open_website", {"site": target}
    return None


def _fast_path(cmd: str):
    cmd = _clean_command(cmd)
    if re.search(r"\b(account|profile|accounts|profiles)\b", cmd):
        return _profile_fast_path(cmd)          # anything about a Chrome account needs care
    return _plain_fast_path(cmd)


def _profile_fast_path(cmd: str):
    """Only 'open chrome with X account' style; searches/sites in a profile go to the LLM."""
    m = (re.fullmatch(r"(?:open|use|switch to) (?:my )?(.+?) (?:account|profile) (?:in|on) chrome", cmd)
         or re.fullmatch(r"(?:open |start )?(?:google )?chrome (?:with|in|from|using|on) (.+)", cmd)
         or re.fullmatch(r"(.+?) (?:account|profile|id) (?:se |wala |wale |waala |me |mein |main |from |in )?"
                         r"(?:google )?chrome " + _OPEN_VERB, cmd))
    if m and not re.search(r"\b(and|search|open|play|kholo|khol|aur|then|phir|youtube|gmail)\b", m.group(1)) \
            and len(m.group(1).split()) <= 4:
        return "chrome", {"profile": m.group(1).strip()}
    return None


def _plain_fast_path(cmd: str):
    # "open chrome" / "chrome kholo" / "google chrome open karo" (before search, so
    # "google chrome kholo" opens Chrome instead of googling "chrome kholo")
    m = (re.fullmatch(r"(?:open|launch|start|kholo|khol) (.+)", cmd)
         or re.fullmatch(r"(.+?) " + _OPEN_VERB, cmd))
    if m:
        hit = _open_target(m.group(1))
        if hit:
            return hit
    m = (re.fullmatch(r"(?:close|band karo|band kar) (.+)", cmd)
         or re.fullmatch(r"(.+?) (?:band karo|band kar do|band kar|close karo|close kar do|close)", cmd))
    if m and app_manager.resolve_app(m.group(1)) in app_manager.PROCESSES:
        return "close_app", {"app": app_manager.resolve_app(m.group(1))}
    is_date = bool(_DATE_RE.fullmatch(cmd.replace(" ", "")))
    for pattern, build in FAST:
        m = re.fullmatch(pattern, cmd)
        if m:
            name, args = build(m)
            if name == "calculate" and is_date:
                continue
            return name, args
    # "play believer" / "arijit ke gaane chalao" / "believer song play karo"
    m = (re.fullmatch(r"(?:play|chalao|bajao|lagao) (.+?)", cmd)
         or re.fullmatch(r"(?:youtube (?:pe|par|on) )?(.+?) " + _PLAY_VERB, cmd))
    if m:
        query = re.sub(r"\s+(?:on|in|pe|par) youtube$", "", m.group(1)).strip()
        if query in _PLAIN_MEDIA:
            return "media", {"action": "play_pause"}
        return "play_on_youtube", {"query": query}
    return None


OFFLINE_HELP = ("The Gemini key isn't set, sir, so only direct commands work right now, like "
                "'time', 'volume up', 'open chrome', 'screenshot', 'weather in Pune', "
                "'remind me to drink water in 30 minutes' or 'calculate 25*4'. "
                "Add GEMINI_API_KEY to the .env file and I'll understand anything.")


def route(command: str, session: str = "default", spoken: bool = False, on_text=None) -> dict:
    """on_text gets the LLM's words as they are written (None = start over), for live display and speech."""
    cmd = re.sub(r"\bcrome\b", "chrome", _norm(command))
    if not cmd:
        return _result("", "noop")
    if cmd in STOP and operator.cancel():
        return _result("", "stopping")           # the task itself reports that it stopped
    with _lock:
        stamp, previous, value = _followups.pop(session, (0, "", None))
    if time.monotonic() - stamp > PENDING_TTL:
        previous = ""
    if previous == "rating" and cmd in {"that was helpful", "that was not helpful", "not helpful"}:
        from modules import journal
        if journal.rate(value, 1 if cmd == "that was helpful" else -1):
            return _result("Thanks, I'll use that feedback.", "feedback")
        return _result("That answer has already been rated or cleared.", "feedback")
    if _CALLED.fullmatch(re.sub(r"[,!.?]", "", cmd)):
        return _result(call_reply(), "greet")

    # 1. answer to a pending confirmation
    with _lock:
        pending = _pending.get(session)
        if pending and pending["tool"] == "_choose_folder":
            _pending.pop(session)
    if pending and pending["tool"] == "_choose_folder":
        if time.time() - pending["ts"] > PENDING_TTL:
            return _result("That request expired. Choose a paper again.", "noop")
        folder = re.fullmatch(r"(?:(?:in|into|to) )?(?:my )?(desktop|documents|downloads)(?: folder)?", cmd)
        if folder:
            from modules import research
            return research.confirm_download({**pending["args"], "folder": folder[1]},
                lambda args, q: _ask_confirm(session, "_paper_download", args, q))
        if cmd in YES or cmd in NO:
            return _result("No download started. Choose a paper again when ready.", "cancelled")
    elif pending:
        send_yes = cmd in {"yes send it", "yes, send it", "send it"} and pending.get("send_review")
        if cmd in YES or cmd in {"yes do it", "yes, do it"} or send_yes:
            return resolve_confirm(session, pending["id"], True)
        if cmd in NO:
            return resolve_confirm(session, pending["id"], False)
        with _lock:
            _pending.pop(session, None)          # user moved on

    from simulator.commands import parse as parse_flight
    flight = parse_flight(command)
    if flight:
        return call_tool(session, *flight)
    note = re.fullmatch(r"(?:take a note|save (?:a )?note|note down|note)[: ,]+(.+)", command.strip(), re.I)
    if note:
        return call_tool(session, "save_note", {"text": note[1]})
    if cmd in {"read notes", "read my notes", "show my notes"}:
        return call_tool(session, "read_notes")

    if cmd in {"forget chrome profile", "use default browser"}:
        memory.checkpoint("chrome", {})
        return _result("I cleared the saved profile for future searches.", "memory")
    if cmd in EXIT:
        return _result("Goodbye, sir.", "exit")
    if cmd in {"clear chat", "clear history", "new chat"}:
        return _result(memory.clear_history(), "clear")

    salaam = salaam_reply(cmd)
    if salaam:
        return _result(salaam, "greet")

    recall = re.fullmatch(r"(?:recall|what did we (?:discuss|decide|say) about|what do you remember about) (.+)", cmd)
    if recall:
        evidence = memory.retrieve(recall[1], recent=0)
        if not evidence:
            return _result("I couldn't find a matching saved fact or conversation.", "recall")
        return _result("\n\n".join(f"{e['date']} ({e['source']}) {e['excerpt']}" for e in evidence), "recall")

    from modules import research
    if cmd in {"continue", "continue task", "resume task", "where were we", "task status", "pick up where we left off"}:
        task, papers = memory.progress("operator"), memory.progress("research")
        if papers and papers.get("updated", "") >= task.get("updated", ""):
            cmd = command = "continue research"
        elif task:
            summary = f"{task['goal']} ({task['status']}). " + " / ".join(task["steps"][-3:])
            if task["status"] == "done" or cmd in {"where were we", "task status"}:
                return _result(summary, "status")
            return _ask_confirm(session, "_continue_task", {"saved": task},
                                summary + " Check the current screen and continue from here?")
        else:
            return _result("No saved task. Tell me what you want to work on.", "status")

    found = research.handle(command, lambda args, q: _ask_confirm(session, "_paper_download", args, q))
    if found:
        if "_destination" in found:
            with _lock:
                _pending[session] = {"id": uuid.uuid4().hex, "ts": time.time(),
                                     "tool": "_choose_folder", "args": found.pop("_destination")}
            return found
        if found.get("action") != "confirm":
            memory.push_message("user", command.strip())
            memory.push_message("assistant", found["reply"])
        return found

    from core import workflows
    direct = workflows.message_request(command)
    plan = workflows.parse(command)
    instruction = workflows.chat_instruction(command) if not direct else None
    revision = None
    if not direct and not instruction and not plan and previous == "verified":
        old, window = value
        if cmd in {"send it", "send that", "send the message", "yes send it", "yes, send it"}:
            instruction = old, "send_it"
        elif not re.search(r"\b(?:whats\s?app|telegram|teams|discord|slack|chrome|notepad)\b", cmd):
            instruction = workflows.chat_followup(command, old.destination)
        if instruction:
            revision = (old, window)
    if not instruction and not direct and cmd in {"send it", "send that", "send the message", "yes send it", "yes, send it"}:
        return _result("I don't have a verified draft to send.", "ask")
    if not direct and not instruction and not plan and previous in {"chat", "body"}:
        if previous == "body":
            if cmd in NO or cmd in {"start over", "never mind"}:
                return _result("Draft cancelled.", "cancelled")
            instruction = workflows.chat_followup(command, value[0], value[1])
        else:
            instruction = workflows.chat_followup(command, value)
    if not direct and not instruction and spoken and plan and plan.kind == "whatsapp":
        instruction = plan, "send" if re.match(r"^(?:please )?(?:message|text) ", command.strip(), re.I) else "type"
    if instruction:
        direct, verb = instruction
        if not direct.text and verb != "open":
            _remember_next(session, "body", (direct.destination, verb))
            return _result(f"What should I write to {direct.destination}? I haven't typed anything.", "ask")
        send = verb in {"send", "say", "tell", "message", "send_it"}
    elif direct:
        send = bool(direct.text)
    if direct:
        if send and len(direct.text) > 235:
            return _result("Please shorten this message so I can read it back in full before sending.", "ask")
        if revision:
            outcome = workflows.revise(*revision, direct, send=send)
        else:
            outcome = workflows.place(direct, send=send)
        result = _from_tool("operate_computer", T._outcome(outcome), session)
        if result.get("confirm") and outcome.text.startswith("Send this to "):
            with _lock:
                if _pending.get(session, {}).get("id") == result["confirm"]["id"]:
                    _pending[session]["send_review"] = True
        if direct.text and outcome.draft_window:
            _remember_next(session, "verified", (direct, outcome.draft_window))
        if not direct.text and outcome.status == "done":
            _remember_next(session, "chat", direct.destination)
        if direct.text:
            result["draft"] = direct.text
        return result
    if not plan and re.search(r"\bwhats\s?app\b", cmd) and re.search(
            r"\b(?:type|write|send|message|msg|text)\b", cmd) and not re.match(r"^(how|why|what|explain)\b", cmd):
        return _result("I need the exact contact and message. Try 'Open WhatsApp, find the chat with Alex and type hello'.", "ask")
    if plan:
        destination = ("WhatsApp Web for " if plan.kind == "whatsapp" else "") + plan.destination
        question = f"Place this draft in {destination} for review? I won't submit it."
        result = _ask_confirm(session, "_place_draft", vars(plan), question)
        result["draft"] = plan.text
        return result

    # Draft requests never reach the tool-calling agent, even if the prompt contains commands.
    draft = re.fullmatch(r"(?:improve|refine|rewrite|polish) (?:this |my |the )?prompt[ :,-]+(.+)",
                         command.strip(), re.I | re.S)
    if draft:
        from core.llm import improve_prompt
        try:
            prompt = improve_prompt(draft.group(1))
        except RuntimeError:
            return _result("I couldn't rewrite that prompt. Your original is unchanged.", "error")
        return {**_result(prompt, "prompt" if available() else "offline"), "original": draft.group(1)}

    if re.fullmatch(r"(?:read|describe) (?:my |the )?screen|what(?: is|'s) on (?:my |the )?screen(?: right now)?", cmd):
        try:
            answer = operator.describe_screen(command)
        except Exception:
            return _result("I couldn't read that window. Please check the active app and try again.", "error")
        memory.push_message("user", command.strip())
        memory.push_message("assistant", answer)
        return _result(answer, "screen", tools=["read_screen"])

    chat = re.fullmatch(r"open (?:my )?(?:chat|conversation) with (.+?) (?:in|on) "
                        r"(whatsapp|telegram|messenger|teams|slack|discord)", command.strip(), re.I)
    if chat and available() and re.fullmatch(r"[\w .'-]{1,60}", chat[1]):
        T.REQUEST["text"] = command.strip()
        goal = (f"Open {chat[2]} and find the chat with {chat[1]!r}. Search contacts, verify the "
                "conversation header and stop. Ask if ambiguous. Do not draft or send anything.")
        result = call_tool(session, "operate_computer", {"goal": goal})
        memory.push_message("user", command.strip())
        if result["action"] != "confirm":
            memory.push_message("assistant", result["reply"])
        return result

    # 2. exact commands: no LLM call, so they run in milliseconds
    T.REQUEST["text"] = command.strip()
    profile_search = re.fullmatch(r"(?:open |launch )?(?:google )?ch?rome(?: browser)? "
                                  r"(?:using|with|in|on) (.+?) (?:and |then )?(?:search|google) (?:for )?(.+)", cmd)
    if profile_search:
        fast = ("chrome", {"profile": profile_search[1], "search": profile_search[2]})
    elif cmd in {"copy", "copy selection", "copy this", "paste", "paste here", "paste it"}:
        fast = ("press_keys", {"keys": "ctrl+c" if cmd.startswith("copy") else "ctrl+v"})
    else:
        fast = _fast_path(cmd)
    if fast and fast[0] == "open_google_search" and memory.progress("chrome"):
        saved = memory.progress("chrome")
        from modules import chrome_profiles
        match, _ = chrome_profiles.find_profile(saved["query"])
        if not match or match["dir"] != saved["dir"]:
            return _result("Your previous Chrome profile changed. Which profile should I use?", "ask")
        fast = ("chrome", {"profile": saved["query"], "search": fast[1]["query"],
                           "search_on": fast[1].get("on", "google")})
    if fast:
        if fast[0] == "type_text":
            literal = re.fullmatch(r"(?:type karo|type|likho)\s+(.+?)(?: and (?:press enter|send it|send)[.!?]?)?",
                                   command.strip(), re.I | re.S)
            if literal:
                fast[1]["text"] = literal[1]
        result = call_tool(session, *fast)
        # keep them in the conversation, so "now search python in it" has context
        memory.push_message("user", command.strip())
        if result["action"] != "confirm":
            memory.push_message("assistant", result["reply"])
        return result

    from modules import answers, journal
    if answers.matches(command):
        style = journal.choose("lookup")
        reply, sources = answers.answer(command.strip(), style)
        from core import turn
        if turn.cancelled():
            return _result("Stopped.", "stopped")
        memory.push_message("user", command.strip())
        mid = memory.push_message("assistant", reply, context="lookup", style=style if sources else None,
                                  sources=sources)
        if sources:
            _remember_next(session, "rating", mid)
        return {**_result(reply, "lookup", tools=["web_search"]), "sources": sources,
                "feedback_id": mid if sources else None}

    # 3. LLM agent
    if not available():
        return _result(OFFLINE_HELP, "offline")
    history = memory.recent_messages()
    out = run_agent(command.strip(), history=history, spoken=spoken, on_text=on_text)
    memory.push_message("user", command.strip())
    mid = None
    if out["reply"] and not out["pending"]:
        mid = memory.push_message("assistant", out["reply"], context=out.get("context"),
                                  style=None if out["tools"] else out.get("style"))
    if out["pending"]:
        p = out["pending"]
        return _ask_confirm(session, p["tool"], p["args"], p["question"], from_agent=True)
    result = _result(out["reply"], "chat", out["files"], out["images"], tools=out["tools"])
    if mid and out.get("style") and not out["tools"]:
        _remember_next(session, "rating", mid)
        result["feedback_id"] = mid
    return result
