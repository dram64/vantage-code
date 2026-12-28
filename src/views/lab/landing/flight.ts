/**
 * The same flight model as lab/landing/sim.py, so the page can fly any day live.
 * Point mass, drag only, rotating Mars. Constants arrive with the results so both copies share them;
 * lab/landing/test_landing.py flies both and compares.
 */
export interface Craft {
  entry: number[]; // Mars-fixed position and velocity at 0 error: x y z vx vy vz
  steer: number[]; // change of velocity per degree of steeper entry
  mass: number;
  q: number;
  offset: number;
  ground: number;
}
export interface Model {
  k: Record<'MU' | 'J2' | 'OMEGA' | 'RE' | 'RP' | 'R' | 'GAMMA' | 'AREA' | 'SHIELD' | 'CHUTE' | 'FILL' | 'ROCKETS' | 'KN_RHO', number>;
  kn: number[][];
  mach: number[][];
  back: number[][];
  /** Heights above datum (m) at which the air is sent: every 1 km low down, 5 km higher up. */
  heights: number[];
  errors: { rho: ArrayLike<number>[]; wind: number[]; down: number[]; mass: number[]; cd: number[]; chute: number[]; back: number[] };
}
const FINE = 500; // m

/** One day's air every 500 m: log density, temperature, eastward wind. */
export type Air = [ArrayLike<number>, ArrayLike<number>, ArrayLike<number>];

/** One flight from just before the parachute to the rockets: time (s), height above datum (m), distance flown (m). */
export interface Path {
  t: number[];
  h: number[];
  x: number[];
  open: number;
  openT: number;
  end: number;
  fell: boolean;
  why: 'time' | 'speed' | '';
}

export function interp(x: number, xs: number[], ys: number[]) {
  if (x <= xs[0]) return ys[0];
  for (let i = 1; i < xs.length; i++) {
    if (x < xs[i]) return ys[i - 1] + ((ys[i] - ys[i - 1]) * (x - xs[i - 1])) / (xs[i] - xs[i - 1]);
  }
  return ys[ys.length - 1];
}

/** Values sent at the model's heights, sampled every 500 m as in the Python version. */
export function refine(m: Pick<Model, 'heights'>, v: number[]): Float64Array {
  const z = m.heights;
  return Float64Array.from({ length: (z[z.length - 1] - z[0]) / FINE + 1 }, (_, i) => interp(z[0] + i * FINE, z, v));
}

/** Prepare the model file once: the random air errors on the fine grid. */
export function prepare<M extends Model>(m: M): M {
  return { ...m, errors: { ...m.errors, rho: m.errors.rho.map((r) => refine(m, Array.from(r))) } };
}

export function flyOne(m: Model, c: Craft, air: Air, n: number, ground: number): Path {
  const { k, errors: e, heights } = m;
  const rhoErr = e.rho[n];
  const down = e.down[n];
  let y = c.entry.map((v, i) => (i < 3 ? v : v + c.steer[i - 3] * down));
  let mass = c.mass + e.mass[n];
  const cd = e.cd[n];
  const target = c.q / (2 * cd - 1);
  let t = 0;
  let open = Infinity;
  let phase = 0;
  let peak = 0;

  const height = (p: number[]) => {
    const r = Math.hypot(p[0], p[1], p[2]);
    return [r - k.RE * (1 - (1 - k.RP / k.RE) * (p[2] / r) ** 2) - c.offset, r];
  };
  const flow = (p: number[], at: number) => {
    const [h, r] = height(p);
    const x = Math.min(Math.max((h - heights[0]) / FINE, 0), air[0].length - 1.001);
    const i = Math.floor(x);
    const f = x - i;
    const pick = (a: ArrayLike<number>) => a[i] * (1 - f) + a[i + 1] * f;
    const rho = Math.exp(pick(air[0]) + pick(rhoErr));
    const wind = pick(air[2]) + e.wind[n];
    const rxy = Math.hypot(p[0], p[1]);
    const rel = [p[3] + (wind * p[1]) / rxy, p[4] - (wind * p[0]) / rxy, p[5]];
    const v = Math.hypot(rel[0], rel[1], rel[2]);
    const mach = v / Math.sqrt(k.GAMMA * k.R * pick(air[1]));
    let body: number;
    if (phase < 2) {
      const kn = Math.log10(k.KN_RHO / rho);
      const more = 1 + Math.min(Math.max((10 - mach) / 5, 0), 1);
      body = (kn > -4 ? interp(kn, m.kn[0], m.kn[1]) : interp(mach, m.mach[0], m.mach[1])) * (1 + (cd - 1) * more);
    } else body = interp(mach, m.back[0], m.back[1]) * e.back[n];
    const cda = body * k.AREA + (phase > 0 && at >= open + k.FILL - 1e-9 ? k.CHUTE * e.chute[n] : 0);
    const q = 0.5 * rho * v * v;
    return { h, r, v, q, dec: (q * cda) / mass, rel };
  };
  const rate = (p: number[], at: number) => {
    const { r, v, dec, rel } = flow(p, at);
    const s = 1.5 * k.J2 * (k.RE / r) ** 2;
    const g = -k.MU / r ** 3;
    const five = 5 * (p[2] / r) ** 2;
    const w = k.OMEGA;
    return [p[3], p[4], p[5],
      g * p[0] * (1 + s * (1 - five)) + w * w * p[0] + 2 * w * p[4] - (dec * rel[0]) / v,
      g * p[1] * (1 + s * (1 - five)) + w * w * p[1] - 2 * w * p[3] - (dec * rel[1]) / v,
      g * p[2] * (1 + s * (3 - five)) - (dec * rel[2]) / v];
  };
  const add = (a: number[], b: number[], f: number) => a.map((v, i) => v + b[i] * f);

  const start = c.entry;
  const r0 = Math.hypot(start[0], start[1], start[2]);
  const along = (p: number[]) => {
    const r = Math.hypot(p[0], p[1], p[2]);
    return k.RE * Math.acos(Math.min(1, (p[0] * start[0] + p[1] * start[1] + p[2] * start[2]) / (r * r0)));
  };
  const path: Path = { t: [], h: [], x: [], open: 0, openT: 0, end: 0, fell: false, why: '' };
  let last: { y: number[]; q: number; rate: number[]; h: number; v: number; t: number } | null = null;
  for (let step = 0; step < 900; step++) {
    let s = flow(y, t);
    let opened = false;
    if (last && phase === 0 && s.q < target && peak > target) {
      const f = (last.q - target) / (last.q - s.q);
      const b = rate(y, t);
      const a = last;
      y = y.map((v, i) => (2 * f ** 3 - 3 * f ** 2 + 1) * a.y[i] + (f ** 3 - 2 * f ** 2 + f) * a.rate[i] + (3 * f ** 2 - 2 * f ** 3) * v + (f ** 3 - f ** 2) * b[i]);
      t -= 1 - f;
      phase = 1;
      open = t;
      opened = true;
      s = flow(y, t);
    }
    if (phase === 1 && t - open > 20 - 1e-6) {
      mass -= k.SHIELD;
      phase = 2;
    }
    peak = Math.max(peak, s.q);
    if (s.h < 30000) {
      if (opened) path.open = path.t.length;
      const stop = s.h < ground + k.ROCKETS && last;
      const f = stop && last ? (last.h - ground - k.ROCKETS) / (last.h - s.h) : 1;
      const px = along(y);
      const n0 = path.x.length - 1;
      path.t.push(stop && last ? last.t + f * (t - last.t) : t);
      path.h.push(stop ? ground + k.ROCKETS : s.h);
      path.x.push(stop && n0 >= 0 ? path.x[n0] + f * (px - path.x[n0]) : px);
      if (stop && last) {
        const speed = last.v + f * (s.v - last.v);
        path.openT = open;
        path.end = path.t[path.t.length - 1];
        const short = !(path.end - open >= 57);
        path.why = short ? 'time' : speed > 93 ? 'speed' : '';
        path.fell = path.why !== '';
        return path;
      }
    }
    const k1 = rate(y, t);
    last = { y, q: s.q, rate: k1, h: s.h, v: s.v, t };
    const k2 = rate(add(y, k1, 0.5), t);
    const k3 = rate(add(y, k2, 0.5), t);
    const k4 = rate(add(y, k3, 1), t);
    y = y.map((v, i) => v + (k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]) / 6);
    t += 1;
  }
  return path;
}
