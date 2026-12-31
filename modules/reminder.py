"""Reminders: persisted to JSON, checked by a background ticker."""
import json
import os
import threading
import time

try:
    from plyer import notification
    _HAS_PLYER = True
except Exception:
    _HAS_PLYER = False

from config import REMINDERS_FILE

_lock = threading.Lock()
_reminders: list[list] = []          # [task, due_epoch]


def _load():
    global _reminders
    try:
        with open(REMINDERS_FILE, "r", encoding="utf-8") as f:
            _reminders = [list(r) for r in json.load(f)]
    except Exception:
        _reminders = []


def _save():
    with open(REMINDERS_FILE, "w", encoding="utf-8") as f:
        json.dump(_reminders, f)


def init_reminders():
    with _lock:
        _load()


def _human(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} second" + ("s" if seconds != 1 else "")
    mins = round(seconds / 60)
    if mins < 60:
        return f"{mins} minute" + ("s" if mins != 1 else "")
    hours, mins = divmod(mins, 60)
    return f"{hours} hour" + ("s" if hours != 1 else "") + (f" {mins} min" if mins else "")


def set_reminder(task: str, delay_sec: int) -> str:
    delay_sec = max(1, int(delay_sec))
    with _lock:
        _reminders.append([task.strip(), time.time() + delay_sec])
        _save()
    return f"Sure, sir. I'll remind you to {task.strip()} in {_human(delay_sec)}."


def check_reminders() -> list[str]:
    """Return tasks that are due and remove them."""
    now = time.time()
    with _lock:
        due = [r for r in _reminders if now >= r[1]]
        if not due:
            return []
        for r in due:
            _reminders.remove(r)
        _save()
    fired = []
    for task, _ in due:
        if _HAS_PLYER:
            try:
                notification.notify(title="Guts Reminder", message=task, timeout=10)
            except Exception:
                pass
        fired.append(task)
    return fired


def list_reminders() -> list[dict]:
    now = time.time()
    with _lock:
        items = sorted(_reminders, key=lambda r: r[1])
    return [{"task": t, "in": _human(max(0, int(w - now)))} for t, w in items]


def cancel_all() -> str:
    with _lock:
        n = len(_reminders)
        _reminders.clear()
        _save()
    return f"Cancelled {n} reminder" + ("s" if n != 1 else "") + ", sir." if n else "There were no reminders, sir."
