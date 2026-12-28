"""Checks against events and orbits whose answers are known independently."""
import json

import numpy as np
import pytest

import catalog
import clouds
import flyback as fb
import orbit as o
import search


def angle(a, b):
    return np.degrees(np.arccos((a * b).sum(-1) / np.linalg.norm(a, axis=-1) / np.linalg.norm(b, axis=-1)))


def seen(body, t):
    """Direction of a body from Earth's centre, with light travel time."""
    e = o.EPH.pos(399, t)
    d = o.EPH.pos(body, t) - e
    for _ in range(3):
        d = o.EPH.pos(body, t - np.linalg.norm(d, axis=1) / o.C) - e
    return d


def test_solar_eclipse_2017():
    """NASA: greatest eclipse 2017 Aug 21 18:26:40 TD, Moon's shadow axis 0.4367 Earth radii from Earth's centre."""
    t = o.jd(2017, 8, 21) + 18 / 24 + np.arange(0, 60, 0.1) / 1440
    moon, sun = seen(301, t), seen(10, t)
    axis = (moon - sun) / np.linalg.norm(moon - sun, axis=1)[:, None]
    miss = np.linalg.norm(np.cross(moon, axis), axis=1) / o.R_EARTH
    assert miss.min() == pytest.approx(0.4367, abs=0.002)
    assert t[miss.argmin()] == pytest.approx(o.jd(2017, 8, 21) + (18 + 26 / 60 + 40 / 3600) / 24, abs=30 / 86400)


def test_venus_transit_2012():
    """NASA: greatest transit 2012 Jun 6 01:29:36 UT, 554.4 arcseconds between centres."""
    t = o.tdb(o.jd(2012, 6, 6) + np.arange(0, 180, 0.1) / 1440)
    o.EPH.seg.setdefault(299, o.EPH.seg[2])
    gap = angle(seen(2, t), seen(10, t)) * 3600
    assert gap.min() == pytest.approx(554.4, abs=0.3)
    assert t[gap.argmin()] == pytest.approx(float(o.tdb(o.jd(2012, 6, 6) + (1 + 29 / 60 + 36 / 3600) / 24)), abs=60 / 86400)


def test_clock():
    assert (o.tdb(o.jd(2020)) - o.jd(2020)) * 86400 == pytest.approx(69.184, abs=1e-3)
    assert (o.tdb(o.jd(1999, 6)) - o.jd(1999, 6)) * 86400 == pytest.approx(64.184, abs=1e-3)


def test_telescope_place():
    """At Greenwich sidereal time 18h41m50.5s (2000 Jan 1 noon) a telescope at longitude 0 faces RA 280.46 deg."""
    x = o.observer([o.J2000], [o.SITES['F51'], ])[0]
    lon, rc, rs = o.SITES['F51']
    assert np.degrees(np.arctan2(x[1], x[0])) % 360 == pytest.approx((280.4606 + lon) % 360, abs=0.01)
    assert np.linalg.norm(x) * o.AU == pytest.approx(6378.137 * np.hypot(rc, rs), abs=0.01)


def test_flight_matches_jpl_planets():
    """A massless test body started where Mars is must follow JPL's Mars for a year, once Mars's own pull is off."""
    t0, k = o.jd(2010), o.BODIES.index(4)
    keep = o.MU[k]
    o.MU[k] = 0
    try:
        y = np.r_[o.EPH.pos(4, t0)[0] + 1e-9, o.EPH.vel(4, t0)[0], 0, 0]
        end = o.path(y, t0, t0, t0 + 365)(t0 + 365)[0, 0, :3]
    finally:
        o.MU[k] = keep
    assert np.linalg.norm(end - o.EPH.pos(4, t0 + 365)[0]) * o.AU < 60


def test_there_and_back():
    t0, y = o.known('00433')
    back, _, _ = o.swarm([y], t0, t0 - 9000, 1e-12)
    again, _, _ = o.swarm(back, t0 - 9000, t0, 1e-12)
    assert np.linalg.norm(again[0, :3] - y[:3]) * o.AU < 20
    a = o.path(y, t0, t0 - 9000, t0)(t0 - 9000)[0, 0]
    assert np.linalg.norm(a[:3] - back[0, :3]) * o.AU < 20


def test_elements_round_trip():
    el = (1.3, 0.2, 5.0, 40.0, 300.0, 170.0)
    y = o.from_elements(*el, o.J2000)
    assert o.elements(y, o.J2000)[0] == pytest.approx(el, abs=1e-7)


def test_sunlight_push():
    """1 m2/kg at 1 au feels 1361/c = 4.54e-6 m/s2, against the Sun's pull of 5.93e-3."""
    assert o.PUSH / o.MU[o.SUN] == pytest.approx(4.54e-6 / 5.93e-3, rel=0.002)


def test_real_asteroid():
    """Our fit to real sightings of 2005 VL1 is good to under an arcsecond and agrees with the Minor Planet Center."""
    s = o.Sightings(o.read80(json.loads((o.RAW / 'obs' / '2005_VL1.json').read_text())[0]['OBS80']))
    t, y = o.known('K05V01L')
    mid = s.t.mean()
    f = o.Fit(o.path(y, t, mid, t, 1e-10)(mid)[0, 0], mid, s, 0, tol=1e-10)
    assert f.rms < 1
    assert f.ok.mean() > 0.85
    ours = o.elements(o.path(f.y, mid, mid, t, 1e-10)(t)[0], t)[0]
    assert ours[:3] == pytest.approx(o.elements(y, t)[0, :3], abs=2e-3)


def test_sunlight_push_matches_project_pluto():
    """Bill Gray's own program gives 0.0145 m2/kg for 2018 AV2 and 0.0077 for 2010 KQ."""
    for name, gray in (('2018 AV2', 0.01448), ('2010 KQ', 0.00770)):
        _, f = search.track(name)
        assert f.rms < 0.6
        assert abs(f.push[0] - gray) < 3 * f.push[1]


def test_flyby_of_2020_so():
    """From sightings up to 28 November 2020: closest to Earth on 1 December at 0.13 Moon distances, as NASA reported."""
    rows = [r for r in fb.page('2020 SO') if r[0] < o.jd(2020, 11, 29)]
    t, el = fb.SO_START
    f = fb.fit(rows, t, o.from_elements(*el, t))
    g = np.arange(o.jd(2020, 11, 30), o.jd(2020, 12, 3), 1 / 1440)
    d = np.linalg.norm(o.path(f.y, f.t0, f.t0 - 1, g[-1])(g)[:, 0, :3] - o.EPH.pos(399, g), axis=1) / o.LUNAR
    assert d.min() == pytest.approx(0.13, abs=0.005)
    assert o.date(g[d.argmin()]).date().isoformat() == '2020-12-01'


def test_push_from_size():
    """The rule used for untracked rockets gives 2020 SO's stage a push inside the 0.013 to 0.019 we measured."""
    row = next(r for r in catalog.around_sun() if r['JCAT'] == 'D00127')
    assert 0.013 < np.median(clouds.push(row, np.random.default_rng(0), 500)) < 0.019


@pytest.mark.parametrize(('name', 'home'), [('Venera-2', 'Venus'), ('Delta 356', 'Earth')])
def test_departure_orbits_start_at_the_right_planet(name, home):
    row = next(r for r in catalog.around_sun() if r['Name'] == name)
    assert row['Parent'] == home
    for day, y in clouds.departures(row, 12):
        leave = o.path(y, day, day - 20, day, 1e-9)
        times = np.arange(day - 20, day, 0.5)
        assert np.linalg.norm(leave(times)[:, 0, :3] - o.EPH.pos(clouds.BODY[home], times), axis=1).min() < 0.05


def test_launch_list():
    days = fb.launches()
    assert np.abs(days - o.jd(1966, 9, 20)).min() < 1
    assert catalog.when('1966 Sep 20 1232') == pytest.approx(o.jd(1966, 9, 20) + (12 + 32 / 60) / 24)


def test_score():
    """Two of four paths come home, one of them on a launch day."""
    launch = o.jd(1966, 9, 20)
    passes = np.array([[0, launch, 0.001, 0.0], [1, launch + 400, 0.001, 0.0], [2, launch, 0.02, 0.0]])
    r = fb.score(passes, 4, o.jd(2015), np.array([launch]))
    assert (r['share'], r['best']) == (0.5, 0.25)
