"""Skips the ground-map test when the full app's height maps are not here."""
from pathlib import Path

import pytest

MAPS = Path(__file__).parents[2] / 'public' / 'lab' / 'planets' / 'walk' / 'ground.json'


def pytest_collection_modifyitems(items):
    if not MAPS.exists():
        for item in items:
            if item.name.startswith('test_ground_starts_level'):
                item.add_marker(pytest.mark.skip(reason='needs the ground maps of the full app'))
