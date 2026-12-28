"""Download what the study needs into raw/. Files already there are kept."""
import json
import sys
import time
import urllib.request
from pathlib import Path

RAW = Path(__file__).parent / 'raw'

AGENT = {'User-Agent': 'research-reader'}
PAGES = {'2020 SO': '66084b', '2018 AV2': '2018av2', '2010 KQ': 'rk', 'Tesla Roadster': '18017a',
         'MSL Centaur': 'msl_cent', 'Solar Orbiter Centaur': 'solo_cen'}


def asteroids():
    """Small bodies on Earth-like orbits, from NEA.txt. `big` ones (H < 24.5, 40 m or more) cannot be rockets."""
    out = []
    for line in open(RAW / 'NEA.txt'):
        try:
            h, a, e, inc = float(line[8:13]), float(line[92:103]), float(line[70:79]), float(line[59:68])
            seasons, arc = int(line[123:126]), line[127:136].strip()
        except ValueError:
            continue
        days = 400 if '-' in arc else int(arc.split()[0])
        near = 0.9 < a < 1.12 and e < 0.12 and inc < 5
        wide = 0.85 < a < 1.2 and e < 0.2 and inc < 8
        if (near and h >= 25) or (wide and h < 24.5 and seasons > 1):
            out.append({'key': line[:7].strip(), 'name': line[166:194].strip(), 'h': h, 'days': days, 'seasons': seasons, 'big': h < 24.5, 'line': line})
    return out


def label(name):
    return name.split(')')[0].strip('( ') if name.startswith('(') else name


def get(url, to, body=None, kind=None):
    if to.exists():
        return False
    req = urllib.request.Request(url, body, AGENT | ({'Content-Type': kind} if kind else {}), method='GET')
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read()
    except OSError as err:
        sys.stderr.write(f'could not fetch {url}: {err}\n')
        return False
    to.write_bytes(data)
    time.sleep(1.2)
    return True


def main():
    (RAW / 'obs').mkdir(exist_ok=True)
    for page in PAGES.values():
        get(f'https://www.projectpluto.com/pluto/mpecs/{page}.htm', RAW / 'obs' / f'{page}.htm')
    bases = {'NEA.txt': 'https://minorplanetcenter.net/iau/MPCORB/NEA.txt', 'obscodes.html': 'https://minorplanetcenter.net/iau/lists/ObsCodes.html',
             'itf.txt.gz': 'https://minorplanetcenter.net/iau/ITF/itf.txt.gz', 'de440s.bsp': 'https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de440s.bsp',
             'hcocat.tsv': 'https://planet4589.org/space/gcat/tsv/cat/hcocat.tsv', 'deepcat.tsv': 'https://planet4589.org/space/gcat/tsv/cat/deepcat.tsv'}
    for name, url in bases.items():
        get(url, RAW / name)
    todo = [a for a in asteroids() if a['big'] or a['days'] >= 10]
    print(len(todo), 'asteroids with enough sightings')
    for a in todo + [{'key': '2005_VL1', 'name': '2005 VL1'}]:
        body = json.dumps({'desigs': [label(a['name'])], 'output_format': ['OBS80']}).encode()
        get('https://data.minorplanetcenter.net/api/get-obs', RAW / 'obs' / f'{a["key"]}.json', body, 'application/json')


if __name__ == '__main__':
    main()
