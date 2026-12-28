"""Shows as skipped when test_lost.py could not run for lack of data."""
import pytest
from conftest import MISSING


def test_data_is_here():
    if MISSING:
        pytest.skip(f'test_lost.py left out, missing {", ".join(MISSING)}: python scripts/get_test_data.py')
