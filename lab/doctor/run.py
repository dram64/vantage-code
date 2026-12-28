"""Tune on 2007-2009, then score once on 2010-2013, and write what the page shows.

python run.py tune      choose settings from the early years only -> settings.json
python run.py           apply them to the final years and write public/lab/doctor/results.json
"""
import itertools
import json
import sys
from collections import Counter
from pathlib import Path

import cause as K
import detect as D
import numpy as np
import score as S
from page import write
from telemetry import BINS, commands

HERE = Path(__file__).parent
OUT = HERE.parents[1] / "public" / "lab" / "doctor" / "results.json"
FIRST = 90 * D.DAY  # the first 90 days only teach the detector what is normal
SURE = 0.7  # below this the answer is "don't know"
WAIT = D.HOUR  # the diagnosis is given one hour after the alarm
SLOW_DATA = 0.5  # alarm when less than this share of the usual data arrives


def summary(name):
    """Group vote, and the single loudest reading, for one kind of score."""
    m = np.load(BINS / f"{name}.npy", mmap_mode="r")
    chans = [int(c) for c in np.load(BINS / "chans.npy")]
    voted = loudest = np.zeros(m.shape[1], np.float32)
    for cs in D.groups().values():
        x = np.array(m[[chans.index(c) for c in cs]])
        voted, loudest = np.maximum(voted, D.vote(x)), np.maximum(loudest, np.abs(x).max(0))
    return voted, loudest


def ours(sig, s):
    return (sig["slow"] > s["slow"]) | (sig["fast"] > s["fast"]) | (sig["one"] > s["one"]) | (sig["pace"] < SLOW_DATA)


def signals():
    (slow, _), (fast, one) = summary("score_slow"), summary("score_fast")
    return dict(slow=slow, fast=fast, one=one, pace=np.load(BINS / "pace.npy"), z=summary("base_z")[0], limit=summary("base_limit")[0])


def tune():
    sig, truth = signals(), S.events()

    def best(options, hit):
        rows = []
        for o in options:
            found = D.alarms(hit(o))
            early, late = S.grade(found, truth, FIRST, D.TRAIN_END), S.grade(found, truth, D.TRAIN_END, D.TUNE_END)
            rows.append((round(late["f05"], 4), round(early["f05"], 4), o))
        return max(rows, key=lambda r: r[:2])[2]

    grid = [dict(slow=a, fast=b, one=c) for a, b, c in itertools.product((1.75, 2, 2.25, 2.5, 3, 4, 5), (3, 5, 8, 12), (10, 20, 50))]
    out = dict(ours=best(grid, lambda o: ours(sig, o)),
               z=best([float(z) for z in np.r_[np.arange(3, 20, 0.5), 20, 25, 30, 50]], lambda o: sig["z"] > o),
               limit=best([float(z) for z in np.r_[np.arange(1, 2, 0.05), 2, 3, 5]], lambda o: sig["limit"] > o))
    (HERE / "settings.json").write_text(json.dumps(out, indent=1))
    print(out)


def diagnose(found, truth, tm, sent_all, lib, share, weights):
    """One record per alarm. `label` is what ESA's engineers wrote, never used to make the answer."""
    out = []
    for a, b in found:
        x = K.fingerprint(tm, a, WAIT)
        sent = K.sent_before(sent_all, share, a)
        p = K.weigh(x, sent, lib, weights)
        top = max(p, key=p.get)
        near = [dict(id=lib[i]["id"], kind=lib[i]["kind"], cause=lib[i]["cause"], start=int(lib[i]["start"]), distance=round(d, 2))
                for i, d in K.neighbours(x, lib)]
        match = [e for e in truth.itertuples() if S.touches((a, b), e)]
        e = min(match, key=lambda e: abs(e.a - a)) if match else None
        out.append(dict(start=int(a), end=int(b), answer=top if p[top] >= SURE else "unsure", top=top, p={k: round(v, 3) for k, v in p.items()},
                        near=near, link=K.link(sent, lib), sent=sent, id=e.id if e else None, kind=e.kind if e else None,
                        label=K.LABEL[e.category] if e else "none", event_start=int(e.a) if e else None))
    return out


def cause_scores(cases, lib):
    """Checked once per labelled event, at its first alarm."""
    seen, rows = set(), []
    for c in cases:
        if c["id"] and c["id"] not in seen:
            seen.add(c["id"])
            rows.append(c)
    n = len(rows)
    usual = Counter(e["cause"] for e in lib).most_common(1)[0][0]
    rule = ["planned" if c["sent"] and c["sent"][0][2] <= 0.01 else "unplanned" for c in rows]
    by_rule = {c["id"]: r == c["label"] for r, c in zip(rule, rows, strict=True)}
    sure = [c for c in rows if c["answer"] != "unsure"]
    table = {t: {a: sum(c["label"] == t and c["answer"] == a for c in rows) for a in (*K.CAUSES, "unsure")} for t in K.CAUSES}
    table["none"] = {a: sum(c["label"] == "none" and c["answer"] == a for c in cases) for a in (*K.CAUSES, "unsure")}
    planned = [c for c in rows if c["label"] == "planned"]
    return dict(events=n, right=sum(c["top"] == c["label"] for c in rows), sure=len(sure), sure_right=sum(c["answer"] == c["label"] for c in sure),
                sure_rule_right=sum(by_rule[c["id"]] for c in sure), usual=usual, usual_right=sum(c["label"] == usual for c in rows),
                rule_right=sum(r == c["label"] for r, c in zip(rule, rows, strict=True)),
                kind_right=sum(c["near"][0]["kind"] == c["kind"] for c in rows),
                kind_usual_right=sum(c["kind"] == Counter(e["kind"] for e in lib).most_common(1)[0][0] for c in rows),
                kind_known=sum(c["kind"] in {e["kind"] for e in lib} for c in rows),
                planned=len(planned), table=table)


def main():
    cfg = json.loads((HERE / "settings.json").read_text())
    sig, truth, sent_all, tm = signals(), S.events(), commands(), K.Telemetry()
    hits = dict(ours=ours(sig, cfg["ours"]), z=sig["z"] > cfg["z"], limit=sig["limit"] > cfg["limit"])
    found = {k: D.alarms(h) for k, h in hits.items()}
    grades = {k: {w: S.grade(f, truth, *r) for w, r in dict(tune=(D.TRAIN_END, D.TUNE_END), test=(D.TUNE_END, D.END)).items()} for k, f in found.items()}
    for k, g in grades.items():
        print(k, {w: {a: round(b, 4) for a, b in x.items() if a != "ids"} for w, x in g.items()})

    def study(split, end):
        share = K.usual_share(sent_all, split)
        lib = K.make_library(tm, truth[(truth.a >= FIRST) & (truth.b < split)], sent_all, share, WAIT)
        cases = diagnose([f for f in found["ours"] if split <= f[0] < end], truth, tm, sent_all, lib, share, K.fit(lib))
        return cases, cause_scores(cases, lib), lib

    _, early, _ = study(D.TRAIN_END, D.TUNE_END)
    cases, late, _ = study(D.TUNE_END, D.END)
    print("cause, tuning years", early)
    print("cause, final years", late)
    write(OUT, sig, cfg, truth, cases, grades, early, late, tm)


if __name__ == "__main__":
    tune() if "tune" in sys.argv else main()
