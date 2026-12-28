"""Physics against textbook answers, then against the two real landings, then the page's copy of the code."""
import json
import subprocess
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

import sim
from atmos import RAW, SITES, R, Z, columns, day, ground
from fetch_days import DAYS, SOL24
from marstime import local_true_time, mars
from sim import CRAFT, Air, fly, judge, reach, scatter
from validate import REAL, air_check, datum, real_day, summary

HERE = Path(__file__).parent
PAGE = HERE.parents[1] / 'public/lab/landing'


def isothermal(rho0=0.0155, h=10e3):
    t = 3.711 * h / R
    return np.log(rho0) - Z / h, np.full(len(Z), t), np.zeros(len(Z))


def craft(v=5600.0, down=11.5, q=725.0):
    return dict(entry=(3522.2e3, 0.0, 0.0, v, down, 90.0), mass=827.0, q=q, site='gusev')


def test_hydrostatic_column_of_constant_temperature():
    lev = np.exp(-np.linspace(0.01, 11, 35))
    lr, _, _ = columns(np.array(700.0), np.full(35, 200.0), np.zeros(35), lev, np.array(-2000.0))
    h = R * 200 / 3.711
    i = np.searchsorted(Z, 20e3)
    # gravity weakens with height: use geopotential height
    geo = lambda z: z * 3.3895e6 / (3.3895e6 + z)  # noqa: E731
    assert np.exp(lr[i]) * R * 200 == pytest.approx(700 * np.exp(-(geo(20e3) - geo(-2000)) / h), rel=0.002)


def test_no_air_keeps_energy():
    o = fly(Air(*isothermal()), craft(down=2.0), 1, vacuum=True, keep=True, floor=60e3)
    y = np.array(o['log'][4:])[:, :, 0]
    r = np.sqrt((y[:3] ** 2).sum(0))
    p2 = 1.5 * (y[2] / r) ** 2 - 0.5
    u = -sim.MU / r * (1 - sim.J2 * (sim.RE / r) ** 2 * p2)
    e = 0.5 * (y[3:] ** 2).sum(0) + u - 0.5 * sim.OMEGA ** 2 * (y[0] ** 2 + y[1] ** 2)
    assert np.ptp(e) / abs(e[0]) < 1e-7


@pytest.mark.parametrize('down', [40.0, 60.0, 80.0])
def test_peak_braking_matches_allen_eggers(down, monkeypatch):
    """Steep entry through thin exponential air: peak braking = v^2 sin(angle) / (2 e H), whatever the capsule."""
    monkeypatch.setattr(sim, 'OMEGA', 0.0)
    monkeypatch.setattr(sim, 'capsule_cd', lambda rho, mach: np.full_like(rho, 1.7))
    h, v = 8e3, 7000.0
    o = fly(Air(*isothermal(h=h)), craft(v=v, down=down, q=0.0), 1, floor=5e3, dt=0.1)
    # gravity speeds the capsule up a little before it meets the air, so compare at the speed it arrives with
    t, z, speed = o['log'][:3]
    arrive = speed.max()
    r1, r2 = 3522.2e3, sim.RE + 30e3
    angle = np.arccos(np.cos(np.radians(down)) * v * r1 / (arrive * r2))
    assert o['peak_g'][0] * 9.80665 == pytest.approx(arrive ** 2 * np.sin(angle) / (2 * np.e * h), rel=0.03)


def test_falls_at_terminal_speed_under_the_parachute():
    o = fly(Air(*isothermal()), craft(), 1, floor=-2500.0)
    z, v = reach(o, 0.0)
    rho = 0.0155 * np.exp(-120 / 10e3)
    cda = sim.CHUTE_CD * sim.CHUTE_FIT * sim.CHUTE_AREA + 1.107 * sim.AREA
    slow = np.sqrt(2 * (827 - sim.SHIELD) * 3.72 / (rho * cda))
    assert v[0] == pytest.approx(slow, rel=0.02)


def test_half_the_time_step_changes_nothing_that_matters():
    a, b = (fly(Air(*real_day('spirit')), CRAFT['spirit'], 1, dt=dt) for dt in (1.0, 0.25))
    assert a['open_h'][0] == pytest.approx(b['open_h'][0], abs=5)
    assert a['peak_g'][0] == pytest.approx(b['peak_g'][0], rel=0.003)


def test_mars_clock_at_the_real_landings():
    # Published: Spirit about 14:26 and Opportunity about 13:13 local true time; seasons 327.7 and 339.1
    assert mars(datetime(2004, 1, 4, 4, 35))[1] == pytest.approx(327.7, abs=0.1)
    assert mars(datetime(2004, 1, 25, 4, 55))[1] == pytest.approx(339.1, abs=0.1)
    assert local_true_time(datetime(2004, 1, 4, 4, 35), 175.47) == pytest.approx(14.43, abs=0.1)
    assert local_true_time(datetime(2004, 1, 25, 4, 55), 354.47) == pytest.approx(13.22, abs=0.1)


def test_weather_matches_what_the_capsules_felt():
    miss = np.array([x for name in REAL for x in air_check(name).values()])
    assert np.sqrt((miss ** 2).mean()) < 0.08


def test_surface_pressure_at_insight():
    """Reanalysis against the 733 Pa used by Karlgaard et al. 2020 (scaled from Curiosity's barometer)."""
    utc, _, _, key, _ = DAYS['insight']
    lr, t, _ = day(f'openmars_{key}', 'insight', mars(utc)[0] - SOL24)
    p = np.exp(np.interp(-2613, Z, lr)) * R * np.interp(-2613, Z, t)
    assert p == pytest.approx(733, rel=0.03)


def test_opportunity_which_nothing_was_tuned_to():
    got, real = summary('opportunity', real_day('opportunity')), REAL['opportunity']
    assert got['peak_g'] == pytest.approx(real['peak_g'], rel=0.05)
    assert got['open_h'] == pytest.approx(real['open_h'], abs=700)
    assert got['open_v'] == pytest.approx(real['open_v'], rel=0.03)
    assert got['rocket_v'] == pytest.approx(real['rocket_v'], rel=0.05)
    assert got['rocket_t'] == pytest.approx(real['rocket_t'], abs=5)


def test_our_scatter_is_close_to_the_mission_teams():
    """Desai and Knocke 2004, table 3, three sigma: opening height 2.5 km, time to rockets 36 s, pressure 70 Pa."""
    drho, wind, kw = scatter(np.random.default_rng(5), 3000)
    a = real_day('spirit')
    o = fly(Air(*a, drho, wind), CRAFT['spirit'], 3000, offset=datum('gusev'), floor=-1800, **kw)
    _, x = judge(o, ground(*SITES['gusev']))
    assert 3 * o['open_h'].std() == pytest.approx(2500, rel=0.2)
    assert 3 * np.nanstd(x['time']) == pytest.approx(36, rel=0.2)
    assert 3 * o['chute_q'].std() == pytest.approx(70, rel=0.2)


@pytest.mark.skipif(not (PAGE / 'air.bin').exists(), reason='export.py has not run')
@pytest.mark.parametrize('name', list(CRAFT))
def test_page_flies_like_python(name):
    from run import errors
    d = np.load(RAW / 'air.npz')
    res = json.loads((PAGE / 'results.json').read_text(encoding='utf8'))
    i = int(np.argmax(res['places'][name]['fail'][0]))
    out = subprocess.run(['node', str(HERE / 'parity.mjs'), str(i), name], capture_output=True, text=True, check=True).stdout
    page = np.array(json.loads(out))
    n, c = len(page), CRAFT[name]
    a = d[f"air_{c['site']}"][np.searchsorted(d['sol'], res['sol'][i])].astype(float)
    drho, wind, kw = errors()
    g = ground(*SITES[c['site']])
    o = fly(Air(*a, drho[:n], wind[:n]), c, n, offset=datum(c['site']), floor=g + 100, **{k: v[:n] for k, v in kw.items()})
    _, x = judge(o, g)
    assert np.abs(page[:, 0] - o['open_t']).max() < 1.5
    assert np.abs(page[:, 1] - (o['open_h'] - g)).max() < 250
    assert ((page[:, 2] < 57) == (x['time'] < 57)).mean() > 0.97


@pytest.mark.skipif(not (PAGE / 'air.bin').exists(), reason='export.py has not run')
@pytest.mark.parametrize('name', list(CRAFT))
def test_game_hangs_as_long_as_our_flights_and_can_be_won(name):
    """Opened where the real one would open, the game's parachute takes as long as our tested flights; careful flying lands."""
    res = json.loads((PAGE / 'results.json').read_text(encoding='utf8'))
    worst = int(np.argmax(res['places'][name]['fail'][0]))
    for i in (100, worst):
        rows = json.loads(subprocess.run(['node', str(HERE / 'fall.mjs'), str(i), name], capture_output=True, text=True, check=True).stdout)
        assert np.mean([r[1] for r in rows]) == pytest.approx(np.mean([r[0] for r in rows]), rel=0.06)
        assert all(r[3] == 'soft' and r[4] > 5 for r in rows if r[1] > 30)  # with less time than that, thin air has already lost it
