import type { Engine } from './engine.ts';

/** A stage as the physics sees it (kg, m, s). Same order as `Stage` in rocket.cpp. */
export interface RealStage {
  prop: number; spare: number; dry: number; engines: number; flow: number; isp: number; exitArea: number;
  tIn: number; inboard: number; tLow: number; low: number; rise: number; coast: number; skirt: number; tSkirt: number;
  length: number; radius: number; gimbal: number;
}
export interface Craft {
  payload: number; tower: number; tTower: number; nose: number; noseShape: number; fin: number; finRoot: number; finTip: number;
  strength: number; thickAir: number; orbit: number; azimuth: number; tilt: number; maxQ: number; side: number; /** Most g the engines are allowed to pull; 0 for no limit. */ maxG: number;
  stages: RealStage[];
  /** Why it could not even be launched, and by how much it misses. */ flaw?: Flaw; over?: number;
}
/** Engines that cannot run at sea level, engines that do not fit, walls that fold under the load, a body too slender to steer. */
export type Flaw = 'nozzle' | 'crowded' | 'buckled' | 'floppy';
export type End = 'orbit' | 'stuck' | 'crushed' | 'tumbled' | 'short' | Flaw;
export const isFlaw = (e: End): e is Flaw => e === 'nozzle' || e === 'crowded' || e === 'buckled' || e === 'floppy';
const ENDS: End[] = ['orbit', 'stuck', 'crushed', 'tumbled', 'short'];

export interface Launch {
  end: End;
  /** Speed still in the tanks at orbit, m/s; negative is what it lacked. */ margin: number;
  kick: number; time: number; height: number; left: number;
  maxQ: number; maxQTime: number; maxQHeight: number; mach1Time: number; mach1Height: number;
  gimbal: number; gimbalTime: number; bend: number; bendTime: number; hot: number; lift: number;
  gees: number[]; fastest: number[]; rows: number; stage: number; speed: number; mass: number;
}

const CRAFT = ['payload', 'tower', 'tTower', 'nose', 'noseShape', 'fin', 'finRoot', 'finTip', 'strength', 'thickAir', 'orbit', 'azimuth', 'tilt', 'maxQ', 'side', 'maxG'] as const;
const STAGE = ['prop', 'spare', 'dry', 'engines', 'flow', 'isp', 'exitArea', 'tIn', 'inboard', 'tLow', 'low', 'rise', 'coast', 'skirt', 'tSkirt', 'length', 'radius', 'gimbal'] as const;

/** One weather balloon: heights (m), temperature (K), pressure (Pa), wind toward the east and north (m/s). */
export interface Sky { z: number[]; T: number[]; p: number[]; e: number[]; n: number[] }

/** Launch in this air from now on; null is the standard, windless day. */
export function setSky({ call, f64 }: Engine, sky: Sky | null) {
  if (sky) {
    const table = f64(call.sky(), 5 * 40);
    [sky.z, sky.p.map(Math.log), sky.T, sky.e, sky.n].forEach((row, i) => table.set(row, i * 40));
  }
  call.setLevels(sky?.z.length ?? 0);
}

const NOWHERE: Launch = {
  end: 'stuck', margin: 0, kick: 0, time: 0, height: 0, left: 0, maxQ: 0, maxQTime: 0, maxQHeight: 0, mach1Time: 0, mach1Height: 0, gimbal: 0, gimbalTime: 0, bend: 0, bendTime: 0, hot: 0, lift: 0,
  gees: [0, 0, 0], fastest: [0, 0, 0], rows: 0, stage: 0, speed: 0, mass: 0,
};
export function launch({ call, f64 }: Engine, craft: Craft, kick = 0): Launch {
  if (craft.flaw) return { ...NOWHERE, end: craft.flaw, margin: -(craft.over ?? 1), mass: craft.payload };
  f64(call.craft(), 1 + CRAFT.length + 3 * STAGE.length).set([craft.stages.length, ...CRAFT.map((k) => craft[k]), ...craft.stages.flatMap((s) => STAGE.map((k) => s[k]))]);
  call.launch(kick);
  const o = [...f64(call.result(), 27)];
  return {
    end: ENDS[o[0]], margin: o[1], kick: o[2], time: o[3], height: o[4], left: o[5], maxQ: o[6], maxQTime: o[7], maxQHeight: o[8], mach1Time: o[9], mach1Height: o[10],
    gimbal: o[11], gimbalTime: o[12], bend: o[13], bendTime: o[14], hot: o[15], lift: o[16], gees: o.slice(17, 20), fastest: o.slice(20, 23), rows: o[23], stage: o[24], speed: o[25], mass: o[26],
  };
}

/** One second of flight. */
export interface Moment { t: number; height: number; range: number; speed: number; ground: number; mass: number; q: number; mach: number; gees: number; lean: number; gimbal: number; hot: number; stage: number }
const MOMENT = ['t', 'height', 'range', 'speed', 'ground', 'mass', 'q', 'mach', 'gees', 'lean', 'gimbal', 'hot', 'stage'] as const;

/** Second by second record of the last launch. */
export function flightPath({ call, f64 }: Engine, rows: number): Moment[] {
  const v = f64(call.path(), rows * MOMENT.length);
  return Array.from({ length: rows }, (_, i) => Object.fromEntries(MOMENT.map((k, j) => [k, v[i * MOMENT.length + j]])) as unknown as Moment);
}
