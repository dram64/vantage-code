# VANTAGE: selected code

Selected C++, Python and TypeScript code from [VANTAGE](https://vantage.desiramirez.com), my space and flight web app, with its tests. This repository holds the simulation, data and graphics modules. The complete app runs on the live site.

## What is here

| Part | Folder | What it does |
|---|---|---|
| Rocket, jet and wind tunnel | `lab/flight/engine/` | C++ compiled to WebAssembly. Flies a rocket to orbit, sizes a fighter jet, and solves supersonic air flow live in the browser. |
| Mars landing | `lab/landing/`, `src/views/lab/landing/` | Simulates the Spirit and Opportunity descents in recorded Mars weather. Python for the study, TypeScript for the page, and a test that compares the two. |
| Lost spacecraft | `lab/lost/` | Fits orbits to telescope sightings and propagates them back to 1957 to see whether an object left Earth. |
| Space junk | `lab/debris/` | Predicts where tracked debris will be, saves the prediction with a signed timestamp, then scores it. PostgreSQL schema, checks and queries in `db/`. |
| Planet physics | `lab/planets/` | Falls, jumps, wind, heat, skin temperature and sound on other worlds. |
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
python run_tests.py               # everything whose data is present, about a minute
python run_tests.py debris        # one part
```

The compiled WebAssembly files are included, so no compiler is needed.

<details>
<summary>Rebuilding the WebAssembly</summary>

To rebuild them, use Zig, which `requirements.txt` installs and which serves here only as a C++ compiler. Set `ZIG` to the path this prints, then build:

```
python -c "import ziglang, pathlib; print(next(pathlib.Path(ziglang.__file__).parent.glob('zig*')))"
node lab/flight/build.mjs
```

With Zig 0.17.1 on Windows this reproduced the included files byte for byte.

</details>

### Data the tests need

Some tests skip, and say why, until their data is present:

| Tests | Why the data is not here | How to get it |
|---|---|---|
| Lost spacecraft, published SGP4 cases | Owned by others or large | `python scripts/get_test_data.py` (42 MB) |
| Mars weather on the real landing days | License does not allow changed copies | `python lab/landing/fetch_days.py` |
| Space junk on live orbits | CelesTrak data is not republished here | `python lab/debris/data.py fetch`, twice, at least 2 hours apart. Two tests also need `SW-All.csv` from [CelesTrak](https://celestrak.org/SpaceData/) saved as `lab/debris/raw/sw.csv`. The comparison with satellite.js looks only for files dated 20 to 29 December 2026. |
| Database | Needs Docker, the live orbits and the training history | `python lab/debris/warehouse.py`, see `lab/debris/README.md` |
| Curiosity weather and Titan air | Large | `python lab/planets/fetch.py` (about 25 minutes) |
| Ground maps | Part of the full app | Not available here |

## Measured results

| Part | Result | Limit |
|---|---|---|
| Rocket | Over ten Saturn V launches, engine cutoff is 2.0 s off on average and 5.2 s at worst | A point mass with standard drag formulas. The checks that stop unbuildable rockets (engine fit, wall load, bending) are first estimates |
| Wind tunnel | Within 1% of exact answers for wedges and cones. Shock distance ahead of a sphere within 3% of a published NASA table | Two-dimensional or axisymmetric, no friction. A second published fit for spheres differs by up to 9% |
| Jet | Tuned on the F-16. On six other jets, empty weight is off by up to 18% and top speed by up to 33% | I corrected two formulas, for the tail and transonic drag, after a first look at the six jets, so this is not a blind test. Its tail check is too strict for one of the six, the F-8 |
| Mars landing | Tuned on Spirit. With the same settings, Opportunity reaches rocket firing at 70.0 m/s against a recorded 71.1 m/s | Its parachute opens about 550 m too low. Breaking a design limit does not mean a crash |
| Lost spacecraft | Sightings from before the December 2020 flyby of 2020 SO predict a pass at 0.13 Moon distances, matching NASA’s figure | The orbit points to a launch year but does not single out the launch. One sunlight term was added after an early miss |
| Space junk | The learned correction did not clearly beat the standard method: 1.8% better, 95% range -0.8% to 3.0%. In the first days of live predictions it was worse | Three debris clouds. The reference is a later published orbit |
| Planet physics | Galileo probe depth 137 km against a measured 131 km | Skin burn times agree with measured ones only to within 30% |

The rocket, wind tunnel, jet, planet and flyby numbers are checked by tests that run here or after the download step. The others come from full runs described in the `lab/` READMEs and need the original data to repeat.

## Not included

- The full app: pages, navigation, styling and the other views.
- 3D models, textures, photos, height maps and sound.
- Downloaded datasets and the database itself.

## Data and credits

See [NOTICE.md](NOTICE.md). No open-source license has been chosen, so the usual copyright rules apply.

## Tools

Claude Code is used for automation and programming help.
