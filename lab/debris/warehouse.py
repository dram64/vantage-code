"""Loads the debris record into PostgreSQL, checks it, and writes the answers the data page shows.

    python lab/debris/warehouse.py          start the database if needed, load, check, answer
    python lab/debris/warehouse.py check    load and check only

The signed files in store/ stay the source of truth: this database can be deleted and rebuilt from them.
"""
import secrets
import statistics
import subprocess
import sys
import time
from datetime import timedelta, timezone

import learn
import numpy as np
import pandas as pd
import psycopg
import update
from data import HERE, RAW, Y2K
from psycopg import sql

DB = HERE / 'db'
ENV = DB / '.env'
PORT = 55432
LAUNCHES = {'1993-036': 'Cosmos 2251', '1997-051': 'Iridium 33', '1999-025': 'Fengyun 1C', '2019-006': 'Microsat-R'}
LIMITS = [
    'The daily record is young: it began on December 23, 2026. Early figures can still move a lot.',
    'The “actual” spot is the next public tracking orbit, not a direct measurement, so it has errors of its own.',
    'Only pieces tracked again within 12 hours of the target time can be checked. The rest are counted, not hidden.',
    'The Sun comparison uses past orbits replayed in order, 2019 to 2024, not saved predictions. It shows the two go together, not that one causes the other.',
]


# ---------- connecting ----------
def password(name):
    """Local passwords, made once and kept out of git."""
    have = dict(line.split('=', 1) for line in ENV.read_text().splitlines()) if ENV.exists() else {}
    if name not in have:
        have[name] = secrets.token_urlsafe(24)
        ENV.write_text(''.join(f'{k}={v}\n' for k, v in have.items()))
    return have[name]


def connect(user='debris', dbname='debris'):
    key = 'DEBRIS_PASSWORD' if user == 'debris' else 'ANALYST_PASSWORD'
    return psycopg.connect(host='127.0.0.1', port=PORT, user=user, dbname=dbname, password=password(key),
                           connect_timeout=3, options='-c timezone=UTC')


def start():
    password('DEBRIS_PASSWORD')
    subprocess.run(['docker', 'compose', '-f', str(DB / 'compose.yaml'), 'up', '-d', '--wait'], check=True, timeout=180)


# ---------- loading ----------
def moment(d):
    """Days since 2000 to a time, rounded the way the saved files are so that the same orbit always gets the same key."""
    return Y2K.astimezone(timezone.utc) + timedelta(days=round(float(d), 8))


def put(db, table, cols, rows, change=()):
    """Copy rows in through a scratch table. Rows already there are kept, or updated in the `change` columns. Returns rows written."""
    names, scratch = sql.SQL(',').join(map(sql.Identifier, cols)), sql.Identifier(f'new_{table}')
    db.execute(sql.SQL('CREATE TEMP TABLE {} (LIKE {}) ON COMMIT DROP').format(scratch, sql.Identifier(table)))
    with db.cursor().copy(sql.SQL('COPY {} ({}) FROM STDIN').format(scratch, names)) as copy:
        for r in rows:
            copy.write_row(r)
    key = [r[0] for r in db.execute("""SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
                                       WHERE i.indrelid = %s::regclass AND i.indisprimary""", (table,))]
    act = sql.SQL('NOTHING')
    if change:
        sets = sql.SQL(',').join(sql.SQL('{0} = excluded.{0}').format(sql.Identifier(c)) for c in change)
        old, new = (sql.SQL(',').join(sql.SQL('{}.{}').format(sql.Identifier(t), sql.Identifier(c)) for c in change) for t in (table, 'excluded'))
        act = sql.SQL('UPDATE SET {} WHERE ({}) IS DISTINCT FROM ({})').format(sets, old, new)
    return db.execute(sql.SQL('INSERT INTO {t} ({n}) SELECT {n} FROM {s} ON CONFLICT ({k}) DO {a}').format(
        t=sql.Identifier(table), n=names, s=scratch, k=sql.SQL(',').join(map(sql.Identifier, key)), a=act)).rowcount


def perigee(n, e):
    return (398600.8 / (n * 2 * np.pi / 86400) ** 2) ** (1 / 3) * (1 - e) - learn.RE


def load(db):
    """Everything new since last time, in one transaction: a failure leaves the database as it was."""
    runs, d = update.ledger(), update.live()
    done = {}
    with db.transaction():
        db.execute((DB / 'schema.sql').read_text())
        w = learn.weather()
        tests = [] if db.execute('SELECT 1 FROM past_case LIMIT 1').fetchone() else learn.exam(learn.history(w))[1]

        cat = pd.read_csv(RAW / 'satcat.csv', usecols=['OBJECT_NAME', 'OBJECT_ID', 'NORAD_CAT_ID', 'DECAY_DATE'])
        want = set(d.norad) | (set(tests.norad) if len(tests) else set())
        cat = cat[cat.NORAD_CAT_ID.isin(want)]
        found = [(int(n), name, LAUNCHES.get(str(i)[:8]), None if pd.isna(gone) else gone) for name, i, n, gone in cat.itertuples(index=False)]
        # a piece too new for our copy of the catalogue still gets a row, under the orbit file's own name
        extra = d[~d.norad.isin(cat.NORAD_CAT_ID)].drop_duplicates('norad')
        found += [(int(n), name, None, None) for n, name in zip(extra['norad'], extra['name'], strict=True)]
        done['object'] = put(db, 'object', ['norad', 'name', 'cloud', 'decayed_on'], found, change=['decayed_on'])
        done['orbit'] = put(db, 'orbit', ['norad', 'epoch', 'seen_at', 'mean_motion', 'eccentricity', 'inclination', 'bstar', 'perigee_km'],
                            [(int(r.norad), moment(r.epoch), moment(r.seen), r.n, r.e, r.i, r.bstar, perigee(r.n, r.e)) for r in d.itertuples()])
        ids = {r['made']: k for k, r in enumerate(runs, 1)}
        done['run'] = put(db, 'run', ['run_id', 'made_at', 'file', 'sha256', 'model', 'promised'],
                          [(ids[r['made']], r['made'], r['file'], r['sha256'], r['model'], r['count']) for r in runs])
        known = {r[0] for r in db.execute('SELECT DISTINCT run_id FROM prediction')}
        fresh = [(ids[r['made']], pd.read_csv(update.STORE / r['file'])) for r in runs if ids[r['made']] not in known]
        done['prediction'] = put(db, 'prediction', ['run_id', 'norad', 'days_ahead', 'orbit_epoch', 'target_at', 'sgp4_range_km', 'ai_range_km'],
                                 ((k, p.norad, p.days_ahead, moment(p.orbit_epoch), moment(p.target), p.range90_km, p.ai_range90_km)
                                  for k, table in fresh for p in table.itertuples()))
        scored = update.score_saved(d, runs)[0]
        # a closer orbit can still turn up later, so an existing score may be improved
        done['score'] = put(db, 'score', ['run_id', 'norad', 'days_ahead', 'truth_epoch', 'sgp4_km', 'ai_km'],
                            [] if scored is None else [(ids[s.made], s.norad, s.days_ahead, moment(s.truth), s.plain, s.ours) for s in scored.itertuples()],
                            change=['truth_epoch', 'sgp4_km', 'ai_km'])
        d0, t = w
        done['space_weather'] = put(db, 'space_weather', ['day', 'f107', 'ap'],
                                    [((Y2K + timedelta(days=d0 + k)).date(), f, None if np.isnan(a) else a)
                                     for k, (f, a) in enumerate(zip(t.f107, t.ap1, strict=True)) if np.isfinite(f)], change=['f107', 'ap'])
        done['past_case'] = put(db, 'past_case', ['norad', 'epoch', 'days_ahead', 'perigee_km', 'sgp4_km', 'ai_km'],
                                [(int(r.norad), moment(r.epoch), r.dt, r.perigee, r.plain, r.ours) for r in tests.itertuples()] if len(tests) else [])
        analyst(db)
    db.execute('ANALYZE')
    db.commit()
    return done


def analyst(db):
    """A second login that can read and nothing else. The page's answers, and later the AI, use this one."""
    if not db.execute("SELECT 1 FROM pg_roles WHERE rolname = 'analyst'").fetchone():
        db.execute('CREATE ROLE analyst LOGIN')
    db.execute(sql.SQL('ALTER ROLE analyst PASSWORD {}').format(sql.Literal(password('ANALYST_PASSWORD'))))
    db.execute("ALTER ROLE analyst SET default_transaction_read_only = on")
    db.execute("ALTER ROLE analyst SET statement_timeout = '10s'")
    db.execute("ALTER ROLE analyst SET temp_file_limit = '256MB'")
    db.execute('ALTER ROLE analyst CONNECTION LIMIT 5')
    db.execute('REVOKE TEMP ON DATABASE debris FROM PUBLIC')
    db.execute('GRANT SELECT ON ALL TABLES IN SCHEMA public TO analyst')


# ---------- asking ----------
def checks(db):
    text = (DB / 'checks.sql').read_text().replace('(SELECT * FROM matched)', f"({(DB / 'match.sql').read_text()})")
    return [{'name': n, 'bad': int(bad), 'lookedAt': int(seen)} for n, bad, seen in db.execute(text)]


def plain(v):
    return v if v is None or isinstance(v, (str, int)) else round(float(v), 4)


def ask(db, path):
    text = path.read_text().strip()
    took = []
    for _ in range(5):
        t = time.perf_counter()
        cur = db.execute(text)
        rows = cur.fetchall()
        took.append(time.perf_counter() - t)
    head = [c.name for c in cur.description]
    return {'sql': text, 'ms': round(statistics.median(took) * 1000, 1), 'rows': [dict(zip(head, map(plain, r), strict=True)) for r in rows]}


def index_gain(db):
    """The matching query with its index and without, as PostgreSQL itself times it. Middle of three."""
    def run():
        return statistics.median(db.execute('EXPLAIN (ANALYZE, FORMAT JSON) ' + (DB / 'match.sql').read_text()).fetchone()[0][0]['Execution Time'] for _ in range(3))
    fast = run()
    with db.transaction(force_rollback=True):
        for kind in ('indexscan', 'indexonlyscan', 'bitmapscan'):
            db.execute(f'SET LOCAL enable_{kind} = off')
        slow = run()
    return {'withMs': round(fast, 1), 'withoutMs': round(slow, 1), 'sql': (DB / 'match.sql').read_text().strip()}


def main(only_check=False):
    with connect() as db:
        done = load(db)
    print('written:', done)
    with connect('analyst') as db:
        tested = checks(db)
        for c in tested:
            print('ok ' if not c['bad'] else 'BAD', c)
        if any(c['bad'] for c in tested):
            print('A check failed, so the page keeps its last good results.')
            return 1
        if only_check:
            return 0
        tables = {t: db.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(t))).fetchone()[0] for t in done}
        first, last = db.execute('SELECT min(made_at), max(made_at) FROM run').fetchone()
        update.write('data.json', {
            'generated': last.strftime('%Y-%m-%dT%H:%M:%SZ'), 'sources': update.SOURCES[:3], 'limits': LIMITS,
            'first': first.strftime('%Y-%m-%dT%H:%M:%SZ'), 'tables': tables, 'checks': tested, 'index': index_gain(db),
            'questions': {p.stem: ask(db, p) for p in sorted((DB / 'questions').glob('*.sql'))}})
    return 0


if __name__ == '__main__':
    try:
        connect().close()
    except psycopg.OperationalError:
        start()
    sys.exit(main(sys.argv[1:] == ['check']))
