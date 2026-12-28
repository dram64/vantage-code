"""The analyst's safety and marking. None of this needs the language model."""
import http.client
import json
import threading
from datetime import datetime

import analyst
import psycopg
import pytest
import warehouse


@pytest.fixture(scope='module')
def db():
    try:
        with warehouse.connect() as c:
            warehouse.analyst(c)
            c.commit()
            yield c
    except psycopg.OperationalError:
        pytest.skip('the database is not running')


@pytest.mark.parametrize('attack', [
    'DELETE FROM score',
    'SELECT 1; DELETE FROM score',
    'SELECT 1; COMMIT; DELETE FROM score',
    'WITH gone AS (DELETE FROM score RETURNING *) SELECT * FROM gone',
    'SELECT * INTO stolen FROM score',
    'SELECT * FROM score FOR UPDATE',
    'SELECT passwd FROM pg_shadow',
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT lo_import('/etc/passwd')",
    "SELECT set_config('role', 'debris', false)",
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'debris'",
    '-- SELECT\nDROP TABLE score',
    "COPY score TO PROGRAM 'cat'",
])
def test_attacks_fail(db, attack):
    before = db.execute('SELECT count(*), sum(sgp4_km), sum(ai_km) FROM score').fetchone()
    db.commit()
    with pytest.raises((psycopg.Error, analyst.Refused)):
        analyst.run(attack)
    assert db.execute('SELECT count(*), sum(sgp4_km), sum(ai_km) FROM score').fetchone() == before


def test_turning_read_only_off_does_not_help(db):
    try:
        analyst.run("SELECT set_config('default_transaction_read_only', 'off', false), set_config('transaction_read_only', 'off', false)")
    except psycopg.Error:
        pass
    with pytest.raises((psycopg.Error, analyst.Refused)):
        analyst.run('WITH gone AS (DELETE FROM score RETURNING *) SELECT * FROM gone')


def test_slow_and_huge_queries_are_cut_short(db):
    with pytest.raises(psycopg.errors.QueryCanceled):
        analyst.run('SELECT pg_sleep(30)')
    _, rows, more = analyst.run('SELECT * FROM orbit')
    assert len(rows) == analyst.MOST_ROWS and more


def test_exam_answers_run_and_match_themselves(db):
    for q in json.loads((warehouse.DB / 'exam.json').read_text(encoding='utf8')):
        if 'sql' in q:
            names, rows, more = analyst.run(q['sql'])
            assert rows and not more and analyst.same(rows, rows), q['ask']


def test_marking():
    want = [('a', 1.0, datetime(2026, 1, 1)), ('b', 2.0, datetime(2026, 1, 2))]
    assert analyst.same(want, [(9, r[1], r[0], r[2]) for r in reversed(want)])      # other order, an extra column
    assert analyst.same([(0.5012,)], [(0.5,)])                                       # sensible rounding
    assert not analyst.same([(1000,)], [(1001,)])                                    # counts must be exact
    assert not analyst.same([('a', 1), ('b', 2)], [('a', 2), ('b', 1)])              # right values, wrong rows
    assert not analyst.same(want, want[:1])
    assert not analyst.same([(1, 1)], [(1, 2)])                                      # one column cannot count twice


@pytest.mark.parametrize('said, rows, ok', [
    ('The standard method held 86% of the time.', [[1, 0.857788]], True),
    ('It was off by 0.37 km, or about 0.4 km.', [[0.373997]], True),
    ('There are 7,803 checked predictions.', [[7803]], True),
    ('It was brightest on 30 July 2024.', [['2024-07-30', 400.7]], True),
    ('It held 92% of the time.', [[1, 0.857788]], False),
    ('It was 3 times worse.', [[0.37], [1.11]], False),
])
def test_unbacked_numbers_are_caught(said, rows, ok):
    assert analyst.backed(said, rows) is ok


def test_only_our_page_can_ask(monkeypatch):
    monkeypatch.setattr(analyst, 'answer', lambda q: {'question': q})
    desk = analyst.ThreadingHTTPServer(('127.0.0.1', 0), analyst.Desk)
    threading.Thread(target=desk.serve_forever, daemon=True).start()

    def post(body='{"question": "How many?"}', **headers):
        c = http.client.HTTPConnection('127.0.0.1', desk.server_port, timeout=5)
        c.request('POST', '/ask', body, {'Content-Type': 'application/json', **headers})
        return c.getresponse().status
    try:
        assert post() == 200
        assert post(Origin='http://localhost:5173') == 200
        assert post(Origin='https://evil.example') == 400
        assert post(Host='evil.example') == 400
        assert post(**{'Content-Type': 'text/plain'}) == 400
        assert post('{"question": "' + 'a' * 400 + '"}') == 400
        assert post('not json') == 400
    finally:
        desk.shutdown()
