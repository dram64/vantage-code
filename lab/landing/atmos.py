"""Turn reanalysis columns into density, sound speed and wind against true height at one place."""
from pathlib import Path

import numpy as np

RAW = Path(__file__).parent / 'raw'
R, GAMMA, G0, RM = 190.78, 1.33, 3.711, 3.3895e6  # gas constant: Karlgaard et al. 2020; gamma: CO2 at 200-250 K
Z = np.arange(-6e3, 130.1e3, 500.0)  # heights above the Mars datum (areoid), m
SITES = {'gusev': (-14.57, 175.47), 'meridiani': (-1.95, 354.47), 'insight': (4.50, 135.62)}


def mola(name='t'):
    """Quarter-degree map: 't' height above datum, 'r' distance from the centre of Mars less 3396 km."""
    return np.fromfile(RAW / f'meg{name}90n000cb.img', '>i2').reshape(720, 1440).astype(float)


def ground(lat, lon, name='t'):
    m = mola(name)
    return m[int((90 - lat) * 4), int((lon % 360) * 4)]


def model_ground():
    """Height of the ground inside the reanalysis model (it is smoother than the real ground, and not published).

    Over a whole day, pressure at one height hardly changes across the tropics, so the model's own surface
    pressure gives its ground height; the average is tied to the measured map.
    """
    f = RAW / 'model_ground.npz'
    if f.exists():
        d = np.load(f)
        return d['lat'], d['lon'], d['z'], d['mola']
    m = np.roll(mola(), 720, axis=1)  # start at 180 W, as the reanalysis does
    zs = []
    for p in sorted((RAW / 'atm').glob('*_full.npz')):
        d = np.load(p)
        lat, lon = d['lat'], d['lon']
        ps = np.exp(np.log(d['ps'][:, 12:22]).mean(0))
        h = R * d['T'][:, :14].mean((0, 1)) / G0
        cell = np.array([[np.roll(m, 10, 1)[int((90 - a - 2.5) * 4):int((90 - a + 2.5) * 4), int((o + 180) * 4):int((o + 180) * 4) + 20].mean() for o in lon] for a in lat])
        z = -h * np.log(ps / 610)
        zs.append(z - z.mean() + cell.mean())
    np.savez(f, lat=lat, lon=lon, z=np.mean(zs, 0), mola=cell, spread=np.std(zs, 0))
    return lat, lon, np.mean(zs, 0), cell


def columns(ps, T, u, lev, z0):
    """(..., level) columns on a ground at z0 -> log density, temperature, wind on the fixed heights Z."""
    ls = np.log(np.r_[1.0, lev])
    t = np.concatenate([T[..., :1], T], -1)
    dphi = R * 0.5 * (t[..., 1:] + t[..., :-1]) * (ls[:-1] - ls[1:])
    h = np.cumsum(dphi, -1) / G0  # geopotential height above ground
    zg = z0[..., None] + h
    z = zg * RM / (RM - zg)
    shape = np.broadcast_shapes(ps.shape, T.shape[:-1])
    out = np.empty((3, *shape, len(Z)))
    z, T, u = (np.broadcast_to(x, (*shape, len(lev))).reshape(-1, len(lev)) for x in (z, T, u))
    lnp = np.log(np.broadcast_to(ps, shape).reshape(-1, 1) * lev)
    for k in range(len(z)):
        tz = np.interp(Z, z[k], T[k])
        lp = np.interp(Z, z[k], lnp[k])
        lo, hi = Z < z[k, 0], Z > z[k, -1]  # beyond the model: constant temperature
        for end, i in ((lo, 0), (hi, -1)):
            lp[end] = lnp[k, i] - (Z[end] - z[k, i]) * G0 * (RM / (RM + Z[end])) ** 2 / (R * T[k, i])
        i = np.unravel_index(k, shape)
        out[0][i], out[1][i], out[2][i] = lp - np.log(R * tz), tz, np.interp(Z, z[k], u[k])
    return out


def corners(lat, lon, site):
    """The four grid cells around a site and their weights."""
    a, o = SITES[site]
    o = (o + 180) % 360 - 180
    i = int(np.searchsorted(-lat, -a)) - 1
    d = (o - lon) % 360
    j = int(np.argmin(d))
    j2 = int(np.argmin((o + 5 - lon) % 360))
    fy, fx = (lat[i] - a) / (lat[i] - lat[i + 1]), d[j] / 5
    return [(i, j, (1 - fy) * (1 - fx)), (i, j2, (1 - fy) * fx), (i + 1, j, fy * (1 - fx)), (i + 1, j2, fy * fx)]


def day(name, site, sol):
    """Profile over a site at an exact moment, from a file saved by fetch_days.py."""
    d = np.load(RAW / 'atm' / f'{name}_full.npz')
    lat, lon, zm, _ = model_ground()
    s = d['steps']
    f = np.clip((sol - d['sol'][s[0]]) * 12, 0, 1)
    out = 0
    for i, j, w in corners(lat, lon, site):
        for k, wt in ((0, 1 - f), (1, f)):
            out = out + w * wt * columns(d['ps'][s[k], 12 + i, j], d['T'][k, :, i, j], d['u'][k, :, i, j], d['lev'], zm[i, j])
    return out
