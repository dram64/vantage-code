"""Measured conditions. Mars and Titan come from the raw mission files; the rest from the cited tables."""
from pathlib import Path

import numpy as np

import weather
from physics import World

RAW = Path(__file__).parent / "raw"

EARTH = World(9.81, 288.0, 101325, 0.02896, 1006, 1.8e-5, 0.0255, 1.0)
MOON = World(1.62, 390.0, 0)
MERCURY = World(3.70, 700.0, 0)
VENUS = World(8.87, 735.3, 92.1e5, 0.04345, 1181, 2.6e-5, 0.0375, 0.5, density=64.8)


def titan():
    """Last reading of the Huygens descent, 3 m above the ground."""
    last = (RAW / "huygens" / "HASI_L4_ATMO_PROFILE_DESCEN.TAB").read_text().strip().splitlines()[-1]
    _, _, pressure, temp, density = (float(x) for x in last.split(";"))
    return World(1.352, temp, pressure, 0.0274, 1090, 1.29e-5, 0.0187, 0.3, density=density)


def mars(days):
    """Curiosity's air on the clear days before the storm, early afternoon."""
    clear = [d for d in days if d["sol"] < 2070]
    temp = float(np.median([d["highC"] for d in clear])) + 273.15
    pressure = float(np.median([d["pressurePa"] for d in clear]))
    return World(3.71, temp, pressure, 0.04334, 800, 1.4e-5, 0.0150, 5.0)


def all_worlds():
    days = weather.days()
    return {"earth": EARTH, "mercury": MERCURY, "moon": MOON, "mars": mars(days), "titan": titan(), "venus": VENUS}, days
