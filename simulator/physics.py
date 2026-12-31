"""Entertainment flight model. SI units, down-positive velocity, heading clockwise from north."""
from dataclasses import dataclass, field
import math

STEP = 1 / 120
G = 9.81
MASS = 90.0
RHO = 1.225
TARGET = (0., 2570.)
TRIM = {"belly": 55., "head": 84., "track": 47.}


def density(height):
    return RHO * math.exp(-max(0., height) / 8500.)


def area(speed):
    """Effective Cd times projected area calibrated at sea level."""
    return 2 * MASS * G / (RHO * speed ** 2)


def acceleration(speed, height, cda):
    return G - 0.5 * density(height) * speed * abs(speed) * cda / MASS


@dataclass
class Flight:
    altitude: float = 4000.
    wind: float = 3.
    automatic: bool = True
    phase: str = "ready"
    posture: str = "belly"
    canopy: str = ""
    used_main: bool = False
    aad: bool = False
    elapsed: float = 0.
    freefall: float = 0.
    opening: float = 0.
    flare_time: float = 0.
    heading: float = 0.
    turn: int = 0
    x: float = 0.
    y: float = 0.
    vx: float = 0.
    vy: float = 0.
    down: float = 0.
    rating: str = ""
    points: int = 0
    events: list = field(default_factory=list)

    @property
    def active(self):
        return self.phase not in ("ready", "landed")

    @property
    def horizontal(self):
        return math.hypot(self.vx, self.vy)

    @property
    def distance(self):
        return math.hypot(TARGET[0] - self.x, TARGET[1] - self.y)

    @property
    def inflation(self):
        if not self.canopy:
            return 0.
        return min(1., self.opening / (3.5 if self.canopy == "main" else 2.2))

    def exit(self):
        if self.phase != "ready":
            return False
        self.phase = "exit"
        self.vy = 35.
        return True

    def deploy(self, reserve=False):
        if not self.active or self.canopy or (self.used_main and not reserve):
            return False
        self.canopy = "reserve" if reserve else "main"
        self.used_main = True
        self.phase = "opening"
        self.opening = 0.
        self.events.append(self.canopy)
        return True

    def cutaway(self):
        if self.canopy != "main" or not self.active:
            return False
        self.canopy = ""
        self.phase = "freefall"
        self.posture = "belly"
        self.flare_time = 0.
        return True

    def flare(self):
        if self.phase != "canopy" or self.flare_time:
            return False
        self.phase = "flare"
        return True

    def step(self):
        if not self.active:
            return
        self.elapsed += STEP
        if self.phase == "exit" and self.elapsed >= 1:
            self.phase = "freefall"
        if not self.canopy:
            if self.altitude <= 225 and self.down > 35:
                self.aad = True
                self.deploy(reserve=True)
            elif self.automatic and self.altitude <= 1500 and not self.used_main:
                self.deploy()
        if self.phase == "opening":
            self.opening += STEP
            if self.inflation >= 1:
                self.phase = "canopy"
        if self.phase == "flare":
            self.flare_time += STEP
            if self.flare_time >= 4.2:
                self.phase = "canopy"
        if not self.canopy:
            self.freefall += STEP

        # A ramp in drag area allows deployment to take time, even at high speed.
        f = self.inflation
        flaring = self.phase == "flare"
        trim = 1.55 if flaring else (5.3 if self.canopy == "reserve" else 5.)
        cda = area(TRIM[self.posture]) * (1 - f**3) + area(trim) * f**3
        self.down += acceleration(self.down, self.altitude, cda) * STEP
        self.heading = (self.heading + self.turn * (45 if self.canopy else 80) * STEP) % 360
        angle = math.radians(self.heading)
        glide = (2.5 if flaring else 9.) * f + (24. if self.posture == "track" else 0.) * (1 - f)
        gain = STEP / (.7 if self.canopy else 3.5)
        self.vx += (self.wind + math.sin(angle) * glide - self.vx) * gain
        self.vy += (math.cos(angle) * glide - self.vy) * gain
        self.x += self.vx * STEP
        self.y += self.vy * STEP
        before = self.altitude
        self.altitude = max(0., self.altitude - self.down * STEP)
        if before > 1524 >= self.altitude and not self.canopy:
            self.events.append("5000 feet")
        if before > 1500 >= self.altitude and not self.canopy and not self.automatic:
            self.events.append("Pull now")
        if before > 6 >= self.altitude and self.phase == "canopy" and not self.flare_time:
            self.events.append("Flare")
        if self.altitude == 0:
            self.phase = "landed"
            self.rating = "soft" if self.down <= 3 else "hard" if self.down <= 9 else "crash"
            maximum = {"soft":100, "hard":55, "crash":0}[self.rating]
            self.points = round(maximum / (1 + self.distance / 350))
            self.events.append(self.rating)
