"""Write results.json: the four-year trace, and for each alarm the readings, evidence and note."""
import json
from datetime import UTC, datetime

import cause as K
import detect as D
import numpy as np
from telemetry import BINS, SRC, STEP, load

SOURCES = [
    dict(name="ESA Anomaly Dataset, Mission 1 (De Canio, Kotowski, Haskamp and others)", url="https://zenodo.org/records/15237121", licence="CC BY 3.0 IGO"),
    dict(name="Paper describing the data and labels", url="https://arxiv.org/abs/2406.17826", licence="read for method, not reproduced"),
]
LIMITS = [
    "ESA hid the names of the spacecraft, its parts, its readings and its commands. We can say which reading moved, not what it measures.",
    "ESA shifted the dates and stretched time by an amount it did not publish. So the years here are not calendar years, and a “minute” is really somewhat shorter.",
    "Because of that, nothing here can be matched to storms on the Sun. We did not try.",
    "The labels say planned, unplanned or missing data. They do not say what broke, so neither do we.",
    "ESA’s engineers also used the commands when they labelled events. Our answer agreeing with theirs is not independent proof.",
    "The final years contain no labelled data gap, so that answer was never tested there.",
    "This is our own scoring, by event. It is not the official ESA benchmark and cannot be compared with its published scores.",
    "One spacecraft and 51 test events: a few events either way would change the percentages noticeably.",
]


def near_words(steps):
    m = steps * STEP / 60
    return f"{m:.0f} minutes" if m < 90 else f"{m / 60:.0f} hours" if m < 2880 else f"{m / 1440:.0f} days"


def year(step):
    return f"year {int(step * STEP // (365.25 * 86400)) + 1}, day {int(step * STEP / 86400 % 365.25) + 1}"


def thin(t, v, limit=900):
    """At most `limit` points, keeping the lowest and highest of every bucket."""
    if len(t) <= limit:
        return t, v
    keep = set()
    for part in np.array_split(np.arange(len(t)), limit // 2):
        keep |= {part[np.argmin(v[part])], part[np.argmax(v[part])]}
    k = np.array(sorted(keep))
    return t[k], v[k]


def moved(tm, a, b, limit):
    """Readings that left their usual range in the first hour: (reading, group, first step, peak), first mover first."""
    w = slice(a - 1, min(b, a + D.HOUR) + 1)
    out = []
    for g, rows in tm.groups.items():
        for r in rows:
            s, f = np.abs(tm.slow[r, w]), np.abs(tm.fast[r, w])
            size = np.maximum(s / limit["slow"], f / limit["fast"])
            if size.max() > 1:
                out.append((tm.chans[r], g, a - 1 + int(np.argmax(size > 1)), float(np.maximum(s, f).max())))
    return sorted(out, key=lambda x: (x[2], -x[3]))


def note(c, move, pace):
    """Fixed sentences filled with this event's evidence. `lean` says which answer each one supports."""
    out = []
    if move:
        peak = max(m[3] for m in move)
        many = f"{len(move)} readings" if len(move) > 1 else "One reading"
        far = f"{peak:.0f}" if peak < 1000 else "over 1,000"
        text = f"{many} left the usual range. The furthest strayed {far} times as far as on a normal day."
        first, last = move[0][2], move[-1][2]
        if last - first > 1:
            lead = [str(m[0]) for m in move if m[2] == first]
            who = f"Reading {lead[0]} moved" if len(lead) == 1 else f"Readings {', '.join(lead[:-1])} and {lead[-1]} moved"
            text += f" {who} first; the last followed {(last - first) * STEP // 60} minutes later."
        out.append(dict(k="moved", text=text, lean=""))
    if pace < 0.5:
        out.append(dict(k="data", text=f"Data arrived at only {pace * 100:.0f}% of its usual pace.", lean="gap"))
    link, good, bad = c["link"]
    rare = [s for s in c["sent"] if s[2] <= 0.01]
    if rare:
        num, ago, _ = next((s for s in rare if s[0] == link), rare[0])
        past = f" In the past it came just before {good} planned events and {bad} unplanned." if link else " It has no useful track record."
        ago = max(round(ago / 60), 1)
        out.append(dict(k="command", text=f"The ground sent a rarely used command {ago} minute{'s' * (ago > 1)} earlier.{past}", lean="planned"))
    else:
        out.append(dict(k="command", text="No rarely used command was sent in the two hours before.", lean="unplanned"))
    n = c["near"][0]
    share = sum(x["cause"] == n["cause"] for x in c["near"])
    word = dict(planned="planned", unplanned="unplanned", gap="missing data")[n["cause"]]
    out.append(dict(k="like", text=f"It looks most like an event in {year(n['start'])}, which engineers marked {word}. "
                                   f"Of the 5 closest matches, {share} {'was' if share == 1 else 'were'} marked that way.", lean=n["cause"]))
    return out


def write(path, sig, cfg, truth, cases, grades, early, late, tm):
    limit = cfg["ours"]
    a, b = D.TUNE_END, D.END
    slow_data = np.where(sig["pace"] < 0.5, 0.5 / np.maximum(sig["pace"], 0.01), 0)
    strange = np.maximum.reduce([sig["slow"] / limit["slow"], sig["fast"] / limit["fast"], sig["one"] / limit["one"], slow_data])
    block = 6 * D.HOUR
    trace = strange[a:b][: (b - a) // block * block].reshape(-1, block).max(1)

    out, wanted, seen_ids = [], {}, set()
    for i, c in enumerate(cases):
        s, e = c["start"], c["end"]
        jump = max(sig["fast"][s] / limit["fast"], sig["one"][s] / limit["one"]) > 1
        quick = e - s < D.HOUR and jump
        lo, hi = (s - 12, s + 18) if quick else (s - 6 * D.HOUR, s + 18 * D.HOUR)
        move = moved(tm, s, e, limit)
        shown, seen = [], set()
        for m in sorted(move, key=lambda m: -m[3]):
            if m[1] not in seen and len(shown) < 3:
                seen.add(m[1])
                shown.append(m)
        pace = float(tm.pace[s : s + D.HOUR + 1].min())
        sparse = pace < 0.5
        if not shown and not sparse:
            raise ValueError(f"alarm {i} has nothing to show")
        repeat = c["id"] in seen_ids
        seen_ids |= {c["id"]} - {None}
        rec = dict(
            at=s - a, long=e - s, repeat=repeat, when=year(s), lasted=near_words(e - s + 1), answer=c["answer"], top=c["top"],
            byCommand=bool(c["sent"]) and c["sent"][0][2] <= 0.01,
            p=c["p"], label=c["label"], delay=(s - c["event_start"]) if c["id"] else None,
            evidence=note(c, move, pace),
            window=[(lo - s) * STEP, (hi - s) * STEP],
            commands=[[round(-ago), share <= 0.01] for _, ago, share in c["sent"] if share <= 0.05][:12],
            readings=[],
        )
        if sparse:
            rec["readings"].append(dict(name="Data arriving", part="", t=[(k - s) * STEP for k in range(lo, hi)],
                                        v=[round(float(x), 3) for x in tm.pace[lo:hi]], usual=[0.5, 1.5]))
        for m in shown:
            wanted.setdefault(m[0], []).append((rec, s, lo, hi))
        out.append(rec)

    ids = set(grades["ours"]["test"]["ids"])
    missed = []
    for e in truth.itertuples():
        if not a <= e.a < b or e.id in ids:
            continue
        s, w = int(e.a), slice(e.a, max(e.b, e.a + 1) + 1)
        quick = e.b - e.a < D.HOUR
        lo, hi = (s - 12, s + 18) if quick else (s - 6 * D.HOUR, s + 18 * D.HOUR)
        best = []
        for g in e.groups:
            rows = tm.groups[g]
            peak = np.maximum(np.abs(tm.slow[rows][:, w]) / limit["slow"], np.abs(tm.fast[rows][:, w]) / limit["fast"]).max(1)
            best.append((float(peak.max()), tm.chans[rows[int(peak.argmax())]]))
        rec = dict(at=s - a, long=int(e.b - e.a), when=year(s), lasted=near_words(e.b - e.a + 1), label=K.LABEL[e.category],
                   closest=round(float(strange[w].max()), 2), window=[(lo - s) * STEP, (hi - s) * STEP], commands=[], readings=[])
        for _, ch in sorted(best, reverse=True)[:3]:
            wanted.setdefault(ch, []).append((rec, s, lo, hi))
        missed.append(rec)

    part = dict(zip(D.CHANNELS.Channel, D.CHANNELS.Subsystem, strict=True))
    for ch, uses in sorted(wanted.items()):
        t, v = load(SRC / "channels" / f"channel_{ch}.zip")
        bins = np.load(BINS / f"channel_{ch}.npy")
        ref, scale = D.scores(bins, D.smallest_step(bins[2]), details=True)
        for rec, s, lo, hi in uses:
            i, j = np.searchsorted(t, [lo * STEP * 10**9, hi * STEP * 10**9])
            x, y = thin(t[i:j] / 1e9 - s * STEP, v[i:j].astype(float))
            half = limit["slow"] * scale[s]
            rec["readings"].append(dict(name=f"Reading {ch}", part=f"part {part[f'channel_{ch}'].split('_')[1]}", t=[round(float(q)) for q in x],
                                        v=[float(f"{q:.5g}") for q in y], usual=[float(f"{ref[s] - half:.5g}"), float(f"{ref[s] + half:.5g}")]))
        print("reading", ch, flush=True)

    first = {}
    for c in cases:
        if c["id"]:
            first.setdefault(c["id"], max(c["start"] - c["event_start"], 0) * STEP // 60)
    print("minutes from labelled start to first alarm, by event: median", np.median(list(first.values())), "90%", np.quantile(list(first.values()), 0.9))
    keep = ("events", "caught", "alarms", "false", "precision", "recall", "f05", "false_per_day")
    data = dict(
        generated=datetime.now(UTC).isoformat(timespec="seconds"), sources=SOURCES, limits=LIMITS,
        step=STEP, steps=b - a, block=block, trace=[round(float(x), 2) for x in trace], alarms=out, missed=missed,
        detect={m: {w: {k: round(float(g[w][k]), 4) for k in keep} for w in g} for m, g in grades.items()},
        cause=dict(tune=early, test=late),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf8")
    print(path, f"{path.stat().st_size / 1e6:.2f} MB")
