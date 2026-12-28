"""What decides a bad day: season, storms, height of the ground, or the day's own weather. Writes raw/analysis.json."""
import json

import numpy as np

from atmos import RAW
from run import RAISE
from sim import CRAFT, RULES

STORM = 1.5  # mean tropical dust: above it only the planet-wide storms remain
BAD = 0.05


def storms(dust):
    """Days inside a dusty spell of at least ten days."""
    edge = np.flatnonzero(np.diff(np.r_[0, (dust >= STORM).astype(int), 0]))
    out = np.zeros(len(dust), bool)
    for a, b in zip(edge[::2], edge[1::2], strict=True):
        out[a:b] = b - a >= 10
    return out


def load(kind):
    parts = [np.load(f) for f in sorted((RAW / 'runs').glob(f'{kind}_*.npz'))]
    return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]} if parts else None


def pc(x):
    return f'{100 * x:.1f}%' if x < 0.095 else f'{100 * x:.0f}%'


def words(n):
    """The findings shown on the page, for one landing place. n: numbers by ground level."""
    a, b, c = n[0], n[1000], n[2000]
    missed = 'all' if a['bad_missed'] > 0.995 else pc(a['bad_missed'])
    return [
        f"Thin air. In late southern winter part of the air is frozen onto the south pole, and {pc(a['winter'])} of flights fail. In southern summer it is {pc(a['summer'])}.",
        f"Big dust storms. The 2018 storm pushed failures to {pc(a['storm_2018'])}. The 2007 storm, later in the year, only reached {pc(a['storm_2007'])}. The same weeks of calmer years average {pc(a['same_season_calm'])}. Two storms are too few for a rule.",
        f"High ground. If the ground were 1 km higher, average failures would go from {pc(a['mean'])} to {pc(b['mean'])}. At 2 km higher, {pc(c['mean'])}.",
        f"The day itself. Judging by season alone would miss {missed} of the {a['bad_days']} days when more than 1 flight in 20 fails.",
    ]


def main():
    d, fly, season = np.load(RAW / 'air.npz'), load('fly'), load('season')
    whole = d['my'][np.searchsorted(d['sol'], fly['sol'])] <= 35
    fly = {k: v[whole] for k, v in fly.items()}
    day = np.searchsorted(d['sol'], fly['sol'])
    ls, my, dust = d['ls'][day], d['my'][day], d['band_gusev'][day]
    storm = storms(dust)
    runs = np.flatnonzero(np.diff(np.r_[0, storm.astype(int), 0]))
    print('storm spells', [(int(my[a]), round(float(ls[a])), round(float(ls[b - 1])), int(b - a)) for a, b in zip(runs[::2], runs[1::2], strict=True)])
    numbers = {}
    for name, c in CRAFT.items():
        s = fly[f'share_{name}']
        ps = d[f"ps_{c['site']}"][day]
        print(f'\n{name}: days {len(s)}')
        for i, up in enumerate(RAISE):
            p, usual = s[:, i, 0], np.interp(fly['sol'], season['sol'], season[f'share_{name}'][:, i, 0])
            quiet = ~storm & np.isin(my, [y for y in np.unique(my) if not (storm & (my == y)).any()])
            # each storm day against the same season in years without a planet-wide storm
            twin = np.array([p[quiet & (np.abs((ls - x + 180) % 360 - 180) < 5)].mean() for x in ls[storm]])
            by_year = np.array([p[my == y].mean() for y in np.unique(my) if (my == y).sum() > 600])
            row = {
                'mean': p.mean(), 'worst': p.max(), 'bad': (p >= BAD).mean(), 'bad_days': int((p >= BAD).sum()),
                'bad_winter': ((ls >= 90) & (ls < 180))[p >= BAD].mean() if (p >= BAD).any() else 0,
                'winter': p[(ls >= 120) & (ls < 180)].mean(), 'summer': p[(ls >= 240) & (ls < 330)].mean(),
                'storm': p[storm].mean(), 'storm_2007': p[storm & (my == 28)].mean(), 'storm_2018': p[storm & (my == 34) & (ls < 300)].mean(), 'same_season_calm': twin.mean(), 'storm_worst': p[storm].max(),
                'miss_usual': np.abs(p - usual).mean(), 'miss_flat': np.abs(p - p.mean()).mean(),
                'bad_missed': (usual[p >= BAD] < BAD).mean() if (p >= BAD).any() else 0,
                'false_alarm': (p[usual >= BAD] < BAD).mean() if (usual >= BAD).any() else 0,
                'share_explained': 1 - ((p - usual) ** 2).sum() / ((p - p.mean()) ** 2).sum(),
                'pressure_link': np.corrcoef(ps, p)[0, 1], 'years': [by_year.min(), by_year.max()],
                'rules': {k: s[:, i, 1 + j].mean() for j, k in enumerate(RULES)},
            }
            numbers[f'{name}+{up}'] = json.loads(json.dumps(row, default=lambda x: float(x) if np.isscalar(x) else [float(v) for v in x]))
            print(up, {k: np.round(np.multiply(v, 100), 2).tolist() if k not in ('bad_days', 'rules') else v for k, v in numbers[f'{name}+{up}'].items() if k != 'rules'})
            print('   ', {k: round(100 * v, 2) for k, v in numbers[f'{name}+{up}']['rules'].items() if v > 5e-5})
        w = int(np.argmax(s[:, 0, 0]))
        print('worst day', int(fly['sol'][w]), my[w], ls[w], s[w, :, 0], 'dust', dust[w])
    says = {name: words({up: numbers[f'{name}+{up}'] for up in RAISE}) for name in CRAFT}
    (RAW / 'analysis.json').write_text(json.dumps(says, indent=1))
    print(json.dumps(says, indent=1))
    (RAW / 'numbers.json').write_text(json.dumps(numbers, indent=1))


if __name__ == '__main__':
    main()
