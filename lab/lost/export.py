"""Write public/lab/lost/results.json, craft.json and flyback.json from the finished runs."""
import datetime as dt
import json

import numpy as np

import catalog
import flyback as fb
import orbit as o

OUT = o.HERE.parents[1] / 'public' / 'lab' / 'lost'
SOURCES = [
    ('Isolated Tracklet File, near-Earth orbits and asteroid sightings, Minor Planet Center', 'https://minorplanetcenter.net/data', 'Data files may be reused with credit'),
    ('General Catalog of Artificial Space Objects, Jonathan McDowell', 'https://planet4589.org/space/gcat/', 'CC BY 4.0'),
    ('Sightings of 2020 SO, 2018 AV2, 2010 KQ and boosters, collected by Bill Gray, Project Pluto', 'https://www.projectpluto.com/pluto/mpecs/pseudo.htm', 'Used for the calculation, not republished'),
    ('Planet positions DE440s, NASA NAIF', 'https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/', 'Public domain'),
]
LIMITS = [
    'The flight back in time gives the year, not the launch. Several launches in 1966 fit 2020 SO about as well as Surveyor 2.',
    'We added a small sideways push from sunlight after a first try without it missed the Earth by 14 Moon distances. Its size comes from the sightings, but adding it was a choice made after seeing that miss.',
    'The clouds use catalogue orbits rounded to three decimals. The catalogue does not say which way a craft was heading, so every direction that fits is included.',
    'The catalogue does not say which craft are still followed. We list rocket stages, covers and parts, and spacecraft launched before 1975.',
    'A path that comes home shows a close visit to Earth. That can be a launch or only a flyby.',
    'A match is a candidate until an observatory confirms it.',
    'Asteroids seen for less than 10 days cannot be tested this way and were left out.',
]


def write(name, data):
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    (OUT / name).write_text(text, 'utf8')
    print(name, len(text) // 1024, 'KB')


def year(t):
    return 2000 + (np.asarray(t) - o.J2000) / 365.25


def runs(kind):
    out = {}
    for file in sorted(o.RAW.glob(f'runs_{kind}_*.jsonl')):
        for r in map(json.loads, file.read_text().splitlines()):
            if r['key'] not in out or fb.settled(r):
                out[r['key']] = r
    return [r for r in out.values() if fb.settled(r)], [r for r in out.values() if not fb.settled(r)]


def closest(passes, count):
    """Each returning path's closest pass to Earth: orbit number, date."""
    best = {}
    for c, t, r, _ in passes[passes[:, 2] < fb.NEAR]:
        if c not in best or r < best[c][1]:
            best[c] = t, r
    return best


def gate():
    d = np.load(o.RAW / 'proof.npz')
    count = int(d['count'])
    p = d['passes'][d['passes'][:, 1] < o.jd(2015)]
    t = np.array([x[0] for x in closest(p, count).values()])
    by_year = np.histogram(year(t), np.arange(1957, 2016))[0]
    rank = []
    for x in catalog.deep_space():
        n = int((np.abs(t - x['launch_jd']) <= fb.WINDOW).sum())
        if n:
            rank.append({'date': str(o.date(x['launch_jd']).date()), 'names': main_names(x['names']), 'share': n / len(t)})
    rank.sort(key=lambda r: -r['share'])
    info = json.loads((o.RAW / 'proof.json').read_text())
    return {'paths': count, 'home': len(t), 'years': by_year.tolist(), 'first_year': 1957, 'launches': rank[:8], 'rank': next(i + 1 for i, r in enumerate(rank) if r['date'] == '1966-09-20'),
            'share': len(t) / count, 'middle': str(o.date(np.median(t)).date()), 'sightings': info['used'], 'push': info['push'], 'error': info['rms']}


def main_names(names):
    keep = [n for n in dict.fromkeys(names) if not any(w in n for w in ('Blok', 'Otdel', 'despin', 'FW4', 'Star ', 'FW-4', 'Agena', 'Radar', 'radar', 'Centaur'))]
    return ', '.join((keep or names)[:2])


def compact(craft):
    """Slowly changing orbit numbers every few years, so the browser can place each possible craft on any date."""
    t = np.array(craft['t'])
    el = np.array(craft['el'], float)[:, ::2]
    pick = np.unique(np.r_[np.arange(0, len(t), 10), len(t) - 1])
    a, e, inc, node, peri, mean = np.moveaxis(el, 2, 0)
    node, peri = np.radians(node), np.radians(peri)
    lon = np.degrees(node + peri) + mean
    ahead = np.degrees(np.sqrt(o.MU[0] / np.abs(a) ** 3)) * 1.0
    out = lon.copy()
    for i in range(1, len(t)):
        guess = out[i - 1] + (ahead[i - 1] + ahead[i]) / 2 * (t[i] - t[i - 1])
        out[i] = guess + (lon[i] - guess + 180) % 360 - 180
    way = node + peri
    tilt = np.tan(np.radians(inc) / 2)
    rows = np.stack([a * 1e4, e * np.sin(way) * 1e4, e * np.cos(way) * 1e4, tilt * np.sin(node) * 1e4, tilt * np.cos(node) * 1e4, out * 10], 2)[pick]
    good = (np.isfinite(rows).all((0, 2))) & (a.min(0) > 0) & (a.max(0) < 6) & (e.max(0) < 0.95)
    return [int(round((x - o.J2000))) for x in t[pick]], [np.round(rows[:, c]).astype(int).ravel().tolist() for c in np.flatnonzero(good)]


def craft():
    data = json.loads((o.RAW / 'clouds.json').read_text())
    found = {'D00127': '2020 SO', 'D00993': 'Tesla Roadster', 'D00924': 'MSL Centaur'}
    out = []
    for c in data['craft']:
        days, paths = compact(c)
        if not paths:
            continue
        out.append({'id': c['id'], 'name': c['name'], 'type': c['type'], 'launch': c['launch'], 'length': c['length'], 'spread': round(c['spread'], 1),
                    'tracked': found.get(c['id']), 'days': days, 'paths': paths})
    return out, data['none']


def flyback(paths=140):
    """Paths of 2020 SO flown back, in a view that turns with the Earth so the Earth stands still."""
    d = np.load(o.RAW / 'proof.npz')
    f = type('F', (), {})()
    f.y, f.cov, f.n = d['y'], d['cov'], 8
    f.push, f.side = (f.y[6], np.sqrt(f.cov[6, 6])), (f.y[7], np.sqrt(f.cov[7, 7]))
    f.clones = lambda count, seed: o.Fit.clones(f, count, seed)
    y = fb.spread(f, 101, int(d['count']))[:paths]
    grid = np.arange(o.jd(1966, 7, 1), float(d['t0']), 10.0)[::-1]
    _, passes, pos = o.swarm(y, float(d['t0']), o.jd(1966, 6, 20), 1e-9, grid=grid)
    home = {int(c): float(x[0]) for c, x in closest(passes[passes[:, 1] < o.jd(2015)], paths).items()}
    sun, earth = o.EPH.pos(10, grid), o.EPH.pos(399, grid)
    e = (earth - sun) @ o.TO_ECL.T
    turn = np.arctan2(e[:, 1], e[:, 0])
    p = (pos[:, :, :3] - sun[:, None]) @ o.TO_ECL.T
    ang = np.arctan2(p[:, :, 1], p[:, :, 0]) - turn[:, None]
    r = np.hypot(p[:, :, 0], p[:, :, 1])
    x, z = r * np.cos(ang), r * np.sin(ang)
    out = []
    for c in range(paths):
        t = home.get(c)
        keep = np.ones(len(grid), bool) if t is None else grid >= t
        xy = np.stack([x[:, c], z[:, c]], 1)[keep]
        out.append({'home': str(o.date(t).date()) if t else None, 'xy': np.round(np.nan_to_num(xy) * 2000).astype(int).ravel().tolist()})
    return {'start': str(o.date(grid[0]).date()), 'step': -10, 'n': len(grid), 'scale': 2000, 'earth': np.round(np.linalg.norm(e, axis=1).mean(), 4), 'paths': out}


def main():
    result = {
        'generated': dt.datetime.now(dt.UTC).isoformat(),
        'sources': [dict(zip(('name', 'url', 'licence'), s, strict=True)) for s in SOURCES],
        'limits': LIMITS,
        'gate': gate(),
    }
    for kind in ('season', 'big', 'small'):
        good, bad = runs(kind)
        result[kind] = {'tested': len(good), 'failed': len(bad), 'home': sum(r['share'] >= 0.05 for r in good), 'both': sum(fb.suspect(r) for r in good)}
    small, _ = runs('small')
    keys = ('name', 'h', 'days', 'sightings', 'push', 'push_error', 'share', 'year', 'sharp', 'best')
    result['asteroids'] = [{k: (round(r[k], 4) if isinstance(r[k], float) else r[k]) for k in keys} for r in sorted(small, key=lambda r: -r['share'])]
    if (o.RAW / 'others.json').exists():
        result['others'] = json.loads((o.RAW / 'others.json').read_text())
    if (o.RAW / 'search.json').exists():
        result['search'] = json.loads((o.RAW / 'search.json').read_text())
    clouds, none = craft()
    result['counts'] = {'around_sun': sum(r['Status'] == 'O' for r in catalog.around_sun()), 'listed': len(clouds) + len(none), 'mapped': len(clouds), 'no_orbit': len(none),
                        'narrow': sum(c['spread'] < 20 for c in clouds), 'wide': sum(20 <= c['spread'] < 120 for c in clouds), 'anywhere': sum(c['spread'] >= 120 for c in clouds)}
    result['no_orbit'] = [{k: c[k] for k in ('name', 'type', 'launch', 'length')} for c in none]
    write('results.json', result)
    write('craft.json', {k: result[k] for k in ('generated', 'sources', 'limits')} | {'epoch': '2000-01-01T12:00:00Z', 'craft': clouds})
    write('flyback.json', {k: result[k] for k in ('generated', 'sources', 'limits')} | flyback())
    print(json.dumps({k: result[k] for k in ('gate', 'season', 'big', 'small', 'counts')}, indent=1))


if __name__ == '__main__':
    main()
