"""Pull only the parts of OpenMARS we need: two times of day, two regions. Resumes where it stopped.

The files are plain (uncompressed) arrays inside HDF5, so byte ranges are enough: about 45 MB of each 407 MB file.
"""
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

import numpy as np

from names import named_arrays

RAW = Path(__file__).parent / 'raw'
OUT = RAW / 'atm'
T, L, Y, X = 360, 35, 36, 72
N3, N2 = T * L * Y * X * 4, T * Y * X * 4
STEP = L * Y * X * 4
NAMES = {'T': 'temp', 'u': 'u', 'ps': 'ps', 'dust': 'dustcol'}
ARTICLES = {28: 24573205, 24: 7352270}
LAT = slice(12, 22)  # 27.5 N to 17.5 S
SPAN = {0: np.arange(66, 73) % 72, 6: np.arange(30, 38)}  # step of day -> longitudes kept (early afternoon there)


class Remote:
    """Range reads from one figshare file; its signed address lasts 10 s, so it is renewed."""

    def __init__(self, fid):
        self.url, self.fid, self.born, self.lock = None, fid, 0.0, Lock()

    def address(self):
        with self.lock:
            if time.time() - self.born > 6:
                r = urllib.request.Request(f'https://ndownloader.figshare.com/files/{self.fid}', headers={'User-Agent': 'research-reader', 'Range': 'bytes=0-0'})
                with urllib.request.urlopen(r, timeout=60) as f:
                    self.url, self.born = f.url, time.time()
            return self.url

    def read(self, at, n):
        for k in range(8):
            try:
                r = urllib.request.Request(self.address(), headers={'Range': f'bytes={at}-{at + n - 1}'})
                with urllib.request.urlopen(r, timeout=90) as f:
                    b = f.read()
                if len(b) == n:
                    return b
            except OSError:
                self.born = 0
            time.sleep(1.5 * (k + 1))
        raise OSError(f'{self.fid}: no answer at byte {at}')


def locate(rf, size):
    """Address of each variable by its name in the file, with a check that the values are possible."""
    pages = {}

    def get(a, n):  # headers are read in 64 kB pages
        out = b''
        while n > 0 and a < size:
            p = a // 65536
            if p not in pages:
                pages[p] = rf.read(p * 65536, min(65536, size - p * 65536))
            part = pages[p][a % 65536:a % 65536 + n]
            out, a, n = out + part, a + len(part), n - len(part)
        return out

    at = named_arrays(get)
    small = {k: np.frombuffer(rf.read(*at[k]), '<f4') for k in ('lon', 'lat', 'lev', 'time', 'Ls')}
    where = {k: at[name][0] for k, name in NAMES.items()}
    for k, (lo, hi) in {'T': (50, 400), 'u': (-900, 900), 'ps': (50, 2500), 'dust': (0, 30)}.items():
        assert at[NAMES[k]][1] == (N2 if k in ('ps', 'dust') else N3)
        x = np.frombuffer(rf.read(where[k], Y * X * 4), '<f4')
        assert lo <= x.min() and x.max() <= hi, (k, x.min(), x.max())
    return where, {'sol': small['time'], 'ls': small['Ls']}, small['lon'], small['lat'], small['lev']


def one(meta, every=None):
    out = OUT / (meta['name'][:-3] + ('_full' if every else '') + '.npz')
    if out.exists():
        return
    rf = Remote(meta['id'])
    where, ones, lon, lat, lev = locate(rf, meta['size'])
    keep = dict(ones, lon=lon, lat=lat[LAT], lev=lev)
    for k in ('ps', 'dust'):
        x = np.frombuffer(rf.read(where[k], N2), '<f4').reshape(T, Y, X)
        keep[k] = x if every else x[::6]
        if k == 'dust' and not every:
            keep[k] = keep[k][::2]
    if every:
        for k in 'Tu':
            keep[k] = np.stack([np.frombuffer(rf.read(where[k] + s * STEP, STEP), '<f4').reshape(L, Y, X)[:, LAT] for s in every])
        keep['steps'] = np.array(every)
    else:
        for s, cols in SPAN.items():
            for k in 'Tu':
                keep[f'{k}{s}'] = np.stack([np.frombuffer(rf.read(where[k] + t * STEP, STEP), '<f4').reshape(L, Y, X)[:, LAT][:, :, cols] for t in range(s, T, 12)])
    np.savez(out, **keep)
    print(meta['name'], {k: v for k, v in where.items()}, 'ls', keep['ls'][[0, -1]], flush=True)


def listing(era):
    f = RAW / f'fig{era}.json'
    if not f.exists():
        urllib.request.urlretrieve(f'https://api.figshare.com/v2/articles/{ARTICLES[era]}', f)
    return sorted((x for x in json.loads(f.read_text(encoding='utf8'))['files'] if x['name'].startswith('openmars_my')), key=lambda x: x['name'])


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    files = listing(28)
    if len(sys.argv) > 1:
        files = files[:int(sys.argv[1])]
    with ThreadPoolExecutor(12) as pool:
        for meta, job in [(m, pool.submit(one, m)) for m in files]:
            try:
                job.result()
            except Exception as e:  # noqa: BLE001  one bad file must not stop the rest; rerun picks it up
                print('FAILED', meta['name'], repr(e), flush=True)
