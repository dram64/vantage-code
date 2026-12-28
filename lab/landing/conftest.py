"""Skips the tests that need OpenMARS weather for the real landing days, which may not be republished (see README)."""
from pathlib import Path

import pytest

ATM = Path(__file__).parent / 'raw' / 'atm'
NEEDS_WEATHER = ('test_half_the_time_step', 'test_weather_matches', 'test_surface_pressure_at_insight',
                 'test_opportunity_which', 'test_our_scatter')


def pytest_collection_modifyitems(items):
    if len(list(ATM.glob('*_full.npz'))) < 3:
        for item in items:
            if item.name.startswith(NEEDS_WEATHER):
                item.add_marker(pytest.mark.skip(reason='needs OpenMARS landing-day weather: python lab/landing/fetch_days.py'))
