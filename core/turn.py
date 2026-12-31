"""Cooperative cancellation across a web turn and its tool calls."""
from contextlib import contextmanager
from contextvars import ContextVar
import threading
from core.cursor import indicator

_current = ContextVar("guts_turn", default=None)
_lock = threading.Lock()
_active = {}


@contextmanager
def running(owner):
    flag = threading.Event()
    token = _current.set(flag)
    with _lock:
        _active[flag] = owner
        indicator.activity("turn", "Think")
    try:
        yield flag
    finally:
        with _lock:
            _active.pop(flag, None)
            if not _active:
                indicator.activity("turn", "")
        _current.reset(token)


def cancelled():
    flag = _current.get()
    return flag is not None and flag.is_set()


def busy():
    with _lock:
        return bool(_active)


def stop(owner=None):
    with _lock:
        for flag, session in _active.items():
            if owner is None or session == owner:
                flag.set()
