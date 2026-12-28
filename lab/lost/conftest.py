"""orbit.py reads its data files as it loads, so without them the tests are left out and test_data_present.py says why."""
from pathlib import Path

RAW = Path(__file__).parent / 'raw'
NEEDED = ['de440s.bsp', 'obscodes.html', 'NEA.txt', 'hcocat.tsv', 'deepcat.tsv',
          'obs/66084b.htm', 'obs/2018av2.htm', 'obs/rk.htm', 'obs/2005_VL1.json']
MISSING = [f for f in NEEDED if not (RAW / f).exists()]
collect_ignore = ['test_lost.py'] if MISSING else []
