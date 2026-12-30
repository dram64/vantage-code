import { LIMIT, POWER, toCraft } from './build.ts';
import type { RocketDesign } from './designs.ts';
import type { Engine } from './engine.ts';
import { launch, setSky, type Craft, type Sky } from './launch.ts';

/** Heaviest payload that still reaches orbit, in tonnes; 0 if none does. */
export function capacity(engine: Engine, d: RocketDesign): number {
  let low = 0, high = 0, kick = 0;
  const reaches = (payload: number) => { const l = launch(engine, toCraft({ ...d, payload })); if (l.end === 'orbit') kick = l.kick; return l; };
  let step = Math.max(2, d.payload);
  for (let at = step, i = 0; i < 9; i++) {
    if (reaches(at).end === 'orbit') { low = at; at += step; step *= 1.6; } else { high = at; break; }
  }
  if (!high) return low;
  for (let i = 0; i < 9 && high - low > Math.max(0.1, high * 0.004); i++) { const mid = (low + high) / 2; if (reaches(mid).end === 'orbit') low = mid; else high = mid; }
  return kick ? low : 0;
}

export interface Knob { key: string; label: string; set: (d: RocketDesign) => RocketDesign }
/** One realistic step for every part of the design. */
export function knobs(d: RocketDesign): Knob[] {
  const names = d.stages.length === 1 ? ['the stage'] : ['the bottom stage', ...(d.stages.length === 3 ? ['the middle stage'] : []), 'the top stage'];
  const stage = (i: number, change: Partial<RocketDesign['stages'][0]>) => (x: RocketDesign) => ({ ...x, stages: x.stages.map((s, k) => (k === i ? { ...s, ...change } : s)) });
  return [
    ...d.stages.flatMap((s, i) => [
      { key: `count${i}`, label: `One more engine on ${names[i]}`, set: stage(i, { count: s.count + 1 }) },
      { key: `more${i}`, label: `10% more fuel in ${names[i]}`, set: stage(i, { propellant: s.propellant * 1.1 }) },
      { key: `less${i}`, label: `10% less fuel in ${names[i]}`, set: stage(i, { propellant: s.propellant * 0.9 }) },
    ]),
    { key: 'wide', label: 'A 10% wider body', set: (x) => ({ ...x, diameter: x.diameter * 1.1 }) },
    { key: 'slim', label: 'A 10% slimmer body', set: (x) => ({ ...x, diameter: x.diameter * 0.9 }) },
    { key: 'light', label: '10% thinner walls', set: (x) => ({ ...x, strength: x.strength * 0.9 }) },
    { key: 'strong', label: '10% thicker walls', set: (x) => ({ ...x, strength: x.strength * 1.1 }) },
    { key: 'fins', label: 'Half a meter more fin', set: (x) => ({ ...x, fin: x.fin + 0.5 }) },
  ];
}

const jitter = (random: () => number) => Math.sqrt(-2 * Math.log(1 - random())) * Math.cos(2 * Math.PI * random());
/** Small repeatable random numbers (mulberry32), so a design always gets the same 300 launches. */
export function dice(seed: number) {
  return () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

/** The same rocket as it might really turn out: engines, weights and drag each a little off. */
export function vary(craft: Craft, random: () => number): Craft {
  const drag = 1 + 0.03 * jitter(random);
  return {
    ...craft, thickAir: drag, maxQ: craft.maxQ * (1 + 0.05 * jitter(random)), side: craft.side * (1 + 0.05 * jitter(random)),
    stages: craft.stages.map((s) => ({ ...s, flow: s.flow * (1 + 0.007 * jitter(random)), isp: s.isp * (1 + 0.003 * jitter(random)), dry: s.dry * (1 + 0.01 * jitter(random)) })),
  };
}

export { LIMIT, POWER, launch, setSky };
export type { Sky };
