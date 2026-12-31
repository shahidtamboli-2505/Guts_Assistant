"""
Safety rules for operating the screen, in plain code so no web page can talk its way past them.

The LLM decides HOW to do a task. These rules decide what needs the user's yes first:
sending, posting, paying, deleting, installing, signing out, and opening sites nobody mentioned.
Passwords and terminals are off limits completely.
"""
from __future__ import annotations
import re
from urllib.parse import urlparse

from core.screen import Element, Snapshot, is_address_bar
from modules.app_manager import SITES
from modules.desktop_control import _BLOCKED

_RISKY = re.compile(
    r"\b(send|post|publish|tweet|reply|submit|buy|purchase|pay|payment|place (your )?order|order now|"
    r"check ?out|book now|donate|transfer|withdraw|subscribe|unsubscribe|delete|remove|erase|discard|"
    r"empty|uninstall|install|sign ?out|log ?out|allow|grant|authori[sz]e|accept|agree|confirm|sign ?up|"
    r"create account|deactivate|block|unfriend|reset|format|shut ?down|restart|bhejo|hatao)\b", re.I)
_PEOPLE = re.compile(r"whatsapp|telegram|gmail|mail\.google|outlook|messenger|messages|discord|slack|teams|"
                     r"instagram|facebook|linkedin|twitter|\bx\.com|snapchat|reddit", re.I)
_AI_CHATS = re.compile(r"chatgpt|chat\.openai|gemini\.google|google gemini|claude\.ai|perplexity|copilot", re.I)
_SEARCH = re.compile(r"\b(search|find|filter|look up|dhundo)\b", re.I)
_TERMINAL_APPS = {"cmd", "powershell", "pwsh", "windowsterminal", "conhost", "openconsole", "wt", "mintty",
                  "wsl", "bash", "regedit", "mmc", "securityhealthsystray", "sechealthui", "consent"}
_KNOWN = {urlparse(u).hostname.removeprefix("www.") for u in SITES.values()}


def off_limits(snap: Snapshot) -> str | None:
    """Windows Guts never types, clicks or presses keys in."""
    # a web page ABOUT PowerShell is fine; the PowerShell window is not
    if snap.app in _TERMINAL_APPS or (not snap.is_browser and _BLOCKED.search(snap.title)):
        return "Terminals, the Run box and system security windows are off limits for safety."
    return None


def cannot_type(e: Element | None) -> str | None:
    if e and e.password:
        return "That is a password field. The user must type passwords themselves; ask them to."
    if e and re.search(r"\bterminal\b", e.name, re.I):
        return "That is a terminal. Guts never types into terminals."
    return None


def _place(snap: Snapshot) -> str:
    where = f"{snap.title} {snap.url} {snap.app}"
    m = _PEOPLE.search(where)
    if not m:
        return snap.app.title() or "this window"
    word = m.group(0).lower()
    return {"mail.google": "Gmail", "x.com": "X", "whatsapp": "WhatsApp", "linkedin": "LinkedIn"}.get(word, word.title())


def _is_ai_chat(snap: Snapshot) -> bool:
    # for a web page only the address counts: any page can call itself "ChatGPT" in its title
    if not snap.is_browser:
        return snap.app.lower() in {"chatgpt", "claude", "copilot", "gemini"}
    host = (urlparse(snap.url if "://" in snap.url else "//" + snap.url).hostname or "").lower()
    return host in {"chatgpt.com", "chat.openai.com", "gemini.google.com", "claude.ai",
                    "www.perplexity.ai", "perplexity.ai", "copilot.microsoft.com"}


def _is_people_app(snap: Snapshot) -> bool:
    return bool(_PEOPLE.search(f"{snap.title} {snap.url} {snap.app}")) and not _is_ai_chat(snap)


def ask_before_click(snap: Snapshot, e: Element | None, what: str = "", says_risky: bool = False) -> str | None:
    """Question to ask before a click, or None. `what` describes a click on a picture."""
    name = (e.name if e else "") or what
    m = _RISKY.search(name)
    if e and e.role in ("link", "item", "tab", "row", "tree item") and len(name.split()) > 4:
        m = None                                         # an article called "How to delete files"
    if m and m.group(0).lower() in ("send", "submit") and _is_ai_chat(snap):
        m = None                                         # a prompt to ChatGPT is not a message to a person
    if snap.app.lower() in {"systemsettings", "control", "msiexec", "appinstaller"}:
        return f'Use "{name}" in {snap.title}? This may change system settings.'
    if m or says_risky:
        return f'Shall I click "{name}" in {_place(snap)}, sir?'
    return None


def ask_before_enter(snap: Snapshot, e: Element | None, text: str = "") -> str | None:
    """Enter in a chat or mail box sends the message to a real person."""
    if e and e.role in ("button", "menu item", "link"):
        return ask_before_click(snap, e)
    if not _is_people_app(snap):
        return None
    if e and (is_address_bar(e) or _SEARCH.search(e.name)):
        return None
    return f'Send "{text}" on {_place(snap)}, sir?' if text else f"Send this on {_place(snap)}, sir?"


def ask_before_key(snap: Snapshot, keys: str) -> str | None:
    focused = next((e for e in snap.elements if e.focused), None)
    if keys in ("enter", "ctrl+enter", "space"):
        if keys == "space" and (not focused or focused.role not in ("button", "menu item")):
            return None
        return ask_before_enter(snap, focused)
    if keys == "delete" and not (focused and focused.role in ("edit", "document")):
        return f"Shall I delete what is selected in {_place(snap)}, sir?"
    return None


def as_domain(text: str) -> str:
    """'https://www.flipkart.com/x' -> 'flipkart.com'; '' when it is not an address."""
    t = (text or "").strip().lower()
    if " " in t or "." not in t:
        return ""
    host = urlparse(t if "://" in t else f"https://{t}").hostname or ""
    return host.removeprefix("www.") if re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}", host) else ""


def ask_before_site(address: str, said: str) -> str | None:
    """
    A page Guts is reading could try to send it somewhere else. Well-known sites and sites
    the user named are fine; anything else needs a yes.
    """
    domain = as_domain(address)
    if not domain or any(domain == k or domain.endswith("." + k) for k in _KNOWN):
        return None
    spoken = re.sub(r"[^a-z0-9.]", "", (said or "").lower())
    parts = domain.split(".")
    brand = parts[-3] if len(parts) > 2 and len(parts[-2]) <= 3 else parts[-2]      # irctc.co.in -> irctc
    if domain in spoken or (len(brand) > 3 and brand in spoken):
        return None
    return f"Shall I open {domain}, sir?"
