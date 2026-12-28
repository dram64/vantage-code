"""Event-level scoring in the spirit of ESA-ADB: an event counts once, a stray alarm counts against us."""
import numpy as np
import pandas as pd
from detect import DAY
from telemetry import SRC, STEP


def steps(times):
    return ((pd.to_datetime(times, utc=True) - pd.Timestamp("2000-01-01", tz="UTC")).dt.total_seconds() / STEP).to_numpy()


def events():
    """One row per labelled event, with its labelled stretches in steps (inclusive)."""
    lab = pd.read_csv(SRC / "labels.csv")
    lab["a"], lab["b"] = np.floor(steps(lab.StartTime)).astype(int), np.floor(steps(lab.EndTime)).astype(int)
    lab = lab.merge(pd.read_csv(SRC / "channels.csv")[["Channel", "Subsystem", "Group"]], on="Channel")
    kind = pd.read_csv(SRC / "anomaly_types.csv").set_index("ID")
    rows = []
    for i, x in lab.groupby("ID"):
        rows.append(dict(id=i, a=x.a.min(), b=x.b.max(), spans=x[["a", "b"]].to_numpy(), groups=sorted(set(x.Group)),
                         category=kind.Category[i], kind=kind.Class[i]))
    return pd.DataFrame(rows).sort_values("a").reset_index(drop=True)


def touches(alarm, ev):
    s = ev.spans
    return bool(np.any((s[:, 0] <= alarm[1]) & (s[:, 1] >= alarm[0])))


def grade(found, truth, start, end):
    """Precision, recall and F0.5 by event, plus false alarms per day, for alarms starting in [start, end)."""
    truth = truth[(truth.a >= start) & (truth.a < end)]
    real = truth[truth.category != "Communication Gap"]
    found = [f for f in found if start <= f[0] < end]
    hit = [i for i, e in zip(real.index, real.itertuples(), strict=True) if any(touches(f, e) for f in found)]
    stray = [f for f in found if not any(touches(f, e) for e in truth.itertuples())]
    label, alarm = np.zeros(end - start, bool), np.zeros(end - start, bool)
    for e in truth.itertuples():
        for a, b in e.spans:
            label[max(a - start, 0) : max(b - start + 1, 0)] = True
    for a, b in found:
        alarm[a - start : b - start + 1] = True
    calm = 1 - (alarm & ~label).sum() / max((~label).sum(), 1)
    tp, fp = len(hit), len(stray)
    p = tp / (tp + fp) * calm if tp + fp else 0
    r = tp / len(real) if len(real) else 0
    return dict(events=len(real), caught=tp, alarms=len(found), false=fp, precision=p, recall=r,
                f05=1.25 * p * r / (0.25 * p + r) if p + r else 0,
                false_per_day=fp / ((end - start) / DAY), ids=[truth.id[i] for i in hit])
