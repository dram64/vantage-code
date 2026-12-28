"""What the measured air, gravity and heat would do to a person. SI units throughout."""
from dataclasses import dataclass

import numpy as np
from scipy.linalg import solve_banded

SIGMA = 5.670e-8
R = 8.314
G_EARTH = 9.81
MASS, HEIGHT, FRONT, TOP = 75.0, 1.75, 0.7, 0.12  # person: kg, m, m2 facing the wind, m2 seen from above
SKIN = 306.0
WIND = 100 / 3.6


@dataclass
class World:
    g: float
    temp: float  # air, or the ground where there is no air
    pressure: float
    molar: float = 0.0  # kg/mol
    cp: float = 0.0  # J/kg/K
    mu: float = 0.0  # Pa s, between air and skin temperature
    k: float = 0.0  # W/m/K, same
    breeze: float = 0.0  # m/s, typical at the surface
    density: float | None = None  # measured, else ideal gas

    @property
    def rho(self):
        if self.density is not None:
            return self.density
        return self.pressure * self.molar / (R * self.temp) if self.pressure else 0.0


# ---------- falling, jumping, wind ----------

def sphere_drag(re):
    """Drag coefficient of a smooth-ish ball, including the drop in drag at high speed."""
    return float(np.interp(re, [0, 2.0e5, 4.0e5], [0.47, 0.47, 0.2]))


BALL_MASS, BALL_RADIUS = 0.43, 0.11  # a football


def drop(w, height=3.0, dt=1e-3):
    """Football let go at `height`: weight, buoyancy, drag and the air it has to push aside."""
    volume, area = 4 / 3 * np.pi * BALL_RADIUS**3, np.pi * BALL_RADIUS**2
    pull = (BALL_MASS - w.rho * volume) * w.g
    inertia = BALL_MASS + 0.5 * w.rho * volume
    t, y, v, path = 0.0, height, 0.0, []
    while y > 0 and t < 60:
        path.append((t, y))
        cd = sphere_drag(w.rho * v * 2 * BALL_RADIUS / w.mu) if w.rho else 0
        v += dt * (pull - 0.5 * w.rho * cd * area * v * abs(v)) / inertia
        y -= v * dt
        t += dt
    return [*path, (t, 0.0)], v


def leg_force(jump=0.45, crouch=0.4):
    """Average push that lifts a person `jump` metres on Earth."""
    return MASS * G_EARTH * (1 + jump / crouch)


def jump(w, crouch=0.4, dt=1e-3):
    """Same legs, same push, over the same crouch. Height is above standing."""
    f, volume = leg_force(crouch=crouch), MASS / 1010
    weight = (MASS - w.rho * volume) * w.g
    inertia = MASS + 0.5 * w.rho * volume
    t, y, v, path = 0.0, -crouch, 0.0, []
    while True:
        push = f if y < 0 and v >= 0 else 0.0
        if y < 0 and v < 0:
            break
        v += dt * (push - weight - 0.5 * w.rho * 1.0 * TOP * v * abs(v)) / inertia
        y += v * dt
        t += dt
        path.append((t, y))
    return path


def wind_force(w, speed=WIND):
    return 0.5 * w.rho * FRONT * 1.0 * speed**2


def same_push_on_earth(w, earth, speed=WIND):
    """Wind on Earth that pushes as hard."""
    return speed * (w.rho / earth.rho) ** 0.5


# ---------- heat ----------

def convection(w, skin=SKIN, d=0.3):
    """W/m2K for a body-sized cylinder: rising or sinking air (Churchill-Chu) plus breeze (Churchill-Bernstein)."""
    if not w.rho:
        return 0.0
    film = (skin + w.temp) / 2
    rho = w.rho * w.temp / film
    pr = w.cp * w.mu / w.k
    ra = w.g * abs(skin - w.temp) / film * d**3 * (rho / w.mu) ** 2 * pr
    free = (0.6 + 0.387 * ra ** (1 / 6) / (1 + (0.559 / pr) ** (9 / 16)) ** (8 / 27)) ** 2
    re = rho * w.breeze * d / w.mu
    forced = 0.3 + 0.62 * re**0.5 * pr ** (1 / 3) / (1 + (0.4 / pr) ** (2 / 3)) ** 0.25 * (1 + (re / 282000) ** 0.625) ** 0.8
    return (free**3 + forced**3) ** (1 / 3) * w.k / d


def heat_loss(w, skin=SKIN):
    """W per m2 of bare skin; negative means it is heating you."""
    return convection(w, skin) * (skin - w.temp) + 0.97 * SIGMA * (skin**4 - w.temp**4)


def feels_like(w, earth):
    """Air temperature on a light-breeze Earth day that would draw the same heat from bare skin."""
    lo, hi = 100.0, 330.0
    for _ in range(60):
        mid = (lo + hi) / 2
        e = World(earth.g, mid, earth.pressure, earth.molar, earth.cp, earth.mu, earth.k, earth.breeze)
        lo, hi = (mid, hi) if heat_loss(e) > heat_loss(w) else (lo, mid)
    return mid


SKIN_K, SKIN_RHOC = 0.40, 3.7e6


def skin(flux, seconds, dt=0.002, depth=0.012, n=240, start=(SKIN, 310.0)):
    """Temperature 0.08 mm under the surface (base of the outer skin) and at the surface, over time.

    `flux(surface)` is W/m2 into the skin. Ignores blood flow, which is too slow to matter here.
    """
    z = np.linspace(0, 1, n) ** 2 * depth
    edges = np.concatenate([[0], (z[1:] + z[:-1]) / 2, [depth]])
    cell, gap = np.diff(edges), np.diff(z)
    temp = np.interp(z, [0, depth], start)
    a = SKIN_K / gap
    diag = SKIN_RHOC * cell / dt
    band = np.zeros((3, n))
    band[1] = diag
    band[1, :-1] += a
    band[1, 1:] += a
    band[0, 1:] = -a
    band[2, :-1] = -a
    out = []
    for i in range(int(seconds / dt)):
        rhs = diag * temp
        rhs[0] += flux(temp[0])
        temp = solve_banded((1, 1), band, rhs)
        out.append(((i + 1) * dt, float(np.interp(8e-5, z, temp)), float(temp[0])))
    return np.array(out)


def burn_time(flux, seconds=60.0, dt=0.002):
    """Seconds to a blistering burn: the Henriques damage sum reaches 1 at the base of the outer skin."""
    run = skin(flux, seconds, dt)
    basal = run[:, 1]
    rate = np.where(basal > 317, 3.1e98 * np.exp(-6.27e8 / (8314 * basal)), 0)
    damage = np.cumsum(rate) * dt
    hit = np.nonzero(damage >= 1)[0]
    return float(run[hit[0], 0]) if len(hit) else None


def freeze_time(w, seconds=600.0, dt=0.05, limit=268.0):
    """Seconds until bare skin reaches -5 C, about where it freezes."""
    run = skin(lambda s: -heat_loss(w, s), seconds, dt)
    hit = np.nonzero(run[:, 2] <= limit)[0]
    return float(run[hit[0], 0]) if len(hit) else None


# ---------- sound ----------

def sound_speed(w, cv_extra=0.0):
    cv = w.cp - R / w.molar - cv_extra
    return ((cv + R / w.molar) / cv * R * w.temp / w.molar) ** 0.5


def co2_vibration(temp):
    """Heat capacity (J/mol/K) of CO2's bending motion, which soaks up sound."""
    x = 960 / temp
    return 2 * R * x**2 * np.exp(x) / (np.exp(x) - 1) ** 2


def absorption(w, f=1000.0, co2=False, extra=0.0):
    """Loss in dB per metre: friction and heat flow, plus CO2's slow internal motion."""
    c = sound_speed(w)
    gamma = w.cp / (w.cp - R / w.molar)
    a = 2 * (np.pi * f) ** 2 / (w.rho * c**3) * (4 / 3 * w.mu + (gamma - 1) * w.k / w.cp)
    if co2:
        cv0 = (w.cp - R / w.molar) * w.molar
        cvib = co2_vibration(w.temp)
        strength = R * cvib / (cv0 * (cv0 - cvib + R))
        relax = 240 * w.pressure / 740  # Hz; 240 Hz measured on Mars by Perseverance, scales with pressure
        x = f / relax
        a += np.pi * strength * x / (1 + x * x) * f / c
    return 8.686 * a + extra


def shout_range(w, earth, co2=False, extra=0.0, level=88.0, floor=30.0):
    """Metres at which a shout (88 dB at 1 m on Earth) drops to a whisper, 30 dB, in still open air."""
    start = level + 20 * np.log10(w.rho / earth.rho)
    r = np.geomspace(1, 1e5, 20000)
    db = start - 20 * np.log10(r) - absorption(w, co2=co2, extra=extra) * (r - 1)
    return float(r[np.nonzero(db >= floor)[0][-1]]) if db[0] > floor else 0.0
