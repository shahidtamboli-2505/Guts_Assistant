"""
Model racing: the fastest healthy model answers, whichever that is right now.

Free LLM endpoints are fast one minute and overloaded the next. Waiting for a timeout
before trying another model makes a voice assistant feel dead, so:

- The pool remembers how quickly each model has been answering (a moving average) and
  asks the quickest one first. A model that just failed sits out for a while.
- Hedging: if the first model has not started answering after `hedge_after` seconds, the
  next one is started too. Whoever speaks first wins and the other is dropped.
"""
from __future__ import annotations
import queue
import threading
import time
from typing import Callable

MAX_IN_FLIGHT = 2                   # never burn the free quota on more than two at once


class Lost(Exception):
    """Another model answered first."""


class ModelPool:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._latency: dict[str, float] = {}
        self._resting: dict[str, float] = {}

    # ---------------- what we know about each model ----------------
    def record(self, model: str, seconds: float) -> None:
        with self._lock:
            old = self._latency.get(model)
            self._latency[model] = seconds if old is None else 0.6 * old + 0.4 * seconds
            self._resting.pop(model, None)

    def rest(self, model: str, seconds: float) -> None:
        with self._lock:
            self._resting[model] = self._clock() + seconds

    def order(self, models: list[str]) -> list[str]:
        """Healthy models first, quickest first; unknown ones keep their configured order."""
        now = self._clock()
        with self._lock:
            def key(item):
                i, m = item
                return self._resting.get(m, 0) > now, self._latency.get(m, 1.5 + 0.3 * i), i
            return [m for _, m in sorted(enumerate(models), key=key)]

    # ---------------- the race ----------------
    def race(self, models: list[str], attempt: Callable, hedge_after: float = 1.5,
             retryable: Callable[[Exception], float | None] = lambda e: 60.0):
        """
        attempt(model, claim) -> answer. It calls claim() when its first token arrives and
        stops with Lost if that returns False.
        retryable(error) -> seconds the model should rest, or None when no model could help.
        """
        waiting = self.order(models)
        results: queue.Queue = queue.Queue()
        lock = threading.Lock()
        winner: list[str] = []
        started: dict[str, float] = {}

        def claim_for(model):
            def claim() -> bool:
                with lock:
                    if winner and winner[0] != model:
                        return False
                    if not winner:
                        winner.append(model)
                        self.record(model, self._clock() - started[model])
                    return True
            return claim

        def work(model):
            try:
                results.put((model, attempt(model, claim_for(model)), None))
            except BaseException as e:
                results.put((model, None, e))

        running: set[str] = set()

        def start_next():
            model = waiting.pop(0)
            started[model] = self._clock()
            running.add(model)
            threading.Thread(target=work, args=(model,), daemon=True, name=f"llm-{model}").start()

        last: Exception | None = None
        start_next()
        while running:
            can_hedge = waiting and len(running) < MAX_IN_FLIGHT and not winner
            try:
                model, answer, error = results.get(timeout=hedge_after if can_hedge else None)
            except queue.Empty:
                if not winner:
                    start_next()
                continue
            running.discard(model)
            if error is None:
                return answer
            if isinstance(error, Lost):
                continue
            with lock:
                if winner and winner[0] == model:       # died halfway: let the others in again
                    winner.clear()
            last = error
            pause = retryable(error)
            if pause is None:
                break
            self.rest(model, pause)
            if waiting and not running:
                start_next()
        raise last or RuntimeError("no model answered")
