import io
import pickle
import zipfile
from types import SimpleNamespace

import cause as K
import detect as D
import numpy as np
import pandas as pd
import pytest
import score as S
from inflate64 import inflate64
from telemetry import N, SafeUnpickler, load, reduce


class Hostile:
    def __reduce__(self):
        return (print, ("code ran",))


def zipped(path, obj):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("x", pickle.dumps(obj, protocol=4))
    return path


def test_hostile_file_is_refused(tmp_path, capsys):
    with pytest.raises(pickle.UnpicklingError, match="refused builtins.print"):
        load(zipped(tmp_path / "bad.zip", Hostile()))
    assert "code ran" not in capsys.readouterr().out


@pytest.mark.parametrize("name", [b"cos\nsystem\n", b"cbuiltins\neval\n", b"cnumpy\nload\n", b"cpandas\nread_pickle\n", b"cbuiltins\ngetattr\n"])
def test_other_functions_are_refused(name):
    with pytest.raises(pickle.UnpicklingError, match="refused"):
        SafeUnpickler(io.BytesIO(name + b".")).load()


def test_inflate64_reads_a_stored_block():
    assert inflate64(b"\x01\x05\x00\xfa\xffhello") == b"hello"


def test_reduce_keeps_peaks():
    t = np.array([0, 60, 120, 700]) * 10**9
    b = reduce(t, np.array([1.0, 9.0, 2.0, 5.0]))
    assert b[:, 0].tolist() == [1, 9, 4, 2, 3] and np.isnan(b[0, 1]) and b[1, 2] == 5
    assert b.shape == (5, N)


@pytest.fixture(scope="module")
def signal():
    """A year of a daily rhythm with noise, and one jump on day 200."""
    n = 300 * D.DAY
    k = np.arange(n)
    x = np.sin(2 * np.pi * k / D.DAY) * 0.1 + np.random.default_rng(1).normal(0, 0.01, n)
    x[200 * D.DAY :] += 3
    return np.array([x - 0.01, x + 0.01, x, x, np.full(n, 10)], np.float32)


def test_detector_only_uses_the_past(signal):
    cut = 150 * D.DAY + 77
    changed = signal.copy()
    changed[:3, cut:] = 50
    changed[4, cut:] = 0
    for a, b in zip(D.scores(signal, 1e-3), D.scores(changed, 1e-3), strict=True):
        assert np.array_equal(a[:cut], b[:cut])
        assert not np.array_equal(a[cut:], b[cut:])
    assert np.array_equal(D.pace(signal[4])[:cut], D.pace(changed[4])[:cut])


def test_detector_sees_the_jump_and_little_else(signal):
    slow, _ = D.scores(signal, 1e-3)
    found = D.alarms(np.abs(slow) > 2.5)
    assert len(found) == 1 and 0 <= found[0][0] - 200 * D.DAY <= 3


def test_one_noisy_reading_cannot_outvote_the_group():
    assert D.vote(np.array([[90.0], [1.0], [1.0], [1.0]]))[0] == 1


def test_grading_counts_events_once_and_stray_alarms_against():
    truth = pd.DataFrame([dict(id="a", a=100, b=200, spans=np.array([[100, 200]]), category="Anomaly"),
                          dict(id="b", a=500, b=510, spans=np.array([[500, 510]]), category="Rare Event")])
    g = S.grade([(110, 112), (150, 151), (300, 301)], truth, 0, 2880)
    assert (g["caught"], g["events"], g["false"]) == (1, 2, 1)
    assert g["false_per_day"] == pytest.approx(0.1) and g["precision"] == pytest.approx(0.5, abs=0.01)


def test_commands_after_the_alarm_are_not_evidence():
    now = 101 * 300
    sent = K.sent_before({1: np.array([now - 60.0]), 2: np.array([now + 1.0]), 3: np.array([now - 9000.0])}, {1: 0.001, 2: 0.0, 3: 0.0}, 100)
    assert [s[0] for s in sent] == [1]


def test_cause_finder_learns_a_command_that_precedes_planned_events():
    rng = np.random.default_rng(0)
    lib = [dict(cause="planned" if i % 2 else "unplanned", rare={7} if i % 2 else set(), sent=[(7, 60.0, 1e-3)] if i % 2 else [],
                print=rng.normal(0, 1, 10)) for i in range(40)]
    w = K.fit(lib)
    assert K.weigh(np.zeros(10), [(7, 60.0, 1e-3)], lib, w)["planned"] > 0.8
    assert K.weigh(np.zeros(10), [], lib, w)["unplanned"] > 0.8


def test_touches_ignores_the_calm_between_labelled_stretches():
    e = SimpleNamespace(spans=np.array([[0, 5], [50, 60]]))
    assert S.touches((4, 9), e) and not S.touches((10, 20), e)
