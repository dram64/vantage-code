# Data sources and credits

Credit here does not mean that any of these organizations endorse this project.

## Included in this repository

| File | Source | Terms |
|---|---|---|
| `lab/landing/raw/MER1.TAB`, `MER2.TAB` | Mars Exploration Rover entry profiles (Withers), [NASA Planetary Data System](https://doi.org/10.17189/1518941) | Public domain, NASA |
| `lab/landing/raw/megt90n000cb.img`, `megr90n000cb.img` | Mars height maps (MOLA), [NASA Planetary Data System](https://pds-geosciences.wustl.edu/missions/mgs/megdr.html) | Public domain, NASA |
| `lab/landing/raw/air.npz`, `public/lab/landing/air.bin`, `results.json` | Calculated from the OpenMARS reanalysis, Mars years 28 to 35 (Holmes et al., The Open University), [doi 10.21954/ou.rd.24573205](https://doi.org/10.21954/ou.rd.24573205). Changed: reduced to air profiles over two sites, then cut to 103 days | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `lab/planets/raw/galileo/loweratm.tab` | Galileo probe atmosphere record (Seiff and others), [NASA Planetary Data System](https://atmos.nmsu.edu/PDS/data/gp_0001/) | US public archive |
| `lab/flight/apollo.json` | [Apollo by the Numbers, NASA SP-2000-4029](https://ntrs.nasa.gov/citations/20010008244) | US government work |
| `lab/flight/apollo-air.json` | Weather balloons over Cape Canaveral, [NOAA IGRA](https://www.ncei.noaa.gov/products/weather-balloon/integrated-global-radiosonde-archive) | Public domain, NOAA |
| F-16 thrust, lift and drag tables in `jet.cpp` and `jetsim.ts` | [NASA TP-1538](https://ntrs.nasa.gov/citations/19800005879) | US government work |
| Planet elements in `src/data/solar/elements.ts` | JPL, Standish and Williams, [approximate positions of the planets](https://ssd.jpl.nasa.gov/planets/approx_pos.html) | Public NASA/JPL data, credit JPL |
| `lab/debris/store/` | Our predictions, calculated from [CelesTrak](https://celestrak.org/NORAD/elements/) orbits. Timestamps (`.tsr`) and `freetsa-root.pem` from [freeTSA](https://freetsa.org/) | CelesTrak [usage policy](https://celestrak.org/usage-policy.php) |

## Used by the studies, not included

| Data | Source | Terms |
|---|---|---|
| Mars weather on the two rover landing days | OpenMARS, [doi 10.21954/ou.rd.7352270](https://doi.org/10.21954/ou.rd.7352270) | CC BY-NC-ND 4.0, not republished |
| Spacecraft readings | ESA Anomaly Dataset, Mission 1 (De Canio, Kotowski, Haskamp and others), [Zenodo](https://zenodo.org/records/15237121), [paper](https://arxiv.org/abs/2406.17826) | CC BY 3.0 IGO |
| Planet positions DE440s | [NASA NAIF](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/) | Public domain |
| Telescope sightings and asteroid orbits | [Minor Planet Center](https://minorplanetcenter.net/data) | Reusable with credit |
| Sightings of 2020 SO, 2018 AV2 and 2010 KQ | Bill Gray, [Project Pluto](https://www.projectpluto.com/pluto/mpecs/pseudo.htm) | Used for the calculation, not republished |
| Spacecraft catalogue and old debris orbits | Jonathan McDowell, [planet4589.org](https://planet4589.org/space/gcat/) | CC BY 4.0 |
| Debris orbits and space weather | [CelesTrak](https://celestrak.org/NORAD/elements/) | Free public data under its usage policy |
| SGP4 test cases | Vallado and others 2006, [AIAA 2006-6753](https://celestrak.org/publications/AIAA/2006-6753/) | Published reference, read from the [sgp4](https://pypi.org/project/sgp4/) package |
| Curiosity weather and Huygens air readings | [NASA Planetary Data System](https://atmos.nmsu.edu/PDS/data/) | US public archive |

## Software

Used, not copied into this repository: NumPy, SciPy, pandas, Requests, psycopg, pytest, sgp4 (Python), satellite.js, three.js, React Three Fiber, React, and Zig as a C++ compiler. Methods taken from papers and handbooks are cited in the code that uses them.
