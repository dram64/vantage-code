import type { Envelope } from './jetsim.ts';

/** `range`: metres flown over the ground, once `takeOff` has worked it out. */
export interface ClimbPoint { t: number; mach: number; height: number; speed: number; power: number; range?: number }
const G = 9.80665;
/** Speed of sound in the standard atmosphere, below 20 km. */
export const sound = (h: number) => Math.sqrt(1.4 * 287.05287 * Math.max(216.65, 288.15 - 0.0065 * h));

/** Speed the instruments show: what the same air pressure would mean at sea level. */
export function indicated(mach: number, height: number) {
  const p = height < 11000 ? (1 - 2.25577e-5 * height) ** 5.25588 : 0.22336 * Math.exp(-(height - 11000) / 6341.6);
  const qc = mach <= 1 ? (1 + 0.2 * mach * mach) ** 3.5 - 1 : (166.9216 * mach ** 7) / (7 * mach * mach - 1) ** 2.5 - 1;
  const x = qc * p; let m = Math.sqrt(5 * ((x + 1) ** (2 / 7) - 1));
  for (let i = 0; m > 1 && i < 12; i++) m = 0.881285 * Math.sqrt((x + 1) * (1 - 1 / (7 * m * m)) ** 2.5);
  return m * 340.294;
}

/**
 * The quickest way from take-off to top speed. Every cell of the envelope is a place the jet can be; a step costs the energy
 * gained over the spare power there. Dijkstra's search then finds the fastest route, dives included.
 */
export function quickestClimb({ mach, height, power, cols, rows }: Envelope): ClimbPoint[] {
  const at = (i: number) => { const h = height[(i / cols) | 0], m = mach[i % cols], v = m * sound(h); return { h, m, v, e: h + (v * v) / (2 * G) }; };
  let from = -1, to = -1;
  for (let c = 0; c < cols && from < 0; c++) if (power[c] > 0 && mach[c] >= 0.3) from = c;
  for (let i = 0; i < power.length; i++) if (power[i] > 6 && (to < 0 || mach[i % cols] >= mach[to % cols])) to = i;
  if (from < 0 || to < 0) return [];
  const best = new Float64Array(power.length).fill(Infinity), before = new Int32Array(power.length).fill(-1), done = new Uint8Array(power.length);
  best[from] = 0;
  for (;;) {
    let here = -1;
    for (let i = 0; i < best.length; i++) if (!done[i] && best[i] < Infinity && (here < 0 || best[i] < best[here])) here = i;
    if (here < 0 || here === to) break;
    done[here] = 1;
    const a = at(here), r = (here / cols) | 0, c = here % cols;
    for (let dr = -2; dr <= 2; dr++) for (let dc = -3; dc <= 3; dc++) {
      const nr = r + dr, nc = c + dc, next = nr * cols + nc;
      if ((!dr && !dc) || nr < 0 || nr >= rows || nc < 0 || nc >= cols || !(power[next] > 0)) continue;
      const b = at(next), spare = (power[here] + power[next]) / 2, tilt = Math.abs(b.h - a.h) / (0.7 * (a.v + b.v) / 2);
      const t = best[here] + Math.max((b.e - a.e) / spare, tilt, Math.abs(b.v - a.v) / (1.2 * G));
      if (t < best[next]) { best[next] = t; before[next] = here; }
    }
  }
  const out: ClimbPoint[] = [];
  for (let i = to; i >= 0; i = before[i]) { const p = at(i); out.unshift({ t: best[i], mach: p.m, height: p.h, speed: p.v, power: power[i] }); }
  return out[0]?.t === 0 ? out : [];
}

/** The same climb from a standstill: a run along the runway, lift-off, then up to where the climb begins. `at` is when the wheels leave the ground. */
export function takeOff(path: ClimbPoint[], run: number, liftOff: number): { path: ClimbPoint[]; at: number } {
  const roll = (2 * run) / liftOff, steps = 24, out: ClimbPoint[] = [], late = Math.max(0, path.findIndex((p) => p.speed >= liftOff)), first = path[late];
  for (let i = 0; i <= steps; i++) { const speed = (liftOff * i) / steps; out.push({ t: (roll * i) / steps, mach: speed / sound(0), height: 0, speed, power: first.power, range: (run * i * i) / (steps * steps) }); }
  const wait = roll + Math.max(0.1, ((first.speed ** 2 - liftOff ** 2) / (2 * G) + first.height) / first.power);
  let range = run, before = out[steps];
  for (const p of path.slice(late)) { const q = { ...p, t: p.t - first.t + wait }; range += ((before.speed + q.speed) / 2) * (q.t - before.t); out.push((before = { ...q, range })); }
  return { path: out, at: roll };
}

/** Brakes hold a jet back with about a third of its weight on dry concrete. */
const BRAKES = 0.35 * G;
/** A run that never reaches flying speed: full power for as long as the pilot can still stop, then the brakes, to a halt at the end of the runway. */
export function abortRun(run: number, liftOff: number, runway: number): ClimbPoint[] {
  const pull = liftOff ** 2 / (2 * run), far = (runway * BRAKES) / (pull + BRAKES), top = Math.sqrt(2 * pull * far), go = top / pull, stop = top / BRAKES, out: ClimbPoint[] = [];
  const add = (t: number, speed: number, range: number) => out.push({ t, mach: speed / sound(0), height: 0, speed, power: 0, range });
  for (let i = 0; i <= 24; i++) add((go * i) / 24, (top * i) / 24, far * (i / 24) ** 2);
  for (let i = 1; i <= 12; i++) { const k = 1 - i / 12; add(go + (stop * i) / 12, top * k, far + (runway - far) * (1 - k * k)); }
  return out;
}

/** Smoothly between the grid's steps. */
export function climbAt(path: ClimbPoint[], t: number): ClimbPoint {
  let i = path.findIndex((p) => p.t >= t);
  if (i < 0) return path[path.length - 1];
  i = Math.max(1, i);
  const a = path[i - 1], b = path[i], k = Math.min(1, Math.max(0, (t - a.t) / (b.t - a.t || 1))), mix = (x: number, y: number) => x + (y - x) * k;
  return { t, mach: mix(a.mach, b.mach), height: mix(a.height, b.height), speed: mix(a.speed, b.speed), power: mix(a.power, b.power), range: mix(a.range ?? 0, b.range ?? 0) };
}
