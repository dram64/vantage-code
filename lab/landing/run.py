"""Fly the lander on every day of the record. Usage: python run.py air | fly <part 0-2> | season <part 0-2>"""
import sys
from functools import lru_cache

import numpy as np

from atmos import RAW, SITES, columns, corners, ground, model_ground
from fetch import LAT, SPAN
from sim import CRAFT, RULES, Air, fly, judge, scatter
from validate import datum

FLIGHTS = 2000
RAISE = (0, 1000, 2000, 3000)  # m above the real landing place
STEP = {'gusev': 0, 'meridiani': 6}  # 02:00 or 14:00 at 0 E: about 13:40 at each site, close to the real landings


def air():
    """One afternoon profile per day per site, from the fetched pieces."""
    lat, lon, zm, _ = model_ground()
    rows = {}
    for f in sorted((RAW / 'atm').glob('openmars_my*.npz')):
        if 'full' in f.name:
            continue
        d = np.load(f)
        for site, s in STEP.items():
            cols = list(SPAN[s])
            out = dust = ps = 0
            for i, j, w in corners(lat, lon, site):
                p = d['ps'][s // 6::2, LAT.start + i, j]
                out = out + w * columns(p, d[f'T{s}'][:, :, i, cols.index(j)], d[f'u{s}'][:, :, i, cols.index(j)], d['lev'], np.full(len(p), zm[i, j]))
                dust = dust + w * d['dust'][:, LAT.start + i, j]
                ps = ps + w * p
            band = d['dust'][:, LAT].mean((1, 2))
            for k in range(len(ps)):
                rows.setdefault(round(float(d['sol'][::12][k])), {})[site] = (out[:, k], d['ls'][::12][k] % 360, dust[k], band[k], ps[k])
    sols = np.array(sorted(rows))
    first = {name: rows[sols[0]][name] for name in STEP}
    keep = {'sol': sols, 'ls': np.array([rows[s]['gusev'][1] for s in sols])}
    keep['my'] = 28 + np.cumsum(np.r_[0, np.diff(keep['ls']) < -180])
    if keep['ls'][0] > 300:
        keep['my'] -= 1
    for site in first:
        for k, name in enumerate(('air', 'ls_', 'dust', 'band', 'ps')):
            if name != 'ls_':
                keep[f'{name}_{site}'] = np.array([rows[s][site][k] for s in sols], np.float32)
    np.savez(RAW / 'air.npz', **keep)
    print(len(sols), 'days', keep['my'][[0, -1]], keep['ls'][[0, -1]], 'gaps', np.diff(sols)[np.diff(sols) != 1])


@lru_cache
def errors():
    return scatter(np.random.default_rng(2004), FLIGHTS)


def flown(name, profile):
    """Share of flights breaking each limit on each ground level, and the highest safe ground."""
    c = CRAFT[name]
    g = ground(*SITES[c['site']])
    drho, wind, kw = errors()
    o = fly(Air(*profile, drho, wind), c, FLIGHTS, offset=datum(c['site']), floor=g + 100, coast=2.5, **kw)
    share = []
    for up in RAISE:
        broke, x = judge(o, g + up)
        share.append([np.any(list(broke.values()), 0).mean(), *(broke[k].mean() for k in RULES)])
        if up == 0:
            mean = [o['open_h'].mean() - g, np.nanmean(x['time']), o['peak_g'].mean(), np.nanmean(x['rocket_speed'])]
    return np.array(share), mean


def sweep(kind, part):
    d = np.load(RAW / 'air.npz')
    out = RAW / 'runs'
    out.mkdir(exist_ok=True)
    block = d['sol'].astype(int) // 60
    for b in np.unique(block)[part::3]:
        f = out / f'{kind}_{b:04d}.npz'
        days = np.flatnonzero((block == b) & (d['my'] >= 28) & ((kind == 'fly') | (d['sol'].astype(int) % 4 == 0)))
        if not len(days) or f.exists() and len(np.load(f)['sol']) == len(days):
            continue
        res = {'sol': d['sol'][days]}
        for name, c in CRAFT.items():
            x = d[f"air_{c['site']}"]
            share, mean = [], []
            for i in days:
                p = x[i] if kind == 'fly' else usual(d, x, i)
                s, m = flown(name, p.astype(float))
                share.append(s)
                mean.append(m)
            res[f'share_{name}'], res[f'mean_{name}'] = np.array(share, np.float32), np.array(mean, np.float32)
        np.savez(f, **res)
        print(f.name, res['share_spirit'][:, 0, 0].mean(), flush=True)


def usual(d, x, i, width=5.0):
    """Season average: the same week of the Mars year in all the other years."""
    gap = np.abs((d['ls'] - d['ls'][i] + 180) % 360 - 180)
    return x[(gap < width / 2) & (d['my'] != d['my'][i])].mean(0)


if __name__ == '__main__':
    if sys.argv[1] == 'air':
        air()
    else:
        sweep(sys.argv[1], int(sys.argv[2]))
