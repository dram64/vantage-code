"""Checks against known answers. Needs raw/vectors."""
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import data
import learn
import numpy as np
import pandas as pd
import pytest
import update
from sgp4 import EL, sgp4

RAW = Path(__file__).parent / 'raw'


def parse(l1, l2):
    s = l1[53:61]
    return dict(zip(EL, [float(l2[52:63]), float('.' + l2[26:33].replace(' ', '0')), float(l2[8:16]), float(l2[17:25]),
                         float(l2[34:42]), float(l2[43:51]), float(s[0].strip() + '.' + s[1:6].strip() + 'e' + s[6:8])], strict=True))


def vallado():
    """Published SGP4 test cases (Vallado 2006), near-Earth ones only: worst position gap in km per object."""
    want, sat = {}, None
    for line in (RAW / 'vectors/tcppver.out').read_text().splitlines():
        if line.endswith('xx'):
            sat = int(line.split()[0])
            want[sat] = []
        elif line.strip():
            want[sat].append([float(x) for x in line.split()[:7]])
    lines = [x for x in (RAW / 'vectors/SGP4-VER.TLE').read_text().splitlines() if x[:1] in '12']
    out = {}
    for l1, l2 in zip(lines[::2], lines[1::2], strict=True):
        el, sat = parse(l1, l2), int(l1[2:7])
        if 1440 / el['n'] >= 225:
            continue
        w = np.array(want[sat])
        r, v = sgp4(el, w[:, 0])
        ok = np.isfinite(r[:, 0])
        out[sat] = (np.abs(r - w[:, 1:4])[ok].max(initial=0), int(ok.sum()), len(w), np.abs(v - w[:, 4:7])[ok].max(initial=0))
    return out


def test_sgp4_matches_published_vectors():
    res = vallado()
    assert len(res) == 9
    for sat, (gap, n, total, _) in res.items():
        assert gap < 1e-5, (sat, gap, n, total)


def test_python_and_browser_agree():
    """Our SGP4 against satellite.js, which draws the page, on real debris orbits."""
    f = sorted((RAW / 'celestrak').glob('fengyun-1c-debris-2026122*.csv.gz'))[-1]
    run = subprocess.run(['node', str(Path(__file__).parent / 'cross.mjs'), str(f)], capture_output=True, text=True, check=True)
    j = pd.DataFrame(json.loads(run.stdout), columns=['norad', 'day', 'x', 'y', 'z']).merge(data.read_csv(f), on='norad')
    t = data.days(datetime(2026, 12, 24, tzinfo=timezone.utc)) + j.day - j.epoch
    p, _ = sgp4(j, t.to_numpy() * 1440)
    gap = np.linalg.norm(p - j[['x', 'y', 'z']].to_numpy(), axis=1)
    print('worst gap km', np.nanmax(gap), 'cases', len(gap))
    assert len(gap) > 4000 and np.nanmax(gap) < 0.02


def test_split_miss_directions():
    p, v = np.array([[7000.0, 0, 0]]), np.array([[0, 7.5, 0.0]])
    for truth, want in (([7000, 10, 0], (10, 0, 0)), ([7000, 0, 3], (0, 3, 0)), ([7005, 0, 0], (0, 0, 5))):
        got = [float(x[0]) for x in learn.split_miss(p, v, np.array([truth], float))]
        assert np.allclose(got, want, atol=0.01)


def test_clock_shift_moves_along_track():
    """Shifting the orbit clock by `along` must move the prediction by that many km, along the track only."""
    f = sorted((RAW / 'celestrak').glob('iridium-33-debris-*.csv.gz'))[-1]
    d = data.read_csv(f)
    s = {c: d[c].to_numpy() for c in data.COLS}
    k = np.arange(len(d))
    t = s['epoch'] + 1
    p, v = learn.at(s, k, t)
    q, _ = learn.at(s, k, t + learn.shift_seconds(np.full(len(d), 20.0), p, v) / 86400)
    along, side, _ = learn.split_miss(p, v, q)
    assert np.abs(along - 20).max() < 0.5 and np.abs(side).max() < 0.05


def test_trees_learn_a_known_quantile():
    rng = np.random.default_rng(3)
    x = rng.uniform(-1, 1, (20000, 2))
    y = np.where(x[:, 0] > 0, 5.0, -5.0) + rng.normal(0, 1, 20000)
    mid = learn.Trees(0.5, rounds=80).fit(x, y).predict(x)
    assert np.abs(mid - np.where(x[:, 0] > 0, 5, -5)).mean() < 0.3
    high = learn.Trees(0.9, rounds=80).fit(x, y)
    assert 0.88 < (y < high.predict(x)).mean() < 0.92


def test_no_peeking():
    """Changing anything after the moment of prediction must not change the inputs."""
    f = sorted((RAW / 'celestrak').glob('iridium-33-debris-*.csv.gz'))
    d = learn.tidy(pd.concat([data.read_csv(x) for x in f]))
    s = {c: d[c].to_numpy().copy() for c in data.COLS}
    base = np.array([i for i in np.flatnonzero(np.diff(s['norad']) == 0) if i == 0 or s['norad'][i - 1] != s['norad'][i]])
    day0, table = learn.weather()
    dt = np.full(len(base), 2.0)
    before = learn.features(s, base, dt, (day0, table))
    table = table.copy()
    table.iloc[int(s['epoch'][base].max()) - day0:] = 999.0
    for c in ('n', 'ma', 'ndot', 'bstar'):
        s[c][base + 1] *= 1.5
    pd.testing.assert_frame_equal(before, learn.features(s, base, dt, (day0, table)))


def test_store_notices_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(update, 'STORE', tmp_path)
    monkeypatch.setattr(update, 'LEDGER', tmp_path / 'ledger.jsonl')
    for made in ('2026-01-01T00:00:00Z', '2026-01-02T00:00:00Z'):
        update.save(pd.DataFrame({'norad': [1], 'x': [2.0]}), made, 'orbits', 'model')
    assert len(update.ledger()) == 2
    target = tmp_path / update.ledger()[0]['file']
    target.write_bytes(target.read_bytes() + b' ')
    with pytest.raises(SystemExit):
        update.ledger()


def test_timestamps_are_real():
    """Every timestamp must be signed by freeTSA for its own ledger line, checked by OpenSSL and not by our code."""
    if not shutil.which('openssl'):
        pytest.skip('needs openssl')
    done = [r for r in update.ledger() if update.sealed(r)]
    assert done
    for row in done:
        check = ['openssl', 'ts', '-verify', '-digest', row['hash'], '-in', str(update.seal_file(row)), '-CAfile', str(update.STORE / 'freetsa-root.pem')]
        assert 'Verification: OK' in (r := subprocess.run(check, capture_output=True, text=True)).stdout + r.stderr


def test_timestamp_for_another_line_is_refused(tmp_path, monkeypatch):
    row = next(r for r in update.ledger() if update.sealed(r))
    (tmp_path / update.seal_file(row).name).write_bytes(update.seal_file(row).read_bytes())
    monkeypatch.setattr(update, 'STORE', tmp_path)
    with pytest.raises(SystemExit):
        update.sealed({**row, 'hash': '00' * 32})


class NoCorrection:
    """Stands in for the trained model: shifts every piece by a known 5 km."""

    def correct(self, f):
        return np.full(len(f), 5.0)

    def range90(self, f, kind='ai'):
        return np.ones(len(f))


def test_saved_predictions_get_scored(tmp_path, monkeypatch):
    """Whole loop on real orbits: predict from the first download only, then score with the next one."""
    monkeypatch.setattr(update, 'STORE', tmp_path)
    monkeypatch.setattr(update, 'LEDGER', tmp_path / 'ledger.jsonl')
    monkeypatch.setattr(update, 'AHEAD', (0.15, 30))
    d = update.live()
    first, second = np.unique(d.seen)[:2]
    d = d[d.seen <= second].reset_index(drop=True)
    table = update.make_predictions(d, NoCorrection(), first, learn.weather())
    update.save(table, data.when(first), 'orbits', 'model')
    scored, waiting, due = update.score_saved(d, update.ledger())
    assert len(scored) > 100 and set(scored.days_ahead) == {0.15}
    assert waiting >= (table.days_ahead == 30).sum() and due is not None
    assert scored.plain.median() < 0.5
    assert abs(scored.ours.median() - 5) < 0.5
    again = update.score_saved(d[d.seen <= first].reset_index(drop=True), update.ledger())
    assert again[0] is None
