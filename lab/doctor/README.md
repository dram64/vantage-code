# Craft doctor

> Copied from the full VANTAGE project, so it names some files that are not in this repository. The page and the ESA data are not here.

Spots odd moments in 14 years of real spacecraft readings, then says what most likely caused each one.

Data: [ESA Anomaly Dataset](https://zenodo.org/records/15237121), Mission 1, CC BY 3.0 IGO (De Canio, Kotowski, Haskamp and others; [paper](https://arxiv.org/abs/2406.17826)). 76 readings, 698 commands, 200 labelled events.

## Run

```
python fetch.py get "\.csv$" channels/ telecommands/   # 3.7 GB into raw/, by range request, checksums verified
python telemetry.py      # five-minute steps, about 2 minutes
python detect.py         # scores for every reading
python run.py tune       # choose thresholds on years 8-10 only -> settings.json
python run.py            # score years 11-14, write public/lab/doctor/results.json
python -m pytest . -q
```

The data files are pickles, which can run code when opened. `telemetry.py` opens them with an unpickler that allows 14 exact numpy/pandas names and refuses everything else.

## Method

- **Split by time.** Years 1-7 teach, years 8-10 tune, years 11-14 are the test. Detector and cause settings were fixed before the test years were scored. Before any design, a few plots of the whole timeline were looked at.
- **Detector.** Each reading is compared with its median over the past day, measured in units of its own typical daily wander (median of the last 30 days). Three readings of a group must agree, or one must stray very far, or data must arrive at under half its usual pace. Past data only; a test checks this. A crossing within 12 hours extends the same alarm.
- **Cause.** One hour after the alarm: rare commands in the two hours before, what those commands preceded in the past, the five most similar past events, and the data pace. A small logistic model weighs them. Below 70% the answer is "not sure".
- **Scoring.** An event counts once if any alarm overlaps a labelled stretch. An alarm that overlaps none is false. Precision is multiplied by the share of calm time left alone, in the spirit of ESA-ADB. This is **not** the official benchmark. No point adjustment.

## Results, years 11-14 (1,461 days, never used for tuning)

| Detector | Caught of 51 | False alarms | False per day | F0.5 |
| --- | --- | --- | --- | --- |
| Ours | 43 | 9 | 0.006 | 0.83 |
| Fixed limits | 27 | 13 | 0.009 | 0.38 |
| Moving z-score | 33 | 434 | 0.297 | 0.08 |

Both baselines use the same group vote and alarm merging, tuned on the same years. They do not get the data-pace check. All 9 false alarms are that check: data slowing down 20 minutes after the same command. They may be routine, but nobody labelled them, so they count as false. The first alarm came a median of 25 minutes after the labelled start; one in ten took over 6.5 hours.

| Cause, first alarm of 41 labelled events | Right |
| --- | --- |
| Ours | 36 |
| "Rare command just before means planned" | 35 |
| Always "unplanned" | 29 |

| Engineers' label | We said planned | Unplanned | Not sure |
| --- | --- | --- | --- |
| Planned (12) | 11 | 1 | 0 |
| Unplanned (29) | 1 | 23 | 5 |
| Nothing marked (9 alarms) | 9 | 0 | 0 |

On the 36 events where ours was sure, it and the one-line rule both got 34. In the tuning years the rule was one better (29 against 28 of 31). So the model does not beat the rule in any meaningful way; its use is the "not sure" flag and the evidence. The closest past event was of the same kind 29 times out of 41 (always guessing the commonest past kind: 11).

## Limits

- **The Sun cannot be tested.** The paper says the timeline was stretched by an undisclosed factor and shifted to start on 1 January 2000. No alignment with solar records is justified, so none was tried. Durations are stretched too.
- Labels say anomaly, rare nominal event or communication gap. They do not give a root cause. Engineers also used commands when labelling, so agreement is partly circular.
- All four labelled gaps are in years 2-3, so "missing data" is untested in the final years.
- Names of parts, readings and commands are hidden by ESA.
- One spacecraft, 51 test events. Slow, small changes are missed (8 of 51).
