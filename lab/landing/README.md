# Could you land on Mars that day?

> Copied from the full VANTAGE project, so it names some files that are not in this repository. The game (`Game.tsx`) and the full results are not here. `raw/air.npz` and `public/lab/landing/` hold a 103-day sample for the tests, and running `run.py air` or `export.py` replaces them.

Flies the Mars Exploration Rover capsule (Spirit, Opportunity) into the recorded weather of every day of eight Mars
years, 2,000 times a day at each of their two landing places, and counts the flights that break a published limit.

## Run it

```
python fetch.py                 # a few GB pass through, 0.4 GB kept in raw/atm. Resumes.
python fetch_days.py            # the real landing days
python validate.py              # real landings against ours
python run.py air               # one afternoon profile per day and place
python run.py fly 0             # and 1, 2: three processes, resumes
python run.py season 0          # and 1, 2: the same with the seasonal average
python analyse.py; python sensitivity.py
python export.py                # writes public/lab/landing/
python -m pytest -q .
```

`raw/` also needs four files that `fetch.py` does not get: `MER1.TAB` and `MER2.TAB` (NASA PDS, volume merimu_2001,
`DATA/MER?PROFILES.TAB`) and the MOLA maps `megt90n000cb.img` and `megr90n000cb.img` (PDS Geosciences, meg004).

## Method

- **Weather**: OpenMARS reanalysis (orbiter measurements fed into a Mars weather model), 5 degree grid, 35 levels, at
  about 13:40 local time. The files store plain arrays, so only the needed byte ranges are read; `names.py` finds each
  variable by its name in the file.
- **Ground**: the reanalysis does not publish its own smoothed ground, so `atmos.model_ground` recovers it from its
  surface pressure. Air is then read against true height at the landing place.
- **Flight** (`sim.py`): point mass, gravity with the bulge of Mars, planet rotation, wind, drag. Entry states come from
  the spacecraft navigation files. The parachute opens when the sensed slowing falls to the mission's setting (725 Pa
  for Spirit, 750 Pa for Opportunity). Heat shield drops 20 s later, lander is lowered 10 s after that, rockets fire
  120 m up.
- **Scatter**: published spreads for entry angle, weight, drag, parachute and wind. Air density error is 7 %, which is
  what we measured the reanalysis to miss by at both landings; the mission team quotes 8 %.
- **Limits**: Desai and Knocke 2004, table 1. The one that matters is 57 s between parachute and rockets.
- **One tuned number**: parachute drag is 13 % above the wind tunnel value so that Spirit reaches its rockets at the real
  69.2 m/s. Opportunity was then flown untouched.
- **The game** (`fall.ts`, `Game.tsx`): the same capsule, weather and scatter from 13 km up, with the player opening the
  parachute and firing the rockets. Opening above 900 Pa or Mach 2.1 tears it. The rocket stage is our addition, with
  roughly InSight's weight, fuel and thrust; the real rovers came down on airbags. `fall.mjs` plays it for the tests.
- The page flies 160 of the 2,000 flights live with `flight.ts`, a copy of `sim.py`. A test compares the two.

## What came out

5,349 days, Mars years 28 to 35 (2006 to 2021). "Bad" means more than 1 flight in 20 breaks a limit.

| | Meridiani | Gusev |
|---|---|---|
| Average failing flights | 1.5% | 0.4% |
| Bad days | 403 | 36 |
| Late southern winter / southern summer | 5.4% / 0.2% | 1.8% / 0.0% |
| 2018 storm / 2007 storm / same weeks in calmer years | 16% / 0.3% / 0.3% | 1.7% / 0.4% / 0.0% |
| Ground 1 km / 2 km higher | 7.9% / 27% | 4.1% / 20% |
| Bad days that a seasonal average misses | 42% | all |

Nearly every failure is the 57 s rule. `raw/numbers.json` has the rest.

`sensitivity.py` changes one guess at a time, on one day in 60. Average failures at Meridiani (1.2% on those days) become:
0.4% with a 5% air error, 2.8% with 9%, 2.0% with the wind tunnel parachute, 3.6% if the air is really 5% thinner.
So the exact percentages are soft. Southern winter stays the worst season, and higher ground stays far worse, in every case.

## Limits of the study

- Breaking a design limit is not the same as crashing.
- No side-wind, airbag, slope or rock failures, no tumbling, no lift, no rocket burn.
- 2,000 flights share the same random errors on every day, so days compare fairly but the scatter itself is sampled once.
- Raised ground is a what-if: the real ground there is not higher.
- The seasonal average is flown every fourth day and interpolated.
