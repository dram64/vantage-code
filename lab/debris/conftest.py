"""Skips the tests whose input files are not in this repository. See "Data the tests need" in the README."""
from pathlib import Path

import pytest

RAW = Path(__file__).parent / 'raw'
LIVE = RAW / 'celestrak'
VECTORS = 'needs the published SGP4 cases: python scripts/get_test_data.py'
ORBITS = 'needs CelesTrak orbit files, which are not republished here'


def missing(name):
    iridium, fengyun = (len(list(LIVE.glob(f'{g}-debris-*.csv.gz'))) for g in ('iridium-33', 'fengyun-1c'))
    if name == 'test_sgp4_matches_published_vectors' and not (RAW / 'vectors/tcppver.out').exists():
        return VECTORS
    if name == 'test_python_and_browser_agree' and not list(LIVE.glob('fengyun-1c-debris-2026122*.csv.gz')):
        return ORBITS
    if name == 'test_clock_shift_moves_along_track' and not iridium:
        return ORBITS
    if name in ('test_no_peeking', 'test_saved_predictions_get_scored') and (min(iridium, fengyun) < 2 or not (RAW / 'sw.csv').exists()):
        return ORBITS + ' (two downloads and space weather)'


def pytest_collection_modifyitems(items):
    for item in items:
        if why := missing(item.name):
            item.add_marker(pytest.mark.skip(reason=why))
