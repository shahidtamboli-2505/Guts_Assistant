"""A single shared flight, advanced by an independent fixed-step clock."""
from dataclasses import replace
import math
from queue import SimpleQueue
import threading
import time

from .physics import Flight, STEP


def number(value, low, high):
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return v if math.isfinite(v) and low <= v <= high else None


class Service:
    def __init__(self, config=None):
        config = config if isinstance(config, dict) else {}
        self.altitude = number(config.get("altitude_m"), 300, 8000) or 4000.
        wind = number(config.get("wind_mps"), -25, 25)
        self.f = Flight(self.altitude, 3. if wind is None else wind, config.get("auto_deploy") is not False)
        self.lock = threading.Condition()
        self.closed = False
        self.paused = False
        self.events = SimpleQueue()
        self.thread = None
        self.pulse = 0.

    def start(self):
        if not self.thread:
            self.thread = threading.Thread(target=self._clock, name="flight-clock", daemon=True)
            self.thread.start()

    def close(self):
        with self.lock:
            self.closed = True
            self.lock.notify_all()
        if self.thread:
            self.thread.join(1)

    def _clock(self):
        with self.lock:
            while not self.closed:
                self.lock.wait_for(lambda: self.closed or (self.f.active and not self.paused))
                last = time.perf_counter()
                remainder = 0.
                while not self.closed and self.f.active and not self.paused:
                    now = time.perf_counter()
                    remainder += min(.25, now - last)
                    last = now
                    while remainder >= STEP:
                        self.f.step()
                        if self.pulse:
                            self.pulse -= STEP
                            if self.pulse <= 0:
                                self.f.turn = 0
                                self.pulse = 0
                        remainder -= STEP
                    for event in self.f.events:
                        self.events.put(event)
                    self.f.events.clear()
                    self.lock.wait(max(.001, STEP - remainder))

    def snapshot(self):
        with self.lock:
            return replace(self.f, events=[]), self.paused

    def command(self, action, value=None):
        with self.lock:
            f = self.f
            if action == "status":
                return f"{f.altitude:.0f} metres. {f.phase.title()}, descending at {f.down:.1f} metres per second."
            if action == "altitude":
                v = number(value, 300, 8000)
                if v is None:
                    return "Choose an exit altitude between 300 and 8000 metres."
                if f.active:
                    return "Finish this jump before changing the exit altitude."
                self.altitude = v
                self.f = Flight(v, f.wind, f.automatic)
                return f"Exit altitude set to {v:.0f} metres."
            if action == "wind":
                v = number(value if value is not None else f.wind + 2, -25, 25)
                if v is None:
                    return "Wind must be between minus 25 and 25 metres per second."
                f.wind = v
                return f"Wind {v:g} metres per second."
            if action == "auto":
                f.automatic = not f.automatic
                return "Automatic main deployment " + ("on." if f.automatic else "off. Reserve protection remains on.")
            if action == "jump":
                if f.active:
                    return "Already airborne."
                self.f = Flight(self.altitude, f.wind, f.automatic)
                self.f.exit()
                self.paused = False
                self.pulse = 0.
                self.lock.notify_all()
                return "Exiting the aircraft."
            if not f.active:
                return "Start a jump first."
            if action == "pause":
                self.paused = not self.paused
                f.turn = 0
                self.lock.notify_all()
                return "Paused." if self.paused else "Resuming."
            if action == "straight":
                f.turn = 0
                self.pulse = 0
                return "Holding heading."
            if self.paused:
                return "Resume the flight first."
            if action in ("left", "right"):
                f.turn = -1 if action == "left" else 1
                self.pulse = 0. if value == "hold" else 1.
                return "Turning " + action + "."
            if action in ("belly", "head", "track") and not f.canopy:
                f.posture = action
                return {"belly":"Arching.", "head":"Head down.", "track":"Tracking."}[action]
            if action in ("deploy", "reserve") and f.deploy(action == "reserve"):
                return f"Opening {f.canopy}."
            if action == "cutaway" and f.cutaway():
                return "Main released. Reserve available."
            if action == "flare" and f.flare():
                return "Flaring."
            return "Unavailable in this phase."


# Only the desktop launcher attaches a flight. Imports never start a simulation.
active = None


def execute(action, value=None):
    if active is None:
        return "Open the Guts desktop simulator first."
    return active.command(action, value)
