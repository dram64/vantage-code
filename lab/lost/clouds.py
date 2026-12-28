"""Where could each lost craft be now? Fly every departure orbit the catalogue allows forward to today."""
import json
import re

import numpy as np

import catalog
import orbit as o

NOW = o.jd(2026, 12, 23)
CLONES = 48
BODY = {'Earth': 3, 'Moon': 3, 'Mars': 4, 'Venus': 2, 'Mercury': 1, 'Jupiter': 5}
KIND = {'R': 'rocket stage', 'C': 'cover or part', 'P': 'spacecraft'}


def nothing_heard(r):
    """Stages and covers never spoke; spacecraft launched before 1975 with this status are all silent."""
    return r['Status'] == 'O' and (r['Type'][0] in 'RC' or int(r['LDate'][:4]) < 1975)


def push(r, rng, n):
    """Sunlight push from the average shadow of a tumbling cylinder; checked on 2020 SO in the tests."""
    size, wide = catalog.number(r['Length']), catalog.number(r['Diameter'])
    mass = catalog.number(r['DryMass']) or catalog.number(r['Mass'])
    k = 0.013
    if size and wide and mass:
        k = 1.3 * np.pi * (wide * size + wide**2 / 2) / 4 / mass
    return np.minimum(k, 0.3) * np.exp(rng.normal(0, 0.3, n))


def departures(r, n, seed=0):
    """Orbits that pass through the parent planet on the day of escape and match the listed near, far and tilt.

    The catalogue does not say which way the craft was heading, so inward and outward, north and south are all tried.
    """
    q, far, inc = (catalog.number(r[k]) for k in ('Perigee', 'Apogee', 'Inc'))
    t = catalog.when(r['SDate']) or catalog.when(r['LDate']) + 5
    if not q or not far or far <= q or inc is None or r['Parent'] not in BODY:
        return None
    rng = np.random.default_rng(seed)
    loose = '?' in r['PF'] + r['AF']
    day_error = 15 if not re.match(r'\d{4} \w{3} +\d+', r['SDate']) else 5 if '?' in r['SDate'] else 1
    out = []
    for i in range(n * 50):
        day = t + rng.normal(0, day_error)
        p = (o.EPH.pos(BODY[r['Parent']], day)[0] - o.EPH.pos(10, day)[0]) @ o.TO_ECL.T
        d = np.linalg.norm(p)
        a1, a2 = q + rng.normal(0, 0.01 if loose else 0.0005), far + rng.normal(0, 0.01 if loose else 0.0005)
        if not 0 < a1 < a2 or not a1 - 0.012 < d < a2 + 0.012:
            continue
        a, e = (a1 + a2) / 2, (a2 - a1) / (a2 + a1)
        x = np.clip((a - d) / (a * e), -1, 1)
        big = np.arccos(x) * (1 if i % 2 else -1)
        f = 2 * np.arctan2(np.sqrt(1 + e) * np.sin(big / 2), np.sqrt(1 - e) * np.cos(big / 2))
        lon = np.arctan2(p[1], p[0])
        up = i // 2 % 2
        node, peri = (lon, -f) if up else (lon + np.pi, np.pi - f)
        mean = big - e * np.sin(big) + np.sqrt(o.MU[0] / a**3) * 20
        tilt = max(inc + rng.normal(0, 0.3 if '?' in r['IF'] else 0.005), 0)
        out.append((day + 20, o.from_elements(a, e, tilt, np.degrees(node), np.degrees(peri), np.degrees(mean), day + 20)))
        if len(out) == n:
            return out
    return None


def spread(states):
    """Smallest arc of the sky around the Sun (deg) that holds two thirds of the possible places."""
    lon = np.sort(np.degrees(np.arctan2(states[:, 1], states[:, 0])) % 360)
    n = len(lon)
    k = int(np.ceil(0.68 * n))
    return float(((np.r_[lon, lon + 360][np.arange(n) + k - 1] - lon) % 360).min())


def main():
    rng = np.random.default_rng(7)
    craft, skipped = [], []
    for r in catalog.around_sun():
        if not nothing_heard(r):
            continue
        orbits = departures(r, CLONES)
        item = {'id': r['JCAT'], 'name': r['Name'], 'type': KIND[r['Type'][0]], 'launch': r['LDate'], 'length': catalog.number(r['Length'])}
        if orbits is None:
            skipped.append(item)
            continue
        craft.append(item | {'orbits': orbits, 'push': push(r, rng, CLONES)})
    print(len(craft), 'with an orbit,', len(skipped), 'without', flush=True)
    grid = np.arange(o.jd(1959), NOW + 1, 73.05)
    grid[-1] = NOW
    out = []
    for c in craft:
        # all of one craft's paths start on slightly different days: bring them to the last one
        t = max(x[0] for x in c['orbits'])
        y = np.array([np.r_[x[1][:6], k, 0] for x, k in zip(c['orbits'], c['push'], strict=True)])
        for i, (ti, _) in enumerate(c['orbits']):
            if ti < t:
                y[i] = o.swarm(y[i:i + 1], ti, t, 1e-8)[0][0]
        g = grid[grid > t]
        if not len(g):
            continue
        _, passes, pos = o.swarm(y, t, NOW + 0.5, 1e-8, grid=g)
        el = np.stack([o.elements(p, x) for p, x in zip(pos, g, strict=True)])
        last = (pos[-1, :, :3] - o.EPH.pos(10, g[-1])) @ o.TO_ECL.T
        ok = np.isfinite(last[:, 0])
        c = {k: v for k, v in c.items() if k not in ('orbits', 'push')}
        out.append(c | {'t': g.tolist(), 'el': np.round(el, 5).tolist(), 'spread': spread(last[ok]), 'back': len(set(passes[passes[:, 2] < o.LUNAR, 0]))})
        print(c['name'], round(out[-1]['spread'], 1), flush=True)
    (o.RAW / 'clouds.json').write_text(json.dumps({'craft': out, 'none': skipped}))


if __name__ == '__main__':
    main()
