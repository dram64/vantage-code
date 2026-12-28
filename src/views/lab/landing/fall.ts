import { interp, type Air, type Craft, type Model, type Path } from './flight.ts';

/** What the player is doing: falling behind the heat shield, hanging from the parachute, flying on rockets, or at rest. */
export type Phase = 'fall' | 'chute' | 'rockets' | 'down' | 'crash';
export type Ending = 'soft' | 'hard' | 'torn' | 'slope' | 'fast';

/** Limits the mission published for its parachute: push of the air in Pa, and speed as a multiple of sound. */
export const CHUTE_LIMIT = { push: 900, mach: 2.1 };
/** Our lander, close to InSight: mass without fuel and fuel in kg, engines in N, exhaust in m/s, drag area in m². */
export const LANDER = { mass: 365, fuel: 62, thrust: 3900, exhaust: 2210, drag: 3.6 };
/** Softer than this is safe, in m/s down and sideways, on ground no steeper than this slope. */
export const SAFE = { down: 4, side: 2.8, slope: 0.27 };
const LEAN = 0.42;

/** East, up and south in metres; up is measured from the middle of the map. */
export type Vec = [number, number, number];

export interface Fall {
  phase: Phase;
  at: Vec;
  v: Vec;
  /** Lean of the rocket craft east and south, in radians. */
  lean: [number, number];
  thrust: number;
  fuel: number;
  time: number;
  /** When the parachute opened. */
  opened: number;
  shieldOff: boolean;
  /** Strain on the parachute if it opened now, 1 being the published limit. */
  strain: number;
  /** Push of the air in Pa. */
  push: number;
  ending: Ending | null;
}

export interface Setting { model: Model; craft: Craft; air: Air; /** Which of the 160 sets of luck this try gets. */ luck: number; ground: number; gravity: number }
export interface Input { act: boolean; hold: boolean; east: number; south: number }

const pick = (a: ArrayLike<number>, model: Model, h: number) => {
  const x = Math.min(Math.max((h - model.heights[0]) / 500, 0), a.length - 1.001), i = Math.floor(x);
  return a[i] + (a[i + 1] - a[i]) * (x - i);
};

/** Moves the fall on by `dt` seconds: the same drag tables and errors as flight.ts. */
export function advance(f: Fall, s: Setting, input: Input, dt: number, floor: (x: number, z: number) => number) {
  const { model: m, craft, air, luck } = s, { k, errors: e } = m;
  const h = f.at[1] + s.ground;
  const rho = Math.exp(pick(air[0], m, h) + pick(e.rho[luck], m, h)), wind = pick(air[2], m, h) + e.wind[luck];
  const rel: Vec = [f.v[0] - wind, f.v[1], f.v[2]], speed = Math.max(Math.hypot(...rel), 0.01);
  const mach = speed / Math.sqrt(k.GAMMA * k.R * pick(air[1], m, h));
  f.push = 0.5 * rho * speed * speed;
  f.strain = Math.max(f.push / CHUTE_LIMIT.push, mach / CHUTE_LIMIT.mach);
  f.time += dt;

  if (input.act) {
    if (f.phase === 'fall') {
      f.phase = 'chute';
      f.opened = f.time;
      if (f.strain > 1) f.ending = 'torn';
    } else if (f.phase === 'chute' && f.shieldOff) f.phase = 'rockets';
  }
  if (f.phase === 'chute' && !f.shieldOff && f.time - f.opened > 20) f.shieldOff = true;

  let mass: number, cda: number;
  const push: Vec = [0, 0, 0];
  if (f.phase === 'rockets') {
    mass = LANDER.mass + f.fuel;
    cda = LANDER.drag;
    const want = f.fuel > 0 ? (input.hold ? 1 : 0.12) : 0;
    f.thrust += (want - f.thrust) * (1 - Math.exp(-dt * 7));
    f.lean[0] += (input.east * LEAN - f.lean[0]) * (1 - Math.exp(-dt * 3.2));
    f.lean[1] += (input.south * LEAN - f.lean[1]) * (1 - Math.exp(-dt * 3.2));
    const force = f.thrust * LANDER.thrust, up = Math.sqrt(Math.max(1 - Math.sin(f.lean[0]) ** 2 - Math.sin(f.lean[1]) ** 2, 0));
    push[0] = force * Math.sin(f.lean[0]);
    push[1] = force * up;
    push[2] = force * Math.sin(f.lean[1]);
    f.fuel = Math.max(f.fuel - (force / LANDER.exhaust) * dt, 0);
  } else {
    mass = craft.mass + e.mass[luck] - (f.shieldOff ? k.SHIELD : 0);
    const body = f.shieldOff ? interp(mach, m.back[0], m.back[1]) * e.back[luck] : interp(mach, m.mach[0], m.mach[1]) * (1 + (e.cd[luck] - 1) * 2);
    const open = f.phase === 'chute' ? Math.min((f.time - f.opened) / k.FILL, 1) ** 2 * (f.ending === 'torn' ? 0.04 : 1) : 0;
    cda = body * k.AREA + open * k.CHUTE * e.chute[luck];
  }
  // solved for the end of the step, so a parachute snapping open cannot throw it backwards
  const slow = 1 / (1 + (0.5 * rho * speed * cda * dt) / mass);
  f.v[0] = wind + rel[0] * slow + (push[0] / mass) * dt;
  // at this speed the ground curves away underneath, which takes a little off the fall
  f.v[1] = rel[1] * slow + (push[1] / mass - s.gravity + (f.v[0] ** 2 + f.v[2] ** 2) / k.RE) * dt;
  f.v[2] = rel[2] * slow + (push[2] / mass) * dt;
  f.at[0] += f.v[0] * dt;
  f.at[1] += f.v[1] * dt;
  f.at[2] += f.v[2] * dt;

  const [x, , z] = f.at, y = floor(x, z);
  if (f.at[1] > y) return;
  f.at[1] = y;
  const slope = Math.hypot(floor(x + 1.5, z) - floor(x - 1.5, z), floor(x, z + 1.5) - floor(x, z - 1.5)) / 3, down = -f.v[1], side = Math.hypot(f.v[0], f.v[2]);
  f.ending = f.ending === 'torn' ? 'torn' : f.phase !== 'rockets' || down > 8 || side > 6 ? 'fast' : down > SAFE.down || side > SAFE.side ? 'hard' : slope > SAFE.slope ? 'slope' : 'soft';
  f.phase = f.ending === 'soft' || f.ending === 'hard' ? 'down' : 'crash';
}

/** Where the flight starts: the real path of this try, `height` metres above the landing place, aimed to come down near the middle. */
export function begin(s: Setting, path: Path, heading: number, height: number): Fall {
  const i = Math.max(path.h.findIndex((z) => z - s.ground < height), 1), t = path.t[i] - path.t[i - 1];
  const along = (path.x[i] - path.x[i - 1]) / t, down = (path.h[i] - path.h[i - 1]) / t;
  const make = (x: number, z: number): Fall => ({
    phase: 'fall', at: [x, path.h[i] - s.ground, z], v: [along * Math.sin(heading), down, along * Math.cos(heading)], lean: [0, 0], thrust: 0, fuel: LANDER.fuel, time: 0, opened: 0, shieldOff: false, strain: 9, push: 0, ending: null,
  });
  const f = make(0, 0);
  while (f.phase === 'fall' || f.phase === 'chute') advance(f, s, { act: (f.phase === 'fall' && f.push < s.craft.q && f.time > 3 && f.strain < 1) || (f.shieldOff && f.at[1] < 900), hold: false, east: 0, south: 0 }, 0.05, () => 0);
  return make(-f.at[0] - f.v[0] * 9, -f.at[2] - f.v[2] * 9);
}
