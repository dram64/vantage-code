"""Look for the few well-tracked lost craft among the sightings nobody could explain (MPC isolated tracklet file)."""
import json
import sys

import numpy as np

import flyback as fb
import orbit as o

# name -> (published Sun-centred starting orbit, or None)
TARGETS = {
    '2020 SO': fb.SO_START,
    '2018 AV2': (o.jd(2018, 1, 19), (1.029147132, 0.02933445, 0.122007, 347.610893, 110.815416, 19.215146)),
    '2010 KQ': (o.jd(2009, 12, 10), (0.96660990, 0.0316577, 0.07281, 307.31161, 119.10050, 4.86597)),
    'Tesla Roadster': (o.jd(2018, 3, 17), (1.32527333, 0.2559537, 1.07826, 317.17445, 177.41653, 26.47030)),
    'MSL Centaur': None,
    'Solar Orbiter Centaur': None,
}


def first_guess(rows):
    """Starting orbit from sightings alone: try every distance and closing speed for the densest day of data."""
    s = o.Sightings(rows)
    t0 = np.median(s.t)
    m = np.abs(s.t - t0) < 0.6
    s = s.keep(m)
    t0 = s.t.mean()
    x = np.vander(s.t - t0, 3, increasing=True)
    c = np.linalg.lstsq(x, s.dir, rcond=None)[0]
    u = c[0] / np.linalg.norm(c[0])
    w = (c[1] - u * (u @ c[1])) / np.linalg.norm(c[0])
    e = np.linalg.lstsq(x, s.obs, rcond=None)[0]
    r, d = (g.ravel() for g in np.meshgrid(np.geomspace(3e-4, 0.1, 50), np.linspace(-0.008, 0.008, 41)))
    y = np.zeros((len(r), 8))
    y[:, :3] = e[0] + r[:, None] * u
    y[:, 3:6] = e[1] + d[:, None] * u + r[:, None] * w
    y[:, 6] = 0.013
    res, sig = o.residuals(y, t0, s, 1e-8)
    cost = ((res / sig[:, None]) ** 2).sum((0, 1))
    fits = []
    for j in np.argsort(cost)[:40:8]:
        try:
            fits.append(o.Fit(y[j], t0, s, 0, rounds=40, tol=1e-9))
        except (np.linalg.LinAlgError, FloatingPointError, ValueError):
            pass
    best = min(fits, key=lambda f: f.chi2 / f.ok.mean())
    return t0, best.y


def after_flyby(rows):
    """2020 SO's December 2020 flyby changed its orbit: carry the earlier orbit through it, then fit only what came after."""
    f = np.load(o.RAW / 'proof.npz')
    t = o.jd(2020, 12, 20)
    y = o.path(f['y'], float(f['t0']), float(f['t0']) - 1, t)(t)[0, 0]
    rows = [r for r in rows if r[0] > o.jd(2020, 12, 3)]
    return rows, fb.fit(rows, t, y)


def track(name):
    rows = fb.page(name)
    if name == '2020 SO':
        return after_flyby(rows)
    start = TARGETS[name]
    if start:
        t, y = start[0], o.from_elements(*start[1], start[0])
        y[6] = 0.012
    else:
        t, y = first_guess(rows)
    f = fb.fit(rows, t, y)
    return rows, f


def visible(v, d_sun, d_earth, mag):
    """Expected brightness from the brightness H the object would have at 1 au, using the usual asteroid law (G 0.15)."""
    cosine = np.clip((d_sun**2 + d_earth**2 - v**2) / (2 * d_sun * d_earth), -1, 1)
    tan = np.tan(np.arccos(cosine) / 2)
    return mag + 5 * np.log10(d_sun * d_earth) - 2.5 * np.log10(0.85 * np.exp(-3.33 * tan**0.63) + 0.15 * np.exp(-1.87 * tan**1.22))


def absolute(f, rows):
    r = [x for x in rows if np.isfinite(x[5])]
    s = o.Sightings(r)
    u, d, _ = o.look(o.path(f.y, f.t0, s.t.min() - 1, s.t.max() + 1), s)
    p = s.obs + u[:, 0] * d
    sun = o.EPH.pos(10, s.t)
    return float(np.median(np.array([x[5] for x in r]) - visible(np.linalg.norm(s.obs - sun, axis=1), np.linalg.norm(p - sun, axis=1), d[:, 0], 0.0)))


FAINT = 23.0
SHIFTS = (0, 365, -365, 730, -730, 1096, -1096, 1461, -1461)


class Pile:
    """One row per unexplained one-night track: first and last sighting."""

    def __init__(self, tracks=None):
        if tracks is None:
            z = np.load(o.RAW / 'tracks.npz')
            ok = (z['n'] >= 2) & (z['t1'] - z['t0'] > 0.005)
            tracks = {k: z[k][ok] for k in z.files}
        self.d = tracks
        self.t = (self.d['t0'] + self.d['t1']) / 2
        self.dir = o.unit((self.d['ra0'] + self.d['ra1']) / 2, (self.d['de0'] + self.d['de1']) / 2)
        a, b = o.unit(self.d['ra0'], self.d['de0']), o.unit(self.d['ra1'], self.d['de1'])
        self.rate = (b - a) / (self.d['t1'] - self.d['t0'])[:, None]
        self.mag = self.d['mag']


def sky(y, t0, times, h):
    """Every orbit at every time, seen from Earth's centre: direction, distance, motion (rad/day), brightness."""
    pos = np.full((len(times), len(y), 6), np.nan)
    for end in (times[-1] + 1, times[0] - 1):
        side = times >= t0 if end > t0 else times < t0
        if side.any():
            pos[side] = o.swarm(y, t0, end, 1e-9, grid=times[side])[2]
    earth, ev, sun = o.EPH.pos(399, times), o.EPH.vel(399, times), o.EPH.pos(10, times)
    d = pos[:, :, :3] - earth[:, None]
    d -= pos[:, :, 3:] * (np.linalg.norm(d, axis=2) / o.C)[..., None]
    r = np.linalg.norm(d, axis=2)
    u = d / r[..., None]
    w = pos[:, :, 3:] - ev[:, None]
    w = (w - (w * u).sum(2)[..., None] * u) / r[..., None]
    return u, r, w, visible(np.linalg.norm(earth - sun, axis=1)[:, None], np.linalg.norm(pos[:, :, :3] - sun[:, None], axis=2), r, h)


STEP = 0.25


def bright_times(y, t0, h, lo, hi):
    """Quarter-day steps at which at least one possible orbit is bright enough to be seen."""
    days = np.arange(lo, hi, 2.0)
    mag = sky(y, t0, days, h)[3]
    ok = np.nanmin(mag, 1) < FAINT + 0.3
    fine = (days[ok][:, None] + np.arange(-1, 1, STEP)).ravel()
    return np.unique(np.round(fine / STEP) * STEP), days, mag


def match(pile, clones, t0, h, times, shifts=SHIFTS):
    """Tracks whose place, motion and brightness fit some possible orbit. Shifted dates give the chance rate."""
    u, r, w, mag = sky(clones, t0, times, h)
    gaps = []
    for x in u:
        cos = np.clip(x @ x.T, -1, 1)
        np.fill_diagonal(cos, -1)
        gaps.append(np.sqrt(2 - 2 * np.nanmax(cos, 1)))
    between = np.minimum(np.nanquantile(np.array(gaps), 0.9, axis=1), 0.05)
    out, looked = {}, {}
    for shift in shifts:
        when = o.tdb(pile.t) + shift
        g = np.clip(np.searchsorted(times, when), 1, len(times) - 1)
        g -= (when - times[g - 1]) < (times[g] - when)
        i = np.flatnonzero(np.abs(times[g] - when) <= STEP / 2 + 1e-6)
        found = []
        for part in np.array_split(i, max(len(i) // 3000, 1)):
            gi, dt = g[part], (when[part] - times[g[part]])[:, None, None]
            gap = np.linalg.norm(u[gi] + w[gi] * dt - pile.dir[part][:, None], axis=2)
            drift = np.linalg.norm(w[gi] - pile.rate[part][:, None], axis=2)
            speed, size = np.linalg.norm(w[gi], axis=2), o.R_EARTH / r[gi]
            room = 1.2 * size + 0.0005 + between[gi][:, None] + 0.02 * speed
            pm = pile.mag[part][:, None]
            fit = (gap < room) & (drift < 0.1 * speed + 6.5 * size + 0.0005) & (np.isnan(pm) | (np.abs(pm - mag[gi]) < 1.5))
            gap = np.where(fit, gap, 9)
            found += [(int(part[a]), int(gap[a].argmin()), float(gap[a].min())) for a in np.flatnonzero(fit.any(1))]
        out[shift], looked[shift] = found, len(i)
    return out, looked


def planted(pile, f, days, h, times, count=200):
    """Share of made-up sightings the search recovers. Each comes from a different possible orbit the search has not
    seen, observed at the time of a real track, with that telescope's position on the turning Earth."""
    rng = np.random.default_rng(5)
    orbits = fb.spread(f, days, count + 1, seed=99)[1:]
    late = pile.t
    grid = times[::8]
    mag = sky(orbits, f.t0, grid, h)[3]
    fake = {k: [] for k in ('t0', 't1', 'ra0', 'ra1', 'de0', 'de1', 'mag')}
    for c in range(count):
        good = np.flatnonzero(mag[:, c] < FAINT - 0.5)
        if not len(good):
            continue
        g = grid[rng.choice(good)]
        near = late[(late >= g - 0.5) & (late < g + 0.5)]
        if not len(near):
            continue
        t = rng.choice(near)
        site = o.SITES[str(rng.choice(['F51', 'G96', '703', 'I52', 'V06']))]
        utc = np.array([t - 0.02, t + 0.02])
        obs = o.EPH.pos(399, o.tdb(utc)) + o.observer(utc, [site] * 2)
        p = o.path(orbits[c], f.t0, min(t, f.t0) - 1, max(t, f.t0) + 1, 1e-9)(o.tdb(utc))[:, 0]
        v = p[:, :3] - obs
        v -= p[:, 3:6] * np.linalg.norm(v, axis=1)[:, None] / o.C
        v /= np.linalg.norm(v, axis=1)[:, None]
        for e in (0, 1):
            fake[f't{e}'].append(utc[e])
            fake[f'ra{e}'].append(np.degrees(np.arctan2(v[e, 1], v[e, 0])) % 360)
            fake[f'de{e}'].append(np.degrees(np.arcsin(v[e, 2])))
        fake['mag'].append(np.interp(t, grid, mag[:, c]) + rng.normal(0, 0.3))
    return Pile({k: np.array(v) for k, v in fake.items()}) if fake['t0'] else None


def confirm(pile, i, rows, f):
    """Fit again without any known sighting from that telescope and night, then see how far off the track is.

    A true match lands within a few arcseconds and stays there when it is added to the fit.
    """
    d = pile.d
    code = d['obs'][i].decode()
    if code not in o.SITES:
        return None
    same = [r for r in rows if r[4] == code and abs(r[0] - pile.t[i]) < 0.3]
    rows = [r for r in rows if r not in same]
    try:
        f = o.Fit(f.y, f.t0, o.Sightings(rows), 2, prior=fb.PRIOR, tol=1e-10)
    except (np.linalg.LinAlgError, FloatingPointError, ValueError):
        return None
    ends = [(float(d[f't{e}'][i]), float(d[f'ra{e}'][i]) % 360, float(d[f'de{e}'][i]), o.SITES[code], code, np.nan) for e in (0, 1)]
    s = o.Sightings(ends)
    u, _, _ = o.look(o.path(f.y, f.t0, min(s.t.min(), f.t0) - 1, max(s.t.max(), f.t0) + 1, 1e-10), s)
    miss = np.degrees(np.linalg.norm(u[:, 0] - s.dir, axis=1)).max()
    both = sorted(rows + ends, key=lambda r: r[0])
    try:
        g = o.Fit(f.y, f.t0, o.Sightings(both), 2, prior=fb.PRIOR, tol=1e-10)
    except (np.linalg.LinAlgError, FloatingPointError, ValueError):
        return None
    new = [k for k, r in enumerate(both) if r in ends]
    err = np.abs(g.res[:, new]).max()
    return {'already_listed': len(same), 'miss_arcsec': float(miss * 3600), 'left_over_arcsec': float(err), 'kept': bool(g.ok[new].all()), 'rms_before': float(f.rms), 'rms_after': float(g.rms),
            'push': float(g.y[6])}


def look_for(name, pile):
    rows, f = track(name)
    days = rows[-1][0] - rows[0][0]
    h = absolute(f, rows)
    clones = fb.spread(f, days, 150)
    lo, hi = max(rows[0][0] - 12 * 365, o.jd(1995)), o.jd(2034, 12, 1)
    times, coarse, mag = bright_times(clones, f.t0, h, lo, hi)
    past = times[times < o.jd(2026, 12, 15)]
    found, looked = match(pile, clones, f.t0, h, past)
    hits = []
    for shift, hit in found.items():
        for i, _, gap in sorted(hit, key=lambda x: x[2])[:40]:
            if shift == 0:
                near = f
                hits.append({'track': pile.d['lab'][i].decode().strip(), 'site': pile.d['obs'][i].decode(), 'date': str(o.date(pile.t[i]))[:16], 'gap_deg': float(np.degrees(gap)),
                             'mag': None if np.isnan(pile.mag[i]) else float(pile.mag[i]), 'check': confirm(pile, i, rows, near)})
    fake = planted(pile, f, days, h, past)
    caught = len(match(fake, clones, f.t0, h, past, (0,))[0][0]) / len(fake.t) if fake else None
    years = 2000 + (coarse - o.J2000) / 365.25
    share = (mag < FAINT).mean(1)
    chances = {int(y): float(share[np.floor(years) == y].max()) for y in np.unique(np.floor(years)) if share[np.floor(years) == y].max() > 0.02}
    out = {'name': name, 'planted': len(fake.t) if fake else 0, 'recovered': caught, 'years': chances, 'days': days, 'sightings': len(rows), 'rms': float(f.rms), 'push': f.push[0].item(), 'push_error': float(f.push[1]), 'h': h,
           'nights': len(np.unique(past.astype(int))), 'matches': len(found[0]), 'chance': [len(found[s]) for s in SHIFTS[1:]],
           'looked': looked[0], 'hits': hits}
    print(json.dumps(out, indent=1), flush=True)
    return out


if __name__ == '__main__':
    pile = Pile()
    print(len(pile.t), 'tracks with motion', flush=True)
    results = []
    for name in sys.argv[1:] or TARGETS:
        results.append(look_for(name, pile))
        (o.RAW / 'search.json').write_text(json.dumps(results))
