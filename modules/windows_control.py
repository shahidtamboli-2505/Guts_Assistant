import os
import subprocess
import webbrowser
from difflib import get_close_matches
from core.voice import speak

SITE_MAP = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "wikipedia": "https://wikipedia.org",
    "chatgpt": "https://chat.openai.com",
    "chat gpt": "https://chat.openai.com",
    "openai": "https://openai.com",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "x": "https://x.com",
    "twitter": "https://x.com",
}

APP_MAP = {
    "notepad": "notepad",
    "calculator": "calc",
    "paint": "mspaint",
    "cmd": "cmd",
    "command prompt": "cmd",
    "powershell": "powershell",
    "explorer": "explorer",
    "file explorer": "explorer",
    "task manager": "taskmgr",
    "control panel": "control",
    "settings": "ms-settings:",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "google chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "vscode": "code",
    "vs code": "code",
    "spotify": "spotify",
}

APP_ID_MAP = {
    "whatsapp": "WhatsApp.WhatsApp",
}

def _safe_start(cmd: str) -> bool:
    try:
        if cmd.endswith(":"):
            os.startfile(cmd)
            return True
        if os.path.exists(cmd) and cmd.lower().endswith(".exe"):
            subprocess.Popen([cmd], close_fds=True)
            return True
        subprocess.Popen(cmd, shell=True, close_fds=True)
        return True
    except Exception:
        return False

def _open_app_by_id(app_id: str) -> bool:
    try:
        subprocess.Popen(f'explorer shell:AppsFolder\\{app_id}', shell=True)
        return True
    except Exception:
        return False

def _looks_like_domain(t: str) -> bool:
    t = (t or "").strip().lower()
    if " " in t:
        return False
    return "." in t

def _fuzzy_pick(name: str, keys: list[str]) -> str | None:
    name = (name or "").strip().lower()
    matches = get_close_matches(name, keys, n=1, cutoff=0.72)
    return matches[0] if matches else None

def open_anything(target: str):
    t = (target or "").strip().lower()
    if not t:
        speak("Tell me the app or website name.")
        return

    if t in SITE_MAP:
        webbrowser.open(SITE_MAP[t])
        speak(f"Opening {t}.")
        return

    if _looks_like_domain(t):
        url = t if t.startswith("http") else f"https://{t}"
        webbrowser.open(url)
        speak(f"Opening {t}.")
        return

    if t in APP_MAP:
        ok = _safe_start(APP_MAP[t])
        speak(f"Opening {t}." if ok else f"I couldn't open {t}.")
        return

    if t in APP_ID_MAP:
        ok = _open_app_by_id(APP_ID_MAP[t])
        speak(f"Opening {t}." if ok else f"I couldn't open {t}.")
        return

    site_key = _fuzzy_pick(t, list(SITE_MAP.keys()))
    if site_key:
        webbrowser.open(SITE_MAP[site_key])
        speak(f"Opening {site_key}.")
        return

    app_key = _fuzzy_pick(t, list(APP_MAP.keys()))
    if app_key:
        ok = _safe_start(APP_MAP[app_key])
        speak(f"Opening {app_key}." if ok else f"I couldn't open {app_key}.")
        return

    appid_key = _fuzzy_pick(t, list(APP_ID_MAP.keys()))
    if appid_key:
        ok = _open_app_by_id(APP_ID_MAP[appid_key])
        speak(f"Opening {appid_key}." if ok else f"I couldn't open {appid_key}.")
        return

    speak("I couldn't find that app. Opening a web search.")
    webbrowser.open(f"https://www.google.com/search?q={t}")
