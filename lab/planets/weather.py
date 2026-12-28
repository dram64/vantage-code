"""Turn Curiosity's second-by-second weather readings into one row per Mars day."""
import gzip
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

RAW = Path(__file__).parent / "raw" / "rems"
J2000 = datetime(2000, 1, 1, 12)
# Columns of the PDS "MODRDR6" table.
TIME, SOLAR_TIME, GROUND, AIR, UV, UV_FLAGS, PRESSURE = 0, 2, 7, 15, 20, 29, 37


def read(path):
    clock, hour, ground, air, uv, pressure = [], [], [], [], [], []
    for line in gzip.open(path, "rt"):
        f = [x.strip().strip('"').strip() for x in line.split(",")]
        try:
            h, m, s = f[SOLAR_TIME].split()[1].split(":")
            row = [float(f[i]) for i in (TIME, GROUND, AIR, UV, PRESSURE)]
        except (ValueError, IndexError):
            continue
        clock.append(row[0])
        hour.append(int(h) + int(m) / 60 + int(s) / 3600)
        ground.append(row[1])
        air.append(row[2])
        # Keep light readings only when the sensor was not in the rover's own shadow.
        uv.append(row[3] if len(f[UV_FLAGS]) > 3 and f[UV_FLAGS][3] == "1" else -999)
        pressure.append(row[4])
    return [np.array(a) for a in (clock, hour, ground, air, uv, pressure)]


def hourly(hour, value):
    """Median of the good readings in each hour; None where the sensor was off."""
    out = []
    for h in range(24):
        v = value[(hour >= h) & (hour < h + 1) & (value > 0)]
        out.append(round(float(np.median(v)), 2) if len(v) >= 10 else None)
    return out


def day(sol):
    clock, hour, ground, air, uv, pressure = read(RAW / f"{sol}.csv.gz")
    if len(clock) == 0:
        return None
    air_h, ground_h, p_h = hourly(hour, air), hourly(hour, ground), hourly(hour, pressure)
    a = [x for x in air_h if x]
    noon = uv[(hour >= 11) & (hour < 13) & (uv > 0)]
    # A day's high and low count only if both the afternoon and the hours before dawn were sampled.
    full = any(air_h[12:16]) and any(air_h[3:7])
    return {
        "sol": sol,
        "date": (J2000 + timedelta(seconds=float(np.median(clock)))).strftime("%Y-%m-%d"),
        "highC": round(max(a) - 273.15, 1) if full else None,
        "lowC": round(min(a) - 273.15, 1) if full else None,
        "groundHighC": round(max(x for x in ground_h if x) - 273.15, 1) if any(ground_h[11:15]) else None,
        "pressurePa": round(float(np.mean([x for x in p_h if x])), 1) if any(p_h) else None,
        "uv": round(float(np.median(noon)), 2) if len(noon) >= 60 else None,
    }


def days():
    return [d for d in (day(int(p.name[:4])) for p in sorted(RAW.glob("*.csv.gz"))) if d]


if __name__ == "__main__":
    for d in days():
        print(*d.values())
