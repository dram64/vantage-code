"""Training examples from past orbits, gradient-boosted trees in plain numpy, and the test against simpler methods.

One example: take an old orbit, run SGP4 forward to a later orbit of the same object, and record the miss.
Everything the model may use was known at the time of the old orbit.
"""
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd
from data import COLS, LIVE, RAW, Y2K, read_any
from sgp4 import EL, sgp4

HERE = Path(__file__).parent
CACHE = RAW / 'examples.pkl.gz'
RE = 6378.135
MAX_DAYS = 9.0
FEATURES = ['dt', 'perigee', 'apogee', 'inc', 'drag', 'fall', 'last', 'lastdt', 'extra', 'steady', 'f107', 'f81', 'fjump', 'ap1', 'ap3', 'ap27']
VERSION = 'trees-1'


# ---------- space weather, only what had been measured by a given moment ----------
def weather():
    d = pd.read_csv(RAW / 'sw.csv')
    for f in sorted(LIVE.glob('space-weather-*.csv.gz'))[-1:]:
        d = pd.concat([d, pd.read_csv(f)]).drop_duplicates('DATE', keep='last')
    d = d[d['F10.7_DATA_TYPE'].isin(['OBS', 'INT'])].sort_values('DATE')
    day = ((pd.to_datetime(d.DATE, utc=True) - pd.Timestamp(Y2K)).dt.days).to_numpy()
    full = pd.DataFrame({'day': np.arange(day[0], day[-1] + 1)}).merge(
        pd.DataFrame({'day': day, 'f': d['F10.7_OBS'].to_numpy(float), 'ap': d['AP_AVG'].to_numpy(float)}), how='left').ffill()
    f, ap = full.f, full.ap
    t = pd.DataFrame({'f107': f, 'f81': f.rolling(81, 1).mean(), 'ap1': ap, 'ap3': ap.rolling(3, 1).mean(), 'ap27': ap.rolling(27, 1).mean()})
    t['fjump'] = t.f107 / t.f81
    return int(day[0]), t


def weather_at(w, epoch):
    """Values of the last full day before `epoch`."""
    d0, t = w
    k = np.clip(np.floor(epoch).astype(int) - 1 - d0, 0, len(t) - 1)
    return t.iloc[k].reset_index(drop=True)


# ---------- misses ----------
def split_miss(p, v, truth):
    """Miss in km: along the track (positive: the object is ahead of us), sideways, height."""
    rp = np.linalg.norm(p, axis=-1)
    rh = p / rp[..., None]
    nh = np.cross(p, v)
    nh /= np.linalg.norm(nh, axis=-1)[..., None]
    th = np.cross(nh, rh)
    x, y, z = ((truth * u).sum(-1) for u in (rh, th, nh))
    return np.arctan2(y, x) * rp, z, np.hypot(x, y) - rp


def at(sets, k, t):
    """Orbit rows k of `sets` (dict of arrays) run to time t."""
    return sgp4({c: sets[c][k] for c in EL}, (t - sets['epoch'][k]) * 1440)


def shift_seconds(along, p, v):
    """Move a prediction along its own track by running the orbit clock early or late."""
    rh = p / np.linalg.norm(p, axis=-1)[..., None]
    vr = (v * rh).sum(-1)
    return along / np.sqrt((v**2).sum(-1) - vr**2)


def previous(norad, epoch, k, dt):
    """For each base orbit k, an earlier orbit of the same object, about `dt` older (0.4 to 10 days); -1 if none."""
    best, cost = np.full(len(k), -1), np.full(len(k), np.inf)
    for back in range(1, 60):
        j = k - back
        ok = (j >= 0) & (norad[np.maximum(j, 0)] == norad[k])
        gap = np.where(ok, epoch[k] - epoch[np.maximum(j, 0)], np.inf)
        if not (gap < 10).any():
            break
        c = np.where((gap >= 0.4) & (gap <= 10), np.abs(np.log(np.maximum(gap, 1e-9) / dt)), np.inf)
        best, cost = np.where(c < cost, j, best), np.minimum(c, cost)
    return best


def past_drag(norad, epoch, drag, k):
    """Median drag term over the 15 days before each base orbit, NaN with fewer than two earlier orbits."""
    out = []
    first = np.searchsorted(norad * 1e5 + epoch, norad[k] * 1e5 + epoch[k] - 15)
    for i, j in zip(first, k, strict=True):
        out.append(np.median(drag[i:j]) if j - i >= 2 else np.nan)
    return np.array(out)


def features(sets, k, dt, w):
    """Inputs for base orbits k and look-ahead dt (days). `sets` is sorted by object, then epoch."""
    n, e, ep = sets['n'][k], sets['e'][k], sets['epoch'][k]
    a = (398600.8 / (n * 2 * np.pi / 86400) ** 2) ** (1 / 3)
    km = 2 * np.pi * a
    f = pd.DataFrame({'dt': dt, 'perigee': a * (1 - e) - RE, 'apogee': a * (1 + e) - RE, 'inc': sets['i'][k]})
    f['drag'] = np.arcsinh(sets['bstar'][k] * 1e5)
    f['fall'] = sets['ndot'][k] * km * dt**2
    j = previous(sets['norad'], sets['epoch'], k, dt)
    has = j >= 0
    jj = np.maximum(j, 0)
    p, v = at(sets, jj, ep)
    q, _ = at(sets, k, ep)
    gap = ep - sets['epoch'][jj]
    with np.errstate(all='ignore'):
        f['last'] = np.where(has, split_miss(p, v, q)[0] * (dt / gap) ** 2, np.nan)
        f['lastdt'] = np.where(has, gap, np.nan)
        f['extra'] = np.where(has, ((n - sets['n'][jj]) / gap / 2 - sets['ndot'][k]) * km * dt**2, np.nan)
    f['steady'] = (past_drag(sets['norad'], sets['epoch'], sets['ndot'], k) - sets['ndot'][k]) * km * dt**2
    return pd.concat([f, weather_at(w, ep)], axis=1)[FEATURES]


def tidy(d):
    d = d[(d.n > 6.4) & (d.n < 17) & (d.e < 0.7)]
    d = d.assign(k=(d.epoch * 1440).round()).drop_duplicates(['norad', 'k']).drop(columns='k')
    return d.sort_values(['norad', 'epoch']).reset_index(drop=True)


def examples(d, w, source, want=(0.5, 1, 2, 3, 5, 7), step=1.0, seed=0, cap=None):
    """All base/truth pairs near each look-ahead in `want`."""
    s = {c: d[c].to_numpy() for c in COLS}
    n = len(d)
    key = s['norad'] * 1e5 + s['epoch'] + 2e4
    base = np.arange(n)
    if step:
        slot = np.floor(s['epoch'] / step)
        base = base[np.r_[True, (np.diff(slot) != 0) | (np.diff(s['norad']) != 0)]]
    pairs = []
    for h in want:
        j = np.searchsorted(key, key[base] + h)
        for c in (j - 1, j):
            c = np.clip(c, 0, n - 1)
            dt = s['epoch'][c] - s['epoch'][base]
            ok = (s['norad'][c] == s['norad'][base]) & (np.abs(dt - h) < 0.3 * h)
            pairs.append(np.stack([base[ok], c[ok]], 1))
    pairs = np.unique(np.concatenate(pairs), axis=0)
    if cap and len(pairs) > cap:
        pairs = pairs[np.sort(np.random.default_rng(seed).choice(len(pairs), cap, replace=False))]
    k, c = pairs.T
    dt = s['epoch'][c] - s['epoch'][k]
    f = features(s, k, dt, w)
    p, v = at(s, k, s['epoch'][c])
    q, _ = at(s, c, s['epoch'][c])
    f['along'], f['side'], f['height'] = split_miss(p, v, q)
    f['norad'], f['epoch'], f['source'] = s['norad'][k], s['epoch'][k], source
    return f[np.isfinite(f.along)]


def history(w):
    """Every training source. The two downloaded histories are cached; live orbits are added fresh each time."""
    if CACHE.exists():
        past = pd.read_pickle(CACHE)
    else:
        old = pd.concat([read_any(p) for p in (RAW / 'mcdowell').glob('*.gz')])
        web = pd.concat([read_any(p) for p in (RAW / 'archive').glob('*-20*.gz')])
        past = pd.concat([examples(tidy(old), w, 'mcdowell', cap=200_000), examples(tidy(web), w, 'archive', step=0)])
        past.to_pickle(CACHE)
    return past


# ---------- gradient-boosted trees ----------
class Trees:
    """Boosted trees for a quantile q (0.5 is the median). Missing values go with the lowest bin."""

    def __init__(self, q=0.5, rounds=200, depth=5, rate=0.08, bins=48, leaf=200, seed=0):
        self.q, self.rounds, self.depth, self.rate, self.bins, self.leaf, self.seed = q, rounds, depth, rate, bins, leaf, seed

    def binned(self, X):
        return np.stack([np.where(np.isfinite(x), np.searchsorted(c, x) + 1, 0) for x, c in zip(np.asarray(X, float).T, self.cuts, strict=True)], 1).astype(np.int64)

    def fit(self, X, y):
        X, y = np.asarray(X, float), np.asarray(y, float)
        rng = np.random.default_rng(self.seed)
        self.cuts = [np.unique(np.nanquantile(x, np.linspace(0, 1, self.bins)[1:-1])) for x in X.T]
        B = self.binned(X)
        nb, nf = self.bins + 1, B.shape[1]
        self.base = np.quantile(y, self.q)
        out, self.trees = np.full(len(y), self.base), []
        for _ in range(self.rounds):
            rows = np.flatnonzero(rng.random(len(y)) < 0.5)
            b, g = B[rows], np.where(y[rows] > out[rows], self.q, self.q - 1)
            size = 2**self.depth
            feat, cut, node = np.zeros(size, int), np.full(size, nb), np.zeros(len(rows), int)
            for level in range(self.depth):
                first, count = 2**level, 2**level
                sums, nums = np.zeros((nf, count, nb)), np.zeros((nf, count, nb))
                for f in range(nf):
                    idx = node * nb + b[:, f]
                    sums[f] = np.bincount(idx, g, count * nb).reshape(count, nb)
                    nums[f] = np.bincount(idx, minlength=count * nb).reshape(count, nb)
                L, N = sums.cumsum(2), nums.cumsum(2)
                S, T = L[..., -1:], N[..., -1:]
                with np.errstate(all='ignore'):
                    gain = L**2 / N + (S - L) ** 2 / (T - N) - S**2 / T
                gain[(N < self.leaf) | (T - N < self.leaf)] = -1
                flat = gain.transpose(1, 0, 2).reshape(count, -1)
                best = flat.argmax(1)
                good = flat[np.arange(count), best] > 0
                feat[first:first + count] = np.where(good, best // nb, 0)
                cut[first:first + count] = np.where(good, best % nb, nb)
                at_ = first + node
                node = node * 2 + (b[np.arange(len(b)), feat[at_]] > cut[at_])
            left = y[rows] - out[rows]
            order = np.lexsort((left, node))
            starts = np.searchsorted(node[order], np.arange(size + 1))
            vals = np.array([np.quantile(left[order[i:j]], self.q) if j > i else 0 for i, j in zip(starts[:-1], starts[1:], strict=True)]) * self.rate
            tree = (feat, cut, vals)
            self.trees.append(tree)
            out += self.drop(B, tree)
        return self

    def drop(self, B, tree):
        feat, cut, vals = tree
        node, r = np.zeros(len(B), int), np.arange(len(B))
        for level in range(self.depth):
            at_ = 2**level + node
            node = node * 2 + (B[r, feat[at_]] > cut[at_])
        return vals[node]

    def predict(self, X):
        B = self.binned(X)
        return self.base + sum(self.drop(B, t) for t in self.trees)

    def dump(self):
        return {'q': self.q, 'depth': self.depth, 'base': float(self.base), 'cuts': [c.tolist() for c in self.cuts],
                'trees': [[f.tolist(), c.tolist(), np.round(v, 6).tolist()] for f, c, v in self.trees]}


def save_json(path, obj):
    with gzip.open(path, 'wt') as f:
        json.dump(obj, f)


# ---------- the correction and its stated range ----------
def scale(f):
    """Rough size of a miss, so easy and hard cases weigh alike."""
    return 0.3 * f.dt + 0.15 * f.fall.abs() + 0.3 * f['last'].fillna(0).abs()


def total(along, d):
    return np.sqrt(along**2 + d.side**2 + d.height**2)


class Model:
    """Trees that predict the along-track miss, and trees that state a 90% range around either method."""

    def fit(self, fit, cal):
        self.trust = 1.0
        self.mid = Trees(0.5, rounds=60, leaf=300).fit(fit[FEATURES], fit.along / scale(fit))
        a = unseen(cal.norad, 50, salt=7)
        first, second = cal[a], cal[~a]
        # how much of the correction to apply, 0 to 1: later data decides, so a correction that did not carry over fades out
        raw = self.correct(first)
        shares = np.linspace(0, 1, 11)
        self.trust = float(shares[np.argmin([total(first.along - s * raw, first).median() for s in shares])])
        self.wide, self.stretch = {}, {}
        for kind in ('ai', 'standard'):
            miss1, miss2 = (total(x.along - (self.correct(x) if kind == 'ai' else 0), x) for x in (first, second))
            self.wide[kind] = Trees(0.9, rounds=80, depth=4, leaf=300).fit(first[FEATURES], np.log(miss1))
            # last step uses objects the range trees never saw, so the 90% is measured and not assumed
            self.stretch[kind] = float(np.quantile(np.log(miss2) - self.wide[kind].predict(second[FEATURES]), 0.9))
        return self

    def correct(self, f):
        return self.trust * self.mid.predict(f[FEATURES]) * scale(f).to_numpy()

    def range90(self, f, kind='ai'):
        return np.exp(self.wide[kind].predict(f[FEATURES]) + self.stretch[kind])

    def dump(self):
        return {'version': VERSION, 'trust': self.trust, 'mid': self.mid.dump(), 'wide': {k: v.dump() for k, v in self.wide.items()}, 'stretch': self.stretch}


def unseen(norad, percent=30, salt=0):
    """A fixed pseudo-random share of catalogue numbers, set aside by number and never by result."""
    return ((np.asarray(norad).astype(np.uint64) + 7919 * salt) * 2654435761 % 2**32 // 1000 % 100) < percent


def clean(x):
    """Drop pairs that cannot be one object: debris does not steer, so a big sideways jump means mixed-up tracking."""
    return x[(x.side.abs() < 20) & (x.along.abs() < 3000) & (x.dt > 0.25) & (x.dt < MAX_DAYS)]


def day0(year: int) -> int:
    return (pd.Timestamp(f'{year}-01-01', tz='UTC') - pd.Timestamp(Y2K)).days


LEARN_BEFORE, TEST_FROM = 2018, 2019


def rule(x, col, past):
    """Simple baseline: a fixed share of one physical estimate, the share chosen on past data."""
    shares = np.linspace(0, 1, 21)
    v = past[col].fillna(0)
    k = shares[np.argmin([total(past.along - s * v, past).median() for s in shares])]
    return k * x[col].fillna(0)


def flat_range(x, past):
    """Baseline range: the same for every piece, the 90% point of past misses at that look-ahead."""
    edges = [1.5, 2.5, 4, 6]
    miss, a, b = total(past.along, past), np.digitize(past.dt, edges), np.digitize(x.dt, edges)
    return np.array([miss[a == k].quantile(0.9) for k in range(5)])[b]


def range_loss(miss, stated, q=0.9):
    """Standard score for a stated range (pinball loss, km): punishes being too wide and being wrong."""
    return float(np.mean(np.where(miss > stated, q * (miss - stated), (1 - q) * (stated - miss))))


def exam(x):
    """Learn on early orbits, set the range on the year or so after, test on other objects from later still."""
    x = clean(x)
    held = unseen(x.norad)
    fit = x[~held & (x.epoch < day0(LEARN_BEFORE) - 10)]
    cal = x[~held & (x.epoch >= day0(LEARN_BEFORE)) & (x.epoch < day0(TEST_FROM) - 10)]
    test = x[held & (x.epoch >= day0(TEST_FROM))].copy()
    m = Model().fit(fit, cal)
    test['plain'] = total(test.along, test)
    test['lastmiss'] = total(test.along - rule(test, 'last', fit), test)
    test['decay'] = total(test.along - rule(test, 'extra', fit), test)
    test['ours'] = total(test.along - m.correct(test), test)
    test['range90'], test['range90plain'] = m.range90(test), m.range90(test, 'standard')
    test['flat'] = flat_range(test, cal)
    return m, test, {'trust': m.trust, 'learnedBefore': LEARN_BEFORE, 'fit': len(fit), 'cal': len(cal), 'fitObjects': int(fit.norad.nunique())}


def gain(t, a='ours', b='plain', draws=400):
    """Cut in the median miss, with a 95% range from resampling whole weeks: pieces tracked in one week share its weather."""
    groups = [g[[a, b]].to_numpy() for _, g in t.groupby(t.epoch // 7)]
    rng = np.random.default_rng(0)
    out = []
    for _ in range(draws):
        s = np.concatenate([groups[i] for i in rng.integers(len(groups), size=len(groups))])
        m = np.median(s, 0)
        out.append(1 - m[0] / m[1])
    return float(1 - t[a].median() / t[b].median()), *np.quantile(out, [0.025, 0.975]).tolist()


def final(x):
    """The model used for new predictions: every example so far, range set on objects left out of the fit."""
    x = clean(x)
    held = unseen(x.norad)
    return Model().fit(x[~held], x[held & (x.epoch > day0(2012))])
