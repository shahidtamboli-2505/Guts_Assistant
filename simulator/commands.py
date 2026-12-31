"""Local grammar and separate safe tools. No desktop input is synthesized here."""
import re
from . import service


def start_jump():
    return service.execute("jump")


def deploy_parachute():
    return service.execute("deploy")


def flight_status():
    return service.execute("status")


def set_altitude(metres):
    return service.execute("altitude", metres)


def set_wind(speed=None):
    return service.execute("wind", speed)


def manoeuvre(action):
    if action not in {"belly", "head", "track", "left", "right", "straight", "reserve", "cutaway", "flare"}:
        return "Unknown flight control."
    return service.execute(action)


def register(tool, Result, S, I):
    @tool("start_jump", "Start a new simulated skydive.")
    def jump():
        return Result(start_jump())

    @tool("deploy_parachute", "Open the main parachute in the simulation.")
    def deploy():
        return Result(deploy_parachute())

    @tool("flight_status", "Get simulated altitude, phase and descent speed.")
    def status():
        return Result(flight_status())

    @tool("set_jump_altitude", "Set simulated exit height before jumping.", {"metres": I("300 to 8000")}, ["metres"])
    def altitude(metres):
        return Result(set_altitude(metres))

    @tool("set_jump_wind", "Set simulated crosswind in m/s.", {"speed": I("-25 to 25")}, ["speed"])
    def wind(speed):
        return Result(set_wind(speed))

    @tool("flight_control", "Steer only the skydiving simulation.", {"action": S("control", enum=[
            "belly", "head", "track", "left", "right", "straight", "reserve", "cutaway", "flare"])}, ["action"])
    def control(action):
        return Result(manoeuvre(action))


def parse(text):
    cmd = re.sub(r"^(?:jarvis[, ]+|please )+", "", text.lower().strip(" .!?"))
    if cmd in {"jump", "start jump", "start a jump", "start the jump", "start skydiving", "start a skydive"}:
        return "start_jump", {}
    if cmd in {"deploy", "deploy parachute", "deploy the parachute", "deploy main", "pull", "open parachute"}:
        return "deploy_parachute", {}
    if cmd in {"altitude", "what's my altitude", "what is my altitude", "how high am i", "flight status"}:
        return "flight_status", {}
    actions = {"arch":"belly", "belly":"belly", "head down":"head", "track":"track", "track forward":"track",
               "turn left":"left", "turn right":"right", "straight":"straight", "cutaway":"cutaway",
               "cut away":"cutaway", "flare":"flare", "reserve":"reserve", "deploy reserve":"reserve"}
    if cmd in actions:
        return "flight_control", {"action": actions[cmd]}
    if cmd == "add wind":
        return "set_jump_wind", {"speed": int(service.active.snapshot()[0].wind + 2) if service.active else 5}
    cmd = re.sub(r"\b(one|two|three|four|five|six|seven|eight) thousand\b",
                 lambda m: str(1000 * "zero one two three four five six seven eight".split().index(m[1])), cmd)
    match = re.fullmatch(r"set (?:the )?altitude (?:to )?([\d,]+)(?: ?(?:m|meters?|metres?))?", cmd)
    if match:
        return "set_jump_altitude", {"metres":match[1].replace(",", "")}
    match = re.fullmatch(r"(?:set|add) wind (?:to )?(-?\d+)(?: ?(?:m/s|metres per second|meters per second))?", cmd)
    if match:
        return "set_jump_wind", {"speed":match[1]}
