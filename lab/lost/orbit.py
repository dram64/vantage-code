"""Orbits under the pull of the Sun, planets and Moon plus the push of sunlight.

Units: au, days (TDB), barycentric equatorial J2000. A state is x, y, z, vx, vy, vz, k, q:
k is the push of sunlight away from the Sun, in m2 of area per kg of mass, and q is the smaller
sideways push (along the orbit) that a tumbling body also gets, in the same unit.
"""
import datetime as dt
import struct
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp
from scipy.integrate._ivp import dop853_coefficients as dop

HERE = Path(__file__).parent
RAW = HERE / 'raw'
AU = 149597870.7
DAY = 86400.0
C = 299792.458 * DAY / AU
J2000 = 2451545.0
ARCSEC = 206264.80624709636
R_EARTH = 6378.137 / AU
LUNAR = 384400 / AU
SUNLIGHT = 1361 / 299792458  # N/m2 at 1 au
PUSH = SUNLIGHT * DAY**2 / (AU * 1000)  # au/day2 at 1 au for 1 m2/kg

GM_KM = {
    10: 132712440041.279419, 1: 22031.868551, 2: 324858.592, 399: 398600.435507, 301: 4902.800118,
    4: 42828.375816, 5: 126712764.1, 6: 37940584.8418, 7: 5794556.4, 8: 6836527.10058,
}
BODIES = list(GM_KM)
SUN, EARTH, MOON = 0, 3, 4
MU = np.array(list(GM_KM.values())) * DAY**2 / AU**3
POLE_J2 = 1.0826e-3


class Ephemeris:
    """Reads Chebyshev position records from a NAIF SPK file."""

    def __init__(self, path=RAW / 'de440s.bsp'):
        data = path.read_bytes()
        record = struct.unpack('<i', data[76:80])[0]
        self.seg = {}
        while record:
            start = (record - 1) * 1024
            following, _, count = map(int, struct.unpack('<3d', data[start:start + 24]))
            for i in range(count):
                at = start + 24 + 40 * i
                body, _, _, _, first, last = struct.unpack('<6i', data[at + 16:at + 40])
                arr = np.frombuffer(data, '<f8', last - first + 1, (first - 1) * 8)
                init, length, size, n = arr[-4:]
                coef = arr[:-4].reshape(int(n), int(size))[:, 2:].reshape(int(n), 3, -1) / AU
                self.seg[body] = init / DAY + J2000, length / DAY, coef
            record = following

    def raw(self, body, t, rate=False):
        start, length, coef = self.seg[body]
        i = np.clip(((t - start) // length).astype(int), 0, len(coef) - 1)
        c = coef[i]
        if rate:
            c = np.polynomial.chebyshev.chebder(c, axis=2) * 2 / length
        return (c @ np.polynomial.chebyshev.chebvander(2 * (t - start - i * length) / length - 1, c.shape[2] - 1)[..., None])[..., 0]

    def pos(self, body, t):
        t = np.atleast_1d(np.asarray(t, float))
        return self.raw(body, t) + (self.raw(3, t) if body in (399, 301) else 0)

    def vel(self, body, t):
        t = np.atleast_1d(np.asarray(t, float))
        return self.raw(body, t, True) + (self.raw(3, t, True) if body in (399, 301) else 0)


class Table:
    """The same polynomials cut to shared 4-day pieces, so all bodies are read in one step. 1950 to 2035."""
    START, STEP, TERMS = 2433264.5, 4.0, 14

    def __init__(self, eph):
        n = int((2464329 - self.START) / self.STEP)
        x = np.cos(np.pi * (np.arange(self.TERMS) + 0.5) / self.TERMS)
        t = self.START + self.STEP * (np.arange(n)[:, None] + (x + 1) / 2)
        values = np.stack([eph.pos(b, t.ravel()).reshape(n, -1, 3) for b in BODIES], 1)
        basis = np.polynomial.chebyshev.chebvander(x, self.TERMS - 1)
        self.coef = np.einsum('kj,nbjc->nbck', np.linalg.inv(basis), values).reshape(n, -1, self.TERMS)
        self.earth_rate = np.polynomial.chebyshev.chebder(self.coef[:, 3 * EARTH:3 * EARTH + 3], axis=2) * 2 / self.STEP

    def _at(self, t):
        x = (np.asarray(t, float) - self.START) / self.STEP
        i = x.astype(int)
        if x.min() < 0 or i.max() >= len(self.coef):
            raise ValueError('time outside 1950 to 2035')
        return i, np.polynomial.chebyshev.chebvander(2 * (x - i) - 1, self.TERMS - 1)[..., None]

    def all(self, t):
        """Position of every body in BODIES, shape (time, body, 3)."""
        i, c = self._at(t)
        return (self.coef[i] @ c).reshape(len(i), -1, 3)

    def earth_vel(self, t):
        i, c = self._at(t)
        return (self.earth_rate[i] @ c[:, :-1])[..., 0]


EPH = Ephemeris()
TAB = Table(EPH)


def accel(t, y):
    d = TAB.all(t) - y[:, None, :3]
    r2 = (d * d).sum(2)
    r = np.sqrt(r2)
    a = ((MU / (r2 * r))[..., None] * d).sum(1)
    h, v, rs = -d[:, SUN], y[:, 3:6], r[:, SUN, None]
    a += MU[SUN] / (C * C * rs**3) * ((4 * MU[SUN] / rs - (v * v).sum(1)[:, None]) * h + 4 * (h * v).sum(1)[:, None] * v)
    a += PUSH * y[:, 6:7] * h / rs**3
    if y[:, 7].any():
        side = v - (v * h).sum(1)[:, None] * h / rs**2
        a += PUSH * y[:, 7:8] * side / (np.linalg.norm(side, axis=1)[:, None] * rs**2)
    e, re = -d[:, EARTH], r[:, EARTH, None]
    z2 = 5 * (e[:, 2:] / re) ** 2
    a += 1.5 * POLE_J2 * MU[EARTH] * R_EARTH**2 / re**5 * e * (z2 - np.array([1, 1, 3]))
    return np.concatenate([v, a, np.zeros((len(y), 2))], 1)


def path(y0, t0, lo, hi, tol=1e-11):
    """Fly a few near-identical orbits together; returns f(t) -> (time, orbit, 8)."""
    y0 = np.atleast_2d(y0)
    n = len(y0)

    def rhs(t, y):
        return accel(np.array([t]), y.reshape(n, 8)).ravel()

    def leg(end):
        return solve_ivp(rhs, (t0, end), y0.ravel(), 'DOP853', rtol=tol, atol=tol * 0.1, dense_output=True, max_step=20).sol

    late = leg(hi) if hi > t0 else None
    early = leg(lo) if lo < t0 else None

    def at(t):
        t = np.atleast_1d(t)
        out = np.empty((len(t), n, 8))
        for sol, m in ((late, t >= t0), (early, t < t0)):
            if m.any():
                out[m] = sol(t[m]).T.reshape(-1, n, 8) if sol else y0
        return out

    return at


def hermite(ya, yb, h, s):
    """Cubic position between two states a time h apart, s in 0..1 (all arrays per orbit)."""
    s, h = s[:, None], h[:, None]
    return ((1 + 2 * s) * (1 - s) ** 2 * ya[:, :3] + s * (1 - s) ** 2 * h * ya[:, 3:6]
            + s * s * (3 - 2 * s) * yb[:, :3] + s * s * (s - 1) * h * yb[:, 3:6])


def hermite_rate(ya, yb, h, s):
    s, h = s[:, None], h[:, None]
    return ((6 * s * s - 6 * s) * (ya[:, :3] - yb[:, :3]) / h + (3 * s * s - 4 * s + 1) * ya[:, 3:6]
            + (3 * s * s - 2 * s) * yb[:, 3:6])


def swarm(y0, t0, t1, tol=1e-9, near=0.05, grid=None):
    """Fly many orbits, each with its own step size, so a close pass by one does not blur the rest.

    Returns final states, close passes (orbit, time, miss distance au, speed au/day) and, if a grid of
    times is given, barycentric positions and velocities there. An orbit that meets the Earth stops there.
    """
    y = np.array(y0, float)
    n = len(y)
    sign = np.sign(t1 - t0)
    t = np.full(n, float(t0))
    h = np.full(n, 0.5)
    going = np.ones(n, bool)
    passes, out = [], None
    if grid is not None:
        grid = np.asarray(grid, float)
        out = np.full((len(grid), n, 6), np.nan)
    f = accel(t, y)
    e0 = TAB.all(t)[:, EARTH]
    ev0 = TAB.earth_vel(t)
    while going.any():
        i = np.flatnonzero(going)
        hi = np.minimum(h[i], np.abs(t1 - t[i]))
        hs = (hi * sign)[:, None]
        k = np.zeros((13, len(i), 8))
        k[0] = f[i]
        for s in range(1, 12):
            k[s] = accel(t[i] + dop.C[s] * hs[:, 0], y[i] + hs * np.tensordot(dop.A[s, :s], k[:s], 1))
        yn = y[i] + hs * np.tensordot(dop.B, k[:12], 1)
        tn = t[i] + hs[:, 0]
        k[12] = accel(tn, yn)
        scale = tol * (0.1 + np.maximum(np.abs(y[i]), np.abs(yn)))[:, :6]
        e5 = ((np.tensordot(dop.E5, k, 1)[:, :6] / scale) ** 2).sum(1)
        e3 = ((np.tensordot(dop.E3, k, 1)[:, :6] / scale) ** 2).sum(1)
        err = hi * e5 / np.sqrt(np.maximum((e5 + 0.01 * e3) * 6, 1e-300))
        if not np.isfinite(err).all():
            raise FloatingPointError('an orbit went through the centre of a planet')
        ok = err < 1
        h[i] = np.minimum(hi * np.clip(0.9 * np.maximum(err, 1e-12) ** -0.125, 0.2, 6), 12)
        if not ok.any():
            continue
        j, yo, to = i[ok], y[i[ok]], t[i[ok]]
        yn, tn, hh = yn[ok], tn[ok], hs[ok, 0]
        e1, ev1 = TAB.all(tn)[:, EARTH], TAB.earth_vel(tn)
        ra = np.concatenate([yo[:, :3] - e0[j], yo[:, 3:6] - ev0[j]], 1)
        rb = np.concatenate([yn[:, :3] - e1, yn[:, 3:6] - ev1], 1)
        da, db = (ra[:, :3] * ra[:, 3:]).sum(1) * sign, (rb[:, :3] * rb[:, 3:]).sum(1) * sign
        turn = np.flatnonzero((da < 0) & (db >= 0) & (np.linalg.norm(rb[:, :3], axis=1) < near + 0.05))
        if len(turn):
            s = np.linspace(0, 1, 201)
            q = np.stack([hermite(ra[turn], rb[turn], hh[turn], np.full(len(turn), x)) for x in s])
            d = np.linalg.norm(q, axis=2)
            m = d.argmin(0)
            for a, (b, c) in enumerate(zip(turn, m, strict=True)):
                if d[c, a] < near:
                    speed = np.linalg.norm(ra[b, 3:] * (1 - s[c]) + rb[b, 3:] * s[c])
                    passes.append((j[b], to[b] + s[c] * hh[b], d[c, a], speed))
        if out is not None:
            lo, up = np.minimum(to, tn), np.maximum(to, tn)
            for g in np.flatnonzero((grid >= lo.min()) & (grid <= up.max())):
                m = (grid[g] >= lo) & (grid[g] <= up)
                if m.any():
                    part = yo[m], yn[m], hh[m], (grid[g] - to[m]) / hh[m]
                    out[g, j[m]] = np.concatenate([hermite(*part), hermite_rate(*part)], 1)
        y[j], t[j], f[j], e0[j], ev0[j] = yn, tn, k[12][ok], e1, ev1
        hit = np.linalg.norm(rb[:, :3], axis=1) < R_EARTH
        for a in np.flatnonzero(hit):
            passes.append((j[a], tn[a], R_EARTH, np.linalg.norm(rb[a, 3:])))
        going[j[hit | (np.abs(t1 - tn) < 1e-9)]] = False
    return y, np.array(passes).reshape(-1, 4), out


# ---- telescopes and sightings

LEAPS = [
    (1972, 1), (1972, 7), (1973, 1), (1974, 1), (1975, 1), (1976, 1), (1977, 1), (1978, 1), (1979, 1), (1980, 1),
    (1981, 7), (1982, 7), (1983, 7), (1985, 7), (1988, 1), (1990, 1), (1991, 1), (1992, 7), (1993, 7), (1994, 7),
    (1996, 1), (1997, 7), (1999, 1), (2006, 1), (2009, 1), (2012, 7), (2015, 7), (2017, 1),
]


def jd(y, m=1, d=1.0):
    return dt.date(int(y), int(m), 1).toordinal() + 1721424.5 + float(d) - 1


def date(t):
    return dt.datetime(2000, 1, 1, 12) + dt.timedelta(days=float(t) - J2000)


LEAP_JD = np.array([jd(*x) for x in LEAPS])


def tdb(utc):
    utc = np.asarray(utc, float)
    return utc + (9 + np.maximum(np.searchsorted(LEAP_JD, utc, 'right'), 1) + 32.184) / DAY


def _sites():
    out = {}
    for line in (RAW / 'obscodes.html').read_text('latin1').splitlines():
        try:
            out[line[:3]] = float(line[4:13]), float(line[13:21]), float(line[21:30])
        except ValueError:
            pass
    return out


SITES = _sites()


def _rot(axis, a):
    c, s, z, o = np.cos(a), np.sin(a), np.zeros_like(a), np.ones_like(a)
    m = {'x': [[o, z, z], [z, c, s], [z, -s, c]], 'y': [[c, z, -s], [z, o, z], [s, z, c]], 'z': [[c, s, z], [-s, c, z], [z, z, o]]}[axis]
    return np.array(m) if np.ndim(a) == 0 else np.moveaxis(np.array(m), -1, 0)


def observer(utc, places):
    """Observer minus Earth's centre, J2000. places: east longitude (deg), rho cos phi', rho sin phi'."""
    utc = np.asarray(utc, float)
    lon, rc, rs = np.asarray(places, float).T
    d = utc - J2000
    cen = d / 36525
    node = np.radians(125.04452 - 1934.136261 * cen)
    sun, moon = np.radians(280.4665 + 36000.7698 * cen), np.radians(218.3165 + 481267.8813 * cen)
    dpsi = (-17.20 * np.sin(node) - 1.32 * np.sin(2 * sun) - 0.23 * np.sin(2 * moon) + 0.21 * np.sin(2 * node)) / ARCSEC
    deps = (9.20 * np.cos(node) + 0.57 * np.cos(2 * sun) + 0.10 * np.cos(2 * moon) - 0.09 * np.cos(2 * node)) / ARCSEC
    eps = np.radians(23.4392911 - 0.0130042 * cen)
    theta = np.radians((280.46061837 + 360.98564736629 * d + 0.000387933 * cen**2 + lon) % 360) + dpsi * np.cos(eps)
    x = np.stack([rc * np.cos(theta), rc * np.sin(theta), rs], 1) * R_EARTH
    zeta = (2306.2181 * cen + 0.30188 * cen**2) / ARCSEC
    z = (2306.2181 * cen + 1.09468 * cen**2) / ARCSEC
    th = (2004.3109 * cen - 0.42665 * cen**2) / ARCSEC
    prec = _rot('z', -z) @ _rot('y', th) @ _rot('z', -zeta)
    nut = _rot('x', -(eps + deps)) @ _rot('z', -dpsi) @ _rot('x', eps)
    return np.einsum('nji,nj->ni', nut @ prec, x)


def unit(ra, dec):
    a, d = np.radians(ra), np.radians(dec)
    return np.stack([np.cos(d) * np.cos(a), np.cos(d) * np.sin(a), np.sin(d)], -1)


def geodetic(lat, lon, alt=0.0):
    f = np.radians(lat)
    n = 6378.137 / np.sqrt(1 - 0.00669438 * np.sin(f) ** 2)
    return lon, (n + alt) * np.cos(f) / 6378.137, (n * 0.99330562 + alt) * np.sin(f) / 6378.137


def _angle(s):
    p = s.split()
    return sum(float(x) / 60**i for i, x in enumerate(p))


def read80(text):
    """MPC 80-column lines -> rows (UTC, RA deg, Dec deg, place, code, magnitude). Space and radar lines are skipped."""
    rows, roving = [], {}
    lines = [ln for ln in text.splitlines() if len(ln) >= 80 and ln[15:19].isdigit()]
    for ln in lines:
        if ln[14] == 'v':
            roving[ln[15:32]] = geodetic(float(ln[44:55]), float(ln[34:44]))
    for ln in lines:
        code = ln[77:80]
        if ln[14] in 'SsRrvXx' or (ln[14] == 'V' and ln[15:32] not in roving):
            continue
        place = roving.get(ln[15:32]) if ln[14] == 'V' else SITES.get(code)
        if place is None or place == (0.0, 0.0, 0.0):
            continue
        try:
            utc = jd(ln[15:19], ln[20:22], ln[23:32])
            ra = 15 * _angle(ln[32:44])
            dec = _angle(ln[45:56]) * (-1 if ln[44] == '-' else 1)
        except ValueError:
            continue
        mag = ln[65:70].strip()
        rows.append((utc, ra, dec, place, code, float(mag) if mag.replace('.', '').isdigit() else np.nan))
    return sorted(rows, key=lambda r: r[0])


class Sightings:
    SHARP = {'F51': 0.25, 'F52': 0.25, '673': 0.3, '568': 0.25, 'T12': 0.25, 'T14': 0.25, 'H01': 0.4, 'I52': 0.5, 'G96': 0.5}

    def __init__(self, rows, clock=1.0):
        self.rows = rows
        self.utc = np.array([r[0] for r in rows])
        self.t = tdb(self.utc)
        ra, dec = np.array([r[1] for r in rows]), np.array([r[2] for r in rows])
        self.code = np.array([r[4] for r in rows])
        self.obs = EPH.pos(399, self.t) + observer(self.utc, [r[3] for r in rows])
        self.dir = unit(ra, dec)
        a, d = np.radians(ra), np.radians(dec)
        self.east = np.stack([-np.sin(a), np.cos(a), 0 * a], 1)
        self.north = np.stack([-np.sin(d) * np.cos(a), -np.sin(d) * np.sin(a), np.cos(d)], 1)
        base = np.array([self.SHARP.get(c, 0.8) for c in self.code])
        base = np.where(self.utc < 2447893, 2.0, base)
        night = np.array([hash((c, int(u + 0.2))) for c, u in zip(self.code, self.utc, strict=True)])
        _, back, count = np.unique(night, return_inverse=True, return_counts=True)
        self.sigma = base * np.sqrt(np.maximum(count[back] / 4, 1))
        self.clock = clock

    def keep(self, mask):
        return Sightings([r for r, m in zip(self.rows, mask, strict=True) if m], self.clock)


def look(at, s):
    """Where each orbit appears from each sighting's telescope: unit vectors, distance (au), sky rate (rad/day)."""
    y = at(s.t)
    d = y[:, :, :3] - s.obs[:, None]
    for _ in range(3):
        lt = np.linalg.norm(d, axis=2) / C
        d = y[:, :, :3] - y[:, :, 3:6] * lt[..., None] - s.obs[:, None]
    r = np.linalg.norm(d, axis=2)
    u = d / r[..., None]
    ve = EPH.vel(399, s.t)[:, None]
    w = y[:, :, 3:6] - ve
    return u, r, np.linalg.norm(w - (w * u).sum(2)[..., None] * u, axis=2) / r


def residuals(y, t0, s, tol=1e-11):
    """Sky error east and north in arcseconds, and its expected size: (2, sighting, orbit), (sighting,)."""
    u, _, rate = look(path(y, t0, min(s.t.min(), t0) - 0.1, max(s.t.max(), t0) + 0.1, tol), s)
    d = (u - s.dir[:, None]) * ARCSEC
    sig = np.hypot(s.sigma, rate[:, 0] * ARCSEC * s.clock / DAY)
    return np.stack([(d * s.east[:, None]).sum(2), (d * s.north[:, None]).sum(2)]), sig


STEP = np.array([1e-7] * 3 + [1e-9] * 3 + [1e-3] * 2)


class Fit:
    """Least-squares orbit. push: 0 holds the sunlight push at its start, 1 fits it, 2 fits the sideways push too.

    prior = (push, its spread, sideways push, its spread) keeps a short arc from giving nonsense.
    """

    def __init__(self, y, t0, s, push=1, rounds=25, cut=3.5, tol=1e-11, prior=None):
        n = 6 + push
        extra = np.zeros((push, n))
        if prior:
            for i in range(push):
                extra[i, 6 + i] = 1 / prior[2 * i + 1]
        y = np.array(y, float)
        ok, lam, best = np.ones(len(s.t), bool), 1e-3, None
        for turn in range(rounds):
            res, sig = residuals(np.vstack([y, y + np.eye(8)[:n] * STEP[:n, None]]), t0, s, tol)
            w = 1 / sig
            r = res[:, :, 0] * w
            size = np.hypot(*r)
            cost = np.minimum(size, 6 * np.median(size) + 3).__pow__(2).sum()
            pull = np.array([(y[6 + i] - prior[2 * i]) / prior[2 * i + 1] for i in range(push)]) if prior else np.zeros(push)
            cost += (pull**2).sum()
            if best is None or cost <= best[0]:
                settled = best is not None and best[0] - cost < 1e-4 * cost
                jac = (res[:, :, 1:] - res[:, :, :1]) / STEP[:n] * w[:, None]
                best = cost, y, r, jac, res[:, :, 0], pull
                lam /= 10
                limit = max(cut, cut * 1.48 * np.median(size) / 1.18)
                new = size < limit
                if settled and turn > 3 and (new == ok).all():
                    break
                ok = new
            else:
                lam *= 10
                if lam > 1e10:
                    break
            _, y0, r, jac, _, pull = best
            a, b = np.vstack([jac[:, ok].reshape(-1, n), extra]), np.r_[r[:, ok].ravel(), pull]
            scale = np.sqrt((a * a).sum(0))
            a = a / scale
            y = y0.copy()
            y[:n] -= np.linalg.solve(a.T @ a + lam * np.eye(n), a.T @ b) / scale
        cost, self.y, r, jac, res, _ = best
        self.t0, self.ok, self.n = t0, ok, n
        a = np.vstack([jac[:, ok].reshape(-1, n), extra])
        scale = np.sqrt((a * a).sum(0))
        a = a / scale
        self.chi2 = (r[:, ok] ** 2).sum() / (2 * ok.sum() - n)
        self.cov = np.linalg.inv(a.T @ a) / np.outer(scale, scale) * max(self.chi2, 1)
        self.rms = np.sqrt((res[:, ok] ** 2).mean())
        self.res = res
        self.push = self.y[6], np.sqrt(self.cov[6, 6]) if push else 0.0
        self.side = self.y[7], np.sqrt(self.cov[7, 7]) if push == 2 else 0.0

    def clones(self, count, seed=0, widen=1.0):
        rng = np.random.default_rng(seed)
        val, vec = np.linalg.eigh(self.cov / np.outer(STEP[:self.n], STEP[:self.n]))
        z = rng.standard_normal((count, self.n)) * np.sqrt(np.maximum(val, 0)) * widen
        out = np.tile(self.y, (count, 1))
        out[:, :self.n] += (z @ vec.T) * STEP[:self.n]
        out[0] = self.y
        return out


# ---- elements

OBLIQUITY = np.radians(84381.448 / 3600)
TO_ECL = np.array([[1, 0, 0], [0, np.cos(OBLIQUITY), np.sin(OBLIQUITY)], [0, -np.sin(OBLIQUITY), np.cos(OBLIQUITY)]])


def from_elements(a, e, inc, node, peri, mean, t, push=0.0):
    """Sun-centred ecliptic elements (au, deg) -> state."""
    inc, node, peri, m = np.radians([inc, node, peri, mean])
    m = (m + np.pi) % (2 * np.pi) - np.pi
    big = m + e * np.sin(m)
    for _ in range(50):
        big -= (big - e * np.sin(big) - m) / (1 - e * np.cos(big))
    n = np.sqrt(MU[SUN] / a**3)
    b = np.sqrt(1 - e * e)
    q = np.array([a * (np.cos(big) - e), a * b * np.sin(big), 0])
    v = np.array([-a * np.sin(big), a * b * np.cos(big), 0]) * n / (1 - e * np.cos(big))
    r = _rot('z', np.array(-node)) @ _rot('x', np.array(-inc)) @ _rot('z', np.array(-peri))
    sun = np.r_[EPH.pos(10, t)[0], EPH.vel(10, t)[0]]
    return np.r_[np.r_[TO_ECL.T @ r @ q, TO_ECL.T @ r @ v] + sun, push, 0]


def elements(y, t):
    """States -> a, e, inc, node, peri, mean anomaly (Sun-centred ecliptic, deg)."""
    y = np.atleast_2d(y)
    r = (y[:, :3] - EPH.pos(10, t)) @ TO_ECL.T
    v = (y[:, 3:6] - EPH.vel(10, t)) @ TO_ECL.T
    mu, d = MU[SUN], np.linalg.norm(r, axis=1)
    h = np.cross(r, v)
    ev = np.cross(v, h) / mu - r / d[:, None]
    e = np.linalg.norm(ev, axis=1)
    a = 1 / (2 / d - (v * v).sum(1) / mu)
    inc = np.arccos(h[:, 2] / np.linalg.norm(h, axis=1))
    node = np.arctan2(h[:, 0], -h[:, 1])
    line = np.stack([np.cos(node), np.sin(node), 0 * node], 1)
    side = np.cross(h / np.linalg.norm(h, axis=1)[:, None], line)
    peri = np.arctan2((ev * side).sum(1), (ev * line).sum(1))
    big = np.arctan2((r * v).sum(1) / np.sqrt(mu * np.abs(a)), 1 - d / a)
    return np.stack([a, e, *np.degrees([inc, node % (2 * np.pi), peri % (2 * np.pi), (big - e * np.sin(big)) % (2 * np.pi)])], 1)


def known(name):
    """Latest catalogue orbit of a near-Earth asteroid from the MPC's NEA.txt, by packed designation."""
    for line in open(RAW / 'NEA.txt'):
        if line[:7].strip() == name:
            return mpc_orbit(line)
    raise KeyError(name)


def packed_epoch(s):
    return jd({'I': 1800, 'J': 1900, 'K': 2000}[s[0]] + int(s[1:3]), int(s[3], 36), int(s[4], 36))


def mpc_orbit(line):
    t = packed_epoch(line[20:25])
    m, peri, node, inc, e, a = (float(line[i:j]) for i, j in ((26, 35), (37, 46), (48, 57), (59, 68), (70, 79), (92, 103)))
    return t, from_elements(a, e, inc, node, peri, m, t)
