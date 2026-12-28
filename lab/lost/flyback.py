"""Fly an object back to 1957 and see whether, and when, it left the Earth.

The same steps, with the same settings, are used on the proof case, the control asteroids and the candidates.
"""
import html
import json
import re
import sys
import warnings

import numpy as np

import fetch
import orbit as o

START = o.jd(1957, 10, 4)
PRIOR = (0.01, 0.015, 0.0, 4e-4)  # from bare rock (0) to an empty rocket (0.01 to 0.02)
TUMBLE = 0.18, 0.024  # push change and sideways push, as shares of the push, seen between 2020 SO's own sub-arcs
NEAR = o.LUNAR
WINDOW = 15

warnings.filterwarnings('ignore', category=RuntimeWarning)


def page(name):
    text = (o.RAW / 'obs' / f'{fetch.PAGES[name]}.htm').read_text('utf8', 'replace')
    return o.read80(html.unescape(re.sub(r'<[^>]+>', '', text)))


def mpc(key):
    data = json.loads((o.RAW / 'obs' / f'{key}.json').read_text('utf8'))
    return o.read80(data[0]['OBS80']) if isinstance(data, list) else []


def busiest_season(rows, days=102):
    """The stretch of `days` (2020 SO's own length before its flyby) with the most nights."""
    t = np.array([r[0] for r in rows])
    nights = [len(np.unique(t[(t >= x) & (t < x + days)].astype(int))) for x in t]
    x = t[int(np.argmax(nights))]
    return [r for r in rows if x <= r[0] < x + days]


def fit(rows, t, y):
    """Fit outward from a published orbit to all sightings, starting with those nearest its epoch."""
    s = o.Sightings(rows)
    mid = s.t[np.argmin(np.abs(s.t - np.median(s.t)))]
    y = o.path(y, t, min(t, mid) - 1, max(t, mid) + 1, 1e-10)(mid)[0, 0]
    return o.Fit(y, mid, s, 2, prior=PRIOR, tol=1e-10)


def spread(f, days, count, seed=0):
    """Starting states for the flight back. A short arc says little about a tumbling body's push decades earlier."""
    y = f.clones(count, seed)
    if days < 400:
        rng = np.random.default_rng(seed + 1)
        k = np.maximum(f.y[6], 0.0)
        y[:, 6] = np.maximum(rng.normal(k, np.hypot(f.push[1], TUMBLE[0] * k), count), 0)
        y[:, 7] = rng.normal(0, np.hypot(f.side[1] if k < 0.001 else 0, TUMBLE[1] * k), count)
        y[0, 6:] = k, 0
    return y


def launches():
    import catalog
    return np.array(sorted({x['launch_jd'] for x in catalog.deep_space()}))


def score(passes, count, before, dates):
    """share: of paths that come within a Moon distance; best: share within WINDOW days of one launch."""
    p = passes[(passes[:, 1] < before) & (passes[:, 2] < NEAR)]
    share = len(set(p[:, 0])) / count
    if not len(p):
        return {'share': 0.0, 'best': 0.0, 'launch': None, 'year': None, 'sharp': 0.0}
    closest = {}
    for c, t, r, _ in p:
        if c not in closest or r < closest[c][1]:
            closest[c] = t, r
    t = np.array([x[0] for x in closest.values()])
    hits = (np.abs(t[None] - dates[:, None]) <= WINDOW).mean(1) * share
    half = max(((t >= x) & (t < x + 183)).mean() for x in t)
    return {'share': share, 'best': float(hits.max()), 'launch': float(dates[hits.argmax()]) if hits.max() else None,
            'year': float(2000 + (np.median(t) - o.J2000) / 365.25), 'sharp': float(half)}


def run(name, rows, t, y, count=300, seed=0):
    f = fit(rows, t, y)
    days = rows[-1][0] - rows[0][0]
    first = rows[0][0] - 3 * 365.25
    _, passes, _ = o.swarm(spread(f, days, count, seed), f.t0, START, 1e-9)
    out = score(passes, count, first, launches())
    out |= {'name': name, 'days': days, 'sightings': len(rows), 'used': int(f.ok.sum()), 'rms': float(f.rms),
            'push': float(f.y[6]), 'push_error': float(f.push[1]), 'side': float(f.y[7]), 'side_error': float(f.side[1])}
    return out, passes, f


SO_START = o.jd(2020, 5, 31), (1.0370762, 0.0338510, 0.14051, 105.96146, 331.32400, 179.85621)


def proof(count=3000):
    """2020 SO, using only sightings from before its 1 December 2020 flyby."""
    rows = [r for r in page('2020 SO') if r[0] < o.jd(2020, 11, 29)]
    t, el = SO_START
    out, passes, f = run('2020 SO', rows, t, o.from_elements(*el, t), count)
    np.savez(o.RAW / 'proof.npz', passes=passes, y=f.y, cov=f.cov, t0=f.t0, count=count)
    (o.RAW / 'proof.json').write_text(json.dumps(out))
    print(json.dumps(out, indent=1))


def settled(r):
    """The orbit fits its sightings; anything else says nothing about where the object came from."""
    return 'error' not in r and r['rms'] < 1.2 and r['used'] >= 0.8 * r['sightings'] and r['push_error'] < 0.1


def suspect(r):
    """Both clues at once: paths that come home, and a push only a hollow shell can feel. Fixed before the candidates were run."""
    return r['share'] >= 0.05 and r['push'] >= 0.005 and r['push'] >= 3 * r['push_error']


def others(count=600):
    """Two more objects thought to be rockets, neither settled."""
    import search
    out = []
    for name in ('2018 AV2', '2010 KQ'):
        rows = page(name)
        t, el = search.TARGETS[name]
        r, passes, _ = run(name, rows, t, o.from_elements(*el, t), count)
        np.savez(o.RAW / f'other_{name.replace(" ", "_")}.npz', passes=passes, count=count, first=rows[0][0])
        out.append(r)
        print(r, flush=True)
        (o.RAW / 'others.json').write_text(json.dumps(out))


def batch(kind, part, parts):
    """kind: big (controls, all sightings), season (controls cut to 2020 SO's length) or small (candidates)."""
    todo = [a for a in fetch.asteroids() if (a['big'] if kind != 'small' else not a['big'] and a['days'] >= 10)]
    file = o.RAW / f'runs_{kind}_{part}.jsonl'
    done = {json.loads(x)['key'] for x in file.read_text().splitlines()} if file.exists() else set()
    for a in todo[part::parts]:
        if a['key'] in done or not (o.RAW / 'obs' / f'{a["key"]}.json').exists():
            continue
        try:
            rows = mpc(a['key'])
            rows = busiest_season(rows) if kind == 'season' else [r for r in rows if r[0] > o.jd(1985)]
            out, _, _ = run(a['name'], rows, *o.mpc_orbit(a['line']))
        except (FloatingPointError, ValueError, np.linalg.LinAlgError, IndexError) as err:
            out = {'name': a['name'], 'error': str(err)[:80]}
        with file.open('a') as fh:
            fh.write(json.dumps({'key': a['key'], 'h': a['h'], 'seasons': a['seasons']} | out) + '\n')


def retry():
    """Objects whose published orbit was a bad starting point: start from their sightings alone instead."""
    import search
    by_key = {a['key']: a for a in fetch.asteroids()}
    for file in sorted(o.RAW.glob('runs_small_[0-9].jsonl')):
        for r in map(json.loads, file.read_text().splitlines()):
            if settled(r):
                continue
            rows = busiest_season(mpc(r['key']))
            try:
                out, _, _ = run(r['name'], rows, *search.first_guess(rows))
            except (FloatingPointError, ValueError, np.linalg.LinAlgError, IndexError) as err:
                out = {'name': r['name'], 'error': str(err)[:80]}
            print(out, flush=True)
            with (o.RAW / 'runs_small_retry.jsonl').open('a') as fh:
                fh.write(json.dumps({'key': r['key'], 'h': by_key[r['key']]['h'], 'seasons': by_key[r['key']]['seasons']} | out) + '\n')


if __name__ == '__main__':
    if sys.argv[1] == 'proof':
        proof()
    elif sys.argv[1] == 'others':
        others()
    elif sys.argv[1] == 'retry':
        retry()
    else:
        batch(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
