"""Checks against known answers and published measurements."""
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
import gas
import physics as ph
import worlds as wo

RAW = Path(__file__).parent / "raw"
needs_raw = pytest.mark.skipif(not (RAW / "rems").exists(), reason="run fetch.py first")
MARS = ph.World(3.71, 240, 740, 0.04334, 780, 1.25e-5, 0.0125, 5)


@pytest.mark.parametrize("world", ["moon", "mars", "titan", "venus", "mercury", "meridiani", "gusev"])
def test_ground_starts_level_and_its_maps_join(world):
    folder = Path(__file__).parents[2] / "public" / "lab" / "planets" / "walk"
    maps = json.loads((folder / "ground.json").read_text())[world]["maps"]
    near, mid = (np.cumsum(np.frombuffer(gzip.decompress((folder / f"{world}-{k}.bin").read_bytes()), "<u2").reshape(m["n"], m["n"]), axis=1, dtype=np.uint16) * m["size"] + m["low"]
                 for k, m in zip(("near", "mid"), maps[:2], strict=True))
    assert abs(near[maps[0]["n"] // 2, maps[0]["n"] // 2]) < 0.01
    edge = np.linspace(-0.45, 0.45, 60) * maps[0]["n"] * maps[0]["step"]
    at = lambda m, i, x, z: m[(z / i["step"] + i["n"] / 2).astype(int), (x / i["step"] + i["n"] / 2).astype(int)]  # noqa: E731
    side = np.full(60, edge[-1])
    for x, z in ((edge, side), (edge, -side), (side, edge), (-side, edge)):
        assert np.median(np.abs(at(near, maps[0], x, z) - at(mid, maps[1], x, z))) < 6


def test_fall_without_air():
    path, v = ph.drop(ph.World(1.62, 390, 0), 1.6)
    assert path[-1][0] == pytest.approx((2 * 1.6 / 1.62) ** 0.5, rel=0.002)
    assert v == pytest.approx((2 * 1.62 * 1.6) ** 0.5, rel=0.002)


def test_fall_reaches_terminal_speed_in_thick_air():
    w = wo.VENUS
    _, v = ph.drop(w, 60)
    volume = 4 / 3 * np.pi * ph.BALL_RADIUS**3
    cd = ph.sphere_drag(w.rho * v * 2 * ph.BALL_RADIUS / w.mu)
    drag = 0.5 * w.rho * cd * np.pi * ph.BALL_RADIUS**2 * v**2
    assert drag == pytest.approx((ph.BALL_MASS - w.rho * volume) * w.g, rel=0.02)


def test_jump_matches_the_earth_jump_it_was_set_from():
    assert max(y for _, y in ph.jump(wo.EARTH)) == pytest.approx(0.45, abs=0.01)


def test_wind_force_gives_a_skydivers_terminal_speed():
    # Belly-down skydivers settle near 53 m/s.
    v = (2 * 80 * 9.81 / (wo.EARTH.rho * ph.FRONT)) ** 0.5
    assert v == pytest.approx(53, rel=0.25)


@pytest.mark.parametrize("seconds", [1, 2, 3, 5, 10, 20])
def test_burn_model_against_stoll_and_chianta(seconds):
    """Measured skin: a blister in t seconds needs 50.2 t^-0.709 kW/m2 (the fire-clothing standard)."""
    flux = 50204 * seconds**-0.709
    assert ph.burn_time(lambda _: flux, 60) == pytest.approx(seconds, rel=0.30)


def test_skin_heats_like_a_thick_slab():
    q, t = 5000.0, 1.0
    run = ph.skin(lambda _: q, t, start=(306.0, 306.0))
    exact = 2 * q * (t / (np.pi * ph.SKIN_K * ph.SKIN_RHOC)) ** 0.5
    assert run[-1, 2] - 306 == pytest.approx(exact, rel=0.02)


def test_speed_of_sound():
    assert ph.sound_speed(wo.EARTH) == pytest.approx(340.3, rel=0.005)
    # Perseverance measured about 240 to 250 m/s.
    assert 236 < ph.sound_speed(MARS) < 256


def test_mars_soaks_up_sound_and_earth_does_not():
    assert ph.absorption(MARS, co2=True) > 100 * ph.absorption(wo.EARTH, extra=0.005)


def test_feels_like_returns_earths_own_temperature():
    assert ph.feels_like(wo.EARTH, wo.EARTH) == pytest.approx(wo.EARTH.temp, abs=0.1)


@needs_raw
def test_storm_blocks_the_published_share_of_ultraviolet():
    """Guzewich et al. 2019 (doi 10.1029/2018GL080839) report a 97% drop."""
    days = wo.weather.days()
    before = np.median([d["uv"] for d in days if d["sol"] < 2070 and d["uv"]])
    worst = min(d["uv"] for d in days if d["uv"])
    assert 1 - worst / before == pytest.approx(0.97, abs=0.01)


@needs_raw
def test_titan_air_follows_the_gas_law():
    t = wo.titan()
    assert t.pressure * t.molar / (ph.R * t.temp) == pytest.approx(t.rho, rel=0.06)


@pytest.mark.skipif(not gas.RAW.exists(), reason="Galileo probe record not fetched")
def test_galileo_probe_depth_from_our_own_sums():
    """The same calculation as Saturn, Uranus and Neptune, run on Jupiter, against how deep the probe really was."""
    c = gas.check()
    assert c["oursKm"] == pytest.approx(c["realKm"], rel=0.06)


@pytest.mark.skipif(not gas.RAW.exists(), reason="Galileo probe record not fetched")
@pytest.mark.parametrize("name", list(gas.WORLDS))
def test_giant_planet_air_gets_thicker_and_warmer_with_depth(name):
    p = gas.profile(name)
    deep = np.array(p["km"]) < 0
    assert (np.diff(p["bar"]) > 0).all() and (np.diff(np.array(p["tempK"])[deep]) > 0).all()
    assert p["bar"][-1] <= gas.PRESSURE_LIMIT * 1.05 and p["tempK"][-1] <= gas.HEAT_LIMIT * 1.02
