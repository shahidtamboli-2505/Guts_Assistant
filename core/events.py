"""Tiny in-process event bus: the brain publishes what it is doing, the UI and voice listen."""
from __future__ import annotations
from typing import Callable

_subscribers: list[Callable[[str, dict], None]] = []


def subscribe(fn: Callable[[str, dict], None]) -> Callable[[], None]:
    """fn(kind, data) is called for every event. Returns a function that unsubscribes it."""
    _subscribers.append(fn)
    return lambda: _subscribers.remove(fn) if fn in _subscribers else None


def publish(kind: str, **data) -> None:
    for fn in list(_subscribers):
        try:
            fn(kind, data)
        except Exception as e:                      # a broken listener must never stop the work
            print(f"[events] {kind}: {e}")
