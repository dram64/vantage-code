"""Real air over Cape Canaveral from NOAA's weather balloons: python lab/flight/air.py

Reads raw/cape.zip (IGRA station USM00074794, from ncei.noaa.gov/pub/data/igra) and writes
apollo-air.json (the ten launch days) and public/lab/flight/air.json (the days a player can launch in).
"""
import json
import math
import pathlib
import random
import zipfile

HERE = pathlib.Path(__file__).parent
OUT = HERE.parent.parent / "public" / "lab" / "flight"
LAUNCHES = {"Apollo 8": ("1968-12-21", 12.85), "Apollo 9": ("1969-03-03", 16.0), "Apollo 10": ("1969-05-18", 16.8), "Apollo 11": ("1969-07-16", 13.53),
            "Apollo 12": ("1969-11-14", 16.37), "Apollo 13": ("1970-04-11", 19.22), "Apollo 14": ("1971-01-31", 21.05), "Apollo 15": ("1971-07-26", 13.57),
            "Apollo 16": ("1972-04-16", 17.9), "Apollo 17": ("1972-12-07", 5.55)}
GRID = [*range(0, 16000, 500), *range(16000, 30001, 2000)]


def soundings(zf):
    """Yields (day, hour, [(z, p, T, east, north)]) for every balloon; missing values are None."""
    name = zf.namelist()[0]
    with zf.open(name) as f:
        head, rows = None, []
        for raw in f:
            line = raw.decode("ascii")
            if line[0] == "#":
                if head:
                    yield *head, rows
                hour = int(line[24:26])
                head, rows = (f"{line[13:17]}-{line[18:20]}-{line[21:23]}", None if hour == 99 else hour), []
                continue
            def num(a, b, k):
                v = int(line[a:b])
                return None if v <= -8888 else v * k
            p, z, t, deg, spd = num(9, 15, 1), num(16, 21, 1), num(22, 27, .1), num(40, 45, 1), num(46, 51, .1)
            e = n = None
            if deg is not None and spd is not None:
                e, n = -spd * math.sin(math.radians(deg)), -spd * math.cos(math.radians(deg))
            rows.append((z, p, None if t is None else t + 273.15, e, n))
        yield *head, rows


def on_grid(rows):
    """Even heights. Heights that were not sent are worked out from pressure and temperature (hypsometric equation)."""
    level = [r for r in rows if r[1] and r[2]]
    level.sort(key=lambda r: -r[1])
    if len(level) < 8 or level[0][1] < 95000 or level[-1][1] > 12000:
        return None
    z, zs = 3.0, []
    for i, (h, p, t, *_ ) in enumerate(level):
        if i:
            z += 287.05 * (t + level[i - 1][2]) / 2 / 9.80665 * math.log(level[i - 1][1] / p)
        zs.append(z)
    winds = sorted((h if h is not None else interp([r[1] for r in level][::-1], zs[::-1], p) if p else None, e, n) for h, p, t, e, n in rows if e is not None and (h is not None or p))
    if len(winds) < 6 or winds[-1][0] < 14000:
        return None
    wz = [w[0] for w in winds]
    top = min(30000, zs[-1])
    grid = [g for g in GRID if g <= top]
    return {"z": grid, "T": [round(interp(zs, [r[2] for r in level], g), 1) for g in grid],
            "p": [round(math.exp(interp(zs, [math.log(r[1]) for r in level], g))) for g in grid],
            "e": [round(interp(wz, [w[1] for w in winds], g), 1) for g in grid], "n": [round(interp(wz, [w[2] for w in winds], g), 1) for g in grid]}


def interp(xs, ys, x):
    if x <= xs[0]:
        return ys[0]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / ((xs[i] - xs[i - 1]) or 1)
    return ys[-1]


def main():
    want = {d: (n, h) for n, (d, h) in LAUNCHES.items()}
    found, days = {}, []
    with zipfile.ZipFile(HERE / "raw" / "cape.zip") as zf:
        for day, hour, rows in soundings(zf):
            if day in want and hour is not None:
                name, launch = want[day]
                got = on_grid(rows)
                if got and (name not in found or abs(hour - launch) < abs(found[name]["hour"] - launch)):
                    found[name] = {"day": day, "hour": hour, **got}
            if "1990-01-01" <= day < "2026-01-01" and hour == 12:
                got = on_grid(rows)
                if got and got["z"][-1] >= 20000:
                    speed = [math.hypot(a, b) for a, b in zip(got["e"], got["n"])]
                    shear = max(math.hypot(got["e"][i + 2] - got["e"][i], got["n"][i + 2] - got["n"][i]) for i in range(len(speed) - 2) if got["z"][i + 2] <= 15000)
                    days.append((max(speed), shear, day, got))
    for n in LAUNCHES:
        print(n, found.get(n, {}).get("hour"), found.get(n, {}).get("z", [0])[-1])
    (HERE / "apollo-air.json").write_text(json.dumps(found, separators=(",", ":")), encoding="utf8")
    # Two 1990 balloons report winds no other morning comes near; they look like recording errors.
    days = sorted((d for d in days if d[1] < 60 and d[0] < 100), key=lambda d: d[0])
    pick = lambda q: days[int((len(days) - 1) * q)]
    named = [("The morning Apollo 11 flew", found["Apollo 11"]), *((label, {"day": d[2], **d[3]}) for label, d in (("A calm day", pick(.02)), ("A typical day", pick(.5)), ("A strong jet stream", pick(.95)), ("The windiest morning", days[-1])))]
    sample = random.Random(1).sample(days, 120)
    out = {"mornings": len(days), "named": [{"label": n, **{k: v for k, v in d.items() if k != "hour"}} for n, d in named], "sample": [{"day": d[2], **d[3]} for d in sample]}
    (OUT / "air.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf8")
    print(len(days), [(x["label"], x["day"], round(max(math.hypot(a, b) for a, b in zip(x["e"], x["n"])))) for x in out["named"]])


if __name__ == "__main__":
    main()
