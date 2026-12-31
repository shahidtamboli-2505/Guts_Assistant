"""Assemble speech fragments without turning silence into a desktop instruction."""
import re
import threading
import uuid

_END = re.compile(r"(?:^|[\s,]+)(?:hey )?(?:guts|gutts|gats)[, ]+(?:go ahead|finish command)[.!? ]*$", re.I)
_STOP = {"stop", "stop listening", "end conversation", "stop conversation",
         "stop guts", "go to sleep", "that's all", "thats all", "bas karo"}
_REVIEW = {"yes", "no", "cancel", "yes send it", "send it", "yes do it", "no don't", "haan", "nahi"}


# Additional quiet after the recognizer's first second of silence.
_UNFINISHED = re.compile(
    r"\b(?:and|then|and then|or|but|because|to|with|for|from|that|about|into|in|on|"
    r"um+|uh+|erm|like|wait|hold on|one second|let me think|aur|phir|ki|"
    r"open|find|search|type|write|send|saying|tell|type in that|the message|a message|"
    r"i want|i need|can you|could you|please|go to|guts)$", re.I)
_DICTATING = re.compile(r"\b(?:type|write|draft|text|message|whats\s?app|send|tell|saying)\b", re.I)


def quiet_delay(text):
    clean = text.strip(" ,.!?")
    if not clean or _UNFINISHED.search(clean):
        return None
    if re.search(r"\bsend it$", clean, re.I):
        return 1.1
    if _DICTATING.search(clean):
        return 3.2
    return 1.8 if re.match(r"^(open|launch|start|click|copy|paste)\b", clean, re.I) else 1.1


class Capture:
    def __init__(self, notify, manual=False):
        self.manual = manual
        self.notify = notify
        self.lock = threading.RLock()
        self.text = ""
        self.token = ""
        self.choice = ""
        self.review = False
        self.local = False
        self.missed = False

    def _display(self, text):
        self.text = text
        self.token = uuid.uuid4().hex if text else ""
        self.choice = ""
        self.notify({"text": text, "id": self.token, "local": self.local, "missed": self.missed})

    def reset(self):
        with self.lock:
            self.review = False
            self.local = False
            self.missed = False
            self._display("")

    def unrecognized(self):
        with self.lock:
            if self.text:
                self.missed = True
                self._display(self.text)

    def request(self, token, choice):
        with self.lock:
            if not token or self.token != token or self.choice or choice not in ("finish", "discard"):
                return False
            self.choice = choice
            return True

    def after_quiet(self, token):
        """Only commit the same complete, online transcript after measured silence."""
        with self.lock:
            if self.manual or self.missed or self.choice or not token or self.token != token or self.local or quiet_delay(self.text) is None:
                return "collect", ""
            text = self.text
            self.reset()
            return "commit", text

    def accept(self, fragment="", local=False):
        """Return (event, command). Only a commit may reach the router."""
        with self.lock:
            key = re.sub(r"[,!.?]", "", fragment.lower()).strip()
            if key in _STOP:
                self.reset()
                return "stop", ""
            if self.choice == "discard" or key in {"start over", "scratch that", "discard command"}:
                self.reset()
                return "discard", ""
            if local:
                self.local = True
            if self.review and not self.local and not self.text and key in _REVIEW:
                self.reset()
                return "commit", "no" if key == "no don't" else key
            finish = self.choice == "finish"
            if finish:
                fragment = ""
            elif self.text and key in {"go ahead", "finish command"}:
                finish, fragment = True, ""
            elif match := _END.search(fragment):
                finish, fragment = True, fragment[:match.start()]
            if self.text and re.match(r"^(?:no[, ]+)?(?:actually[, ]+|instead[, ]+|start over[, ]+)", fragment, re.I):
                fragment = re.sub(r"^(?:no[, ]+)?(?:actually[, ]+|instead[, ]+|start over[, ]+)", "", fragment, flags=re.I)
                self.text = ""
            combined = " ".join(filter(None, (self.text, fragment.strip())))
            if finish and combined and (not (self.local or self.missed) or self.choice == "finish"):
                self.reset()
                return "commit", combined
            if combined and combined != self.text:
                self._display(combined)
            return "collect", ""
