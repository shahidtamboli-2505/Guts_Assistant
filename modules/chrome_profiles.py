"""
Chrome profiles: open Chrome in a chosen account, then a site or a search.

Profiles are read from Chrome's own 'Local State' file, so whatever accounts
are signed in on this PC can be picked by profile name, Google name, or part of
the email ("open chrome with my demoacct account and search python").

Safety: Chrome is started with an argument list (no shell). The profile folder
comes only from Chrome's own list, and URLs are built here or checked to be a
plain http(s) website address.
"""
from __future__ import annotations
import json
import os
import re
import subprocess
import urllib.parse
from pathlib import Path

from modules import app_manager

_USER_DATA = Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data"
LOCAL_STATE = _USER_DATA / "Local State"

_children: list = []

# words people wrap around a profile name: "my college wala account se"
_FILLER = {"my", "the", "a", "account", "accounts", "profile", "id", "wala", "wale", "waala", "waale",
           "vala", "wali", "se", "me", "mein", "main", "in", "from", "with", "using", "on", "of",
           "chrome", "google", "gmail", "mail", "email", "open", "kholo", "khol", "do", "karo",
           "kar", "sir", "please", "guts", "bhai", "browser", "ka", "ki", "ke", "pe", "par",
           "vale", "waali", "wali", "vaala", "mera", "meri", "mere", "apna", "apni", "wala",
           "andar", "usmein", "usme", "login", "window", "tab", "abhi", "ek"}
_ORDINALS = {"first": 1, "1st": 1, "pehla": 1, "pehle": 1, "pahla": 1, "pahle": 1, "pehli": 1,
             "pahli": 1, "second": 2, "2nd": 2, "dusra": 2, "dusre": 2, "doosra": 2, "dusri": 2,
             "third": 3, "3rd": 3, "teesra": 3, "teesre": 3, "tisra": 3, "teesri": 3}


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", (text or "").lower()) if t]


def list_profiles() -> list[dict]:
    """[{dir, name, gaia, email, label}] in Chrome's own order."""
    try:
        state = json.loads(LOCAL_STATE.read_text(encoding="utf-8"))
    except Exception:
        return []
    prof = state.get("profile", {})
    cache = prof.get("info_cache", {}) or {}
    order = [d for d in prof.get("profiles_order", []) if d in cache]
    order += [d for d in cache if d not in order]
    out = []
    for d in order:
        info = cache[d] or {}
        name = info.get("name") or d
        gaia = info.get("gaia_name") or info.get("gaia_given_name") or ""
        out.append({"dir": d, "name": name, "gaia": gaia,
                    "email": (info.get("user_name") or "").lower(),
                    "label": info.get("shortcut_name") or name})
    return out


def _score(query_tokens: list[str], query: str, p: dict) -> float:
    email_local, _, email_domain = p["email"].partition("@")
    # tie-break: "alex doe" fits several accounts named Alex Doe, but best
    # the one whose email is alexdoe...@
    compact = query.replace(" ", "")
    bonus = 5 if " " in query and len(compact) >= 6 and compact in email_local else 0
    fields = [p["name"].lower(), p["gaia"].lower(), p["label"].lower(), email_local, email_domain,
              p["email"], p["dir"].lower()]
    if query in fields:
        return 100 + bonus
    if len(query) >= 3 and query in p["email"]:
        return 80 + bonus
    if bonus:
        return 75 + bonus
    hay = set(_tokens(" ".join(fields)))
    hits = sum(1 for t in query_tokens if t in hay)
    if hits == len(query_tokens):
        return 60 + hits
    return 30 * hits / len(query_tokens)


def spoken_email(text: str) -> str | None:
    """'alex doe 321 at the rate example dot com' -> 'alexdoe321@example.com'.
    Words before the email in a sentence stay in the local part; email_match() copes."""
    t = (text or "").lower()
    t = re.sub(r"\s*(?:at the rate(?: of)?|at rate|@)\s*", "@", t)
    if "@" not in t:
        return None
    local, _, domain = t.partition("@")
    local = re.sub(r"[^a-z0-9._]", "", local)
    domain = re.sub(r"\s*(?:dot|\.)\s*", ".", domain.strip())
    m = re.match(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", domain)
    return f"{local}@{m.group(0)}" if local and m else None


def email_match(said: str, profiles: list[dict]) -> dict | None:
    """Profile whose email the user spoke, even inside a longer sentence."""
    email = spoken_email(said)
    if not email:
        return None
    hits = [p for p in profiles if p["email"] and email.endswith(p["email"])]
    return max(hits, key=lambda p: len(p["email"])) if hits else None


def find_profile(query: str) -> tuple[dict | None, list[dict]]:
    """
    Returns (profile, []) for a clear match, (None, candidates) when several fit
    equally well, and (None, []) when nothing fits.
    """
    profiles = list_profiles()
    hit = email_match(query, profiles)
    if hit:
        return hit, []
    toks = [t for t in _tokens(query) if t not in _FILLER]
    if not profiles or not toks:
        return None, []
    if len(toks) == 1 and toks[0] in _ORDINALS:
        i = _ORDINALS[toks[0]] - 1
        return (profiles[i], []) if i < len(profiles) else (None, [])
    if toks in (["default"], ["main"]):
        return next((p for p in profiles if p["dir"] == "Default"), profiles[0]), []
    q = " ".join(toks)
    scored = sorted(((_score(toks, q, p), p) for p in profiles), key=lambda x: -x[0])
    best = scored[0][0]
    if best < 30:
        return None, []
    top = [p for s, p in scored if s == best]
    return (top[0], []) if len(top) == 1 else (None, top)


def _chrome_exe() -> str | None:
    for target in app_manager.APPS["chrome"]:
        if os.path.isabs(target) and os.path.exists(target):
            return target
    return None


def build_url(site: str = "", search: str = "", search_on: str = "google") -> str | None:
    if search:
        q = urllib.parse.quote_plus(search.strip())
        if search_on == "youtube":
            return f"https://www.youtube.com/results?search_query={q}"
        return f"https://www.google.com/search?q={q}"
    s = (site or "").strip().lower()
    if not s:
        return None
    if s in app_manager.SITES:
        return app_manager.SITES[s]
    if app_manager._URL_RE.match(s):
        return s if s.startswith("http") else f"https://{s}"
    return None


def _describe(p: dict) -> str:
    return f"{p['label']} ({p['email']})" if p["email"] else p["label"]


def refine(query: str, choices: list[dict], said: str) -> dict | None:
    """
    The LLM often shortens the profile ("alex doe" -> "Alex"). Look in what the
    user actually said for a longer phrase around that word that picks exactly one.
    """
    hit = email_match(said, choices)
    if hit:
        return hit
    words = re.findall(r"[\w.@]+", (said or "").lower())
    key = set(_tokens(query))
    dirs = {c["dir"] for c in choices}
    for n in (4, 3, 2):
        for i in range(len(words) - n + 1):
            gram = words[i:i + n]
            if not key & set(gram):
                continue
            p, _ = find_profile(" ".join(gram))
            if p and p["dir"] in dirs:
                return p
    return None


def open_chrome(profile: str = "", site: str = "", search: str = "", search_on: str = "google",
                said: str = "") -> str:
    exe = _chrome_exe()
    if not exe:
        return "I couldn't find Google Chrome on this PC, sir."
    url = build_url(site, search, search_on)
    if site and not search and not url:
        return f"{site} doesn't look like a website address, sir."

    args = [exe]
    who = ""
    if profile:
        p, choices = find_profile(profile)
        if choices and said:
            p = refine(profile, choices, said)
            choices = [] if p else choices
        if choices:
            names = "; ".join(_describe(c) for c in choices[:6])
            return f"More than one Chrome profile matches {profile}, sir: {names}. Which one?"
        if not p:
            names = ", ".join(sorted({x['label'] for x in list_profiles()}))
            return f"I couldn't find a Chrome profile called {profile}, sir. Your profiles are: {names}."
        args.append(f"--profile-directory={p['dir']}")
        who = f" in your {p['label']} profile"
    if url:
        args.append(url)
    proc = subprocess.Popen(args, close_fds=True)
    # keep a reference while Chrome's launcher runs (avoids "still running" warnings)
    _children[:] = [c for c in _children if c.poll() is None] + [proc]

    if search:
        where = "YouTube" if search_on == "youtube" else "Google"
        return f"Searching {where} for {search}{who}, sir."
    if url:
        return f"Opening {site}{who}, sir."
    return f"Opening Chrome{who}, sir."


def profile_names() -> list[str]:
    """Short names for the tool description (no emails sent to the LLM)."""
    seen, out = set(), []
    for p in list_profiles():
        label = p["label"]
        if label.lower() not in seen:
            seen.add(label.lower())
            out.append(label)
    return out
