# Planets: what would it feel like to stand there?

> Copied from the full VANTAGE project, so it names some files that are not in this repository. Only the physics, air and weather parts are here. The picture, ground, suit, rover and model scripts named below, the height maps and the 3D files are not.

Measured conditions on nine worlds, turned into something you can walk on, drive over or fly through.

## Run

```
python lab/planets/fetch.py      # about 25 min; raw mission data and photos into raw/
python lab/planets/pictures.py   # wrap-around views, about 5 min
python lab/planets/ground.py     # the ground you walk on, about 5 min
python lab/planets/suit/build.py <blender>  # spacesuit, about 3 min, needs Blender 5
python lab/planets/models.py     # packs the suit, rocks and ground textures for the game
<blender> -b -P lab/planets/machines.py  # rover, lander and drone
python lab/planets/slabs.py      # flat broken rock
python lab/planets/run.py        # results.json
python -m pytest lab/planets -q
```

## Method

- **Weather** (`weather.py`): Curiosity's second-by-second readings, 120 Mars days in 2018, reduced to daily high, low, pressure and noon ultraviolet. Hours with fewer than 10 good readings and light readings in the rover's own shadow are dropped.
- **Physics** (`physics.py`): falls with buoyancy, drag and added mass; jumps from a fixed leg push; wind force; heat loss from a body-sized cylinder by air and radiation; a layered skin model with the Henriques burn sum; sound loss from friction and from carbon dioxide's internal motion.
- **Views** (`pictures.py`): NASA panoramas for the Moon and Mars, with hidden ground filled from the same photo. Titan is the one Huygens photo set in drawn ground. Venus is drawn.

- **Ground** (`ground.py`): three nested height maps per world, plus sunlight and sky seen from each point. The Moon is the LROC 5 m map around the Apollo 17 site; Mars is a HiRISE 1 m map at the foot of Mount Sharp, joined to the 200 m global map. Titan and Venus are drawn with noise. Expects `moon_dtm.tif` and `mars_b.img` in `raw/ground/` (links in `run.py`).
- **Walk** (`src/views/lab/planets/walk/`): rings of ground around the camera, each at twice the spacing of the last, shaped in the shader by the same curve the feet use. Haze by distance, loose-dust brightness (Lommel-Seeliger with a bright spot opposite the Sun), and ground that curves away with each world's radius. A step becomes a leap above a speed of sqrt(0.5 g L), the walk-to-run change seen in people.

- **Suit** (`suit/`): NASA's spacewalk suit, 343,000 triangles, taken apart. The cloth pieces are given more fabric than fits and settle against their seams in a small solver, which makes the creases. Colour, roughness, metal and shade are stored on each point, so there are no texture files; the weave, stitching, stripes and dust are drawn by the shader. Two sizes: 298,000 triangles for computers, 84,000 for phones.
- **Walking** (`walk/Astronaut.tsx`): no recorded animation. Each boot stays where it lands, tilts to the slope and peels off at the heel; the knees are solved from hip and ankle. Lean comes from speeding up and turning. On the Moon the time in the air follows from gravity.

- **Rover** (`walk/Rover.tsx`, Mercury and Venus): six wheels, each a spring and damper on the ground under it, with grip and air drag. Titan, the Moon and Mars are walked because a suited person could stand there; Venus and Mercury are driven.
- **Giant planets** (`gas.py`, `walk/Fly.tsx`, `walk/Clouds.tsx`): Jupiter's air is the Galileo probe's record. The other three start from the measured temperature at 1 bar and follow rising, cooling air downwards. The drone has weight, lift, drag and thrust; distances pass 27 times faster than real. Clouds are marched through in the shader and reused between frames.
- **Landing sites**: `meridiani` and `gusev` are made here for the Mars Landing game.

## Checked against

| Check | Known | Ours |
| --- | --- | --- |
| Drop in ultraviolet at the storm's worst (Guzewich 2019) | 97% | 97.1% |
| Time to a blister at 6 to 50 kW/m2 (Stoll and Chianta) | 1 to 20 s | within 30% |
| Speed of sound on Earth | 340 m/s | 340 m/s |
| Speed of sound on Mars (Perseverance) | 240 to 250 m/s | inside 236 to 256 m/s at 240 K |
| Depth of the Galileo probe at the end of its record | 131 km | 137 km |
| Titan air density against the gas law | 5.34 kg/m3 | within 6% |

## Limits

- Times awake are published values (9 to 11 s without pressure, 17 to 20 s breathing nitrogen), not calculated. The nitrogen figure was read through a secondary quotation of Ernsting 1963.
- The Venus burn time uses heat far above the range the burn model was checked on.
- Voice range and skin temperature are rough. The voice model has no measurement to check it against.
- Soviet Venera photos were not used because their licence is unclear.
