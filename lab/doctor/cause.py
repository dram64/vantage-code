"""Why did it happen? Turns one alarm into evidence, and evidence into a ranked list of causes."""
import numpy as np
from detect import HOUR, groups, vote
from scipy.optimize import minimize
from telemetry import BINS, STEP

LOOK_BACK = 2 * HOUR  # commands sent this long before the alarm count as "just before"
CAUSES = ("planned", "unplanned", "gap")
LABEL = {"Rare Event": "planned", "Anomaly": "unplanned", "Communication Gap": "gap"}


class Telemetry:
    def __init__(self):
        self.chans = [int(c) for c in np.load(BINS / "chans.npy")]
        self.slow = np.load(BINS / "score_slow.npy", mmap_mode="r")
        self.fast = np.load(BINS / "score_fast.npy", mmap_mode="r")
        self.pace = np.load(BINS / "pace.npy")
        self.groups = {g: [self.chans.index(c) for c in cs] for g, cs in groups().items()}


def usual_share(commands, end):
    """For each command: share of all time (up to step `end`) that has one in the two hours before."""
    out, back = {}, LOOK_BACK * STEP
    for k, t in commands.items():
        t = t[t < end * STEP]
        out[k] = float(np.minimum(np.diff(np.r_[t, end * STEP]), back).sum() / (end * STEP)) if len(t) else 0.0
    return out


def sent_before(commands, share, start):
    """Commands in the two hours before step `start` ended, rarest first: (number, seconds before, usual share)."""
    now = (start + 1) * STEP
    out = []
    for k, t in commands.items():
        i = np.searchsorted(t, now) - 1
        if i >= 0 and now - t[i] <= LOOK_BACK * STEP:
            out.append((k, float(now - t[i]), share[k]))
    return sorted(out, key=lambda x: x[2])


def fingerprint(tm, start, wait):
    """How far and which way each group moved in the `wait` steps after the alarm, on a log scale."""
    w = slice(start, start + wait + 1)
    out = []
    for rows in tm.groups.values():
        for m in (tm.slow, tm.fast):
            x = np.array(m[rows[0] : rows[-1] + 1, w]) if rows == list(range(rows[0], rows[-1] + 1)) else np.array(m[rows][:, w])
            size = vote(x)
            k = int(np.argmax(size))
            sign = np.sign(np.median(x[np.argsort(-np.abs(x[:, k]))[:3], k]))
            out.append(sign * min(np.log2(1 + size[k]), 8))
        out.append(min(np.log2(1 + np.abs(x).max()), 8))
    out.append(8 * (1 - min(float(tm.pace[w].min()), 1)))
    return np.array(out)


def neighbours(x, library, k=5, skip=None):
    """The k most similar past events: (index, distance)."""
    d = np.array([np.sqrt(np.mean((x - e["print"]) ** 2)) for e in library])
    if skip is not None:
        d[skip] = np.inf
    return [(int(i), float(d[i])) for i in np.argsort(d)[:k] if np.isfinite(d[i])]


def link(sent, library, skip=None):
    """Did past events that followed one of these rare commands turn out planned? Best (command, planned, unplanned)."""
    best = (None, 0, 0)
    for k, _, share in sent:
        if share > 0.01:
            break
        n = [0, 0]
        for i, e in enumerate(library):
            if i != skip and e["cause"] != "gap" and k in e["rare"]:
                n[e["cause"] == "unplanned"] += 1
        if n[0] - n[1] > best[1] - best[2]:
            best = (k, *n)
    return best


def features(x, sent, library, skip=None):
    """Numbers the final weighing uses; each is one sentence of evidence."""
    near = neighbours(x, library, skip=skip)
    weight = [1 / (0.3 + d) for _, d in near]
    vote_ = {c: sum(w for (i, _), w in zip(near, weight, strict=True) if library[i]["cause"] == c) / sum(weight) for c in CAUSES}
    _, good, bad = link(sent, library, skip)
    rare = -np.log10(max(sent[0][2], 1e-5)) if sent else 0
    return np.array([1.0, vote_["planned"] - vote_["unplanned"], vote_["gap"], np.log1p(good) - np.log1p(bad), rare / 5, x[-1] / 8])


def fit(library, strength=1.0):
    """Weights of a three-way logistic model, learnt with each event hidden from its own evidence."""
    X = np.array([features(e["print"], e["sent"], library, i) for i, e in enumerate(library)])
    y = np.array([CAUSES.index(e["cause"]) for e in library])

    def loss(w):
        s = X @ w.reshape(X.shape[1], 3)
        m = s.max(1, keepdims=True)
        p = np.exp(s - m)
        p /= p.sum(1, keepdims=True)
        grad = X.T @ (p - np.eye(3)[y]) + strength * w.reshape(-1, 3)
        return -np.log(p[np.arange(len(y)), y] + 1e-12).sum() + strength * (w**2).sum() / 2, grad.ravel()

    return minimize(loss, np.zeros(X.shape[1] * 3), jac=True, method="L-BFGS-B").x.reshape(-1, 3)


def weigh(x, sent, library, weights):
    s = features(x, sent, library) @ weights
    p = np.exp(s - s.max())
    return dict(zip(CAUSES, (p / p.sum()).tolist(), strict=True))


def make_library(tm, truth, commands, share, wait):
    out = []
    for e in truth.itertuples():
        sent = sent_before(commands, share, e.a)
        out.append(dict(id=e.id, kind=e.kind, cause=LABEL[e.category], start=e.a, sent=sent,
                        rare={k for k, _, s in sent if s <= 0.01}, print=fingerprint(tm, e.a, wait)))
    return out
