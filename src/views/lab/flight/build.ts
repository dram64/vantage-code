import type { EngineId, RocketDesign } from './designs.ts';
import type { Craft } from './launch.ts';
import { ENGINES, rocketLayout } from './shape.ts';

const MN = 1e6, G0 = 9.80665, SEA = 101325;
/** Newtons, seconds and kilograms, in space, from the makers' and NASA's data sheets. */
export const POWER: Record<EngineId, { label: string; fuel: string; thrust: number; isp: number; exitArea: number; mass: number }> = {
  f1: { label: 'F-1', fuel: 'kerosene', thrust: 7.762 * MN, isp: 303.4, exitArea: 9.79, mass: 8391 },
  j2: { label: 'J-2', fuel: 'hydrogen', thrust: 1.0231 * MN, isp: 424, exitArea: 3.0, mass: 1579 },
  rs25: { label: 'RS-25', fuel: 'hydrogen', thrust: 2.2788 * MN, isp: 452, exitArea: 4.14, mass: 3527 },
  rl10: { label: 'RL10', fuel: 'hydrogen', thrust: 0.10182 * MN, isp: 449.7, exitArea: 1.646, mass: 191 },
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
    payload: d.payload * 1000, tower: d.nose === 'cone' ? 4040 : Math.PI * 2 * r * long * 12, tTower: 198, nose: long, noseShape: NOSE[d.nose],
    fin: layout.fins?.out ?? 0, finRoot: layout.fins?.root ?? 0, finTip: layout.fins?.tip ?? 0, strength: d.strength, thickAir: 1,
    orbit: 195000, azimuth: Math.PI / 2, tilt: Math.min(20, Math.max(5, 2.5 / Math.max(0.1, lift - 1))), maxQ: LIMIT.q, side: LIMIT.side, maxG: LIMIT.gees, stages,
  };
}
