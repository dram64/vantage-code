"""One command: fetch new orbits, score old predictions, relearn, predict again, write the page's results.

Safe to run as often as you like: CelesTrak is asked at most once per 2 hours and a prediction is saved only for new data.
"""
import gzip
import hashlib
import json
import re
import sys
from datetime import datetime, timezone

import data
import learn
import numpy as np
import pandas as pd
import requests
from data import COLS, GROUPS, HERE, LIVE, days, read_csv, stamp, when
from sgp4 import EL

STORE = HERE / 'store'
LEDGER = STORE / 'ledger.jsonl'
OUT = HERE.parents[1] / 'public/lab/debris'
AHEAD = (1, 2, 3, 7)
STALE = 3  # days: older orbits get no prediction
LINE = ['made', 'file', 'sha256', 'orbits', 'model', 'count', 'prev']
SOURCES = [
    {'name': 'CelesTrak debris orbits', 'url': 'https://celestrak.org/NORAD/elements/', 'licence': 'free public data, usage policy followed'},
    {'name': 'CelesTrak space weather', 'url': 'https://celestrak.org/SpaceData/', 'licence': 'free public data'},
    {'name': 'Jonathan McDowell, historical orbits', 'url': 'https://planet4589.org/space/ele.html', 'licence': 'openly redistributable; site data CC BY 4.0'},
    {'name': 'Internet Archive copies of CelesTrak debris pages', 'url': 'https://web.archive.org/', 'licence': 'used for research, not republished here'},
    {'name': 'freeTSA, independent timestamps', 'url': 'https://freetsa.org/', 'licence': 'free service'},
    {'name': 'SGP4 test cases, Vallado and others 2006', 'url': 'https://celestrak.org/publications/AIAA/2006-6753/', 'licence': 'published reference'},
]
LIMITS = [
    'The “actual” spot is the next public tracking orbit, not a direct measurement. It is itself uncertain, commonly by about a kilometre, and the gaps shown cannot reveal errors both orbits share.',
    'The history test uses past orbits replayed in order. Only the scores marked as saved predictions were written down before the answer existed.',
    'Old orbits come from public pages saved on irregular days, so some look-ahead times have fewer cases than others.',
    'Three breakup clouds in low orbit are covered, not all space debris. Tiny pieces are not tracked by anyone.',
    'This is a study. Do not use it to steer a spacecraft.',
]


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---------- append-only store ----------
def ledger():
    """Saved runs, oldest first. Stops if any file or line was changed after it was written."""
    if not LEDGER.exists():
        return []
    prev, out = '', []
    for raw in LEDGER.read_text().splitlines():
        row = json.loads(raw)
        body = json.dumps({k: row[k] for k in LINE}, sort_keys=True)
        if row['prev'] != prev or row['hash'] != sha(body.encode()):
            raise SystemExit(f'The ledger was changed at {row["made"]}')
        if sha((STORE / row['file']).read_bytes()) != row['sha256']:
            raise SystemExit(f'{row["file"]} was changed after it was saved')
        prev = row['hash']
        out.append(row)
    return out


def save(table: pd.DataFrame, made: str, orbits: str, model: str):
    STORE.mkdir(exist_ok=True)
    past = ledger()
    name = made.replace(':', '').replace('-', '') + '.csv.gz'
    blob = gzip.compress(table.to_csv(index=False, lineterminator='\n').encode(), mtime=0)
    with open(STORE / name, 'xb') as f:
        f.write(blob)
    row = dict(zip(LINE, [made, name, sha(blob), orbits, model, len(table), past[-1]['hash'] if past else ''], strict=True))
    row['hash'] = sha(json.dumps(row, sort_keys=True).encode())
    with open(LEDGER, 'a', newline='\n') as f:
        f.write(json.dumps(row) + '\n')


# ---------- independent clock ----------
# An RFC 3161 request for a SHA-256 fingerprint, with the clock's certificate wanted in the answer.
ASK = bytes.fromhex('30390201013031300d060960864801650304020105000420'), bytes.fromhex('0101ff')


def seal_file(row):
    return STORE / row['file'].replace('.csv.gz', '.tsr')


def sealed(row):
    """When the outside clock signed this ledger line, in days since 2000, or None. `openssl ts` checks the signature itself."""
    if not seal_file(row).exists():
        return None
    b = seal_file(row).read_bytes()
    at = b.find(bytes.fromhex(row['hash']))
    said = re.search(rb'\x18.(\d{14})', b[at:], re.S)
    if at < 0 or not said:
        raise SystemExit(f'{seal_file(row).name} does not belong to its ledger line')
    return days(datetime.strptime(said[1].decode(), '%Y%m%d%H%M%S').replace(tzinfo=timezone.utc))


def seal(runs):
    """Ask freeTSA to sign every ledger line that has no signature yet. It sees only the fingerprint."""
    for row in runs:
        if sealed(row) is None:
            try:
                r = requests.post('https://freetsa.org/tsr', ASK[0] + bytes.fromhex(row['hash']) + ASK[1],
                                  headers={**data.UA, 'Content-Type': 'application/timestamp-query'}, timeout=30)
            except requests.RequestException as e:
                return print('no timestamp this time:', type(e).__name__)
            if r.status_code != 200 or bytes.fromhex(row['hash']) not in r.content:
                return print('no timestamp this time: answer', r.status_code)
            seal_file(row).write_bytes(r.content)


# ---------- live orbits ----------
def live():
    """Every downloaded orbit once, with the first time we had it."""
    parts = []
    for g in GROUPS:
        for p in sorted(LIVE.glob(f'{g}-*.csv.gz')):
            parts.append(read_csv(p).assign(group=g, seen=stamp(p)))
    d = pd.concat(parts).sort_values('seen', kind='stable')
    d = d[(1440 / d.n < 225) & (d.epoch < d.seen + 0.05)]
    d = d.assign(k=(d.epoch * 1440).round()).drop_duplicates(['norad', 'k']).drop(columns='k')
    return d.sort_values(['norad', 'epoch']).reset_index(drop=True)


def arrays(d):
    return {c: d[c].to_numpy() for c in COLS}


def newest(d, t):
    """Row numbers of each object's newest orbit that we had by time t."""
    known = d[d.seen <= t]
    return known.groupby('norad').tail(1).index.to_numpy()


def make_predictions(d, m, now, w):
    s = arrays(d)
    k = newest(d, now)
    k = k[now - s['epoch'][k] < STALE]
    rows = []
    for h in AHEAD:
        t = np.full(len(k), now + h)
        f = learn.features(s, k, t - s['epoch'][k], w)
        p, v = learn.at(s, k, t)
        fix = m.correct(f)
        q, _ = learn.at(s, k, t + learn.shift_seconds(fix, p, v) / 86400)
        rows.append(pd.DataFrame({'norad': s['norad'][k], 'orbit_epoch': s['epoch'][k].round(8), 'days_ahead': h, 'target': round(now + h, 8),
                                  'x': p[:, 0], 'y': p[:, 1], 'z': p[:, 2], 'ai_x': q[:, 0], 'ai_y': q[:, 1], 'ai_z': q[:, 2],
                                  'ai_shift_km': fix, 'ai_range90_km': m.range90(f), 'range90_km': m.range90(f, 'standard')}))
    out = pd.concat(rows).round({c: 3 for c in ('x', 'y', 'z', 'ai_x', 'ai_y', 'ai_z', 'ai_shift_km', 'ai_range90_km', 'range90_km')})
    return out[np.isfinite(out.x) & np.isfinite(out.ai_x)]


def score_saved(d, runs):
    """Saved predictions against the later orbit closest to the target time, at most 12 hours from it."""
    s, done, waiting, due = arrays(d), [], 0, []
    key = s['norad'] * 1e5 + s['epoch']
    for run in runs:
        p = pd.read_csv(STORE / run['file'])
        made = days(datetime.fromisoformat(run['made'].replace('Z', '+00:00')))
        t, n = p.target.to_numpy(), p.norad.to_numpy()
        j = np.searchsorted(key, n * 1e5 + t)
        best, off = np.full(len(p), -1), np.full(len(p), 0.5)
        for c in (j - 1, j):
            c = np.clip(c, 0, len(d) - 1)
            gap = np.where((s['norad'][c] == n) & (d.seen.to_numpy()[c] > made) & (s['epoch'][c] > p.orbit_epoch + 1e-6), np.abs(s['epoch'][c] - t), np.inf)
            best, off = np.where(gap <= off, c, best), np.minimum(gap, off)
        ok = (best >= 0) & (d.seen.max() >= t)
        still = ~ok & (t + 1 > d.seen.max())  # after a day with no tracking near the target it can never be scored
        waiting += int(still.sum())
        due += t[still].tolist()
        if ok.any():
            q, _ = learn.at(s, best[ok], t[ok])
            r = p[ok].assign(made=run['made'], truth=s['epoch'][best[ok]], sealed=t[ok] > (sealed(run) or np.inf))
            r['plain'] = np.linalg.norm(r[['x', 'y', 'z']].to_numpy() - q, axis=1)
            r['ours'] = np.linalg.norm(r[['ai_x', 'ai_y', 'ai_z']].to_numpy() - q, axis=1)
            done.append(r)
    return (pd.concat(done) if done else None), waiting, (when(min(due)) if due else None)


def replay(d, m, w):
    """The oldest snapshot of the last week run forward to each object's newest orbit."""
    snaps = np.unique(d.seen)
    start = snaps[snaps > snaps[-1] - 8][0]
    k = newest(d, start)
    s = arrays(d)
    last = newest(d, snaps[-1])
    pair = pd.DataFrame({'norad': s['norad'][k], 'k': k}).merge(pd.DataFrame({'norad': s['norad'][last], 'c': last}), on='norad')
    pair = pair[(s['epoch'][pair.c] - s['epoch'][pair.k] > 0.02) & (s['epoch'][pair.c] - s['epoch'][pair.k] < learn.MAX_DAYS)]
    k, c = pair.k.to_numpy(), pair.c.to_numpy()
    t = s['epoch'][c]
    f = learn.features(s, k, t - s['epoch'][k], w)
    p, v = learn.at(s, k, t)
    q, _ = learn.at(s, c, t)
    f['along'], f['side'], f['height'] = learn.split_miss(p, v, q)
    f['norad'], f['k'], f['c'], f['fix'] = s['norad'][k], k, c, m.correct(f)
    f['range90'], f['range90plain'] = m.range90(f), m.range90(f, 'standard')
    f['plain'], f['ours'] = learn.total(f.along, f), learn.total(f.along - f.fix, f)
    return f, start, snaps[-1]


# ---------- results ----------
def summary(t, cols=('plain', 'ours')):
    out = {'n': len(t), 'objects': int(t.norad.nunique()), 'inRange': round(float((t.ours <= t.range90).mean()), 4),
           'inRangePlain': round(float((t.plain <= t.range90plain).mean()), 4)}
    for c in cols:
        out[c] = round(float(t[c].median()), 3)
        out[c + '90'] = round(float(t[c].quantile(0.9)), 3)
    return out


def write(name, obj):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(obj, separators=(',', ':'), allow_nan=False), encoding='utf8')


def main():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    print('fetched:', data.fetch() or 'nothing, data is under 2 hours old')
    runs, d, w = ledger(), live(), learn.weather()

    past = learn.history(w)
    fresh = learn.examples(d, w, 'live', step=0)
    m_exam, test, size = learn.exam(past)
    cols = ('plain', 'lastmiss', 'decay', 'ours')
    rows = []
    for lo, hi, name in ((0.25, 1.5, 1), (1.5, 2.5, 2), (2.5, 4, 3), (5, 9, 7)):
        t = test[(test.dt >= lo) & (test.dt < hi)]
        rows.append({'days': name, **summary(t, cols)})
    rivals = {b: learn.gain(test, 'ours', b) for b in cols[:3]}
    wins = all(g[1] > 0 for g in rivals.values())
    print('exam', summary(test, cols), {k: np.round(v, 3).tolist() for k, v in rivals.items()}, 'wins' if wins else 'loses', 'trust', m_exam.trust)

    model = learn.final(pd.concat([past, fresh]))
    dump = model.dump()
    tag = f'{learn.VERSION}-{sha(json.dumps(dump).encode())[:10]}'
    learn.save_json(data.RAW / f'model-{tag}.json.gz', dump)
    orbits = sha(d[COLS].to_csv(index=False).encode())
    if not runs or runs[-1]['orbits'] != orbits:
        save(make_predictions(d, model, days(now), w), now.strftime('%Y-%m-%dT%H:%M:%SZ'), orbits, tag)
        runs = ledger()
    seal(runs)
    scored, waiting, due = score_saved(d, runs)
    total = sum(r['count'] for r in runs)
    rep, start, end = replay(d, m_exam, w)

    s = arrays(d)
    ep = s['epoch']
    near = np.flatnonzero((np.diff(s['norad']) == 0) & (np.diff(ep) < 0.15) & (np.diff(ep) > 0.02))
    a, _ = learn.at(s, near, ep[near + 1])
    b, _ = learn.at(s, near + 1, ep[near + 1])
    floor = np.linalg.norm(a - b, axis=1)

    from test_debris import vallado
    v = vallado()
    live_rows, by_run = None, []
    if scored is not None:
        scored['range90'], scored['range90plain'] = scored.ai_range90_km, scored.range90_km
        live_rows = [{'days': int(h), **summary(g)} for h, g in scored.groupby('days_ahead')]
        by_run = [{'made': made, **summary(g)} for made, g in scored.groupby('made')]
    write('results.json', {
        'generated': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'sources': SOURCES, 'limits': LIMITS,
        'winner': 'ai' if wins else 'standard',
        'saved': {'runs': len(runs), 'total': total, 'waiting': waiting, 'nextDue': due,
                  'firstMade': runs[0]['made'], 'lastHash': runs[-1]['hash'], 'scored': live_rows, 'byRun': by_run,
                  'all': None if scored is None else {**summary(scored), 'sealed': int(scored.sealed.sum())},
                  'missed': total - waiting - (0 if scored is None else len(scored))},
        'exam': {**size, 'from': when(test.epoch.min())[:10], 'to': when(test.epoch.max())[:10], 'all': summary(test, cols), 'rows': rows,
                 'range': {'learned': round(learn.range_loss(test.plain, test.range90plain), 3), 'flat': round(learn.range_loss(test.plain, test.flat), 3),
                           'flatHeld': round(float((test.plain <= test.flat).mean()), 4)},
                 'gain': {k: [round(x, 4) for x in g] for k, g in rivals.items()}},
        'replay': {'from': when(start), 'to': when(end), **summary(rep), 'hours': round(float(rep.dt.median() * 24), 1),
                   **{c: round(float(rep[c].abs().median()), 3) for c in ('along', 'side', 'height')}},
        'floor': {'km': round(float(np.median(floor)), 3), 'n': len(floor)},
        'sgp4': {'cases': len(v), 'points': sum(x[1] for x in v.values()), 'worstMm': round(max(x[0] for x in v.values()) * 1e6, 3)},
    })
    write_orbits(d, s, rep, model, start, w, 'ai' if wins else 'standard')
    print('replay', summary(rep), '| waiting', waiting, 'next due', due, '| floor', np.median(floor))
    print('scored', live_rows)
    database()


def database():
    """Pass the new day on to PostgreSQL if it is running. It catches up by itself next time, so being off costs nothing."""
    try:
        import psycopg
        import warehouse
    except ImportError:
        return print('database: psycopg is not installed, skipped')
    try:
        warehouse.main()
    except psycopg.OperationalError:
        print('database: not running, skipped')


def write_orbits(d, s, rep, model, start, w, winner):
    """What the page needs to move every piece: newest orbit, stated range, and the check if there was one."""
    k = newest(d, d.seen.max())
    r90 = np.array([model.range90(learn.features(s, k, np.full(len(k), float(h)), w), winner) for h in AHEAD]).T
    hit = {int(r.norad): r for r in rep.itertuples()}
    digits = {'epoch': 8, 'n': 8, 'e': 8, 'i': 4, 'raan': 4, 'argp': 4, 'ma': 4, 'bstar': 10, 'ndot': 9}

    def orbit(i):
        return [round(float(s[c][i]), digits[c]) for c in ('epoch', *EL, 'ndot')]

    pieces = []
    for a, i in enumerate(k):
        r = hit.get(int(s['norad'][i]))
        pieces.append({'id': int(s['norad'][i]), 'g': GROUPS.index(d.group[i]), 'orbit': orbit(i), 'range': r90[a].round(2).tolist(),
                       'hit': None if r is None else [round(float(x), 3) for x in (r.dt, r.along, r.side, r.height, r.fix, r.range90 if winner == 'ai' else r.range90plain, r.plain, r.ours)]})
    write('orbits.json', {'epoch0': '2000-01-01T00:00:00Z', 'ahead': AHEAD, 'groups': GROUPS, 'snapshot': round(start, 6), 'pieces': pieces})


if __name__ == '__main__':
    if sys.stdout is None:  # started by the daily schedule, without a window
        sys.stdout = sys.stderr = open(data.RAW / 'update.log', 'a', encoding='utf8', buffering=1)
        print('\n' + datetime.now().isoformat(' ', 'seconds'))
    sys.exit(main())
