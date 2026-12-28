"""The air of the giant planets, from high above the clouds down to where a machine would fail.

Jupiter's is the Galileo probe's own record of its fall in December 1995. Nothing has fallen into the others, so theirs is
worked out: Voyager's temperatures at 0.1 and 1 bar, and below that air that warms as it is squeezed. How fast it warms is
set by the probe's record, the only one there is.
"""
from pathlib import Path

import numpy as np

RAW = Path(__file__).parent / "raw" / "galileo"
R = 8.314
# gravity (m/s2), temperature at 1 bar and at 0.1 bar (K), mean molar mass (kg/mol): NASA fact sheets
WORLDS = {
    "jupiter": (23.12, 165, 112, 0.00222),
    "saturn": (10.44, 134, 84, 0.00207),
    "uranus": (8.87, 76, 53, 0.00264),
    "neptune": (11.15, 72, 55, 0.00261),
}
HEAT_LIMIT = 428.0  # K: where the Galileo probe's record ends
PRESSURE_LIMIT = 100.0  # bar: our choice for the drone's hull
TOP = 80  # km above the 1 bar level


def probe():
    """Height above 1 bar (km), pressure (bar), temperature (K), density: going down."""
    t = np.loadtxt(RAW / "loweratm.tab")
    return t[:, 4], t[:, 1], t[:, 2], t[:, 3]


def warming():
    """How temperature follows pressure as air sinks: T goes as P to this power. Fitted to the probe below 1 bar."""
    _, p, t, _ = probe()
    deep = p > 1
    return float(np.polyfit(np.log(p[deep]), np.log(t[deep]), 1)[0])


def column(name, power=None):
    """Heights from TOP down to the drone's limit, with pressure, temperature and density at each."""
    g, t1, t01, molar = WORLDS[name]
    power = power or warming()
    above = np.log(t1 / t01) / np.log(10)
    p = np.concatenate([np.geomspace(1e-3, 1, 500), np.geomspace(1, 400, 1500)[1:]])
    t = np.where(p < 1, np.maximum(t1 * p**above, t01), t1 * p**power)
    step = np.diff(np.log(p)) * R * (t[1:] + t[:-1]) / 2 / (molar * g) / 1000
    z = -np.concatenate([[0], np.cumsum(step)])
    z -= np.interp(1, p, z)
    return z, p, t, p * 1e5 * molar / (R * t)


def profile(name):
    z, p, t, rho = column(name)
    if name == "jupiter":
        zz, pp, tt, dd = probe()
        inside = (z < zz[0]) & (z > zz[-1])
        gap = np.interp(pp[-1], p, z) - zz[-1]  # below the record, our own sums carry on from the probe's last reading
        p, t, rho = (np.where(inside, np.interp(-z, -zz, a), np.where(z > 0, b, np.interp(-(z + gap), -z, b))) for a, b in ((pp, p), (tt, t), (dd, rho)))
    end = min(np.interp(HEAT_LIMIT, t[500:], -z[500:]), np.interp(PRESSURE_LIMIT, p, -z))
    heights = np.append(np.arange(TOP, -end, -4.0), -end)
    at = lambda a: [float(f"{v:.4g}") for v in np.interp(-heights, -z, a)]  # noqa: E731
    g, _, _, molar = WORLDS[name]
    return {"gravity": g, "molar": molar, "km": [round(float(h), 1) for h in heights], "bar": at(p), "tempK": at(t), "density": at(rho),
            "ends": "heat" if np.interp(-end, z[::-1], t[::-1]) > HEAT_LIMIT - 2 else "pressure"}


def check():
    """The worked-out Jupiter against the measured one, where the probe stopped."""
    zz, pp, tt, _ = probe()
    z, p, t, _ = column("jupiter")
    return {"realKm": round(float(-zz[-1])), "oursKm": round(float(-np.interp(pp[-1], p, z))), "realK": round(float(tt[-1])), "oursK": round(float(np.interp(pp[-1], p, t)))}


if __name__ == "__main__":
    print("power", round(warming(), 4), check())
    for w in WORLDS:
        q = profile(w)
