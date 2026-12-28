"""Fly the two real landings on their real days and compare with what the spacecraft recorded."""
import numpy as np

from atmos import RAW, SITES, Z, day, ground
from fetch_days import DAYS, SOL24
from marstime import mars
from sim import CRAFT, Air, RE, RP, fly, reach

# D&K tables 3 and 4, reconstructed column (heating: their 3DOF prediction, nothing was measured)
REAL = {
    'spirit': dict(peak_g=5.6, open_t=251, open_h=7540, open_v=411, chute_q=730, shield_t=271, rocket_t=339.4, fall=88.4, rocket_v=69.2),
    'opportunity': dict(peak_g=6.3, open_t=250.3, open_h=7520, open_v=434, chute_q=764, shield_t=270.3, rocket_t=336.3, fall=86.0, rocket_v=71.1),
}


def datum(site):
    """How far the real datum sits above the simple ellipsoid used in sim.height."""
    lat, lon = SITES[site]
    s2 = np.sin(np.radians(lat)) ** 2
    return 3396e3 + ground(lat, lon, 'r') - ground(lat, lon) - RE * (1 - (1 - RP / RE) * s2)


def real_day(name):
    utc, _, _, key, _ = DAYS[name]
    c = CRAFT[name]
    return day(f'openmars_{key}', c['site'], mars(utc)[0] - SOL24)


def measured_air(name, model):
    """The density the capsule itself felt, with reanalysis air below parachute opening."""
    a = np.loadtxt(RAW / f"{dict(spirit='MER2', opportunity='MER1')[name]}.TAB")
    lat, lon = SITES[CRAFT[name]['site']]
    rho = a[:, 42]
    h = a[:, 2] - (3396e3 + ground(lat, lon, 'r') - ground(lat, lon))
    ok = rho > 0
    o = np.argsort(h[ok])
    x = np.interp(Z, h[ok][o], np.log(rho[ok][o]))
    lo = Z < h[ok].min()
    hi = Z > h[ok].max()
    x[lo] = model[0][lo] + x[~lo][0] - model[0][~lo][0]
    x[hi] = model[0][hi]
    return np.array([x, model[1], np.zeros(len(Z))])


def air_check(name, heights=(10e3, 15e3, 20e3, 25e3, 30e3, 35e3, 40e3)):
    """Reanalysis density over measured density, minus one, at set heights (m)."""
    model = real_day(name)
    real = measured_air(name, model)
    return {int(h): float(np.exp(np.interp(h, Z, model[0] - real[0])) - 1) for h in heights}


def summary(name, air):
    c = CRAFT[name]
    o = fly(Air(*air), c, 1, offset=datum(c['site']))
    g = ground(*SITES[c['site']])
    t, v = reach(o, g)
    got = {k: float(o[k][0]) for k in ('peak_g', 'open_t', 'open_h', 'open_v', 'chute_q', 'chute_mach', 'shield_v', 'lander_g', 'heat_rate', 'heat_load')}
    # D&K heights are above the landing site
    got.update(open_h=got['open_h'] - g, shield_t=got['open_t'] + 20, rocket_t=float(t[0]), fall=float(t[0]) - got['open_t'], rocket_v=float(v[0]))
    return got


if __name__ == '__main__':
    miss = [x for name in REAL for x in air_check(name).values()]
    print('density miss, %:', np.round(np.array(miss) * 100, 1), 'rms', round(100 * np.sqrt(np.mean(np.square(miss))), 1))
    for name in REAL:
        air = real_day(name)
        a, b = summary(name, air), summary(name, measured_air(name, air))
        print(f'\n{name:12}{"real":>9}{"weather":>9}{"measured air":>14}')
        for k in {**REAL[name], **a}:
            print(f'{k:12}{REAL[name].get(k, np.nan):9.1f}{a[k]:9.2f}{b[k]:14.2f}')
