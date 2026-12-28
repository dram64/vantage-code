import type { Craft } from './launch.ts';

/** One Saturn V launch in lab/flight/apollo.json, in the units NASA printed: pounds, feet, seconds. */
export interface Flight {
  name: string; azimuth: number;
  s1: { dry: number; other: number; prop: number; used: number; thrust: number; inboard: number; end: number };
  inter1: number;
  s2: { dry: number; other: number; prop: number; used: number; thrust: number; endThrust: number; start: number; inboard: number | null; end: number };
  inter2: number;
  s3: { dry: number; other: number; prop: number; thrust: number; start: number };
  iu: number; tower: number; craft: number; orbitAlt: number;
  real: Record<'mach1' | 'mach1Alt' | 'maxq' | 'maxqAlt' | 'maxqPsf' | 'g1' | 'v1' | 'g2' | 'v2' | 'cutoff' | 's3used' | 'orbitSpeed', number>;
}

export const LB = 0.45359237, FT = 0.3048, PSF = 47.880259;
const F1 = { sea: 264.5, exit: 9.79 }, J2 = { two: 424.6, three: 428.7, exit: 3.0 };

/** The vehicle as it left the pad. Engine levels come from measured thrust; the rest is set so each stage burns the fuel it really burned. */
export function saturn(f: Flight, beforeLiftoff: number): Craft {
  const { s1, s2, s3 } = f;
  const each = s1.thrust / 5 / F1.sea, need = s1.used - beforeLiftoff, area = (t: number, k: number) => t + (k * t * t) / 2;
  const burn = (k: number) => each * (4 * area(s1.end, k) + area(s1.inboard, k));
  const rise = (need / burn(0) - 1) / ((burn(1e-3) / burn(0) - 1) / 1e-3);
  const full = s2.thrust / 5 / J2.two, T = s2.end - s2.start, tIn = s2.inboard === null ? -1 : s2.inboard - s2.start;
  const late = s2.inboard === null ? 5 : 4, low = s2.endThrust / late / (s2.thrust / 5);
  const extra = full * (4 * T + (tIn < 0 ? T : tIn)) - s2.used;
  const tLow = T - extra / (full * late * (1 - low));
  return {
    payload: (f.craft - f.tower + f.iu) * LB, tower: f.tower * LB, tTower: s2.start + 34, nose: 25, noseShape: 0, fin: 2.2, finRoot: 4.5, finTip: 2.2,
    strength: 1, thickAir: 1, orbit: f.orbitAlt * FT, azimuth: (f.azimuth * Math.PI) / 180, tilt: 13, maxQ: 1e9, side: 0, maxG: 0,
    stages: [
      { prop: (s1.prop - beforeLiftoff) * LB, spare: (s1.prop - s1.used) * LB, dry: (s1.dry + s1.other) * LB, engines: 5, flow: each * LB, isp: F1.sea * (1 + (101325 * F1.exit) / ((s1.thrust / 5) * LB * 9.80665)), exitArea: F1.exit, tIn: s1.inboard, inboard: 1, tLow: -1, low: 1, rise, coast: 0, skirt: 0, tSkirt: 0, length: 42.07, radius: 5.029, gimbal: 0.084 },
      { prop: s2.prop * LB, spare: (s2.prop - s2.used) * LB, dry: (s2.dry + s2.other + f.inter2) * LB, engines: 5, flow: full * LB, isp: J2.two, exitArea: J2.exit, tIn, inboard: 1, tLow, low, rise: 0, coast: s2.start - s1.end, skirt: f.inter1 * LB, tSkirt: 28.3, length: 24.84, radius: 5.029, gimbal: 0.084 },
      { prop: s3.prop * LB, spare: 0, dry: (s3.dry + s3.other) * LB, engines: 1, flow: (s3.thrust / J2.three) * LB, isp: J2.three, exitArea: J2.exit, tIn: -1, inboard: 0, tLow: -1, low: 1, rise: 0, coast: s3.start - s2.end, skirt: 0, tSkirt: 0, length: 18.8, radius: 3.302, gimbal: 0.084 },
    ],
  };
}
