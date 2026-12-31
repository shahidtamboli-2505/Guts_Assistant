"""
Every app in the Start menu, so "open X" works for anything installed, not just a fixed list.

Only entries Windows itself lists can be opened, by their registered id. Free text is matched
against that list; it never becomes a path or a command.
"""
from __future__ import annotations
import difflib
import json
import os
import re
import subprocess
import threading

_LIST = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
         "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
_SKIP = re.compile(r"uninstall|readme|release notes|documentation|website|\bhelp\b|manual|license", re.I)

_apps: dict[str, tuple[str, str]] | None = None        # normalized name -> (name, app id)
_lock = threading.Lock()


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9+#]+", " ", (s or "").lower()).strip()


def _load() -> dict[str, tuple[str, str]]:
    global _apps
    with _lock:
        if _apps is None:
            try:
                raw = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _LIST],
                                     capture_output=True, timeout=20, creationflags=0x08000000).stdout
                rows = json.loads(raw.decode("utf-8", "replace") or "[]")
                rows = rows if isinstance(rows, list) else [rows]
                _apps = {_norm(r["Name"]): (r["Name"], r["AppID"]) for r in rows
                         if r.get("Name") and r.get("AppID") and not _SKIP.search(r["Name"])
                         and "://" not in r["AppID"]}
            except Exception as e:
                print(f"[apps] could not list installed apps: {e}")
                _apps = {}
        return _apps


def warm_up() -> None:
    threading.Thread(target=_load, daemon=True, name="guts-apps").start()


def known(name: str) -> bool:
    """Exact name in the list, if it is loaded already (never waits)."""
    return bool(_apps) and _norm(name) in _apps


def find(name: str) -> tuple[str, str] | None:
    """Best match: exact, then all words present, then close spelling (speech mishears names)."""
    apps, q = _load(), _norm(re.sub(r"\s+(app|application|software)$", "", (name or "").strip(), flags=re.I))
    if not q or not apps:
        return None
    if q in apps:
        return apps[q]
    words = set(q.split())
    hits = [k for k in apps if words <= set(k.split())] or \
           [k for k in apps if len(q) > 3 and k.replace(" ", "").startswith(q.replace(" ", ""))]
    if hits:
        return apps[min(hits, key=len)]
    close = difflib.get_close_matches(q, apps, n=1, cutoff=0.82)
    return apps[close[0]] if close else None


def open_installed(name: str) -> str | None:
    """Opens the app and returns its real name, or None if nothing matches."""
    hit = find(name)
    if not hit:
        return None
    os.startfile(f"shell:AppsFolder\\{hit[1]}")
    return hit[0]
