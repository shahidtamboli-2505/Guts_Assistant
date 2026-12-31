from simulator.physics import Flight, STEP, acceleration, area, density
import pytest


def advance(f, seconds):
    for _ in range(round(seconds / STEP)):
        f.step()


def test_si_model():
    assert density(4000) < density(1000) < density(0)
    for speed in (55, 84, 5):
        assert acceleration(speed, 0, area(speed)) == pytest.approx(0)
    assert acceleration(0, 4000, .5) == 9.81


def test_full_jump():
    f = Flight()
    assert not f.deploy() and f.exit() and not f.exit()
    advance(f, 2)
    assert f.phase == "freefall" and f.down > 15
    advance(f, 55)
    assert f.phase == "canopy" and 4.9 < f.down < 5.7 and f.x > 0
    assert 35 < f.freefall < 55
    assert f.events == ["5000 feet", "main"]
    for _ in range(45000):
        if f.altitude <= 6:
            break
        f.step()
    assert f.flare()
    advance(f, 6)
    assert f.rating == "soft" and f.points > 0 and f.altitude == 0


def test_manual_aad_and_cutaway():
    f = Flight(automatic=False, posture="head")
    f.exit()
    advance(f, 53)
    assert f.aad and f.canopy == "reserve" and "Pull now" in f.events
    assert not f.cutaway()
    f = Flight()
    f.exit()
    assert f.deploy() and f.cutaway() and not f.deploy()
    assert f.deploy(reserve=True) and not f.deploy(reserve=True)


def test_motion_and_scoring():
    f = Flight(altitude=1, down=40, automatic=False)
    f.exit()
    advance(f, 1)
    assert f.rating == "crash" and f.points == 0
    f = Flight(altitude=100, wind=0, automatic=False)
    f.exit()
    f.deploy()
    advance(f, 4)
    f.turn = -1
    advance(f, 2)
    assert f.heading == pytest.approx(270) and f.vx < 0
    advance(f, 25)
    assert f.rating == "hard"


def test_commands(monkeypatch):
    from simulator import service
    from modules.intent_router import route
    game = service.Service()
    monkeypatch.setattr(service, "active", game)
    assert "4000" in route("Jarvis set altitude to four thousand metres")["reply"]
    assert "Wind" in route("add wind")["reply"]
    assert "Exiting" in route("start a jump")["reply"]
    assert "4000" in route("what's my altitude?")["reply"]
    assert "Opening" in route("deploy parachute")["reply"]
    route("cut away")
    route("deploy reserve")
    assert game.snapshot()[0].canopy == "reserve"
    assert game.command("altitude", 3000).startswith("Finish")
    assert "between" in game.command("wind", float("nan"))
    route("Take a note: Finish demo")
    assert route("read my notes")["reply"] == "Finish demo"


def test_clock_and_pause():
    from simulator.service import Service
    import time
    g = Service()
    g.start()
    try:
        g.command("jump")
        time.sleep(.12)
        g.command("pause")
        t = g.snapshot()[0].elapsed
        time.sleep(.06)
        assert t > 0 and t == g.snapshot()[0].elapsed
    finally:
        g.close()
    assert not g.thread.is_alive()
