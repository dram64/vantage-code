# Debris: did the junk go where we said it would?

> Copied from the full VANTAGE project, so it names some files that are not in this repository. The page, the downloaded orbits and the trained models are not here. `store/` is a copy made on 28 December 2026; the daily job adds to the original.

Predicts where about 2,300 pieces of space debris will be each day, saves each prediction before the answer exists, then scores it when new tracking arrives.

## Run

```
python lab/debris/data.py history   # once, about an hour: old orbits to learn from
python lab/debris/update.py         # any time: fetch, score, relearn, predict, write the page's results
python -m pytest lab/debris -q
```

`update.py` is safe to repeat. CelesTrak is asked at most once per group every 2 hours, and a prediction is saved only when there is new data. If CelesTrak answers with anything but 200, all downloads stop until a person reads and deletes `raw/celestrak/STOPPED.txt`, as its [usage policy](https://celestrak.org/usage-policy.php) asks.

A Windows scheduled task, *VANTAGE space junk*, runs it every day at 05:30, or as soon as the computer is next on. Its log is `raw/update.log`. To stop it: `Unregister-ScheduledTask 'VANTAGE space junk'`. Daily runs matter: a prediction can only be checked if an orbit was downloaded within 12 hours of its target time.

## Database

```
pip install "psycopg[binary]"
python lab/debris/warehouse.py            # needs Docker; starts PostgreSQL 16, loads, checks, answers
python -m pytest lab/debris/test_warehouse.py -q
```

`warehouse.py` loads the signed files in `store/`, the orbits, the scores and the space weather into PostgreSQL (`db/schema.sql`), runs six checks on the data (`db/checks.sql`) and answers the questions in `db/questions/`. The answers go to `public/lab/debris/data.json` for the page `?view=debris#data`, which needs no running database. `update.py` does all this each day if the database is up; if it is off, the next load catches up. The files stay the source of truth, so the database can be deleted and rebuilt.

It listens on 127.0.0.1:55432 only. Passwords are made on first use and kept in `db/.env`, outside git. Queries for the page run as `analyst`, a login that can only read.

## Ask the data

`analyst.py` turns a plain question into one SQL query with a free model on this computer (Qwen 2.5 14B through Ollama), runs it as `analyst`, and shows the answer with its query. If a number in the model's sentence is not in the result, the sentence is dropped and only the rows are shown.

```
python lab/debris/analyst.py "Which cloud is hardest to predict?"
python lab/debris/analyst.py serve            # lets the page ask; this computer only
python lab/debris/analyst.py practice         # the ten questions used for tuning
python lab/debris/analyst.py exam qwen2.5:14b qwen2.5:14b+bare qwen2.5vl:7b
```

`db/exam.json` holds the questions and hand-written correct queries. An exam answer must match on the real data and on a copy with rows removed. Do not tune on the exam questions. The model needs about 10 GB of free memory. **The exam has not been run yet**, and the page says so. `test_analyst.py` attacks the login directly and needs no model.

## Method

1. **Standard method.** `sgp4.py` runs a public orbit forward. This is the usual public method.
2. **Saved predictions.** `store/` holds one file per run with positions 1, 2, 3 and 7 days ahead, from both methods. `store/ledger.jsonl` records each file's SHA-256 and the hash of the line before it, so an edit or a removed line in the middle breaks the chain and `update.py` stops. Someone who rewrote the whole folder could still rebuild the chain, so [freeTSA](https://freetsa.org/), an outside clock, signs each line's fingerprint (`.tsr`, RFC 3161). It sees only the fingerprint. Check one: `openssl ts -verify -digest <hash> -in store/<run>.tsr -CAfile store/freetsa-root.pem`. The first run was signed a day late, so its 1-day predictions do not count as signed in time.
3. **Scoring.** The truth is the later public orbit nearest the target time. The miss is split into along-track, sideways and height.
4. **The AI.** Gradient-boosted trees, written in plain numpy (`learn.py`), predict the along-track miss from things known at the time: height, tilt, drag term, how the last forecasts for this piece went, and measured solar activity. Later data decides how much of the correction is applied. A second set of trees states a range meant to hold 90% of the time.
5. **The exam.** Learn on orbits before 2018, set the range on 2018, test on *other* pieces from 2019 on. The AI is called the winner only if it beats all three rivals with 95% confidence: plain SGP4, repeating a share of the last miss, and using the measured decay. The confidence range resamples whole weeks, because pieces tracked in the same week share the same space weather.

The page's "tracked again" figures use the exam model, which has never seen recent data. Saved predictions use a model relearned from everything so far.

## Results, 23 December 2026

Typical (median) miss in km on pieces the AI never saw, 2019-01-02 to 2024-03-07:

| Days ahead | Cases | SGP4 | Last miss | Decay | AI | Range held (goal 90%) |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 4,409 | 0.13 | 0.12 | 0.13 | 0.12 | 95% |
| 2 | 3,307 | 0.25 | 0.25 | 0.26 | 0.25 | 92% |
| 3 | 2,946 | 0.44 | 0.42 | 0.48 | 0.43 | 93% |
| 7 | 6,669 | 1.61 | 1.80 | 2.14 | 1.63 | 93% |
| All | 19,504 | 0.48 | 0.47 | 0.51 | 0.47 | 93% |

The AI **did not clearly win**: 1.8% better than plain SGP4, 95% range -0.8% to 3.0%. Plain SGP4 stays in charge. The learned error range is the useful part: its score (pinball loss) is 37% better than one range for every piece.

An earlier version of the test resampled pieces instead of weeks and called a 2.7% win. That verdict flipped when a few more dates were added, so the stricter week-by-week test replaced it after the fact. The change went against the AI.

First live check, orbits downloaded 05:32 UTC against 09:23 UTC: 403 pieces, median 11.8 hours ahead. SGP4 63 m, AI 73 m; 90% of SGP4 misses under 283 m. These are reruns, not saved predictions, and orbits a few hours apart share much of their tracking data, so the small numbers flatter both methods.

## Record

Live scores are on the page and in `public/lab/debris/results.json` (`saved`). First scoring, 24 December 2026: 462 one-day predictions, SGP4 0.32 km and AI 0.48 km typical miss, 85% inside the SGP4 range and 62% inside the AI's, against a goal of 90%. Predictions with no tracking within 12 hours of their target are counted as `missed`, not dropped quietly.

## History used

CelesTrak has no free archive and Space-Track needs an account, so there are two open sources: Jonathan McDowell's collection (160 random debris pieces, mostly 1990 to 2004) and Internet Archive copies of CelesTrak's debris pages (2016 on, irregular days). The Planet Labs files in `raw/pl` are working satellites that steer, so they are not used.

## Checked

- SGP4 against the published Vallado test cases for near-Earth orbits, and against `satellite.js`, which draws the page.
- Inputs do not change when later data is altered.
- The store notices an edited file, and OpenSSL confirms every timestamp.

## Limits

- The truth is another fitted orbit. Agreement between two public orbits says nothing about errors they share.
- Three breakup clouds in low orbit only.
- Not for steering a spacecraft.
