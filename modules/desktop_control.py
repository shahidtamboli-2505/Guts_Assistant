"""
Desktop control: type into any app or web page, press keys, scroll, switch windows.

This is what lets Guts finish a job instead of stopping at "I opened it":
"open ChatGPT in my Alex profile and ask it what RAG is" -> Chrome opens,
Guts waits for the ChatGPT window, types the question and presses Enter.

Safety
- Text is pasted through the clipboard (works for Hindi and emoji too); the
  user's clipboard is put back afterwards.
- Guts never types or presses keys in a terminal, the Run box or the registry
  editor, so a misheard or injected command can't become a shell command.
- Only a fixed list of keys and shortcuts can be pressed (no Windows key combos).
"""
from __future__ import annotations
import re
import time
from core import turn

from core import screen  # noqa: F401  (sets DPI awareness before pyautogui loads)

try:
    import pyautogui
    import pygetwindow as gw
    import pyperclip
    pyautogui.FAILSAFE = False
    _HAS = True
except Exception:
    _HAS = False

# windows where typed text could run as a command
_BLOCKED = re.compile(
    r"command prompt|powershell|windows terminal|\bterminal\b|cmd\.exe|^run$|administrator:|"
    r"registry editor|regedit|git bash|mingw|\bwsl\b|ubuntu|task scheduler|windows security",
    re.IGNORECASE)

_KEY_ALIASES = {"return": "enter", "esc": "escape", "del": "delete", "control": "ctrl",
                "pgup": "pageup", "pgdn": "pagedown", "page up": "pageup", "page down": "pagedown",
                "arrow up": "up", "arrow down": "down", "arrow left": "left", "arrow right": "right"}
_SINGLE_KEYS = {"enter", "tab", "escape", "backspace", "delete", "space", "up", "down", "left",
                "right", "home", "end", "pageup", "pagedown", "f5", "f11", "playpause",
                "nexttrack", "prevtrack", "volumeup", "volumedown", "volumemute"}
_COMBOS = {
    "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+y", "ctrl+s", "ctrl+f", "ctrl+t",
    "ctrl+w", "ctrl+n", "ctrl+l", "ctrl+r", "ctrl+p", "ctrl+tab", "ctrl+shift+tab", "ctrl+shift+t",
    "ctrl+enter", "shift+enter", "shift+tab", "alt+tab", "alt+left", "alt+right",
    "ctrl++", "ctrl+-", "ctrl+0", "ctrl+home", "ctrl+end", "ctrl+backspace",
}


def _missing() -> str:
    return "Desktop control needs pyautogui, pygetwindow and pyperclip, sir."


def active_title() -> str:
    try:
        w = gw.getActiveWindow()
        return (w.title or "").strip() if w else ""
    except Exception:
        return ""


def _short(title: str) -> str:
    return re.sub(r"\s+-\s+(Google Chrome|Microsoft​? Edge|Brave|Mozilla Firefox).*$", "", title) or "the window"


def find_window(name: str, wait: float = 0.0):
    """First visible window whose title contains `name` (case-insensitive), waiting up to `wait` s."""
    name = (name or "").strip().lower()
    end = time.time() + wait
    while True:
        try:
            for w in gw.getAllWindows():
                t = (w.title or "").strip()
                if t and name in t.lower() and w.width > 100 and w.height > 100:
                    return w
        except Exception:
            pass
        if time.time() >= end:
            return None
        time.sleep(0.4)


def focus(win) -> bool:
    """Bring a window to the front. Windows refuses this sometimes; try a few ways."""
    try:
        if win.isMinimized:
            win.restore()
        # any key press lets this process take the foreground; NOT alt: a lone alt
        # puts the window in menu mode and the next ctrl+v gets swallowed
        pyautogui.press("shift")
        win.activate()
    except Exception:
        try:
            win.minimize()
            win.restore()
        except Exception:
            return False
    time.sleep(0.4)
    return win.title.strip().lower() in active_title().lower()


def _blocked_here() -> str | None:
    title = active_title()
    if _BLOCKED.search(title):
        return (f"For safety I don't type or press keys in {_short(title)}, sir. "
                "Terminals and the Run box are off limits.")
    return None


def type_text(text: str, press_enter: bool = False, window: str = "") -> str:
    if not _HAS:
        return _missing()
    if not text:
        return "What should I type, sir?"
    if window:
        win = find_window(window)
        appeared_late = win is None
        if appeared_late:                  # just opened: wait for it to load
            win = find_window(window, wait=12)
        if not win:
            return f"I couldn't find a {window} window, sir."
        if not focus(win):
            return f"Windows wouldn't let me switch to {_short(win.title)}, sir. Click on it once and ask again."
        time.sleep(2.0 if appeared_late else 0.4)    # let a fresh page put the cursor in its box
    block = _blocked_here()
    if block:
        return block
    target = active_title()
    if turn.cancelled() or (window and window.lower() not in target.lower()):
        return "Stopped before typing because the target changed."
    if paste_text(text, still_safe=lambda: active_title() == target) is False:
        return "Stopped before pasting. Check the active window and clipboard."
    if press_enter:
        if turn.cancelled() or active_title() != target:
            return "I left the text unsent."
        pyautogui.press("enter")
        time.sleep(0.2)
    where = _short(active_title())
    return f"Typed it in {where}" + (" and sent it, sir." if press_enter else ", sir.")


def paste_text(text: str, *, still_safe=None) -> bool:
    """Paste text where the cursor is, then put the user's clipboard back."""
    old = ""
    try:
        old = pyperclip.paste()
    except Exception:
        pass
    pyperclip.copy(text)
    try:
        time.sleep(0.08)
        if turn.cancelled() or (still_safe and not still_safe()) or pyperclip.paste() != text:
            return False
        _paste()
        time.sleep(0.3)
        return True
    finally:
        try:
            if pyperclip.paste() == text:
                pyperclip.copy(old)
        except Exception:
            pass


def _paste() -> None:
    # held a moment: apps that just got focus miss an instant ctrl+v
    pyautogui.keyDown("ctrl")
    try:
        time.sleep(0.05)
        pyautogui.press("v")
        time.sleep(0.05)
    finally:
        pyautogui.keyUp("ctrl")


def _normalize_keys(keys: str) -> str:
    k = (keys or "").strip().lower()
    for a, b in _KEY_ALIASES.items():
        k = re.sub(rf"\b{a}\b", b, k)
    k = re.sub(r"\s*(\+|\bplus\b)\s*", "+", k)
    return re.sub(r"\s+", "+", k)


def press_keys(keys: str, times: int = 1) -> str:
    if not _HAS:
        return _missing()
    k = _normalize_keys(keys)
    if k not in _SINGLE_KEYS and k not in _COMBOS:
        return f"I'm not allowed to press {keys}, sir."
    block = _blocked_here()
    if block:
        return block
    times = max(1, min(int(times or 1), 20))
    for _ in range(times):
        if turn.cancelled():
            return "Stopped."
        if "+" in k and k not in ("ctrl++",):
            pyautogui.hotkey(*k.split("+"))
        elif k == "ctrl++":
            pyautogui.hotkey("ctrl", "+")
        else:
            pyautogui.press(k)
        time.sleep(0.05)
    return f"Pressed {keys}, sir."


def scroll(direction: str = "down", amount: int = 5) -> str:
    if not _HAS:
        return _missing()
    amount = max(1, min(int(amount or 5), 30))
    pyautogui.scroll(amount * 120 * (1 if direction == "up" else -1))
    return f"Scrolled {direction}, sir."


def window_action(action: str, name: str = "") -> str:
    if not _HAS:
        return _missing()
    if action == "desktop":
        pyautogui.hotkey("win", "d")
        return "Showing the desktop, sir."
    win = find_window(name) if name else gw.getActiveWindow()
    if not win:
        return f"I couldn't find a {name} window, sir." if name else "There's no active window, sir."
    label = _short(win.title.strip())
    try:
        if action == "switch":
            return f"Switched to {label}, sir." if focus(win) else \
                f"Windows wouldn't let me switch to {label}, sir."
        if action == "minimize":
            win.minimize()
            return f"Minimized {label}, sir."
        if action == "maximize":
            if win.isMinimized:
                win.restore()
            win.maximize()
            return f"Maximized {label}, sir."
    except Exception as e:
        return f"That didn't work, sir: {e}"
    return f"I can't {action} a window, sir."


def list_windows() -> list[str]:
    try:
        return [w.title.strip() for w in gw.getAllWindows()
                if w.title.strip() and w.width > 100 and w.height > 100]
    except Exception:
        return []
