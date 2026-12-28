"""Causal detector: how far has each reading strayed, in units of its own typical daily wander?

Every number at step k uses steps up to k only (test_doctor.py checks this).
"""
import numpy as np
import pandas as pd
from telemetry import BINS, N, SRC, STEP

DAY = 86400 // STEP
HOUR = 3600 // STEP
QUIET = 12 * HOUR  # an alarm closes after this long without a crossing
TRAIN_END = int((pd.Timestamp("2007-01-01") - pd.Timestamp("2000-01-01")).total_seconds() // STEP)
TUNE_END = int((pd.Timestamp("2010-01-01") - pd.Timestamp("2000-01-01")).total_seconds() // STEP)
END = int((pd.Timestamp("2014-01-01") - pd.Timestamp("2000-01-01")).total_seconds() // STEP)

CHANNELS = pd.read_csv(SRC / "channels.csv") if (SRC / "channels.csv").exists() else None


def groups():
    """{group: [channel numbers]} for the readings ESA's engineers labelled."""
    t = CHANNELS[CHANNELS.Target == "YES"]
    return {int(g): [int(c.split("_")[1]) for c in x.Channel] for g, x in t.groupby("Group")}


def usual(offset):
    """Median over the last 30 finished days of each day's largest offset, for each step."""
    days = len(offset) // DAY
    daily = pd.Series(np.nanmax(np.nan_to_num(np.abs(offset[: days * DAY])).reshape(days, DAY), axis=1))
    past = daily.rolling(30, min_periods=10).median().shift(1).to_numpy()
    out = np.repeat(past, DAY)
    return np.r_[out, np.full(len(offset) - len(out), daily[-30:].median())]


def scores(bins, floor, details=False):
    """Signed slow and fast scores of one reading; with `details`, its usual level and wander instead."""
    low, high, mean = (pd.Series(b) for b in bins[:3])
    level = mean.ffill(limit=6).rolling(3, min_periods=1).median()
    ref = level.rolling(DAY, min_periods=HOUR).median().shift(HOUR)
    slow = (level - ref).to_numpy()
    up, down = (high - ref).to_numpy(), (low - ref).to_numpy()
    fast = np.where(up > -down, up, down)
    out = []
    for x in (slow, fast):
        scale = np.maximum(usual(x), floor)
        out.append(np.nan_to_num(x / scale).astype(np.float32))
        if details:
            return ref.to_numpy(), scale
    return out


def smallest_step(mean):
    """The reading's own resolution, from the training years."""
    d = np.abs(np.diff(mean[:TRAIN_END]))
    d = d[d > 1e-8]
    return float(np.median(d)) if len(d) else 1e-6


def vote(stack):
    """Third largest size in the group, so one or two noisy readings cannot raise an alarm."""
    k = min(3, len(stack))
    return np.partition(np.abs(stack), len(stack) - k, axis=0)[len(stack) - k]


def pace(count):
    """Share of the usual amount of data that arrived in the last half hour."""
    half = pd.Series(count).rolling(6, min_periods=1).sum()
    return (half / half.rolling(DAY, min_periods=HOUR).median().shift(HOUR)).fillna(1).to_numpy(np.float32)


def alarms(hit, quiet=QUIET):
    """[start, last crossing] of each alarm; crossings closer than `quiet` steps are one alarm."""
    k = np.flatnonzero(hit)
    if not len(k):
        return np.empty((0, 2), int)
    cut = np.flatnonzero(np.diff(k) > quiet)
    return np.c_[k[np.r_[0, cut + 1]], k[np.r_[cut, len(k) - 1]]]


def build():
    """Score every reading and save raw/bins/score_slow.npy, score_fast.npy (channels x steps)."""
    chans = [c for cs in groups().values() for c in cs]
    slow, fast, z, limit = (np.lib.format.open_memmap(BINS / f"{n}.npy", "w+", np.float32, (len(chans), N))
                            for n in ("score_slow", "score_fast", "base_z", "base_limit"))
    total = np.zeros(N)
    for i, c in enumerate(chans):
        b = np.load(BINS / f"channel_{c}.npy")
        total += b[4]
        slow[i], fast[i] = scores(b, smallest_step(b[2]))
        mean = pd.Series(b[2])
        roll = mean.rolling(DAY, min_periods=HOUR)
        z[i] = np.nan_to_num((mean - roll.mean().shift(1)) / np.maximum(roll.std().shift(1), smallest_step(b[2])))
        lo, hi = np.nanquantile(b[2][:TRAIN_END], [0.001, 0.999])
        mid, half = (lo + hi) / 2, max((hi - lo) / 2, smallest_step(b[2]))
        limit[i] = np.nan_to_num((b[2] - mid) / half)
        print(c, flush=True)
    np.save(BINS / "chans.npy", chans)
    np.save(BINS / "pace.npy", pace(total))


if __name__ == "__main__":
    build()
