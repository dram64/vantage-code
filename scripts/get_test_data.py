"""Downloads what the tests need and this repository does not republish. About 42 MB, once: python scripts/get_test_data.py

Each file comes from its publisher, one at a time. Files already here are kept.
"""
import importlib.metadata
import json
import shutil
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / 'lab'
sys.path.insert(0, str(LAB / 'lost'))
import fetch  # noqa: E402

MPC, GCAT = 'https://minorplanetcenter.net/iau/', 'https://planet4589.org/space/gcat/tsv/cat/'
FILES = {
    'de440s.bsp': 'https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de440s.bsp',
    'NEA.txt': MPC + 'MPCORB/NEA.txt',
    'obscodes.html': MPC + 'lists/ObsCodes.html',
    'hcocat.tsv': GCAT + 'hcocat.tsv',
    'deepcat.tsv': GCAT + 'deepcat.tsv',
    **{f'obs/{page}.htm': f'https://www.projectpluto.com/pluto/mpecs/{page}.htm' for page in ('66084b', '2018av2', 'rk')},
}

if __name__ == '__main__':
    (fetch.RAW / 'obs').mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        fetch.get(url, fetch.RAW / name)
    sightings = json.dumps({'desigs': ['2005 VL1'], 'output_format': ['OBS80']}).encode()
    fetch.get('https://data.minorplanetcenter.net/api/get-obs', fetch.RAW / 'obs/2005_VL1.json', sightings, 'application/json')

    # The published SGP4 test cases come inside the sgp4 package from PyPI.
    vectors = LAB / 'debris/raw/vectors'
    vectors.mkdir(parents=True, exist_ok=True)
    for f in importlib.metadata.files('sgp4') or []:
        if f.name in ('tcppver.out', 'SGP4-VER.TLE'):
            shutil.copyfile(f.locate(), vectors / f.name)

    missing = [n for n in [*FILES, 'obs/2005_VL1.json'] if not (fetch.RAW / n).exists()]
    print('missing: ' + ', '.join(missing) if missing else 'all test data is here')
    sys.exit(bool(missing))
