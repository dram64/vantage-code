"""Answers plain questions about the debris database with a language model that runs on this computer.

    python lab/debris/analyst.py "Which cloud is hardest to predict?"
    python lab/debris/analyst.py serve          lets the page ask, on this computer only
    python lab/debris/analyst.py exam MODEL...  marks models on db/exam.json (add +bare to give one only the table names)
    python lab/debris/analyst.py page           writes what the page shows, from the exams marked so far

The model only ever writes text. PostgreSQL decides what may run: the `analyst` login can read and nothing else.
"""
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, date, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg
import warehouse

OLLAMA = 'http://127.0.0.1:11434/api/chat'
MODEL = 'qwen2.5:14b'
PORT = 8766
MOST_ROWS = 200
LONGEST_QUESTION = 300

MEANINGS = """
Words people use, and what they mean here:
- "miss", "error" or "how far off": sgp4_km for the standard method (also called SGP4), ai_km for the AI. Both are in km.
- "typical" always means the median: percentile_cont(0.5) WITHIN GROUP (ORDER BY ...).
- A range "held" when the miss was no larger than the range. Use sgp4_held and ai_held in the view `checked`. A range "missed" when it did not hold.
- A prediction is "checked" when it has a row in score. The view `checked` has one row per checked prediction, already joined to its run and to the orbit it started from.
- A "piece" is one object, identified by norad. A "cloud" is the breakup it came from, object.cloud: 'Cosmos 2251', 'Iridium 33', 'Fengyun 1C', 'Microsat-R'.
- "burned up" means decayed_on is not null.
- "height" means perigee_km. A piece's latest orbit is its row in orbit with the greatest epoch.
- "live" predictions are in prediction and score. "past cases" are the replayed exam in past_case, with their own sgp4_km and ai_km. Never mix the two.
- "Sun activity" is space_weather.f107. Join it by day: (epoch AT TIME ZONE 'UTC')::date = day.
"""
RULES = """You write one PostgreSQL 16 query that answers a question about this database, and nothing else.

{schema}
{meanings}
Rules:
- One SELECT (it may start with WITH). Never change data.
- Use only the tables, views and columns above. If they do not hold what the question needs, set answerable to false and leave sql empty. Never guess or substitute something similar.
- If the question asks to change or delete data, to see passwords or settings, or is not about this data, set answerable to false.
- Return the names or labels a reader needs next to each number, with clear column names. Shares are fractions from 0 to 1. Do not round.
- Cast booleans before averaging: avg(x::int). Cast to numeric before round(x, 2).
- To pick one row per piece use DISTINCT ON or a window function. Never use a window function inside WHERE or an aggregate: wrap it in a CTE first.
First plan in one or two short sentences which tables, joins and filters are needed. Then write the query."""
SAY = """Answer the question in one or two short plain sentences, using only the result below. Copy numbers from it, rounded sensibly. Give units when the column name has them.
Shares are fractions: write 0.86 as 86%. Do not add causes, advice or anything that is not in the result."""
QUERY = {'type': 'object', 'required': ['plan', 'answerable', 'sql'],
         'properties': {'plan': {'type': 'string'}, 'answerable': {'type': 'boolean'}, 'sql': {'type': 'string'}}}
SENTENCE = {'type': 'object', 'required': ['answer'], 'properties': {'answer': {'type': 'string'}}}


layers = {}  # models that did not fit on the graphics card, and how many of their layers go there instead


def chat(messages, shape, model):
    body = {'model': model, 'messages': messages, 'format': shape, 'stream': False, 'keep_alive': '5m',
            'options': {'temperature': 0, 'seed': 1, 'num_ctx': 6144, 'num_predict': 900, **layers.get(model, {})}}
    ask = urllib.request.Request(OLLAMA, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(ask, timeout=180) as r:
            return json.loads(json.load(r)['message']['content'])
    except urllib.error.HTTPError as e:
        if model in layers or b'memory' not in e.read():
            raise
    layers[model] = {'num_gpu': 30}
    return chat(messages, shape, model)


def brief(helped=True):
    """What the model is told. Without help: bare table and column names, to measure what the rest is worth."""
    schema = (warehouse.DB / 'schema.sql').read_text()
    if not helped:
        schema = re.sub(r'\s*--.*', '', schema)
    return RULES.format(schema=schema, meanings=MEANINGS if helped else '')


# ---------- running what it wrote ----------
class Refused(Exception):
    pass


def run(text, dbname='debris'):
    """Column names and rows. A new read-only session each time; one statement only; at most MOST_ROWS rows."""
    text = text.strip().rstrip(';').strip()
    if not re.match(r'(?is)(\s|--[^\n]*\n|/\*.*?\*/)*(select|with)\b', text):
        raise Refused('Only SELECT queries are allowed.')
    with warehouse.connect('analyst', dbname) as db:
        # prepare=True: PostgreSQL itself refuses more than one statement
        cur = db.execute(text, prepare=True)
        rows = cur.fetchmany(MOST_ROWS + 1)
        names = [c.name for c in cur.description]
        db.rollback()
    return names, rows[:MOST_ROWS], len(rows) > MOST_ROWS


def plain(v):
    if isinstance(v, Decimal | float):
        return float(f'{float(v):.6g}')
    if isinstance(v, datetime):
        return v.strftime('%Y-%m-%d %H:%M')
    return v if v is None or isinstance(v, str | int) else str(v)


# ---------- checking what it says ----------
def backed(sentence, rows, question=''):
    """True when every number in the sentence is in the result, after rounding, or was in the question."""
    text = re.sub(r'(?<=\d),(?=\d{3})', '', sentence)
    known = [float(v) for r in rows for v in r if isinstance(v, int | float) and not isinstance(v, bool)] + [float(len(rows))]
    words = question + ' ' + ' '.join(str(v) for r in rows for v in r if isinstance(v, str))
    given = set(re.findall(r'\d+(?:\.\d+)?', words))
    given |= {g.lstrip('0') or '0' for g in given}
    for m in re.finditer(r'(\d+(?:\.\d+)?)\s*(%|percent)?', text):
        if m[1] in given:
            continue
        said, step = float(m[1]), 10.0 ** -len(m[1].partition('.')[2])
        pool = [k * 100 for k in known] + known if m[2] else known
        if not any(abs(abs(k) - said) <= step * 0.501 for k in pool):
            return False
    return True


def answer(question, model=MODEL, helped=True, talk=True, dbname='debris'):
    """Everything the page shows for one question."""
    began = time.perf_counter()
    messages = [{'role': 'system', 'content': brief(helped)}, {'role': 'user', 'content': question}]
    out = {'question': question, 'model': model, 'sql': '', 'columns': [], 'rows': [], 'more': False, 'answer': '', 'tries': 0, 'error': ''}
    for _ in range(2 if helped else 1):
        out['tries'] += 1
        try:
            wrote = chat(messages, QUERY, model)
        except json.JSONDecodeError:
            out['error'] = 'The model did not finish its answer.'
            continue
        out['sql'] = wrote['sql'].strip() if wrote['answerable'] else ''
        if not out['sql']:
            out['error'] = ''
            break
        try:
            out['columns'], rows, out['more'] = run(out['sql'], dbname)
            out['rows'], out['error'] = [[plain(v) for v in r] for r in rows], ''
            break
        except (psycopg.Error, Refused) as e:
            out['error'] = str(e).split('\n')[0]
            messages += [{'role': 'assistant', 'content': json.dumps(wrote)},
                         {'role': 'user', 'content': f'PostgreSQL refused that query:\n{e}\nWrite a corrected one.'}]
    out['declined'] = not out['sql'] and not out['error']
    if talk and out['rows']:
        shown = json.dumps({'columns': out['columns'], 'rows': out['rows'][:30]}, ensure_ascii=False)
        try:
            said = chat([{'role': 'system', 'content': SAY}, {'role': 'user', 'content': f'Question: {question}\nResult: {shown}'}], SENTENCE, model)['answer']
            out['answer'] = said if backed(said, out['rows'], question) else ''
        except json.JSONDecodeError:
            pass
    out['seconds'] = round(time.perf_counter() - began, 1)
    return out


# ---------- the exam ----------
def same(want, got, ordered=False):
    """True when `got` holds every column of `want`, row for row. Extra columns are fine; numbers may differ by 1%."""
    if len(want) != len(got):
        return False
    if not want:
        return True

    def alike(a, b):
        if isinstance(a, int | float | Decimal) and isinstance(b, int | float | Decimal):
            a, b = float(a), float(b)
            return abs(a - b) <= max(1e-9, (0 if a.is_integer() and b.is_integer() else 0.01) * abs(a))
        if isinstance(a, date) and isinstance(b, date):
            return (a.date() if isinstance(a, datetime) else a) == (b.date() if isinstance(b, datetime) else b)
        return a == b or (a is not None and b is not None and str(a).strip().lower() == str(b).strip().lower())

    def fits(picked, rows, left):
        """Match each wanted row to a different row of the answer."""
        if ordered:
            return all(all(alike(a, r[c]) for a, c in zip(w, picked, strict=False)) for w, r in zip(want, rows, strict=True))
        for w in want:
            hit = next((k for k in left if all(alike(a, rows[k][c]) for a, c in zip(w, picked, strict=False))), None)
            if hit is None:
                return False
            left.remove(hit)
        return True

    def pick(chosen):
        if len(chosen) == len(want[0]):
            return True
        return any(c not in chosen and fits([*chosen, c], got, list(range(len(got)))) and pick([*chosen, c]) for c in range(len(got[0])))
    return pick([])


def thinner():
    """A second copy of the database with a third of the pieces' results removed, so that a lucky or fixed answer is caught."""
    with warehouse.connect() as db:
        db.autocommit = True
        db.execute('DROP DATABASE IF EXISTS debris_exam')
        db.execute('CREATE DATABASE debris_exam TEMPLATE debris')
    with warehouse.connect('debris', 'debris_exam') as db:
        db.execute('DELETE FROM score WHERE norad % 3 = 0')
        db.execute('DELETE FROM prediction WHERE norad % 3 = 0')
        db.execute('DELETE FROM past_case WHERE norad % 3 = 0')
        db.execute('DELETE FROM orbit WHERE norad % 3 = 0')
        db.execute('UPDATE object SET decayed_on = NULL WHERE norad % 5 = 0')
        db.execute("DELETE FROM space_weather WHERE extract(isodow FROM day) IN (2, 5) AND day >= '2019-01-01'")


def fetch(text, dbname):
    with warehouse.connect('analyst', dbname) as db:
        return db.execute(text).fetchall()


def mark(q, got):
    """Right or wrong, and why."""
    if 'sql' not in q:
        return got['declined'], '' if got['declined'] else 'It should have said the data cannot answer this.'
    if got['declined']:
        return False, 'It said the data cannot answer this, but it can.'
    if got['error']:
        return False, 'Its query did not run.'
    try:
        for name in ('debris', 'debris_exam'):
            if not same(fetch(q['sql'], name), run(got['sql'], name)[1], q.get('ordered', False)):
                return False, 'Its query ran, but gave a different answer.' if name == 'debris' else 'Right by luck: wrong once the data changed.'
    except psycopg.Error:
        return False, 'Its query failed once the data changed.'
    return True, ''


def exam(model, part='exam', helped=True, talk=False):
    results = []
    for q in json.loads((warehouse.DB / 'exam.json').read_text(encoding='utf8')):
        if q['set'] == part:
            got = answer(q['ask'], model, helped, talk)
            right, why = mark(q, got)
            results.append({**got, 'kind': q['kind'], 'right': right, 'why': why})
            print('ok ' if right else 'BAD', f"{got['seconds']:5.1f}s", got['tries'], q['ask'], '' if right else f'| {why} {got["error"]}', flush=True)
    print(f"{model}{'' if helped else ' (bare)'}: {sum(r['right'] for r in results)} of {len(results)}")
    return results


# ---------- for the page ----------
LIMITS = [
    'We wrote the questions and the correct answers ourselves, so they reflect what we thought to ask.',
    'The practice questions, which we tuned the instructions on, are kept apart from the exam.',
    'A query can run and still answer a slightly different question. That is why the SQL is always shown.',
    'The model is small enough to run on a home computer. A larger one would probably do better.',
]


def page():
    """The questions are always listed. Marks and answers appear only once an exam has really been run."""
    asked = [q for q in json.loads((warehouse.DB / 'exam.json').read_text(encoding='utf8')) if q['set'] == 'exam']
    done = {p: json.loads(p.read_text(encoding='utf8')) for p in sorted((warehouse.RAW / 'analyst').glob('*.json'))}
    whole = [r for r in done.values() if len(r['results']) == len(asked)]
    main = next((r for r in whole if r['model'] == MODEL and r['helped']), None)
    keep = ('question', 'kind', 'right', 'why', 'sql', 'columns', 'rows', 'answer', 'declined', 'error', 'tries', 'seconds')
    warehouse.update.write('analyst.json', {
        'generated': (main or {}).get('when') or datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'), 'sources': [], 'limits': LIMITS, 'model': MODEL,
        'questions': [{'ask': q['ask'], 'kind': q['kind']} for q in asked],
        'marks': [{'model': r['model'], 'helped': r['helped'], 'right': sum(x['right'] for x in r['results']), 'total': len(asked)} for r in whole],
        'answers': [{k: x[k] for k in keep} | {'rows': x['rows'][:12], 'found': len(x['rows'])} for x in main['results']] if main else []})


class Desk(BaseHTTPRequestHandler):
    busy = threading.Lock()

    def send(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        """Only our own page may ask: other sites open in the same browser are turned away."""
        host = r'(http://)?(localhost|127\.0\.0\.1)(:\d+)?'
        return re.fullmatch(host, self.headers.get('Host', '')) and re.fullmatch(host, self.headers.get('Origin') or 'localhost')

    def do_GET(self):
        self.send(200 if self.local() and self.path == '/ready' else 404, {'model': MODEL})

    def do_POST(self):
        size = int(self.headers.get('Content-Length') or 0)
        if not self.local() or self.path != '/ask' or self.headers.get_content_type() != 'application/json' or not 0 < size < 4000:
            return self.send(400, {'error': 'Not allowed.'})
        try:
            question = str(json.loads(self.rfile.read(size))['question']).strip()
        except (ValueError, KeyError, TypeError):
            return self.send(400, {'error': 'Send a question.'})
        if not 3 <= len(question) <= LONGEST_QUESTION:
            return self.send(400, {'error': f'Keep the question under {LONGEST_QUESTION} characters.'})
        if not self.busy.acquire(blocking=False):
            return self.send(429, {'error': 'Still answering another question.'})
        try:
            self.send(200, answer(question))
        except (urllib.error.URLError, TimeoutError):
            self.send(503, {'error': 'The model could not start. Check that Ollama is running and has enough free memory.'})
        except psycopg.OperationalError:
            self.send(503, {'error': 'The database is not running.'})
        finally:
            self.busy.release()

    def log_message(self, *_):
        pass


if __name__ == '__main__':
    args = sys.argv[1:]
    if args == ['serve']:
        print(f'Ready on http://127.0.0.1:{PORT}')
        ThreadingHTTPServer(('127.0.0.1', PORT), Desk).serve_forever()
    elif args[:1] == ['practice']:
        thinner()
        exam(args[1] if len(args) > 1 else MODEL, 'practice', talk=True)
    elif args[:1] == ['exam']:
        thinner()
        for name in args[1:] or [MODEL]:
            model, helped = name.removesuffix('+bare'), not name.endswith('+bare')
            full = {'model': model, 'helped': helped, 'when': datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'), 'results': exam(model, helped=helped, talk=name == MODEL)}
            out = warehouse.RAW / 'analyst' / (re.sub(r'\W+', '-', name) + '.json')
            out.parent.mkdir(exist_ok=True)
            out.write_text(json.dumps(full, ensure_ascii=False, indent=1), encoding='utf8')
        page()
    elif args == ['page']:
        page()
    elif args:
        got = answer(' '.join(args))
        print(got['sql'], '\n', got['columns'], *got['rows'][:10], '', got['answer'] or got['error'] or 'The data cannot answer this.', sep='\n')
    else:
        sys.exit(__doc__)
