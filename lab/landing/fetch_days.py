"""The three real landing days, all variables needed around the hour of landing."""
from datetime import datetime

from fetch import listing, one
from marstime import mars

DAYS = {  # UTC at parachute opening, east longitude, era, file, clock of its first step
    'spirit': (datetime(2004, 1, 4, 4, 24, 3), 175.47, 24, 'my26_ls313_my26_ls330', 1921 + 1 / 12),
    'opportunity': (datetime(2004, 1, 25, 4, 52, 53), 354.47, 24, 'my26_ls330_my26_ls347', 1951 + 1 / 12),
    'insight': (datetime(2018, 11, 26, 19, 44, 0), 135.62, 28, 'my34_ls289_my34_ls307', 7231 + 1 / 12),
}
SOL24 = 44270.0  # Mars Sol Date at sol 0 of the reanalysis clock (its hour is mean time at 0 E)

if __name__ == '__main__':
    for name, (utc, _, era, key, sol0) in DAYS.items():
        sol = mars(utc)[0] - SOL24
        for m in listing(era):
            if key in m['name']:
                i = int((sol - sol0) * 12)
                one(m, every=[i, i + 1])
                print(name, m['name'], 'steps', i, i + 1)
