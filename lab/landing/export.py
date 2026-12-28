"""Collect the sweeps into the files the page loads: results.json, model.json and air.bin."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

import sim
from analyse import load, storms
from atmos import RAW, SITES, Z, ground
from fetch_days import SOL24
from run import FLIGHTS, RAISE, errors
from sim import CRAFT, RULES
from validate import REAL, air_check, datum, real_day, summary

OUT = Path(__file__).parents[2] / 'public/lab/landing'
SHOWN = 160  # flights the page draws
SENT = np.flatnonzero((Z % 1000 == 0) & (Z <= 30e3) | (Z % 5000 == 0) | (Z == Z[-1]))  # heights the page gets
SOURCES = [
    {'name': 'OpenMARS reanalysis, Mars years 28 to 35 (Holmes et al., The Open University)', 'url': 'https://doi.org/10.21954/ou.rd.24573205', 'licence': 'CC BY 4.0'},
    {'name': 'OpenMARS reanalysis, Mars years 24 to 27: only for the two real landing days', 'url': 'https://doi.org/10.21954/ou.rd.7352270', 'licence': 'CC BY-NC-ND 4.0, data not republished here'},
    {'name': 'Rover entry profiles (Withers), NASA Planetary Data System', 'url': 'https://doi.org/10.17189/1518941', 'licence': 'Public domain, NASA'},
    {'name': 'Rover landing limits, spreads and flight record (Desai and Knocke 2004)', 'url': 'https://ntrs.nasa.gov/citations/20040095912', 'licence': 'US government work'},
    {'name': 'Entry error sizes (Desai et al. 2003)', 'url': 'https://ntrs.nasa.gov/citations/20030065170', 'licence': 'US government work'},
    {'name': 'Parachute size and drag (Cruz et al. 2003)', 'url': 'https://ntrs.nasa.gov/citations/20030064894', 'licence': 'US government work'},
    {'name': 'Heat shield release study: weights and drag', 'url': 'https://ntrs.nasa.gov/citations/20110012167', 'licence': 'US government work'},
    {'name': 'Mars height map (MOLA), NASA Planetary Data System', 'url': 'https://pds-geosciences.wustl.edu/missions/mgs/megdr.html', 'licence': 'Public domain, NASA'},
    {'name': 'Mars surface picture (Solar System Scope)', 'url': 'https://www.solarsystemscope.com/textures/', 'licence': 'CC BY 4.0'},
]


def earth_date(sol):
    """Calendar date on Earth at the landing hour of a day on the reanalysis clock."""
    return (datetime(2000, 1, 6, tzinfo=UTC) + timedelta(days=(SOL24 + sol - 44796 + 0.0009626) * 1.0274912517)).date().isoformat()


def model():
    rng, wind, kw = errors()
    n = slice(SHOWN)
    r = lambda x, d: np.round(np.asarray(x, float), d).tolist()  # noqa: E731
    craft = {}
    for name, c in CRAFT.items():
        e = c['entry']
        y = sim.entry_state(*e, 1)[:, 0]
        steer = (sim.entry_state(*e[:4], e[4] + 0.01, e[5], 1)[3:, 0] - y[3:]) / 0.01
        craft[name] = {'entry': y.tolist(), 'steer': steer.tolist(), 'mass': c['mass'], 'q': c['q'], 'offset': datum(c['site']), 'ground': ground(*SITES[c['site']])}
    return {
        'k': {'MU': sim.MU, 'J2': sim.J2, 'OMEGA': sim.OMEGA, 'RE': sim.RE, 'RP': sim.RP, 'R': sim.R, 'GAMMA': sim.GAMMA, 'AREA': sim.AREA,
              'SHIELD': sim.SHIELD, 'CHUTE': sim.CHUTE_CD * sim.CHUTE_FIT * sim.CHUTE_AREA, 'FILL': sim.FILL, 'ROCKETS': sim.ROCKETS, 'KN_RHO': sim.KN_RHO},
        'kn': [r(sim.KN_X, 4), r(sim.KN_C, 4)], 'mach': [r(sim.MA_X, 3), r(sim.MA_C, 4)], 'back': [sim.BACK_M, sim.BACK_CD],
        'heights': Z[SENT].tolist(),
        'errors': {'rho': r(rng[n][:, SENT], 4), 'wind': r(wind[n], 2), **{k: r(v[n], 6) for k, v in kw.items()}},
        'craft': craft,
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    d = np.load(RAW / 'air.npz')
    fly, season = load('fly'), load('season')
    whole = d['my'][np.searchsorted(d['sol'], fly['sol'])] <= 35  # drop the few days of year 36
    fly = {k: v[whole] for k, v in fly.items()}
    day = np.searchsorted(d['sol'], fly['sol'])
    mille = lambda x: [int(v) if v == int(v) else v for v in np.round(1000 * x.astype(float), 1).tolist()]  # noqa: E731
    places = {}
    for name, c in CRAFT.items():
        s = fly[f'share_{name}']
        places[name] = {
            'fail': [mille(s[:, i, 0]) for i in range(len(RAISE))],
            'rule': [np.argmax(s[:, i, 1:], 1).tolist() for i in range(len(RAISE))],  # the one broken most, by place in RULES
            'dust': np.round(d[f"dust_{c['site']}"][day], 2).tolist(),
            'chuteTime': np.round(fly[f'mean_{name}'][:, 1], 1).tolist(),
        }
        if season is not None and len(season['sol']) >= len(day) // 4:
            places[name]['usual'] = [mille(np.interp(fly['sol'], season['sol'], season[f'share_{name}'][:, i, 0])) for i in range(len(RAISE))]
    checks = {}
    for name in REAL:
        got = summary(name, real_day(name))
        checks[name] = {'real': REAL[name], 'ours': {k: round(float(got[k]), 2) for k in REAL[name]}, 'airMiss': {k: round(v, 3) for k, v in air_check(name).items()}}
    analysis = RAW / 'analysis.json'
    res = {
        'generated': datetime.now(UTC).isoformat(),
        'sources': SOURCES,
        'limits': [
            'A failed flight here broke a published design limit. It would not always have crashed.',
            'The weather is a reanalysis: a computer model steered by orbiter measurements, on a coarse grid. It misses small gusts and local dust.',
            'Dust storms are where the orbiter measurements are weakest, so storm days are the least certain. There are only two planet-wide storms in the record.',
            'Side winds, rocks, slopes, the airbags and the final rocket burn are not simulated.',
            'One number, parachute drag, was set 13 % above the wind tunnel value so that Spirit matches. Opportunity was then flown without changes.',
            'The capsule flies as a point with drag only. It does not tumble or glide.',
            'Only one time of day is flown, early afternoon, like the real landings. Raised ground is a what-if, not a real place. The picture squeezes sideways distance to fit.',
        ],
        'flights': FLIGHTS, 'raise': RAISE, 'rules': {k: v[0] for k, v in RULES.items()},
        'sol': np.round(d['sol'][day]).astype(int).tolist(), 'year': d['my'][day].tolist(), 'ls': np.round(d['ls'][day], 1).tolist(),
        'date': [earth_date(s) for s in d['sol'][day]],
        'dust': np.round(d['band_gusev'][day], 2).tolist(),
        'storm': storms(d['band_gusev'][day]).astype(int).tolist(), 'places': places, 'checks': checks, 'analysis': json.loads(analysis.read_text()) if analysis.exists() else None,
    }
    (OUT / 'results.json').write_text(json.dumps(res, separators=(',', ':')), encoding='utf8')
    (OUT / 'model.json').write_text(json.dumps(model(), separators=(',', ':')), encoding='utf8')
    x = np.stack([d[f"air_{c['site']}"][day][:, :, SENT] for c in CRAFT.values()], 1)  # day, place, kind, height
    (x * np.array([1000, 50, 50])[:, None]).round().astype('<i2').tofile(OUT / 'air.bin')
    print({f.name: f.stat().st_size for f in OUT.iterdir()}, 'days', len(day))


if __name__ == '__main__':
    main()
