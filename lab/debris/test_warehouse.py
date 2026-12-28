"""Checks on the database itself. Skipped when it is not running: python lab/debris/warehouse.py starts it."""
import pandas as pd
import psycopg
import pytest
import update
import warehouse


@pytest.fixture(scope='module')
def db():
    try:
        with warehouse.connect() as c:
            warehouse.load(c)
            yield c
    except psycopg.OperationalError:
        pytest.skip('the database is not running')


def test_loading_again_writes_nothing(db):
    assert not any(warehouse.load(db).values())


def test_all_checks_pass(db):
    assert [c['name'] for c in warehouse.checks(db) if c['bad']] == []


@pytest.mark.parametrize('damage, caught', [
    ("DELETE FROM prediction p WHERE NOT EXISTS (SELECT 1 FROM score s WHERE (s.run_id, s.norad, s.days_ahead) = (p.run_id, p.norad, p.days_ahead)) AND run_id = 1",
     'Every saved prediction was loaded'),
    ("UPDATE run SET made_at = made_at + interval '30 days' WHERE run_id = 1", 'Each prediction was made before its moment'),
    ("UPDATE orbit SET seen_at = seen_at - interval '10 days'", 'Each answer arrived after its prediction'),
    ("UPDATE run SET made_at = made_at - interval '5 days' WHERE run_id = 1", 'No day is missing between runs'),
    ("DELETE FROM score WHERE run_id = 1 AND days_ahead = 1", 'SQL and Python pick the same answer'),
])
def test_checks_catch_damage(db, damage, caught):
    with db.transaction(force_rollback=True):
        assert db.execute(damage).rowcount
        assert caught in [c['name'] for c in warehouse.checks(db) if c['bad']]


def test_answers_match_pandas(db):
    s = update.score_saved(update.live(), update.ledger())[0]
    got = pd.DataFrame(warehouse.ask(db, warehouse.DB / 'questions/distance.sql')['rows']).set_index('days_ahead')
    want = s.groupby('days_ahead')
    assert got.checked.tolist() == want.size().tolist()
    assert got.standard_km.tolist() == pytest.approx(want.plain.median().tolist(), abs=1e-4)
    assert got.ai_held.tolist() == pytest.approx((s.ours <= s.ai_range90_km).groupby(s.days_ahead).mean().tolist(), abs=1e-4)


def test_reader_cannot_write():
    try:
        c = warehouse.connect('analyst')
    except psycopg.OperationalError:
        pytest.skip('the database is not running')
    with c:
        c.execute('SET default_transaction_read_only = off')
        c.commit()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute('DELETE FROM score')
