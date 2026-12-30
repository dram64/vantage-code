# VANTAGE: selected code

VANTAGE is a space and flight web app: <https://vantage.desiramirez.com>. This repository holds the physics, data and graphics code behind it that is most worth reading, with the tests that check it. It is not the full app, and there is no page to start here.

## What is here

| Part | Folder | What it does |
|---|---|---|
| Rocket, jet and wind tunnel | `lab/flight/engine/` | C++ compiled to WebAssembly. Flies a rocket to orbit, sizes a fighter jet, and solves supersonic air flow live in the browser. |
| Mars landing | `lab/landing/`, `src/views/lab/landing/` | Flies the Spirit and Opportunity capsules through recorded Mars weather. Python for the study, TypeScript for the page, and a test that compares the two. |
| Lost spacecraft | `lab/lost/` | Fits orbits to telescope sightings and flies them back to 1957 to see whether an object left Earth. |
| Space junk | `lab/debris/` | Predicts where tracked debris will be, saves the prediction with a signed timestamp, then scores it. PostgreSQL schema, checks and queries in `db/`. |
| Planet physics | `lab/planets/` | Falls, jumps, wind, heat, skin burns and sound on other worlds. |
| Graphics | `src/views/solar/planetShaders.ts`, `src/data/solar/elements.ts`, `src/views/lab/planets/walk/` | Planet shaders, planet positions, ray-marched clouds and walkable ground. `Clouds.tsx` and `terrain.ts` import other app files, so they are here to read, not to run. |

Each `lab/` folder has its own README with the method, results and limits.

```mermaid
flowchart LR
  data["Public data<br/>NASA, NOAA, ESA, CelesTrak, MPC"] --> py["Python studies<br/>lab/"]
  py --> json["Result files"]
  py <--> db[("PostgreSQL<br/>space junk record")]
  cpp["C++ engine<br/>lab/flight/engine"] --> wasm["WebAssembly"]
  json --> app["TypeScript, React, Three.js<br/>src/"]
  wasm --> app
```

## Run the tests

You need Python 3.13 and Node 22.18 or newer.

```
python -m venv .venv
.venv/Scripts/activate            # Windows. On Linux or macOS: source .venv/bin/activate
pip install -r requirements.txt
npm ci
python run_tests.py               # everything, about a minute
python run_tests.py debris        # one part
```

The compiled WebAssembly files are included, so no compiler is needed. To rebuild them, use Zig, which `requirements.txt` installs and which serves here only as a C++ compiler. Set `ZIG` to the path this prints, then build:

```
python -c "import ziglang, pathlib; print(next(pathlib.Path(ziglang.__file__).parent.glob('zig*')))"
node lab/flight/build.mjs
```

With Zig 0.17.1 on Windows this reproduced the included files byte for byte.

### Data the tests need

Some tests skip, and say why, until their data is present:

| Tests | Why the data is not here | How to get it |
|---|---|---|
| Lost spacecraft, published SGP4 cases | Owned by others or large | `python scripts/get_test_data.py` (42 MB) |
| Mars weather on the real landing days | Licence does not allow changed copies | `python lab/landing/fetch_days.py` |
| Space junk on live orbits | CelesTrak data is not republished here | `python lab/debris/data.py fetch`, twice, at least 2 hours apart. Two tests also need `SW-All.csv` from [CelesTrak](https://celestrak.org/SpaceData/) saved as `lab/debris/raw/sw.csv`. The comparison with satellite.js looks only for files dated 20 to 29 December 2026. |
| Database | Needs Docker, the live orbits and the training history | `python lab/debris/warehouse.py`, see `lab/debris/README.md` |
| Curiosity weather and Titan air | Large | `python lab/planets/fetch.py` (about 25 minutes) |
| Ground maps | Part of the full app | Not available here |

## Measured results

| Part | Result | Limit |
|---|---|---|
| Rocket | Ten real Saturn V launches reach orbit with engine cutoff 2.0 s from the real time on average, 5.2 s at worst | A point mass with standard drag formulas. The checks that stop unbuildable rockets (engine fit, wall load, bending) are first estimates |
| Wind tunnel | Within 1% of exact answers for wedges and cones. Shock distance ahead of a sphere within 3% of a published NASA table | Two-dimensional or axisymmetric, no friction. A second published fit for spheres differs by up to 9% |
| Jet | Tuned on the F-16 only. On six other jets, empty weight is off by up to 18% and top speed by up to 33% | First-design formulas, not a flight simulator. Its tail check is too strict for one of the six, the F-8 |
| Mars landing | Tuned on Spirit. Opportunity, flown untouched, reaches its rockets at 70.0 m/s against a real 71.1 m/s | Its parachute opens about 550 m too low. Breaking a design limit is not the same as crashing |
| Lost spacecraft | From sightings before the event, the December 2020 flyby of 2020 SO comes out at 0.13 Moon distances, as NASA reported | The method gives a year, not a launch, and one force was added after an early miss |
| Space junk | The learned correction did not clearly beat the standard method: 1.8% better, 95% range -0.8% to 3.0%. In the first days of live predictions it was worse | Three debris clouds. The truth is another fitted orbit |
| Anomalies | Caught 43 of 51 labelled events with 9 false alarms in the four test years | One spacecraft. The scoring is ours, not the official benchmark |
| Anomaly cause | Right for 36 of 41 alarms; a one-line rule got 35 | The model adds a "not sure" answer, not better accuracy |
| Planet physics | Galileo probe depth 137 km against a measured 131 km | Skin burn times agree with measured ones only to within 30% |

The rocket, wind tunnel, jet, planet and flyby numbers are checked by tests that run here or after the download step. The others come from full runs described in the `lab/` READMEs and need the original data to repeat.

## Not included

- The full app: pages, navigation, styling and the other views.
- 3D models, textures, photos, height maps and sound.
- Downloaded datasets and the database itself.

## Data and credits

See [NOTICE.md](NOTICE.md). No open-source license has been chosen, so the usual copyright rules apply.

## How this was made

I use Claude and ChatGPT to help research problems, draft code and explore alternatives. I make the product and engineering decisions, review the work, and check results with automated tests, real datasets and comparisons with published measurements.
