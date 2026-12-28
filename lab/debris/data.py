"""Downloads and orbit files. `python data.py history` fetches the training history once (about an hour; the archive limits speed)."""
import gzip
import io
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).parent
RAW = HERE / 'raw'
LIVE = RAW / 'celestrak'
STOP = LIVE / 'STOPPED.txt'
GROUPS = ['cosmos-2251-debris', 'iridium-33-debris', 'fengyun-1c-debris']
UA = {'User-Agent': 'research-reader'}
SESSION = requests.Session()
Y2K = datetime(2000, 1, 1, tzinfo=timezone.utc)
FIELDS = {'MEAN_MOTION': 'n', 'ECCENTRICITY': 'e', 'INCLINATION': 'i', 'RA_OF_ASC_NODE': 'raan',
          'ARG_OF_PERICENTER': 'argp', 'MEAN_ANOMALY': 'ma', 'BSTAR': 'bstar', 'MEAN_MOTION_DOT': 'ndot'}
COLS = ['norad', 'epoch', *FIELDS.values()]


def days(t: datetime) -> float:
    return (t - Y2K).total_seconds() / 86400


def when(d: float) -> str:
    return pd.Timestamp(Y2K + pd.Timedelta(days=d)).strftime('%Y-%m-%dT%H:%M:%SZ')


def stamp(path: Path) -> float:
    """Download time in the file name, in days since 2000."""
    return days(datetime.strptime(path.name.split('.')[0][-13:], '%Y%m%dT%H%M').replace(tzinfo=timezone.utc))


def celestrak(url: str, name: str, min_hours: float) -> bool:
    """One polite download. Any answer but 200 stops every later download until a person deletes STOPPED.txt."""
    LIVE.mkdir(parents=True, exist_ok=True)
    if STOP.exists():
        raise SystemExit(f'CelesTrak downloads are stopped: {STOP.read_text()}\nLook into it, then delete {STOP}')
    now = datetime.now(timezone.utc)
    old = sorted(LIVE.glob(f'{name}-*.csv.gz'))
    if old and days(now) - stamp(old[-1]) < min_hours / 24:
        return False
    out = LIVE / f'{name}-{now:%Y%m%dT%H%M}.csv.gz'
    try:
        r = requests.get(url, headers=UA, timeout=60, allow_redirects=False)
    except requests.RequestException as e:
        raise SystemExit(f'CelesTrak could not be reached, nothing changed: {type(e).__name__}')
    if r.status_code != 200 or ',' not in r.text[:200]:
        STOP.write_text(f'{now:%Y-%m-%d %H:%M} UTC {url} answered {r.status_code}: {r.text[:300]}')
        raise SystemExit(STOP.read_text())
    out.write_bytes(gzip.compress(r.content))
    return True


def fetch() -> list[str]:
    got = [g for g in GROUPS if celestrak(f'https://celestrak.org/NORAD/elements/gp.php?GROUP={g}&FORMAT=csv', g, 2)]
    if celestrak('https://celestrak.org/SpaceData/SW-Last5Years.csv', 'space-weather', 3):
        got.append('space-weather')
    return got


def read_csv(path: Path) -> pd.DataFrame:
    d = pd.read_csv(path)
    ep = (pd.to_datetime(d.EPOCH, utc=True) - pd.Timestamp(Y2K)) / pd.Timedelta(days=1)
    out = d.rename(columns={**FIELDS, 'NORAD_CAT_ID': 'norad', 'OBJECT_NAME': 'name'})
    out['epoch'] = ep
    return out[['name', *COLS]]


def exp_field(s: str) -> float:
    s = s.replace(' ', '')
    if not s:
        return 0.0
    sign = -1 if s[0] == '-' else 1
    s = s.lstrip('+-')
    return sign * float('0.' + s[:-2]) * 10 ** int(s[-2:])


def read_tle(text: str) -> pd.DataFrame:
    """Two-line sets; lines that fail the checksum or do not parse are dropped."""
    rows, l1 = [], None
    for line in text.splitlines():
        line = line.rstrip()
        if line[:2] == '1 ' and len(line) >= 64:
            l1 = line
        elif line[:2] == '2 ' and l1 and line[2:7] == l1[2:7]:
            a, l1 = l1, None
            if not (check(a) and check(line)):
                continue
            try:
                yy = int(a[18:20])
                ep = days(datetime(yy + (1900 if yy > 56 else 2000), 1, 1, tzinfo=timezone.utc)) + float(a[20:32]) - 1
                rows.append((int(a[2:7]), ep, float(line[52:63]), float('0.' + line[26:33].replace(' ', '0')),
                             float(line[8:16]), float(line[17:25]), float(line[34:42]), float(line[43:51]),
                             exp_field(a[53:61]), float(a[33:43].replace(' ', ''))))
            except ValueError:
                continue
    return pd.DataFrame(rows, columns=COLS)


def check(line: str) -> bool:
    if len(line) < 69 or not line[68].isdigit():
        return True
    return sum(int(c) if c.isdigit() else c == '-' for c in line[:68]) % 10 == int(line[68])


def get(url: str, path: Path, wait: float) -> bool:
    if path.exists():
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    for pause in (0, 60, 120, 240, 480):
        time.sleep(pause)
        try:
            r = SESSION.get(url, headers=UA, timeout=90)
        except requests.RequestException:
            continue
        if r.status_code == 200:
            path.write_bytes(gzip.compress(r.content))
            time.sleep(wait)
            return True
        if r.status_code == 404:
            return False
    return False


def archive_list(tag: str, query: str) -> list[tuple[str, str, str]]:
    """Dated copies the Internet Archive holds, saved once per page list."""
    path = RAW / f'archive/list-{tag}.txt.gz'
    if not get(f'https://web.archive.org/cdx/search/cdx?fl=timestamp,original&filter=statuscode:200&collapse=digest&url={query}', path, 5):
        return []
    rows = [line.split() for line in gzip.decompress(path.read_bytes()).decode().splitlines()]
    return [(tag, *r) for r in rows if len(r) == 2 and len(r[0]) == 14 and r[0].isdigit() and r[0] >= '2016']


def paired(todo):
    """Copies at least 12 hours apart that have a neighbour within 10 days: only those can check each other."""
    seconds = {ts: datetime.strptime(ts, '%Y%m%d%H%M%S').timestamp() for _, ts, _ in todo}
    out = []
    for tag in {t[0] for t in todo}:
        rows, last = [], -1e18
        for r in sorted((r for r in todo if r[0] == tag), key=lambda r: r[1]):
            if seconds[r[1]] - last > 43200:
                rows.append(r)
                last = seconds[r[1]]
        out += [r for r in rows if any(0 < abs(seconds[r[1]] - seconds[q[1]]) < 864000 for q in rows)]
    return sorted(out, key=lambda r: r[1])


def archive_history():
    """CelesTrak debris pages kept by the Internet Archive, 2016 on (older copies are few and far apart)."""
    todo = []
    for tag, page in {'2251': 'cosmos-2251-debris', '33': 'iridium-33-debris', '1c': '1999-025', '1408': '2019-006'}.items():
        todo += archive_list(tag, f'celestrak.com/NORAD/elements/{page}.txt')
    for page in GROUPS:
        for kind in ('tle', '2le', 'csv'):
            todo += archive_list(f'{page}-{kind}', f'celestrak.org/NORAD/elements/gp.php%3FGROUP={page}%26FORMAT={kind}')
    todo = paired(todo)
    for k, (tag, ts, url) in enumerate(todo):
        ok = get(f'https://web.archive.org/web/{ts}id_/{url}', RAW / f'archive/{tag}-{ts}.gz', 5)
        if k % 25 == 0 or not ok:
            print('archive', k, len(todo), '' if ok else f'failed {url}', flush=True)


def mcdowell_history(count=160):
    """Dense histories of single debris pieces, about 1990 to 2004, from Jonathan McDowell's open collection."""
    sc = pd.read_csv(RAW / 'satcat.csv', low_memory=False)
    d = sc[(sc.OBJECT_TYPE == 'DEB') & sc.NORAD_CAT_ID.between(5000, 27000) & (sc.PERIOD < 130)
           & (sc.DECAY_DATE.isna() | (sc.DECAY_DATE > '1997'))]
    for k, n in enumerate(d.NORAD_CAT_ID.sample(count, random_state=1)):
        ok = get(f'https://planet4589.org/space/elements/{n // 100 * 100:05d}/S{n:05d}', RAW / f'mcdowell/{n}.gz', 1.0)
        if k % 25 == 0 or not ok:
            print('mcdowell', k, count, '' if ok else f'failed {n}', flush=True)


def read_any(path: Path) -> pd.DataFrame:
    text = gzip.decompress(path.read_bytes()).decode('utf8', 'replace')
    if text.startswith('OBJECT_NAME'):
        return read_csv(io.StringIO(text))[COLS]
    return read_tle(text)


if __name__ == '__main__':
    if sys.argv[1:] == ['history']:
        mcdowell_history()
        archive_history()
    elif sys.argv[1:] == ['fetch']:
        print(fetch())
