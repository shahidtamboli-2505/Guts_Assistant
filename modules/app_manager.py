"""
Open & close apps / websites on Windows.

Safety: only the apps below, apps in the Start menu, known sites and plain web addresses can
be opened, and only the apps below can be closed. User text never reaches a shell.
"""
import os
import re
import shutil
import webbrowser
from pathlib import Path

from modules import installed_apps

try:
    import psutil
    _HAS_PSUTIL = True
except Exception:
    _HAS_PSUTIL = False

_LOCAL = os.environ.get("LOCALAPPDATA", "")

# name -> list of candidate launch targets (first one that exists wins)
APPS = {
    "chrome":     [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                   r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"],
    "edge":       [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                   r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"],
    "firefox":    [r"C:\Program Files\Mozilla Firefox\firefox.exe"],
    "notepad":    ["notepad.exe"],
    "calculator": ["calc.exe"],
    "cmd":        ["cmd.exe"],
    "powershell": ["powershell.exe"],
    "word":       ["winword.exe"],
    "excel":      ["excel.exe"],
    "powerpoint": ["powerpnt.exe"],
    "vscode":     [os.path.join(_LOCAL, r"Programs\Microsoft VS Code\Code.exe"), "code.cmd"],
    "paint":      ["mspaint.exe"],
    "explorer":   ["explorer.exe"],
    "settings":   ["ms-settings:"],
    "task manager": ["taskmgr.exe"],
    "spotify":    [os.path.join(os.environ.get("APPDATA", ""), r"Spotify\Spotify.exe"), "spotify:"],
    "whatsapp":   ["whatsapp:"],
    "discord":    [os.path.join(_LOCAL, r"Discord\Update.exe")],
}
ALIASES = {
    "vs code": "vscode", "visual studio code": "vscode", "code": "vscode",
    "calc": "calculator", "file explorer": "explorer", "files": "explorer",
    "ms word": "word", "microsoft word": "word", "ppt": "powerpoint",
    "command prompt": "cmd", "terminal": "powershell", "google chrome": "chrome",
    "microsoft edge": "edge", "taskmgr": "task manager",
}
DISPLAY = {"vscode": "VS Code", "powerpoint": "PowerPoint", "whatsapp": "WhatsApp",
           "cmd": "Command Prompt", "powershell": "PowerShell"}


def _label(key: str) -> str:
    return DISPLAY.get(key, key.title())


# app name -> process names to close
PROCESSES = {
    "chrome": ["chrome.exe"], "edge": ["msedge.exe"], "firefox": ["firefox.exe"],
    "notepad": ["notepad.exe"], "calculator": ["calculatorapp.exe", "calc.exe"],
    "word": ["winword.exe"], "excel": ["excel.exe"], "powerpoint": ["powerpnt.exe"],
    "vscode": ["code.exe"], "paint": ["mspaint.exe"], "spotify": ["spotify.exe"],
    "whatsapp": ["whatsapp.exe"], "discord": ["discord.exe"],
}

SITES = {
    "youtube":       "https://youtube.com",
    "google":        "https://google.com",
    "github":        "https://github.com",
    "linkedin":      "https://linkedin.com",
    "chatgpt":       "https://chatgpt.com",
    "gmail":         "https://mail.google.com",
    "stackoverflow": "https://stackoverflow.com",
    "colab":         "https://colab.research.google.com",
    "kaggle":        "https://kaggle.com",
    "leetcode":      "https://leetcode.com",
    "codeforces":    "https://codeforces.com",
    "gemini":        "https://gemini.google.com",
    "drive":         "https://drive.google.com",
    "maps":          "https://maps.google.com",
    "claude":        "https://claude.ai",
    "whatsapp web":  "https://web.whatsapp.com",
    "amazon":        "https://www.amazon.in",
    "flipkart":      "https://www.flipkart.com",
    "wikipedia":     "https://www.wikipedia.org",
    "instagram":     "https://www.instagram.com",
    "facebook":      "https://www.facebook.com",
    "twitter":       "https://x.com",
    "reddit":        "https://www.reddit.com",
    "netflix":       "https://www.netflix.com",
}
FOLDERS = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop",
           "pictures": "Pictures", "videos": "Videos", "music folder": "Music"}

_URL_RE = re.compile(r"^(https?://)?([a-z0-9-]+\.)+[a-z]{2,}(/[^\s]*)?$", re.I)


def resolve_app(name: str) -> str:
    """Map free text to an allowlisted app key, or '' if none matches exactly."""
    t = re.sub(r"\s+", " ", (name or "").lower().strip())
    t = re.sub(r"^(the|my)\s+", "", t)
    t = re.sub(r"\s+(app|application)$", "", t)
    if t in APPS:
        return t
    return ALIASES.get(t, "")


def _launch(target: str) -> bool:
    if target.endswith(":"):              # URI scheme like ms-settings:
        os.startfile(target)
        return True
    if os.path.isabs(target):
        if os.path.exists(target):
            os.startfile(target)
            return True
        return False
    found = shutil.which(target)
    if found:
        os.startfile(found)
        return True
    try:                                  # registered App Paths (winword.exe etc.)
        os.startfile(target)
        return True
    except OSError:
        return False


def open_app(name: str) -> str:
    key = resolve_app(name)
    if not key:
        try:
            opened = installed_apps.open_installed(name)
        except OSError as e:
            return f"Windows couldn't open {name}, sir: {e}"
        return f"Opening {opened}, sir." if opened else f"I couldn't find an app called {name} on this PC, sir."
    for target in APPS[key]:
        try:
            if _launch(target):
                return f"Opening {_label(key)}, sir."
        except OSError:
            continue
    opened = installed_apps.open_installed(key)          # e.g. the store version of WhatsApp
    return f"Opening {opened}, sir." if opened else f"I couldn't find {_label(key)} on this PC, sir."


def folder_path(name: str) -> Path | None:
    """Downloads, Documents...: OneDrive may have moved them, so check both places."""
    n = re.sub(r"\s+folder$", "", (name or "").strip().lower())
    sub = FOLDERS.get(n) or FOLDERS.get(f"{n} folder")
    if not sub:
        return None
    home = Path.home()
    return next((p for p in (home / "OneDrive" / sub, home / sub) if p.is_dir()), None)


def open_website(site: str) -> str:
    s = (site or "").strip().lower()
    if s in SITES:
        webbrowser.open(SITES[s])
        return f"Opening {s.title()}, sir."
    if _URL_RE.match(s):
        url = s if s.startswith("http") else f"https://{s}"
        webbrowser.open(url)
        return f"Opening {url}, sir."
    return f"{site} doesn't look like a website address, sir."


def open_anything(target: str) -> str:
    """App, folder, site or web address, in that order."""
    t = (target or "").strip().lower()
    folder = folder_path(t)
    if folder:
        os.startfile(str(folder))
        return f"Opening {folder.name}, sir."
    if not resolve_app(t) and (t in SITES or _URL_RE.match(t)):
        return open_website(t)
    return open_app(target)


def close_app(name: str) -> str:
    if not _HAS_PSUTIL:
        return "psutil is not installed, sir."
    key = resolve_app(name)
    if key not in PROCESSES:
        return f"{name} isn't on the list of apps I may close, sir."
    targets = set(PROCESSES[key])
    closed = 0
    for proc in psutil.process_iter(["name"]):
        try:
            if (proc.info["name"] or "").lower() in targets:
                proc.terminate()
                closed += 1
        except Exception:
            pass
    return f"Closed {_label(key)}, sir." if closed else f"{_label(key)} wasn't running, sir."
