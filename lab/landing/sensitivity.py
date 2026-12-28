"""Does the answer survive our own guesses? Reflies one day in 60 with one guess changed at a time."""
import numpy as np

import run
import sim
from atmos import RAW, Z
from sim import CRAFT


def shares(days, air):
    return {name: np.array([run.flown(name, air[f"air_{c['site']}"][i].astype(float))[0][:, 0] for i in days]) for name, c in CRAFT.items()}


def main():
    d = np.load(RAW / 'air.npz')
    days = np.flatnonzero(d['my'] >= 28)[::60]
    ls = d['ls'][days]
    winter = (ls >= 90) & (ls < 180)
    base_errors, fit = run.errors(), sim.CHUTE_FIT
    drho, wind, kw = base_errors
    tests = {
        'as published on the page': (fit, base_errors),
        'parachute drag from the wind tunnel, no fit': (1.0, base_errors),
        'air error 5 %': (fit, (drho * np.interp(Z, [55e3, 65e3], [5 / 7, 1]), wind, kw)),
        'air error 9 %': (fit, (drho * np.interp(Z, [55e3, 65e3], [9 / 7, 1]), wind, kw)),
        'air 5 % thinner than the reanalysis': (fit, (drho - 0.05, wind, kw)),
        'air 5 % thicker than the reanalysis': (fit, (drho + 0.05, wind, kw)),
    }
    for label, (f, e) in tests.items():
        sim.CHUTE_FIT = f
        run.errors = lambda e=e: e
        for name, s in shares(days, d).items():
            print(f'{label:46}{name:12} mean fail % by ground', np.round(100 * s.mean(0), 1), ' winter', np.round(100 * s[winter].mean(0), 1), ' rest', np.round(100 * s[~winter].mean(0), 1), flush=True)


if __name__ == '__main__':
    main()
