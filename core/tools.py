"""
Guts tool registry.

Every action Guts can take on the PC is a Tool. The LLM sees the JSON
schemas and picks a tool (function calling). Tools marked `confirm`
never run straight away: the user must press Confirm (or say "haan").
"""
from __future__ import annotations
import json
from contextvars import ContextVar
from core import turn
from dataclasses import dataclass, field
from typing import Callable

from modules import (
    time_date, weather, news, location, reminder, calculator, entertainment,
    volume_control, media_control, app_manager, web_search, windows_control, memory,
    chrome_profiles,
)
try:
    from modules import brightness_control
    _HAS_BRIGHT = True
except Exception:
    _HAS_BRIGHT = False


class Request:
    """Keep the utterance local to the current caller, even across concurrent sessions."""
    text = ContextVar("utterance", default="")

    def __getitem__(self, key):
        return self.text.get()

    def __setitem__(self, key, value):
        self.text.set(value)


REQUEST = Request()


@dataclass
class Result:
    text: str
    file: str | None = None
    images: list[str] = field(default_factory=list)
    ok: bool = True
    pending: dict | None = None      # {"tool", "args", "question"}: needs a yes before going on


@dataclass
class Tool:
    name: str
    description: str
    params: dict
    fn: Callable[..., Result]
    confirm: Callable[[dict], str] | None = None   # returns the question to ask
    required: list[str] = field(default_factory=list)

    def schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": self.params,
                           "required": self.required}}}


TOOLS: dict[str, Tool] = {}


def tool(name, description, params=None, required=None, confirm=None):
    def deco(fn):
        TOOLS[name] = Tool(name, description, params or {}, fn, confirm, required or [])
        return fn
    return deco


def S(desc, **extra):
    return {"type": "string", "description": desc, **extra}


def I(desc, **extra):
    return {"type": "integer", "description": desc, **extra}


from simulator import commands as flight_commands

flight_commands.register(tool, Result, S, I)


@tool("save_note", "Save a short user-requested note locally.", {"text": S("Note body")}, ["text"])
def save_note(text):
    from modules import journal
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 2000:
        return Result("Please give me a note of up to 2000 characters.", ok=False)
    with journal.connection() as db:
        db.execute("CREATE TABLE IF NOT EXISTS notes(body TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP)")
        db.execute("INSERT INTO notes(body) VALUES(?)", (text.strip(),))
    return Result("Note saved.")


@tool("read_notes", "Read the user's last five local notes on request.")
def read_notes():
    from modules import journal
    with journal.connection() as db:
        db.execute("CREATE TABLE IF NOT EXISTS notes(body TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP)")
        rows = db.execute("SELECT body FROM notes ORDER BY rowid DESC LIMIT 5").fetchall()
    return Result("\n".join(row[0] for row in rows) or "No notes saved.")


# ---------------- info ----------------
@tool("get_time_date", "Current local time and date in India.")
def _t():
    return Result(f"It's {time_date.get_time()} on {time_date.get_date()}, sir.")


@tool("get_weather", "Current weather for a city.", {"city": S("City name")}, ["city"])
def _w(city):
    return Result(weather.get_weather(city))


@tool("get_news", "Latest news headlines, optionally about a topic.",
      {"topic": S("Optional topic, empty for top India headlines")})
def _n(topic=""):
    items = news.get_news(topic=topic or "")
    if not items:
        return Result("I couldn't get the news, sir. Please check NEWSAPI_KEY.", ok=False)
    return Result("Here are the headlines, sir:\n" + "\n".join(f"- {h}" for h in items))


@tool("get_location", "Approximate current location of this PC from its IP address.")
def _loc():
    return Result(location.get_location())


@tool("web_search", "Search the internet for current facts, prices, events or anything "
      "you are unsure about. Returns result snippets to read and summarise.",
      {"query": S("Search query")}, ["query"])
def _ws(query):
    res = web_search.quick_search(query)
    if not res:
        return Result("No search results, sir.", ok=False)
    return Result(json.dumps(res, ensure_ascii=False))


@tool("open_google_search", "Show Google or YouTube search results to the user in the browser.",
      {"query": S("Search query"), "on": S("Where to search", enum=["google", "youtube"])}, ["query"])
def _gs(query, on="google"):
    return Result(web_search.search_in_browser(query, on=on or "google"))


@tool("calculate", "Evaluate an arithmetic expression exactly, e.g. '(2+3)*4' or 'sqrt(81)'.",
      {"expression": S("Math expression")}, ["expression"])
def _calc(expression):
    return Result(calculator.calculate_from_text(expression))


@tool("tell_joke", "Tell a programming joke.")
def _joke():
    return Result(entertainment.tell_joke())


# ---------------- memory ----------------
@tool("remember_fact", "Save a fact about the user for future chats.",
      {"key": S("Short name, e.g. 'project deadline'"), "value": S("The fact")}, ["key", "value"])
def _rem(key, value):
    return Result(memory.remember(key, value))


@tool("forget_fact", "Delete a saved fact by its key.", {"key": S("Fact key")}, ["key"])
def _forget(key):
    return Result(memory.forget(key))


# ---------------- reminders ----------------
@tool("set_reminder", "Remind the user about something after a delay.",
      {"task": S("What to remind"), "minutes": {"type": "number", "description": "Delay in minutes"}},
      ["task", "minutes"])
def _setrem(task, minutes):
    return Result(reminder.set_reminder(task, int(float(minutes) * 60)))


@tool("list_reminders", "List pending reminders.")
def _listrem():
    items = reminder.list_reminders()
    if not items:
        return Result("You have no pending reminders, sir.")
    return Result("Your reminders, sir:\n" + "\n".join(f"- {r['task']} (in {r['in']})" for r in items))


@tool("cancel_reminders", "Cancel all pending reminders.",
      confirm=lambda a: "Shall I cancel all your reminders, sir?")
def _cancelrem():
    return Result(reminder.cancel_all())


# ---------------- apps & web ----------------
_APP_LIST = ", ".join(sorted(app_manager.APPS))


@tool("open_app", f"Open any app installed on this PC, by name: {_APP_LIST}, or any other.",
      {"app": S("App name")}, ["app"])
def _open(app):
    text = app_manager.open_app(app)
    return Result(text, ok=text.startswith("Opening"))


@tool("open_folder", "Open one of the user's folders in File Explorer.",
      {"folder": S("Which folder", enum=sorted(app_manager.FOLDERS))}, ["folder"])
def _folder(folder):
    if not app_manager.folder_path(folder):
        return Result(f"I couldn't find the {folder} folder, sir.", ok=False)
    return Result(app_manager.open_anything(folder))


# ---------------- operating the screen ----------------
@tool("operate_computer", "Use the PC like a person until a goal is reached: looks at the screen, "
      "opens apps and sites, clicks, types, searches, scrolls, picks results, fills forms, changes "
      "settings, reads what is on the screen. For anything that needs looking or clicking.",
      {"goal": S("The complete goal with every detail the user gave, in English, e.g. 'Open YouTube, "
                 "search for lofi music and play the first video'")}, ["goal"])
def _operate(goal):
    from core import operator
    return _outcome(operator.operate(goal, REQUEST["text"]))


def _outcome(out) -> Result:
    if out.status == "confirm":
        return Result(out.text, pending={"tool": RESUME, "args": {"run_id": out.run_id}, "question": out.text})
    return Result(out.text, ok=out.status == "done")


RESUME = "_operator_resume"          # internal: runs after the user said yes, never offered to the LLM


@tool("close_app", "Close a running desktop app (unsaved work may be lost).",
      {"app": S("App name", enum=sorted(app_manager.PROCESSES))}, ["app"],
      confirm=lambda a: f"Shall I close {a.get('app', '').title()}, sir? Unsaved work may be lost.")
def _close(app):
    return Result(app_manager.close_app(app))


@tool("open_website", "Open a website in the browser. Use a known name "
      f"({', '.join(sorted(app_manager.SITES))}) or a domain like 'example.com'.",
      {"site": S("Site name or domain")}, ["site"])
def _site(site):
    return Result(app_manager.open_website(site))


_PROFILES = chrome_profiles.profile_names()


@tool("chrome", "Open Google Chrome, optionally in one of the user's Chrome profiles "
      "(accounts), and optionally open a website or search Google or YouTube in it. Use this "
      "whenever the user mentions a Chrome account or profile. "
      + (f"Profiles on this PC: {', '.join(_PROFILES)}." if _PROFILES else ""),
      {"profile": S("Which profile/account, in the user's OWN words (e.g. 'demoacct', 'college', "
                    "'alex doe', 'pehla'). Do not swap in a different name you guessed; "
                    "Guts matches it and asks if it is unclear. 'first'/'pehla' means Chrome's "
                    "first profile. Empty for the last used profile."),
       "site": S("Website to open: a known name like youtube or gmail, or a domain"),
       "search": S("Text to search for"),
       "search_on": S("Where to search", enum=["google", "youtube"])})
def _chrome(profile="", site="", search="", search_on="google"):
    text = chrome_profiles.open_chrome(profile, site, search, search_on or "google", said=REQUEST["text"])
    if profile and text.startswith(("Opening", "Searching")):
        picked, _ = chrome_profiles.find_profile(profile)
        if picked:
            memory.checkpoint("chrome", {"query": profile, "dir": picked["dir"]})
    # a question back to the user ends the turn (and keeps profile emails away from the LLM)
    asking = text.endswith("Which one?") or text.startswith("I couldn't find")
    return Result(text, ok=not asking)


@tool("play_on_youtube", "Play a song or video on YouTube.", {"query": S("Song or video")}, ["query"])
def _yt(query):
    return Result(entertainment.play_song(query))


# ---------------- media / system ----------------
@tool("volume", "Change system volume.",
      {"action": S("up, down or mute", enum=["up", "down", "mute"])}, ["action"])
def _vol(action):
    fn = {"up": volume_control.volume_up, "down": volume_control.volume_down,
          "mute": volume_control.volume_mute}[action]
    return Result(fn())


@tool("media", "Control music/video playback.",
      {"action": S("play_pause, next or previous", enum=["play_pause", "next", "previous"])}, ["action"])
def _media(action):
    fn = {"play_pause": media_control.pause_play, "next": media_control.next_track,
          "previous": media_control.prev_track}[action]
    return Result(fn())


@tool("brightness", "Set or change screen brightness.",
      {"action": S("up, down or set", enum=["up", "down", "set"]),
       "level": I("0-100, only for set")}, ["action"])
def _bright(action, level=None):
    if not _HAS_BRIGHT:
        return Result("Brightness control isn't available, sir.", ok=False)
    if action == "up":
        return Result(brightness_control.brightness_up())
    if action == "down":
        return Result(brightness_control.brightness_down())
    if level is None:
        return Result("What brightness level, sir? 0 to 100.", ok=False)
    return Result(brightness_control.set_brightness(int(level)))


@tool("screenshot", "Take a screenshot of the screen.")
def _shot():
    path = windows_control.screenshot()
    return Result("Screenshot taken, sir.", file=path)


@tool("lock_pc", "Lock the computer.")
def _lock():
    return Result(windows_control.lock_screen())


@tool("power", "Shut down, restart or sleep THIS computer. Only when the user clearly "
      "asks to do it now, never when they are asking how to do it.",
      {"action": S("shutdown, restart or sleep", enum=["shutdown", "restart", "sleep"])}, ["action"],
      confirm=lambda a: {"shutdown": "Shall I shut down the PC, sir?", "restart": "Shall I restart the PC, sir?",
                         "sleep": "Shall I put the PC to sleep, sir?"}.get(a.get("action"), "Are you sure, sir?"))
def _power(action):
    fn = {"shutdown": windows_control.shutdown, "restart": windows_control.restart,
          "sleep": windows_control.sleep_pc}[action]
    return Result(fn())


@tool("cancel_shutdown", "Cancel a scheduled shutdown or restart.")
def _cancel_sd():
    return Result(windows_control.cancel_shutdown())


# ---------------- keyboard, scrolling, windows ----------------
@tool("type_text", "Type text into any app or web page, like a person at the keyboard: a chat "
      "box (ChatGPT, WhatsApp Web), a search box, a document, a form. Give `window` (part of the "
      "window title, e.g. 'ChatGPT', 'YouTube', 'Notepad') to switch to that window first; it "
      "waits for a just-opened page. Set press_enter to send or submit.",
      {"text": S("Exact text to type"),
       "press_enter": {"type": "boolean", "description": "Press Enter after typing (send/submit)"},
       "window": S("Part of the target window's title; empty = the window in front")}, ["text"])
def _type_text(text, press_enter=False, window=""):
    from modules import desktop_control
    return Result(desktop_control.type_text(text, bool(press_enter), window or ""))


@tool("press_keys", "Press a key or shortcut in the window in front, e.g. enter, tab, escape, "
      "backspace, space, up, down, pageup, f5, ctrl+t (new tab), ctrl+w (close tab), "
      "ctrl+tab (next tab), ctrl+l (address bar), ctrl+a, ctrl+c, ctrl+v, ctrl+z, alt+tab, alt+left (back).",
      {"keys": S("Key or shortcut, e.g. 'enter' or 'ctrl+t'"), "times": I("How many times (default 1)")},
      ["keys"])
def _press(keys, times=1):
    from modules import desktop_control
    return Result(desktop_control.press_keys(keys, times or 1))


@tool("scroll", "Scroll the window in front up or down.",
      {"direction": S("up or down", enum=["up", "down"]), "amount": I("1-30, default 5")}, ["direction"])
def _scroll(direction, amount=5):
    from modules import desktop_control
    return Result(desktop_control.scroll(direction, amount or 5))


@tool("window", "Switch to, minimize or maximize a window by part of its title, or show the desktop.",
      {"action": S("switch, minimize, maximize or desktop",
                   enum=["switch", "minimize", "maximize", "desktop"]),
       "name": S("Part of the window title; empty = the window in front")}, ["action"])
def _window(action, name=""):
    from modules import desktop_control
    return Result(desktop_control.window_action(action, name or ""))


# ---------------- office & creative ----------------
@tool("type_in_word", "Type/paste text into the MS Word document that is already open.",
      {"text": S("Exact text to insert")}, ["text"])
def _type(text):
    from modules.word_automation import type_in_open_word
    return Result(type_in_open_word(text))


@tool("create_word_doc", "Write a full Word (.docx) document on a topic and save it.",
      {"topic": S("Document topic"),
       "length": S("short, medium or long", enum=["short", "medium", "long"])}, ["topic"])
def _doc(topic, length="medium"):
    from modules.word_automation import create_word_doc
    path = create_word_doc(topic, length=length)
    return Result(f"Your Word document on {topic} is ready, sir.", file=path)


@tool("create_ppt", "Make a PowerPoint (.pptx) presentation on a topic.",
      {"topic": S("Presentation topic"), "slides": I("Number of slides, 3-20 (default 8)")}, ["topic"])
def _ppt(topic, slides=8):
    from modules.ppt_generator import create_ppt
    path = create_ppt(topic, slide_count=slides or 8)
    return Result(f"Your presentation on {topic} is ready, sir.", file=path)


@tool("generate_image", "Generate an image from a text description.",
      {"prompt": S("Detailed image description in English")}, ["prompt"])
def _img(prompt):
    from modules.image_gen import generate_image
    paths = generate_image(prompt)
    if not paths:
        return Result("I couldn't generate the image, sir. Please check the Gemini key and image model access.", ok=False)
    return Result("Here's your image, sir.", images=paths)


# ---------------- execution ----------------
def schemas() -> list[dict]:
    return [t.schema() for t in TOOLS.values()]


# Tools that only read information and change nothing on the PC.
READ_ONLY = {"flight_status", "get_time_date", "get_weather", "get_news", "get_location", "web_search",
             "calculate", "tell_joke", "list_reminders"}


def _describe(name: str, args: dict) -> str:
    shown = ", ".join(f"{k}={str(v)[:60]!r}" for k, v in args.items())
    return f"{name}({shown})" if shown else name


def needs_confirm(name: str, args: dict, untrusted_context: bool = False) -> str | None:
    """
    Return the question to ask before running `name`, or None if it can run now.

    `untrusted_context` is True once the agent has read web content in this turn.
    A web page can carry hidden instructions ("open this site", "remember that ..."),
    so after a web search every tool that changes something needs a confirmation.
    """
    t = TOOLS.get(name)
    if t and t.confirm:
        return t.confirm(args)
    if t and untrusted_context and name not in READ_ONLY:
        return (f"After reading web results I was about to run {_describe(name, args)}. "
                "Did you ask for this, sir? Shall I go ahead?")
    if name == "lock_pc":
        return "Lock this computer now?"
    if name == "forget_fact":
        return f"Forget the saved fact about {args.get('key', 'this topic')}?"
    return _submission_check(name, args)


def _submission_check(name: str, args: dict) -> str | None:
    if name not in ("type_text", "press_keys"):
        return None
    from modules import desktop_control
    key = desktop_control._normalize_keys(str(args.get("keys", "")))
    if name == "press_keys" and key == "ctrl+v":
        return "Paste your clipboard into the active window? Check its input field first."
    if name == "press_keys" and key in ("delete", "ctrl+w", "alt+f4", "ctrl+shift+w"):
        return f"Press {key} in the active window? This could delete content or close it."
    if not (args.get("press_enter") if name == "type_text" else key in ("enter", "return", "ctrl+enter")):
        return None
    where = args.get("window") or desktop_control.active_title() or "the active window"
    if "whatsapp" in where.lower():
        if name == "type_text":
            return f'Send "{args.get("text", "")}" on WhatsApp, sir?'
        return "Send this WhatsApp message, sir?"
    if name == "type_text" and where.lower() in ("chatgpt", "gemini", "claude", "copilot"):
        return None
    if name == "type_text":
        return f'Submit "{args.get("text", "")}" in {where}?'
    return f"Press {key} in {where}? This can send a message or submit a form."


def run(name: str, args: dict | None = None) -> Result:
    if turn.cancelled():
        return Result("Stopped.", ok=False)
    if name == "_place_draft":
        from core import workflows
        return _outcome(workflows.place(workflows.Draft(**args)))
    if name == RESUME:
        from core import operator
        return _outcome(operator.resume((args or {}).get("run_id", "")))
    t = TOOLS.get(name)
    if not t:
        return Result(f"Unknown tool: {name}", ok=False)
    args = {k: v for k, v in (args or {}).items() if k in t.params}
    missing = [r for r in t.required if args.get(r) in (None, "")]
    if missing:
        return Result(f"I need {', '.join(missing)} for that, sir.", ok=False)
    try:
        return t.fn(**args)
    except Exception as e:
        print(f"[tool:{name}] error: {e}")
        return Result(f"{name} failed, sir: {e}", ok=False)
