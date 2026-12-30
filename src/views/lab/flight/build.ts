import type { EngineId, RocketDesign } from './designs.ts';
import type { Craft, Flaw } from './launch.ts';
import { ENGINES, rocketLayout, type RocketLayout } from './shape.ts';

const MN = 1e6, G0 = 9.80665, SEA = 101325;
/** Newtons, seconds and kilograms, in space, from the makers' and NASA's data sheets. */
export const POWER: Record<EngineId, { label: string; fuel: string; thrust: number; isp: number; exitArea: number; mass: number; /** Runs at sea level. The wide nozzles of the others are made for thin air: down here the flow tears away from their walls. */ ground: boolean }> = {
  f1: { label: 'F-1', fuel: 'kerosene', thrust: 7.762 * MN, isp: 303.4, exitArea: 9.79, mass: 8391, ground: true },
  j2: { label: 'J-2', fuel: 'hydrogen', thrust: 1.0231 * MN, isp: 424, exitArea: 3.0, mass: 1579, ground: false },
  rs25: { label: 'RS-25', fuel: 'hydrogen', thrust: 2.2788 * MN, isp: 452, exitArea: 4.14, mass: 3527, ground: true },
  rl10: { label: 'RL10', fuel: 'hydrogen', thrust: 0.10182 * MN, isp: 449.7, exitArea: 1.646, mass: 191, ground: false },
};

/** Empty weight, fitted to Saturn V's three stages: kg per m² of tank wall, per meganewton of thrust, and per m² of the ring between stages. */
const WALL = 45.2, THRUST = 1395, RING = 52, SPARE = 0.01;
/** Saturn V's hardest real flight times NASA's usual 1.4 safety factor: Apollo 8's air pressure, and Apollo 9's sideways load in our simulation. */
export const LIMIT = { q: 37200 * 1.4, side: 5610 * 1.4, gimbal: (6 * Math.PI) / 180, gees: 4 };
const NOSE = { cone: 0, ogive: 1, blunt: 2 };

export const SATURN: RocketDesign = {
  diameter: 10.06, fin: 2.2, nose: 'cone', strength: 1, payload: 48,
  stages: [{ engine: 'f1', count: 5, propellant: 2107 }, { engine: 'j2', count: 5, propellant: 443 }, { engine: 'j2', count: 1, propellant: 107 }],
};

/** Saturn V's height, m: the length its sideways limit was set at. */
const TALL = 110.6;
/** The same wind bends a longer rocket harder, so it can take less of it. */
export const sideLimit = (d: RocketDesign) => LIMIT.side * d.strength * Math.min(1, TALL / rocketLayout(d).height);

/** Bending stiffness of aluminium, Pa, and its weight, kg/m³. */
const ALUMINIUM = 70e9, DENSE = 2700;
/**
 * What the body itself must stand before any wind. `squeeze`: hardest push down through the walls, N per metre round the body.
 * `sway`: how many times a second it bends back and forth, as a free beam. `cluster`: how far the engines reach against the room they have.
 */
export function frame(d: RocketDesign, layout: RocketLayout, stages: { prop: number; dry: number }[]) {
  const load = d.payload * 1000, above = (i: number) => load + stages.slice(i).reduce((s, x) => s + x.prop + x.dry, 0);
  let squeeze = 0, soft = 0, cluster = 0;
  stages.forEach((_, i) => {
    const at = layout.stages[i], r = at.diameter / 2, e = ENGINES[at.engine];
    for (let j = 0; j <= i; j++) {
      const end = above(j) - stages[j].prop, pull = Math.min(LIMIT.gees * G0, (d.stages[j].count * POWER[d.stages[j].engine].thrust) / end);
      squeeze = Math.max(squeeze, (pull * (i === j ? end : above(i))) / (Math.PI * at.diameter));
    }
    soft += at.length / (ALUMINIUM * Math.PI * r ** 3 * ((WALL * d.strength) / DENSE));
    cluster = Math.max(cluster, (Math.max(...at.engines.map(([x, y]) => Math.hypot(x, y))) + e.exit) / (i ? layout.stages[i - 1].diameter / 2 : r * SKIRT));
  });
  const long = layout.stages.reduce((s, x) => s + x.length, 0), all = layout.height;
  return { squeeze, cluster, sway: (22.37 / (2 * Math.PI)) * Math.sqrt(long / soft / ((above(0) / all) * all ** 4)) };
}
/** Saturn V's outer engines stand out past its body, under fairings. This is as far as we let any go. */
const SKIRT = 1.35;
/** Squeeze: Saturn V's own, by the sum above, times 1.4. Sway: steering answers about 0.15 times a second, and the body must bend well faster than that. Our own rule of thumb. */
export const FRAME = { squeeze: 0.98e6 * 1.4, sway: 0.4 };

function flawOf(d: RocketDesign, f: ReturnType<typeof frame>): { flaw?: Flaw; over: number } {
  if (!POWER[d.stages[0].engine].ground) return { flaw: 'nozzle', over: 9 };
  if (f.cluster > 1) return { flaw: 'crowded', over: f.cluster - 1 };
  if (f.squeeze > FRAME.squeeze * d.strength) return { flaw: 'buckled', over: f.squeeze / (FRAME.squeeze * d.strength) - 1 };
  if (f.sway < FRAME.sway) return { flaw: 'floppy', over: FRAME.sway / f.sway - 1 };
  return { over: 0 };
}

export function toCraft(d: RocketDesign): Craft {
  const layout = rocketLayout(d), last = d.stages.length - 1, r = layout.nose.diameter / 2, long = layout.nose.length;
  const stages = d.stages.map((s, i) => {
    const e = POWER[s.engine], at = layout.stages[i], prop = s.propellant * 1000, radius = at.diameter / 2;
    const wall = (2 * prop) / ENGINES[s.engine].density / radius;
    const fins = i === 0 && layout.fins ? 4 * layout.fins.out * (layout.fins.root + layout.fins.tip) / 2 * 60 : 0;
    return {
      prop, spare: prop * SPARE, dry: s.count * e.mass + (WALL * wall + RING * (i < last ? at.diameter ** 2 : 0)) * d.strength + (THRUST * s.count * e.thrust) / MN + fins,
      engines: s.count, flow: e.thrust / (e.isp * G0), isp: e.isp, exitArea: e.exitArea, tIn: -1, inboard: 0, tLow: -1, low: 1, rise: 0,
      coast: i ? 3 : 0, skirt: 0, tSkirt: 0, length: at.length, radius,
      // With several engines the middle one is fixed, as on Saturn V.
      gimbal: LIMIT.gimbal * (s.count > 4 ? (s.count - 1) / s.count : 1),
    };
  });
  const total = d.payload * 1000 + stages.reduce((sum, s) => sum + s.prop + s.dry, 0), first = d.stages[0], e = POWER[first.engine];
  const lift = (first.count * (e.thrust - e.exitArea * SEA)) / (total * G0);
  return {
    ...flawOf(d, frame(d, layout, stages)),
    payload: d.payload * 1000, tower: d.nose === 'cone' ? 4040 : Math.PI * 2 * r * long * 12, tTower: 198, nose: long, noseShape: NOSE[d.nose],
    fin: layout.fins?.out ?? 0, finRoot: layout.fins?.root ?? 0, finTip: layout.fins?.tip ?? 0, strength: d.strength, thickAir: 1,
    orbit: 195000, azimuth: Math.PI / 2, tilt: Math.min(20, Math.max(5, 2.5 / Math.max(0.1, lift - 1))), maxQ: LIMIT.q, side: sideLimit(d) / d.strength, maxG: LIMIT.gees, stages,
  };
}
