# Lost craft

> Copied from the full VANTAGE project, so it names some files that are not in this repository. `models/` and the page are not here.

Where are the rockets and probes that went into orbit around the Sun and were never seen again?

## Run

```
cd lab/lost
python fetch.py                 # downloads into raw/
python tracks.py                # 8.9 million sightings -> 2.7 million one-night tracks
python flyback.py proof         # 2020 SO, sightings before 29 November 2020
python flyback.py others        # 2018 AV2 and 2010 KQ
python flyback.py season 0 1    # controls, cut to 2020 SO's length of data
python flyback.py big 0 1       # controls, all their data
python flyback.py small 0 1     # candidates (add parts: small 0 2, small 1 2)
python flyback.py retry         # candidates whose published orbit was a bad start
python search.py                # well-tracked craft against the unexplained tracks
python clouds.py                # where every catalogued craft could be now
python export.py                # public/lab/lost/*.json
python -m pytest . -q           # about a minute
```

## Method

`orbit.py` flies objects under the Sun, planets, Moon, relativity, the Earth's flattening and sunlight, with positions from NASA's DE440s file. It fits an orbit to telescope sightings by least squares, including two unknowns for sunlight: a push away from the Sun and a small sideways push.

**Fly back.** Make many orbits that all fit the sightings, fly each to 1957, and note when it comes within one Moon distance of Earth. With under 400 days of data the push may differ in earlier decades by the amount it changed between parts of 2020 SO's own data (18%, and 2.4% sideways).

**Suspect rule**, fixed before the candidates were run: at least 5% of paths come home, and a push of at least 0.005 m2/kg measured to 3 sigma. Rock a few metres wide feels under 0.001.

**Search.** For six craft followed for days to months, predict place, motion and brightness on every night they were bright enough, and compare with every track. Matches are refitted without that telescope's sightings from that night. The chance rate comes from shifting the dates by 1 to 4 years; the catch rate from planting made-up sightings.

**Clouds.** The catalogue gives nearest and farthest distance and tilt, not direction. Every orbit that passes the right planet on the escape date is flown to today, 48 per craft.

## What was checked

- 2017 solar eclipse and 2012 Venus transit, against NASA's published times and distances.
- JPL's own Mars, followed for a year to about 1 km.
- 2005 VL1 fitted to under 1 arcsecond, matching the Minor Planet Center's orbit.
- 2020 SO's flyby of 1 December 2020, predicted from earlier sightings: 0.13 Moon distances.
- Sunlight push against Bill Gray's separate program: 2018 AV2 0.0137 +/- 0.0011 (his 0.0145), 2010 KQ 0.0075 +/- 0.0009 (0.0077), Tesla Roadster 0.0136 +/- 0.0009 (0.0129).

## Results (23 December 2026)

- 2020 SO: 220 of 3,000 paths come home, 216 of them in 1966.
- Controls: 2 of 98 asteroids too big to be rockets pass the first half of the suspect rule, none pass both. 2020 SO, 2018 AV2 and 2010 KQ all pass both.
- Candidates: of the small asteroids on Earth-like orbits with enough sightings, none pass both. 2018 GE has a rocket-like push (0.0065 +/- 0.0015) but never comes home.
- Search: one track of 2020 SO (13 January 2021, Kitt Peak) that is not on the list we fitted, 0.3 arcseconds from prediction. Three tracks of 2018 AV2 already on its list, within 1.5 arcseconds when left out of the fit. Nothing for the other four.
- Clouds: of 292 craft, 91 have no usable orbit and 70 could be anywhere.

## Limits

- The fly back gives a year, not a launch. Surveyor 2 ranks fifth among 1966 launches by date.
- The first version had no sideways push. It missed the Earth by 14 Moon distances in early 1967. The sideways push was added after seeing that, so 2020 SO is not a fully blind test. The controls use the same final settings.
- 2020 SO's fitted push changes from 0.013 to 0.020 between parts of its data. One constant is a simplification for a tumbling rocket.
- A return is a close visit, not always a launch: 2018 AV2 mostly returns in 1986, when nothing suitable was launched.
- The first search caught only 28% of planted sightings. It was widened after that, and no match had been seen by then.
- Bill Gray's sightings are used for the calculation and are not copied into the app.
- J002E3 (Apollo 12) was not tested: it was already circling Earth when found. The boosters of ExoMars and the Hope probe were dropped because our fits to them were poor.
