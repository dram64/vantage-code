"""Entry, parachute and descent of a Mars Exploration Rover capsule: point mass, drag only, rotating Mars.

Every number below is published. D&K = Desai & Knocke 2004 (NTRS 20040095912). SEP = heat shield separation study
(NTRS 20110012167). PDS = Withers entry profiles (doi 10.17189/1518941). DSC = Desai et al. 2003 (NTRS 20030065170).
"""
from pathlib import Path

import numpy as np

from atmos import GAMMA, R, Z

MU, J2, OMEGA = 4.282838233e13, 0.001958616, 7.088218e-5  # SEP table 3
RE, RP = 3396.19e3, 3376.20e3
EARTH_G = 9.80665
AREA = np.pi * 2.648 ** 2 / 4  # PDS
SHIELD = 89.6  # kg dropped 20 s after the parachute, SEP table 3
CHUTE_AREA = 178.7  # m2, full-size MER parachute, Cruz et al. 2003 (NTRS 20030064894)
CHUTE_CD = 0.405  # same report, wind tunnel, Mars conditions
CHUTE_FIT = 1.134  # the one tuned number: set so Spirit reaches its rockets at the real 69.2 m/s; Opportunity is the test
BACK_M, BACK_CD = [0.30, 0.55, 0.75, 0.95], [1.107, 1.1058, 1.1742, 1.2834]  # SEP table 1
FILL = 1.0  # s from trigger to full parachute, our simplification
ROCKETS = 120.0  # m above ground, D&K
NOSE = 0.66  # m, DSC figure 2

# Entry states from spacecraft navigation files, listed in PDS: r, lat, lon, inertial speed, angle below horizon, azimuth
CRAFT = {
    'spirit': dict(entry=(3522202.1, -17.749196, 161.77632, 5627.5267, 11.494375, 79.025420), mass=827.0, q=725.0, site='gusev'),
    'opportunity': dict(entry=(3522201.3, -2.9091901, 340.90205, 5698.6452, 11.469960, 86.503350), mass=832.3, q=750.0, site='meridiani'),
}

# D&K table 1. Key -> (limit, which side is safe)
RULES = {
    'time': (57.0, 'min'),      # s from parachute to rockets
    'rocket_speed': (93.0, 'max'),  # m/s
    'chute_q': (900.0, 'max'),  # Pa
    'chute_mach': (2.1, 'max'),
    'shield_mach': (0.6, 'max'),
    'lander_g': (0.53, 'max'),  # Earth g when the lander is lowered on its tether
    'peak_g': (8.0, 'max'),
    'heat_rate': (56.5, 'max'),  # W/cm2
    'heat_load': (3815.0, 'max'),  # J/cm2
}


def drag_table():
    """Capsule drag measured along Spirit's entry (PDS), against thinness of the air and against Mach number."""
    a = np.loadtxt(Path(__file__).parent / 'raw/MER2.TAB')
    ca, mach, kn = a[:, 32], a[:, 38], a[:, 40]
    ok = ca > 0
    thin = ok & (kn > 1e-4)
    k = np.linspace(-4, np.log10(kn[thin].max()), 25)
    lk = np.log10(np.where(kn > 0, kn, 1))
    ck = np.array([np.median(ca[thin][np.abs(lk[thin] - x) < 0.15]) for x in k])
    m = np.arange(1.75, 23, 0.5)
    late = ok & (kn <= 1e-4)
    near = [ca[late][np.abs(mach[late] - x) < 0.4] for x in m]
    m, cm = np.array([(x, np.median(c)) for x, c in zip(m, near, strict=True) if len(c)]).T
    return k, ck, np.r_[0.3, 0.55, 0.75, 0.95, m], np.r_[1.01, 1.05, 1.12, 1.23, cm]  # below Mach 1: SEP table 2


KN_X, KN_C, MA_X, MA_C = drag_table()
KN_RHO = 43.49e-3 / (np.sqrt(2) * np.pi * 4.46e-10 ** 2 * 6.02214e23 * 2.648)  # Knudsen number x density


def capsule_cd(rho, mach):
    kn = np.log10(KN_RHO / rho)
    return np.where(kn > -4, np.interp(kn, KN_X, KN_C), np.interp(mach, MA_X, MA_C))


def entry_state(r, lat, lon, v, down, az, n):
    """Mars-fixed position and velocity from the inertial entry state."""
    lat, lon = np.radians(lat), np.radians(lon)
    down, az = np.radians(np.broadcast_to(down, n)), np.radians(az)
    up = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    east = np.array([-np.sin(lon), np.cos(lon), 0])
    north = np.cross(up, east)
    pos = np.broadcast_to(r * up[:, None], (3, n)).copy()
    vel = v * (-np.sin(down) * up[:, None] + np.cos(down) * (np.sin(az) * east + np.cos(az) * north)[:, None])
    vel = vel - OMEGA * np.array([-pos[1], pos[0], np.zeros(n)])
    return np.concatenate([pos, vel])


def height(pos, offset):
    r = np.sqrt((pos ** 2).sum(0))
    s2 = (pos[2] / r) ** 2
    return r - RE * (1 - (1 - RP / RE) * s2) - offset, r


class Air:
    """Log density, temperature and eastward wind on the fixed heights: one profile, plus each flight's own errors."""

    def __init__(self, logrho, temp, wind, drho=None, gust=0.0):
        self.a = logrho, temp, wind
        self.drho, self.gust = None if drho is None else drho.ravel(), gust
        self.start = None if drho is None else np.arange(len(drho)) * drho.shape[1]

    def at(self, z):
        x = np.clip((z - Z[0]) / (Z[1] - Z[0]), 0, len(Z) - 1.001)
        i = x.astype(int)
        f = x - i
        rho, t, w = (a.take(i) * (1 - f) + a.take(i + 1) * f for a in self.a)
        if self.drho is not None:
            j = self.start + i
            rho = rho + self.drho.take(j) * (1 - f) + self.drho.take(j + 1) * f
        return np.exp(rho), t, w + self.gust


def fly(air, craft, n, down=0.0, mass=0.0, cd=1.0, chute=1.0, back=1.0, trigger=0.0, floor=-3000.0, offset=0.0, dt=1.0, coast=1.0, keep=False, vacuum=False):
    """Fly n capsules. down (deg), mass (kg), trigger (Pa) are errors added; cd, chute, back multiply drag.

    Stops at `floor` metres above the datum and reports speed and time at every height below parachute opening,
    so one flight answers for any ground level. coast > 1 takes longer steps before the hard braking, to save time.
    """
    e = craft['entry']
    y = entry_state(*e[:4], e[4] + down, e[5], n)
    m = np.broadcast_to(craft['mass'] + mass, n).astype(float).copy()
    one = np.ones(n)
    cd, chute, back = cd * one, chute * one, back * one
    # The capsule senses its slowing, not the wind pressure, so an error in drag moves the opening point too.
    target = craft['q'] / (2 * cd - 1) + trigger * one
    t = np.zeros(n)
    t_open = np.full(n, np.inf)
    phase = np.zeros(n, int)  # 0 capsule, 1 parachute, 2 heat shield gone, 3 lander on tether
    peak_q = np.zeros(n)
    out = {k: np.full(n, np.nan) for k in ('peak_g', 'peak_t', 'heat_rate', 'heat_load', 'open_t', 'open_h', 'open_v', 'chute_q', 'chute_mach', 'shield_mach', 'shield_v', 'lander_g', 'lander_v')}
    for k in ('peak_g', 'peak_t', 'heat_rate', 'heat_load'):
        out[k][:] = 0
    log = []

    def flow(y, phase, t):
        h, r = height(y[:3], offset)
        rho, temp, wind = air.at(h)
        rxy = np.sqrt(y[0] ** 2 + y[1] ** 2)
        rel = y[3:] - wind * np.array([-y[1] / rxy, y[0] / rxy, np.zeros(n)])
        v = np.sqrt((rel ** 2).sum(0))
        mach = v / np.sqrt(GAMMA * R * temp)
        body = np.where(phase < 2, capsule_cd(rho, mach) * (1 + (cd - 1) * np.interp(mach, [5, 10], [2, 1])), np.interp(mach, BACK_M, BACK_CD) * back)
        cda = body * AREA + np.where((phase > 0) & (t >= t_open + FILL - 1e-9), CHUTE_CD * CHUTE_FIT * CHUTE_AREA * chute, 0)
        q = 0.5 * rho * v * v
        return h, r, rho, v, mach, q, q * cda / m * (not vacuum), rel

    def rate(y, phase, t):
        _, r, _, v, _, _, dec, rel = flow(y, phase, t)
        x, yy, z, vx, vy, vz = y
        s = 1.5 * J2 * (RE / r) ** 2
        g = -MU / r ** 3
        c = 5 * (z / r) ** 2
        ax = g * x * (1 + s * (1 - c)) + OMEGA ** 2 * x + 2 * OMEGA * vy
        ay = g * yy * (1 + s * (1 - c)) + OMEGA ** 2 * yy - 2 * OMEGA * vx
        az = g * z * (1 + s * (3 - c))
        return np.concatenate([y[3:], np.array([ax, ay, az]) - dec * rel / v])

    prev, fine = None, dt
    for _ in range(int(900 / dt)):
        dt = fine * (coast if t[0] < 200 and (phase == 0).all() else 1)
        h, r, rho, v, mach, q, dec, _ = flow(y, phase, t)
        # The parachute fires when wind pressure falls through the target; step back to that moment.
        if prev is not None:
            hit = (phase == 0) & (q < target) & (peak_q > target)
            if hit.any():
                f = np.where(hit, (prev[1] - target) / np.where(hit, prev[1] - q, 1), 1)
                a, b, ya, yb = prev[2] * fine, rate(y, phase, t) * fine, prev[0], y
                y = np.where(hit, (2 * f ** 3 - 3 * f ** 2 + 1) * ya + (f ** 3 - 2 * f ** 2 + f) * a + (3 * f ** 2 - 2 * f ** 3) * yb + (f ** 3 - f ** 2) * b, y)
                t = np.where(hit, t - fine * (1 - f), t)
                phase = np.where(hit, 1, phase)
                t_open = np.where(hit, t, t_open)
                h, r, rho, v, mach, q, dec, _ = flow(y, phase, t)
                for k, x in (('open_t', t), ('open_h', h), ('open_v', v), ('chute_q', q), ('chute_mach', mach)):
                    out[k][hit] = x[hit]
        since = t - t_open
        drop = (phase == 1) & (since > 20 - 1e-6)
        if drop.any():
            out['shield_mach'][drop], out['shield_v'][drop] = mach[drop], v[drop]
            m[drop] -= SHIELD
            phase[drop] = 2
        low = (phase == 2) & (since > 30 - 1e-6)
        if low.any():
            out['lander_g'][low], out['lander_v'][low] = dec[low] / EARTH_G, v[low]
            phase[low] = 3
        peak_q = np.maximum(peak_q, q)
        first = phase == 0
        new = first & (dec / EARTH_G > out['peak_g'])
        out['peak_g'][new], out['peak_t'][new] = dec[new] / EARTH_G, t[new]
        heat = 1.9027e-4 * np.sqrt(rho / NOSE) * v ** 3 / 1e4  # Sutton & Graves 1971, W/cm2
        out['heat_rate'] = np.maximum(out['heat_rate'], np.where(first, heat, 0))
        out['heat_load'] += np.where(first, heat, 0) * dt
        log.append((t.copy(), h, v, phase.copy(), *(y.copy() if keep else ())))
        if (h < floor).all():
            break
        k1 = rate(y, phase, t)
        prev = (y, q, k1)
        k2 = rate(y + dt / 2 * k1, phase, t)
        k3 = rate(y + dt / 2 * k2, phase, t)
        k4 = rate(y + dt * k3, phase, t)
        y = y + dt / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
        t = t + dt
    out['log'] = [np.array([row[i] for row in log]) for i in range(len(log[0]))]
    return out


def reach(out, ground):
    """Time, and speed, when each flight is at rocket height above a given ground level (NaN if never)."""
    t, h, v = out['log'][:3]
    below = h < ground + ROCKETS
    i = np.where(below.any(0), below.argmax(0), 0)
    j, n = np.maximum(i - 1, 0), np.arange(h.shape[1])
    f = np.where(i > 0, (h[j, n] - ground - ROCKETS) / np.where(i > 0, h[j, n] - h[i, n], 1), np.nan)
    return t[j, n] + f * (t[i, n] - t[j, n]), v[j, n] + f * (v[i, n] - v[j, n])


def judge(out, ground):
    """Which published limits each flight broke on this ground level."""
    t, v = reach(out, ground)
    x = {k: out[k] for k in RULES if k in out}
    x['time'], x['rocket_speed'] = t - out['open_t'], v
    broke = {k: ~(x[k] >= lim) if side == 'min' else x[k] > lim for k, (lim, side) in RULES.items()}
    return broke, x


def scatter(rng, n):
    """Random errors for n flights. Published three-sigma spreads: D&K table 2, DSC tables 2-3, SEP table 4."""
    from scipy.ndimage import gaussian_filter1d
    noise = gaussian_filter1d(rng.standard_normal((n, len(Z) + 200)), 16, axis=1)[:, 100:-100]  # about 8 km tall ripples
    noise /= noise.std()
    # One sigma 7 % low down: what we measured the reanalysis to miss by at both landings (validate.py); D&K quote 8 %. 15 % above 60 km
    # (DSC). Half is a whole-column error, half is ripple.
    size = np.interp(Z, [0, 55e3, 65e3], [0.07, 0.07, 0.15])
    drho = size * (rng.standard_normal((n, 1)) + noise) / np.sqrt(2)
    wind = rng.standard_normal(n) * 40 / 3  # DSC: 40 m/s three sigma below 60 km
    kw = dict(
        down=rng.standard_normal(n) * 0.02 / 3,   # D&K, as navigated
        mass=rng.standard_normal(n) * 2.3 / 3,    # D&K
        cd=1 + rng.standard_normal(n) * 0.05 / 3,  # DSC: 5 % hypersonic, twice that below about Mach 5
        chute=rng.uniform(0.88, 1.12, n),         # D&K: uniform, 12 %
        back=1 + rng.standard_normal(n) * 0.05 / 3,  # D&K
    )
    return drho, wind, kw
