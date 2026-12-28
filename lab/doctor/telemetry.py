"""Read the ESA files safely and reduce each reading to five-minute steps.

python telemetry.py     build raw/bins/*.npy (skips what is already done)
"""
import pickle
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path(__file__).parent / "raw"
SRC = RAW / "ESA-Mission1"
BINS = RAW / "bins"
START = np.datetime64("2000-01-01", "ns")
STEP = 300  # seconds
N = 14 * 366 * 86400 // STEP

# Pickle files can run code. Only these exact names, needed to rebuild a table of numbers, may be used.
ALLOWED = {
    ("builtins", "slice"),
    ("numpy", "dtype"),
    ("numpy", "ndarray"),
    ("numpy.core.numeric", "_frombuffer"),
    ("numpy.core.multiarray", "_reconstruct"),
    ("pandas.core.frame", "DataFrame"),
    ("pandas.core.internals.managers", "BlockManager"),
    ("pandas._libs.internals", "_unpickle_block"),
    ("pandas.core.indexes.base", "_new_Index"),
    ("pandas.core.indexes.base", "Index"),
    ("pandas.core.indexes.datetimes", "_new_DatetimeIndex"),
    ("pandas.core.indexes.datetimes", "DatetimeIndex"),
    ("pandas._libs.arrays", "__pyx_unpickle_NDArrayBacked"),
    ("pandas.core.arrays.datetimes", "DatetimeArray"),
}


class SafeUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) not in ALLOWED:
            raise pickle.UnpicklingError(f"refused {module}.{name}")
        return super().find_class(module.replace("numpy.core", "numpy._core"), name)


def load(path):
    """Times (ns since START) and values of one zipped table."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if len(names) != 1:
            raise ValueError("expected one file inside")
        with z.open(names[0]) as f:
            table = SafeUnpickler(f).load()
    if not isinstance(table, pd.DataFrame) or table.shape[1] != 1:
        raise ValueError("expected a one-column table")
    t = (table.index.to_numpy().astype("datetime64[ns]") - START).astype(np.int64)
    return t, table.iloc[:, 0].to_numpy()


def reduce(t, v):
    """min, max, mean, last and count per step; steps without data are NaN."""
    v = v.astype(np.float32)
    ok = np.isfinite(v) & (t >= 0) & (t < N * STEP * 10**9)
    t, v = t[ok], v[ok]
    k = t // (STEP * 10**9)
    first = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
    slot, count = k[first], np.diff(np.r_[first, len(k)])
    out = np.full((5, N), np.nan, np.float32)
    out[0, slot] = np.minimum.reduceat(v, first)
    out[1, slot] = np.maximum.reduceat(v, first)
    out[2, slot] = np.add.reduceat(v.astype(np.float64), first) / count
    out[3, slot] = v[np.r_[first[1:], len(k)] - 1]
    out[4] = 0
    out[4, slot] = count
    return out


def build(name):
    out = BINS / f"{name}.npy"
    if not out.exists():
        t, v = load(SRC / "channels" / f"{name}.zip")
        if np.any(np.diff(t) < 0):
            raise ValueError(f"{name} is not in time order")
        np.save(out, reduce(t, v))
    return name


def commands():
    """Times in seconds of every command, as {number: array}."""
    out = BINS / "commands.npz"
    if not out.exists():
        files = sorted((SRC / "telecommands").glob("*.zip"))
        found = {}
        for p in files:
            t, v = load(p)
            found[p.stem.split("_")[1]] = np.sort(t[v > 0]) / 1e9
        np.savez_compressed(out, **found)
    with np.load(out) as z:
        return {int(k): z[k] for k in z.files}


if __name__ == "__main__":
    BINS.mkdir(exist_ok=True)
    names = [f"channel_{i}" for i in (range(1, 77) if len(sys.argv) < 2 else map(int, sys.argv[1:]))]
    with ProcessPoolExecutor(2) as pool:
        for name in pool.map(build, names):
            print(name, flush=True)
