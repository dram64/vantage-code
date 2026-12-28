"""Work out what each world would do to you and write public/lab/planets/results.json."""
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

import gas
import physics as ph
from worlds import all_worlds

OUT = Path(__file__).parents[2] / "public" / "lab" / "planets"
STEP = 0.04  # seconds between saved points of a fall or jump
STORM = range(2060, 2129)

SOURCES = [
    ("Moon ground: LROC height map of Taurus-Littrow", "https://data.lroc.im-ldi.com/lroc/view_rdr/NAC_DTM_APOLLO17", "NASA/GSFC/Arizona State University, free with credit"),
    ("Mars ground: HiRISE height map DTEEC_009650_1755_009716_1755", "https://www.uahirise.org/dtm/PSP_009650_1755", "NASA/JPL/University of Arizona, public domain"),
    ("Mars horizon: HRSC and MOLA global height map, USGS", "https://astrogeology.usgs.gov/search/map/mars_mgs_mola_mex_hrsc_blended_dem_global_200m", "NASA/ESA/DLR/USGS, free with credit"),
    ("Mercury ground: MESSENGER global height map, USGS", "https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m", "NASA/JHUAPL/USGS, public domain"),
    ("Where Curiosity stood for its April 2016 photo: rover position log", "https://mars.nasa.gov/mmgis-maps/MSL/Layers/json/MSL_waypoints.json", "NASA/JPL-Caltech"),
    ("Jupiter's air: Galileo probe structure instrument, NASA Planetary Data System", "https://atmos.nmsu.edu/PDS/data/gp_0001/", "US public archive; Seiff and others, 1998"),
    ("Saturn, Uranus and Neptune: temperatures at 0.1 and 1 bar, NASA fact sheets", "https://nssdc.gsfc.nasa.gov/planetary/planetfact.html", "NASA, public domain"),
    ("Cloud layers of Uranus and Neptune: Moses and others, 2020", "https://arxiv.org/abs/2006.11367", "facts cited"),
    ("Flying machine: nuclear ramjet flyer for Jupiter, Maise and Powell, NASA NIAC study, 2002", "https://www.slideshare.net/cliffordstone/nuclear-ramjetflyerjun02", "design facts cited; our own shape"),
    ("Rover: Perseverance model, NASA 3D Resources", "https://github.com/nasa/NASA-3D-Resources/tree/master/3D%20Models/Mars%202020%20Perseverance%20Rover", "NASA, free to use; markings left out"),
    ("Spacesuit: Extravehicular Mobility Unit model, NASA 3D Resources", "https://github.com/nasa/NASA-3D-Resources", "NASA, free to use; logos and flag left out"),
    ("Rock and ground scans, Poly Haven", "https://polyhaven.com", "CC0"),
    ("Curiosity weather station (REMS), NASA Planetary Data System", "https://atmos.nmsu.edu/PDS/data/mslrem_1001/", "US public archive, free to use"),
    ("Huygens probe air readings (HASI), NASA Planetary Data System", "https://atmos.nmsu.edu/PDS/data/PDS4/Huygens/hphasi_bundle/", "US public archive, free to use"),
    ("Mars photo PIA20332", "https://science.nasa.gov/photojournal/full-circle-vista-from-naukluft-plateau-on-mars", "NASA/JPL-Caltech/MSSS, free with credit"),
    ("Moon photo jsc2004e20304, Apollo 17", "https://images.nasa.gov/details/jsc2004e20304", "NASA, public domain"),
    ("Titan photo PIA07232", "https://images.nasa.gov/details/PIA07232", "NASA/JPL/ESA/University of Arizona, free with credit; ask the owner before commercial use"),
    ("Venus surface conditions, NASA fact sheet", "https://nssdc.gsfc.nasa.gov/planetary/factsheet/venusfact.html", "NASA, public domain"),
    ("Moon temperatures and gravity, NASA fact sheet", "https://nssdc.gsfc.nasa.gov/planetary/factsheet/moonfact.html", "NASA, public domain"),
    ("Time awake without pressure: Bioastronautics Data Book, 1973", "https://ntrs.nasa.gov/citations/19730006364", "NASA, public use; facts cited"),
    ("Time awake breathing nitrogen: Ernsting, 1963", "https://doi.org/10.1113/jphysiol.1963.sp007257", "facts cited, through a secondary quotation"),
    ("Storm check: Guzewich and others, 2019", "https://doi.org/10.1029/2018GL080839", "facts cited"),
]
LIMITS = [
    "The shape of the Moon and Mars is measured. Bumps and craters too small for those maps, and every rock, are placed by us. The ground of Titan and Venus is drawn. On Mercury only shapes wider than about 2 km are measured. Ground colours are chosen to match photos, and the textures are scans of ground on Earth.",
    "You walk and run at the same speed on every world so the places are worth crossing. Only the length and height of each step follow from gravity. The bounding step is our own simple model, set to begin where people switch from walking to running.",
    "The Sun stands still, and nothing on the ground at the landing site, such as the lander, is shown.",
    "The spacesuit is the one NASA uses for spacewalks outside the space station, with creases and dust added by us. It was never made for walking on a world, and no suit exists that would survive Venus.",
    "The rover is NASA's Perseverance. It was built for Mars, and no rover has been to Mercury or Venus. The drone is our own drawing of a studied idea that was never built.",
    "On the giant planets the shapes of the clouds are drawn, the sunlight is brightened, and distances pass faster than in real life. Only Jupiter's air was measured on the way down; the others are calculated from what is seen at their cloud tops.",
    "Temperatures, pressures, air density and the Mars weather are measured. Falls, jumps, wind, voice, burns and the skin temperature are calculated from them.",
    "The Mars photo is from April 2016, not from the storm, and its colours are warmed. During the storm the walk dims by the light measured each day; how thick the haze looks is our choice. Ground hidden by the rover is filled with ground from elsewhere in the photo, and part of the sky is extended.",
    "Time awake comes from accidents and tests on Earth and is good to a few seconds. The Venus burn time is calculated; the same model is within 30% of measured burns on Earth, at far lower heat.",
    "Jumps assume no spacesuit and the same push from the legs as a 45 cm jump on Earth.",
    "The skin temperature is for dry bare skin in a light wind (5 m/s on Mars, assumed). It ignores sunlight, sweat and the fact that thin air also boils moisture off skin.",
    "The football is treated as rigid. A real one would be crushed on Venus and would swell on Mars.",
    "Voice range assumes your throat moves the same amount of air everywhere, and still, open ground.",
    "The rover's light sensor gathered dust in the storm, so light after the peak reads somewhat low. Days without a noon reading are left blank.",
]


def thin(path):
    t, y = np.array(path).T
    grid = np.append(np.arange(0, t[-1], STEP), t[-1])
    return [round(float(v), 3) for v in np.interp(grid, t, y)]


def flight(w):
    path = ph.jump(w)
    left = next(t for t, y in path if y > 0)
    up = [(t - left, max(y, 0)) for t, y in path if t >= left]
    return {"height": round(max(y for _, y in up), 2), "seconds": round(up[-1][0], 2), "y": thin(up)}


def describe(name, w, earth):
    fall, _ = ph.drop(w)
    push, weight = ph.wind_force(w), ph.MASS * w.g
    co2 = name in ("mars", "venus")
    extra = 0.005 if name == "earth" else 0.0  # damp air on Earth, about 5 dB per km at this pitch
    return {
        "gravity": w.g,
        "tempC": round(w.temp - 273.15, 1),
        "pressureBar": float(f"{w.pressure / 1e5:.3g}"),
        "density": float(f"{w.rho:.3g}"),
        "ball": {"seconds": round(fall[-1][0], 2), "y": thin(fall)},
        "jump": flight(w),
        "wind": {
            "newtons": float(f"{push:.3g}"),
            "feelsKmh": round(ph.same_push_on_earth(w, earth) * 3.6),
            # Shoes start to slide when the push passes about 0.6 of your weight.
            "slides": push > 0.6 * weight,
            "leanDeg": round(float(np.degrees(np.arctan2(push, weight))), 1),
        },
        "soundMs": round(ph.sound_speed(w)) if w.rho else None,
        "voiceM": float(f"{ph.shout_range(w, earth, co2, extra):.1g}") if w.rho else None,
        "heatKw": round(-ph.heat_loss(w) / 1000, 1) if w.rho else None,
    }


def main():
    worlds, days = all_worlds()
    earth = worlds["earth"]
    out = {name: describe(name, w, earth) for name, w in worlds.items()}

    venus, titan, mars = worlds["venus"], worlds["titan"], worlds["mars"]
    out["venus"]["burnSeconds"] = round(ph.burn_time(lambda s: -ph.heat_loss(venus, s), 5, 5e-4), 2)
    # Published times awake: 9 to 11 s without pressure, 17 to 20 s breathing nitrogen. Venus burns first.
    for name, seconds, basis in (("moon", 10, "cited"), ("mercury", 10, "cited"), ("mars", 10, "cited"), ("titan", 17, "cited")):
        out[name]["awake"] = {"seconds": seconds, "basis": basis}
    out["venus"]["awake"] = {"seconds": round(out["venus"]["burnSeconds"], 1), "basis": "calculated"}
    out["titan"]["freezeMinutes"] = round(ph.freeze_time(titan) / 60, 1)

    def feels(day, key):
        if day[key] is None or day["pressurePa"] is None:
            return None
        w = ph.World(**{**vars(mars), "temp": day[key] + 273.15, "pressure": day["pressurePa"]})
        return round(ph.feels_like(w, earth) - 273.15)

    clear = float(np.median([d["uv"] for d in days if d["sol"] < 2070 and d["uv"]]))
    storm = [
        {**d, "light": round(d["uv"] / clear, 3) if d["uv"] else None, "feelsHighC": feels(d, "highC"), "feelsLowC": feels(d, "lowC")}
        for d in days if d["sol"] in STORM
    ]
    data = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "sources": [{"name": n, "url": u, "licence": lic} for n, u, lic in SOURCES],
        "limits": LIMITS,
        "step": STEP,
        "worlds": out,
        "gas": {name: gas.profile(name) for name in gas.WORLDS},
        "gasCheck": gas.check(),
        "storm": storm,
        "check": {"stormUvDropPct": round(100 * (1 - min(d["uv"] for d in days if d["uv"]) / clear), 1), "publishedPct": 97},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(data, separators=(",", ":"), allow_nan=False))
    for name, w in out.items():
        print(name, {k: v for k, v in w.items() if k not in ("ball", "jump")}, w["ball"]["seconds"], w["jump"]["height"], w["jump"]["seconds"])
    print(data["check"], storm[0], storm[25])


if __name__ == "__main__":
    main()
