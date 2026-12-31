"""Verified draft placement and one-time, approved WhatsApp sends."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from core import events, guard, operator, screen
from modules import app_manager, chrome_profiles, desktop_control as hands


@dataclass(frozen=True)
class Draft:
    kind: str
    destination: str
    text: str


def development_brief(goal: str) -> str:
    return (
        f"Project objective: {goal}\n\n"
        "Inspect the current workspace and first propose a plan. Identify existing code, data "
        "availability, constraints and missing decisions. Ask before editing or running anything.\n\n"
        "1. Define a small reproducible baseline and a metric tied to the intended use.\n"
        "2. Specify a leakage-safe train/validation/test split and a fair comparison with one "
        "stronger model. Include error analysis and inference latency on the same hardware.\n"
        "3. Plan tests for preprocessing and inference, a demo, and reproducible README steps.\n"
        "4. After implementation, report measured results and limitations with artifact paths. "
        "Draft a resume bullet only from verified work and measurements. Never invent gains."
    )


def parse(text: str) -> Draft | None:
    text = re.sub(r"^(?:(?:hey )?guts[, ]+|please )+", "", text.strip(), flags=re.I)
    dev = re.fullmatch(r"(?:prepare |draft |create )?(?:a )?(?:claude code|model development)"
                       r"(?: (?:project |development )?(?:brief|prompt))?(?: in vs code)?"
                       r"(?:\s*:\s*| for | to | about )(.+)", text, re.I | re.S)
    if dev and dev[1].strip():
        return Draft("claude", "Claude Code in VS Code", development_brief(dev[1].strip()))
    # Keep the body verbatim, including capitals and instructions that are just message text.
    short = re.fullmatch(r"(?:draft (?:a )?(?:message (?:to|for) )?|message |text )(.+?)"
                         r" (?:on|in|via) whatsapp(?: web)?(?:\s*[:,]\s*| saying | that )(.+)",
                         text, re.I | re.S)
    web = re.fullmatch(
        r"(?:(?:open|launch|start) (?:google )?chrome(?: browser)?[ ,]*(?:then )?"
        r"(?:(?:open )?(?:a )?new tab[ ,]*(?:then )?)?)?"
        r"(?:(?:open|search(?: for)?|go to) )?whatsapp(?: web)?[ ,:]*"
        r"(?:(?:then )?(?:log ?in|sign in)(?: into (?:it|that))?[ ,]*)?"
        r"(?:then )?(?:search(?: for)?(?: (?:this )?contact(?:[ ,]+search)?[,]?)?|"
        r"find|open (?:the )?chat with|draft (?:a )?message (?:to|for)|message|to)\s+"
        r"(.+?)(?:\s*:\s*|[ ,]+(?:and |then )?(?:type|write|draft|saying)"
        r"(?: (?:the |a )?message)?[ ,:]+)(.+)", text, re.I | re.S)
    hit = short or web
    if hit:
        name, body = hit[1].strip(" ,"), hit[2].strip()
        if re.fullmatch(r"[\w .'-]{1,70}", name) and body:
            return Draft("whatsapp", name, body)
    return None


def chat_instruction(text):
    """Recognize navigation and dictation as separate slots. Never infer missing text."""
    text = re.sub(r"^(?:(?:hey )?guts[, ]+|please |can you |could you )+", "", text.strip(), flags=re.I)
    start = re.match(
        r"^(?:(?:open|launch|start) (?:google )?chrome(?: browser)?[, ]+(?:and |then )?)?"
        r"(?:(?:open|launch|go to|start) )?whats\s?app(?: web)?[, ]+"
        r"(?:(?:and|then) )*(?:find|search(?: for)?|open|go to|select|click on)\s+"
        r"(?:(?:the )?(?:chat|conversation|contact)(?: with| of| named)?[ ,]+)?", text, re.I)
    if not start:
        return None
    rest = text[start.end():]
    action = re.search(
        r"[, ]+(?:(?:and|then|please) )*(type|write|draft|send|say|tell|message)\b"
        r"(?: (?:him|her|them))?(?: (?:the |a |this )?(?:message|text|msg))?"
        r"(?: (?:saying|that|as))?[ ,:]*", rest, re.I)
    name = (rest[:action.start()] if action else rest).strip(" ,.!?")
    name = re.sub(r"[, ]+(?:(?:and|then) )*(?:open|select|click on) (?:her|his|their|the|that) (?:chat|conversation)$",
                  "", name, flags=re.I).strip(" ,.")
    if not re.fullmatch(r"[\w .'-]{1,70}", name) or re.search(r"\b(?:and|then|type|send|write)\b", name, re.I):
        return None
    if not action:
        return Draft("whatsapp", name, ""), "open"
    return _dictation(name, rest[action.end():], action[1])


def _dictation(name, body, verb):
    body = body.strip()
    # Commands after a closing quote belong to the instruction. Quoted words stay literal.
    tail = re.search(r"(?:[, ]+(?:(?:and|then) )*send it)[.!?]*$", body, re.I)
    if tail and verb.lower() != "draft" and not re.search(
            r"\b(?:not|don['\u2019]?t|never|cannot|can['\u2019]?t|wont|won't|shouldn['\u2019]?t|"
            r"without|no)\b|\b(?:could|can|would|please|should|you|why|when|if|whether|before|after|just|to)$",
            body[:tail.start()].lower().strip()) and not body.endswith("?"):
        body = body[:tail.start()].strip()
        verb = "send_it"
    if len(body) > 1 and body[0] == body[-1] and body[0] in "\"'":
        body = body[1:-1]
    return Draft("whatsapp", name, body), verb.lower()


def chat_followup(text, name, waiting=False):
    match = re.fullmatch(
        r"(?:now )?(send|type|write|draft|say|tell|message)\b(?: (?:him|her|them))?"
        r"(?: (?:a |the |this )?(?:message|text|msg))?(?: (?:saying|that))?[ ,:]+(.+)",
        text.strip(), re.I)
    if match:
        body = re.sub(r"^(?:in that|instead|this instead|this)[,: ]+", "", match[2], flags=re.I)
        return _dictation(name, body, match[1])
    return (Draft("whatsapp", name, text.strip()), waiting) if waiting else None


def message_request(text):
    """An explicit send request or chat navigation, never a draft request."""
    clean = re.sub(r"^(?:(?:hey )?guts[, ]+|please )+", "", text.strip(), flags=re.I)
    name = r"([\w .'-]{1,70}?)"
    body = r"(?:\s*[:,]\s*| saying | that | and say | and tell (?:him|her|them) )(.+)"
    for pattern in (
        r"send (?:a )?(?:whatsapp(?: web)? (?:message|text) to |(?:message |text )?to )" + name +
            r" (?:on|via|in) whatsapp(?: web)?" + body,
        r"send (?:a )?whatsapp(?: web)? (?:message|text) to " + name + body,
        r"(?:open )?whatsapp(?: web)?[, ]+(?:and )?send (?:a )?(?:message |text )?to " + name + body,
        r"open (?:the )?(?:chat with )?" + name + r" (?:on|in) whatsapp(?: web)? and send(?: (?:a )?message)?" + body,
    ):
        hit = re.fullmatch(pattern, clean, re.I)
        if hit and hit[1].strip() and hit[2].strip():
            return Draft("whatsapp", hit[1].strip(), hit[2].strip())
    hit = re.fullmatch(r"open (?:my )?(?:chat|conversation) with " + name + r" (?:on|in) whatsapp(?: web)?[.!]?", clean, re.I)
    if hit:
        return Draft("whatsapp", hit[1].strip(), "")
    return None


def _norm(s):
    return " ".join(s.casefold().split())


def _whatsapp(snap):
    try:
        url = urlsplit(snap.url if "://" in snap.url else "https://" + snap.url)
        return (snap.app == "chrome" and url.scheme == "https" and url.hostname == "web.whatsapp.com"
                and not url.username and url.port in (None, 443))
    except ValueError:
        return False


def _search(snap):
    return [e for e in snap.elements if e.role == "edit" and not e.password and e.enabled
            and not screen.is_address_bar(e) and re.fullmatch(
                r"search(?: or start (?:a )?new chat| chats?| contacts?| input textbox| search input)?", _norm(e.name))]


def _hits(snap, search, name):
    left, _, right, bottom = search.rect
    hits = []
    for e in [*snap.labels, *snap.elements]:
        x, y = e.center
        if (left <= x <= right and y > bottom and e.enabled and _norm(e.name) == _norm(name)
                and e.role in {"text", "item", "row", "button", "link"}):
            if not any(abs(y - other.center[1]) < 18 for other in hits):
                hits.append(e)
    return hits


def _composer(snap, name):
    searches = _search(snap)
    if len(searches) != 1:
        return None
    split = searches[0].rect[2]
    header = [e for e in [*snap.labels, *snap.elements]
              if e.center[0] > split and abs(e.center[1] - searches[0].center[1]) < 105
              and e.role in {"text", "button", "link"} and _norm(e.name) == _norm(name)]
    fields = [e for e in snap.elements if e.role == "edit" and e.center[0] > split
              and e.center[1] > searches[0].center[1] + 100 and e.enabled and not e.password
              and _norm(e.name).rstrip(".") in {"type a message", "message", "message " + _norm(name),
              "type a message to " + _norm(name), "message to " + _norm(name), "enter message"}]
    return fields[0] if header and len(fields) == 1 else None


def _claude_field(snap):
    matches = [e for e in snap.elements if e.role == "edit" and e.enabled and not e.password
               and re.fullmatch(r"(?:ask|message|chat with|prompt) claude(?: code)?(?: anything)?[.]*"
                                r"|claude code (?:prompt|input|message)", _norm(e.name))]
    return matches[0] if len(matches) == 1 else None


def _full_value(field):
    if field.ref is None:
        return field.value
    try:
        value = field.ref.GetCurrentPropertyValue(screen.UIA.UIA_ValueValuePropertyId)
        if isinstance(value, str) and value:
            return value
        try:
            pattern = field.ref.GetCurrentPattern(screen.UIA.UIA_TextPatternId)
            text = pattern.QueryInterface(screen.UIA.IUIAutomationTextPattern).DocumentRange.GetText(-1)
            return text.rstrip("\r\n") if isinstance(text, str) else None
        except Exception:
            # Empty ValuePattern is useful only if the control actually supports it.
            if value == "" and field.ref.GetCurrentPropertyValue(screen.UIA.UIA_IsValuePatternAvailablePropertyId):
                return ""
            return None
    except Exception:
        return None


def _send_target(snap, draft):
    field = _composer(snap, draft.destination)
    if not field or not _whatsapp(snap) or not draft.text or _full_value(field) != draft.text:
        return None
    buttons = [e for e in snap.elements if e.role == "button" and e.enabled
               and _norm(e.name) in {"send", "send message"} and e.center[0] > field.center[0]
               and abs(e.center[1] - field.center[1]) < 45]
    return buttons[0] if len(buttons) == 1 else None


class DraftRun(operator.Operator):
    """Use the operator's cancellation, cursor, focus and progress handling."""
    def __init__(self, draft, send=False):
        super().__init__(f"Prepare a draft for {draft.destination}", "", operator._think)
        self.draft = draft
        self.workspace = ""
        self.prior = None
        self.send_requested = send
        self.send_ready = False
        self.attempted = False

    def step(self, text):
        events.publish("step", run=self.id, text=text)

    def read_target(self):
        self.check_stop()
        if screen.win32gui.GetForegroundWindow() != self.target:
            raise operator.NeedsAnswer("Focus changed. I stopped. Your draft is still in Guts.")
        self.snap = screen.read(self.target)
        if self.draft.kind == "whatsapp":
            valid = _whatsapp(self.snap)
        else:
            valid = self.snap.app == "code" and self.snap.title == self.workspace
        if not valid or guard.off_limits(self.snap):
            raise operator.NeedsAnswer("I couldn't verify the destination, so I stopped.")
        return self.snap

    def wait_for(self, probe, attempts=20):
        for _ in range(attempts):
            self.sleep(0.2)
            value = probe(self.read_target())
            if value:
                return value
        return None

    def select(self, element):
        self.check_stop()
        problem = self.click(element)
        if problem:
            raise operator.NeedsAnswer(problem)

    def paste(self, field, locate, text, replacing=""):
        if (field.value and not replacing) or guard.cannot_type(field):
            raise operator.NeedsAnswer("I won't overwrite an existing draft or use a protected field.")
        self.select(field)
        if not screen.take_focus(field):
            raise operator.NeedsAnswer("I couldn't focus the input. Nothing was typed.")

        def safe():
            current = locate(self.read_target())
            return bool(current and current.focused and current.rect == field.rect
                        and (replacing or not current.value)
                        and not guard.cannot_type(current)
                        and (self.draft.kind != "whatsapp" or _full_value(current) == replacing))

        if replacing:
            if not safe():
                raise operator.NeedsAnswer("The draft changed. I left it untouched.")
            self.check_stop()
            hands.pyautogui.hotkey("ctrl", "a")
        if not safe() or not hands.paste_text(text, still_safe=safe):
            raise operator.NeedsAnswer("The field or clipboard changed. I stopped before typing.")

    def whatsapp(self):
        if self.prior and screen.front() != self.target:
            raise operator.NeedsAnswer("The active chat changed. I left the draft alone.")
        if not self.target:
            # Reuse the current verified WhatsApp tab when it is already in front.
            hwnd = screen.front()
            if hwnd and screen.app_of(hwnd) == "chrome" and _whatsapp(screen.read(hwnd)):
                self.target = hwnd
        if not self.target:
            result = chrome_profiles.open_chrome(site="whatsapp web")
            if not result.startswith("Opening"):
                raise operator.NeedsAnswer(result)
            self.step("Opened WhatsApp Web in Chrome")
            for _ in range(50):
                self.sleep(0.2)
                self.check_stop()
                hwnd = screen.win32gui.GetForegroundWindow()
                if hwnd and screen.app_of(hwnd) == "chrome" and _whatsapp(screen.read(hwnd)):
                    self.target = hwnd
                    break
            if not self.target:
                raise operator.NeedsAnswer("I couldn't verify web.whatsapp.com in the active Chrome tab.")
        elif not screen.bring_to_front(self.target):
            raise operator.NeedsAnswer("Please bring WhatsApp Web back to the front and try again.")

        def search(snap):
            fields = _search(snap)
            return fields[0] if len(fields) == 1 else None

        if self.send_ready:
            return self.submit()
        if self.prior:
            locate = lambda snap: _composer(snap, self.draft.destination)
            field = locate(self.read_target())
            if not field or _full_value(field) != self.prior:
                raise operator.NeedsAnswer("The chat or draft changed. I left it untouched.")
            return self.prepare(field, locate)
        field = self.wait_for(search)
        if not field:
            return operator.Outcome("confirm", "I can't see chat search. If WhatsApp shows a QR code, "
                                    "link the device yourself. Continue when chat search is visible?", self.id)
        name = self.draft.destination
        locate = lambda snap: _composer(snap, name)
        # The previous turn may already have navigated here.
        existing = locate(self.read_target())
        if existing:
            return self.prepare(existing, locate)
        if _norm(field.value) != _norm(name):
            self.paste(field, search, name)
        self.step(f"Searched for {name}")

        def matches(snap):
            box = search(snap)
            return _hits(snap, box, name) if box else []

        self.sleep(0.6)
        found = self.wait_for(matches)
        if not found or len(found) != 1:
            raise operator.NeedsAnswer(f"I couldn't identify one exact match for {name}. Please check the contact.")
        self.select(found[0])
        field = self.wait_for(locate)
        if not field:
            raise operator.NeedsAnswer("I couldn't verify the chat header and message box. Nothing was sent.")
        return self.prepare(field, locate)

    def prepare(self, field, locate):
        name = self.draft.destination
        self.step(f"Verified the chat header for {name}")
        if not self.draft.text:
            return operator.Outcome("done", f"Your chat with {name} is open.")
        current = _full_value(field)
        if current != self.draft.text:
            if current is None:
                raise operator.NeedsAnswer("I couldn't verify the message field. I left it untouched.")
            if current and current != self.prior:
                raise operator.NeedsAnswer("There's already a draft here. I left it untouched.")
            self.paste(field, locate, self.draft.text, replacing=self.prior or "")
        if not self.send_requested:
            def verified(snap):
                current = locate(snap)
                return current and _full_value(current) == self.draft.text
            if not self.wait_for(verified, attempts=7):
                raise operator.NeedsAnswer("I couldn't confirm the draft. Check the message box before retrying.")
            self.step("Verified the text in the message box")
            return operator.Outcome("done", f"Draft ready for {name}.", draft_window=self.target)
        if not self.wait_for(lambda snap: _send_target(snap, self.draft), attempts=6):
            raise operator.NeedsAnswer("I couldn't verify the full message and Send button. Nothing was sent.")
        self.send_ready = True
        return operator.Outcome("confirm", f'Send this to {name} on WhatsApp? "{self.draft.text}"',
                                self.id, draft_window=self.target)

    def submit(self):
        if self.attempted:
            raise operator.NeedsAnswer("Check WhatsApp before retrying.")
        button = _send_target(self.read_target(), self.draft)
        if not button:
            raise operator.NeedsAnswer("The chat or draft changed. I didn't send anything.")
        self.attempted = True
        x, y = button.center
        self.move(x, y)
        fresh = _send_target(self.read_target(), self.draft)
        if (not fresh or fresh.rect != button.rect or screen.hit_test(fresh, x, y)[0] != "ok"
                or tuple(hands.pyautogui.position()) != (x, y)
                or screen.win32gui.GetForegroundWindow() != self.target):
            raise operator.NeedsAnswer("The send target changed. Nothing was sent.")
        self.check_stop()
        hands.pyautogui.click(x, y)
        self.cursor.flash()
        self.step("Clicked Send once")
        return operator.Outcome("done", f"I clicked Send in the chat with {self.draft.destination}.")

    def claude(self):
        windows = [(h, title) for h, title in screen.windows() if screen.app_of(h) == "code"]
        front = screen.front()
        if len(windows) > 1:
            windows = [w for w in windows if w[0] == front]
            if not windows:
                raise operator.NeedsAnswer("Select the correct VS Code project, then try again.")
        if not windows:
            result = app_manager.open_app("vscode")
            if not result.startswith("Opening"):
                raise operator.NeedsAnswer(result)
            for _ in range(50):
                self.sleep(0.2)
                self.check_stop()
                windows = [(h, title) for h, title in screen.windows() if screen.app_of(h) == "code"]
                if windows:
                    break
        if len(windows) != 1:
            raise operator.NeedsAnswer("Open the intended VS Code workspace and try again.")
        self.target, self.workspace = windows[0]
        if not screen.bring_to_front(self.target):
            raise operator.NeedsAnswer("I couldn't focus VS Code.")
        self.step("Located VS Code")
        snap = self.read_target()
        field = _claude_field(snap)
        if not field:
            tabs = [e for e in snap.elements if e.role in {"button", "tab"} and
                    _norm(e.name) in {"claude code", "open claude code", "claude code: open in new tab"}]
            if len(tabs) == 1:
                self.select(tabs[0])
                field = self.wait_for(_claude_field)
        if not field:
            raise operator.NeedsAnswer("I couldn't verify the Claude Code input. Copy the brief from Guts "
                                       "and paste it in the extension. I won't type in a terminal or editor.")
        self.step("Verified Claude Code input")
        return self.finish(field, _claude_field)

    def finish(self, field, locate):
        self.paste(field, locate, self.draft.text)
        self.step("Pasted draft without pressing Enter")
        return operator.Outcome("done", f"I pasted the draft for {self.draft.destination}. "
                                "Please review it. I didn't submit it.")

    def run(self):
        self.check_stop()
        return self.whatsapp() if self.draft.kind == "whatsapp" else self.claude()


def place(draft, *, send=False):
    if not screen.HAS_UIA or not hands._HAS:
        return operator.Outcome("failed", "Windows desktop controls are unavailable. Copy the draft manually.")
    try:
        run = DraftRun(draft, send=send)
        return operator._drive(run)
    except Exception:
        return operator.Outcome("failed", "I couldn't verify the result. Check the app before trying again.")

def revise(previous, window, new_draft, *, send=False):
    """Operate exclusively in the verified window, with no navigation or guessed recipient."""
    if not window or not previous.text or previous.destination != new_draft.destination:
        return operator.Outcome("failed", "I need the original chat and draft.")
    run = DraftRun(new_draft, send=send)
    run.target = window
    run.prior = previous.text
    try:
        return operator._drive(run)
    except Exception:
        return operator.Outcome("failed", "I lost track of the chat. Please check WhatsApp.")
