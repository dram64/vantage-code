import type { EngineId, JetDesign, RocketDesign } from './designs';

/** Everything here is in metres. Rockets stand on y = 0 (the nozzle exits); jets are measured from the nose along x. */
export interface EngineShape { /** Gimbal to nozzle exit. */ length: number; /** Radius of the nozzle exit. */ exit: number; /** Radius of the throat. */ throat: number; fuel: 'kerosene' | 'hydrogen'; /** Fuel and oxygen together, kg/m³. */ density: number }
export const ENGINES: Record<EngineId, EngineShape> = {
  f1: { length: 5.7, exit: 1.88, throat: 0.445, fuel: 'kerosene', density: 1030 },
  j2: { length: 3.38, exit: 1.02, throat: 0.187, fuel: 'hydrogen', density: 360 },
  rs25: { length: 4.24, exit: 1.15, throat: 0.131, fuel: 'hydrogen', density: 360 },
  rl10: { length: 2.2, exit: 0.73, throat: 0.076, fuel: 'hydrogen', density: 360 },
};

export type SectionKind = 'interstage' | 'aft' | 'tank' | 'intertank' | 'forward' | 'ring' | 'adapter' | 'service' | 'capsule' | 'tower' | 'fairing' | 'tip';
/** A slice of the outside, from y0 up to y1. `stage` is -1 for what sits above the last stage. */
export interface Section { kind: SectionKind; stage: number; y0: number; y1: number; r0: number; r1: number }
export interface StageLayout {
  engine: EngineId; count: number;
  /** Nozzle exits and top. */ y0: number; y1: number;
  length: number; diameter: number;
  /** Bottom and top of the tanks, and the middle of the propellant when full. */ tank: [number, number]; centre: number;
  /** Bottom of the closed body, where the engines come out once the stage flies on its own. */ base: number;
  /** Where each engine stands, from the axis. */ engines: [number, number][];
}
export interface FinLayout { out: number; root: number; tip: number; lean: number; y0: number; radius: number }
export interface RocketLayout {
  stages: StageLayout[]; sections: Section[];
  nose: { y0: number; length: number; diameter: number };
  fins: FinLayout | null;
  height: number; diameter: number;
  /** Middle of the side area, fins included: about where a side wind pushes. */ sideCentre: number;
}
export interface ProfilePoint { x: number; r: number }

const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));
const mix = (a: number, b: number, t: number) => a + (b - a) * t;
const smooth = (a: number, b: number, v: number) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

/** One in the middle, the rest in rings around it. */
function engineRings(count: number, exit: number, radius: number): [number, number][] {
  const n = Math.max(1, Math.round(count)), at: [number, number][] = [];
  const ring = (k: number, r: number, turn: number) => { for (let i = 0; i < k; i++) { const a = turn + (i / k) * Math.PI * 2; at.push([Math.cos(a) * r, Math.sin(a) * r]); } };
  const need = (k: number, inner: number) => Math.max((exit * 1.1) / Math.sin(Math.PI / Math.max(2, k)), inner);
  if (n === 1) return [[0, 0]];
  if (n <= 4) { ring(n, Math.max(need(n, 0), radius * 0.45), n === 4 ? Math.PI / 4 : 0); return at; }
  if (n <= 9) { at.push([0, 0]); ring(n - 1, Math.max(need(n - 1, exit * 2.4), radius * 0.53), n === 5 ? Math.PI / 4 : 0); return at; }
  const outer = Math.ceil((n - 1) * 0.68), inner = n - 1 - outer, r1 = need(inner, exit * 2.2);
  at.push([0, 0]); ring(inner, r1, 0); ring(outer, Math.max(need(outer, r1 + exit * 2.2), radius * 0.8), 0);
  return at;
}

export function rocketLayout(d: RocketDesign): RocketLayout {
  const stages: StageLayout[] = [], sections: Section[] = [];
  let y = 0, below = d.diameter;
  d.stages.forEach((s, i) => {
    const e = ENGINES[s.engine], kerosene = e.fuel === 'kerosene', volume = (s.propellant * 1000) / e.density;
    // An upper stage stays as wide as the one below unless its tanks would come out squatter than 1.32 diameters.
    const dia = i ? clamp(Math.cbrt((4 * volume) / (Math.PI * 1.32)), below * 0.4, below) : d.diameter, r = dia / 2;
    const tank = volume / (Math.PI * r * r), length = tank + (kerosene ? 1 : 0.7) * dia + e.length, engines = engineRings(s.count, e.exit, r);
    const top = y + e.length, add = (kind: SectionKind, y0: number, y1: number, r0 = r, r1 = r) => sections.push({ kind, stage: i, y0, y1, r0, r1 });
    const aft = top + (kerosene ? 0.3 : 0.22) * dia, base = y + e.length * 0.55;
    const reach = Math.max(...engines.map(([a, b]) => Math.hypot(a, b))) + e.exit * 0.55;
    if (i) add('interstage', y, aft, below / 2, r);
    else add('aft', base, aft, engines.length > 5 ? Math.max(r, reach) : r, r);
    let tanks: [number, number];
    if (kerosene) {
      const mid = aft + tank * 0.39, up = mid + 0.32 * dia;
      add('tank', aft, mid); add('intertank', mid, up); add('tank', up, up + tank * 0.61);
      tanks = [aft, up + tank * 0.61];
    } else { add('tank', aft, aft + tank); tanks = [aft, aft + tank]; }
    add('forward', tanks[1], y + length);
    stages.push({ engine: s.engine, count: engines.length, y0: y, y1: y + length, length, diameter: dia, tank: tanks, centre: (tanks[0] + tanks[1]) / 2, base, engines });
    y += length; below = dia;
  });

  const y0 = y, r = below / 2, add = (kind: SectionKind, len: number, r0: number, r1: number) => { sections.push({ kind, stage: -1, y0: y, y1: y + len, r0, r1 }); y += len; };
  if (d.nose === 'cone') {
    const cap = Math.min(below * 0.59, 4.2) / 2;
    add('ring', below * 0.14, r, r);
    add('adapter', below * 1.29 * clamp((d.payload / 130) ** 0.15, 0.8, 1.15), r, cap);
    add('service', cap * 2.3, cap, cap);
    add('capsule', cap * 1.8, cap, cap * 0.2);
    add('tower', cap * 4.4, cap * 0.2, cap * 0.16);
  } else {
    // Room for the payload at 150 kg/m³, then the nose itself.
    const bay = clamp((d.payload * 1000) / 150 / (Math.PI * r * r), below * 0.35, below * 1.8);
    add('ring', below * 0.1, r, r);
    add('fairing', bay, r, r);
    add('tip', below * (d.nose === 'ogive' ? 1.75 : 0.72), r, 0);
  }

  let fins: FinLayout | null = null;
  if (d.fin > 0.05) {
    const root = Math.min(d.fin * 1.25 + d.diameter * 0.12, stages[0].length * 0.4);
    fins = { out: d.fin, root, tip: root * 0.5, lean: root * 0.42, y0: stages[0].base, radius: d.diameter / 2 };
  }
  let area = 0, moment = 0;
  for (const s of sections) { const a = (s.r0 + s.r1) * (s.y1 - s.y0); area += a; moment += (a * (s.y0 + s.y1)) / 2; }
  if (fins) { const a = (fins.root + fins.tip) * fins.out; area += a; moment += a * (fins.y0 + fins.root * 0.45); }
  return { stages, sections, nose: { y0, length: y - y0, diameter: below }, fins, height: y, diameter: d.diameter, sideCentre: moment / area };
}

/** Radius of a section at t (0 bottom, 1 top): only the capsule and nose tips are curved. */
export function sectionRadius(s: Section, t: number, nose: RocketDesign['nose']): number {
  if (s.kind === 'interstage') return mix(s.r0, s.r1, clamp((t - 0.04) / 0.92, 0, 1));
  if (s.kind === 'tower') return s.r1 * (t < 0.42 ? 0.8 : t < 0.93 ? 1 : Math.sqrt(Math.max(0, 1 - ((t - 0.93) / 0.07) ** 2)));
  if (s.kind === 'capsule') return mix(s.r0, s.r1, t < 0.06 ? 0 : (t - 0.06) / 0.94);
  if (s.kind !== 'tip') return mix(s.r0, s.r1, t);
  if (nose === 'ogive') { const l = (s.y1 - s.y0) / s.r0, rho = (1 + l * l) / 2; return s.r0 * Math.max(0, Math.sqrt(Math.max(0, rho * rho - (t * l) ** 2)) + 1 - rho); }
  return s.r0 * Math.pow(Math.max(0, 1 - t ** 2.1), 0.56);
}

export function rocketProfile(d: RocketDesign): ProfilePoint[] {
  const l = rocketLayout(d), out: ProfilePoint[] = [];
  for (const s of [...l.sections].reverse()) {
    const n = s.kind === 'tip' ? 28 : s.kind === 'tower' || s.kind === 'capsule' ? 12 : 4;
    for (let i = 0; i <= n; i++) {
      const x = l.height - mix(s.y1, s.y0, i / n), r = sectionRadius(s, 1 - i / n, d.nose), last = out[out.length - 1];
      if (last && x - last.x < 1e-6 && Math.abs(r - last.r) < 1e-6) continue;
      out.push({ x, r });
    }
  }
  return out;
}

/* ---------- jet ---------- */

/** A flat surface seen from above (or, for fins, from the side): `at` is how far out it starts, x is from the nose. */
export interface Surface { at: number; semi: number; root: number; tip: number; x: number; lean: number; thick: number }
export interface JetLayout {
  length: number; half: number;
  /** Half width of the body at the cockpit. */ fore: number;
  wing: Surface;
  /** Where the slim root extension starts, and how far out it meets the wing. */ strake: { x: number; out: number };
  tail: Surface; fin: Surface; fins: 1 | 2; /** Radians each fin leans outward. */ cant: number;
  canopy: { x0: number; x1: number; half: number; rise: number };
  /** Nozzles: outer radius, length, side offset of each. */ nozzle: { r: number; length: number; at: number[] };
  intake: { x: number; x1: number; half: number; top: number; bottom: number; at: number[] };
  /** Centre line of the body above the ground when parked. */ stand: number;
  /** Highest point above the centre line. */ top: number;
  /** Half width, height above and below the centre line. */ body: (x: number) => BodyShape;
  /** Half thickness of the wing at a point, blend into the body included. */ wingHalf: (x: number, y: number) => number;
  wingFront: (y: number) => number; wingBack: (y: number) => number;
}
export interface BodyShape { a: number; up: number; down: number; nu: number; nd: number; /** 0..1: how far the round engine housings have taken over. */ rear: number }

/** Smooth curve through points, without overshoot. */
function curve(p: [number, number][]): (x: number) => number {
  const n = p.length, d = p.slice(1).map((q, i) => (q[1] - p[i][1]) / Math.max(1e-6, q[0] - p[i][0]));
  const m = p.map((_, i) => (i === 0 ? d[0] : i === n - 1 ? d[n - 2] : d[i - 1] * d[i] <= 0 ? 0 : (2 * d[i - 1] * d[i]) / (d[i - 1] + d[i])));
  return (x) => {
    if (x <= p[0][0]) return p[0][1];
    if (x >= p[n - 1][0]) return p[n - 1][1];
    let i = 0; while (x > p[i + 1][0]) i++;
    const h = p[i + 1][0] - p[i][0], t = (x - p[i][0]) / h, t2 = t * t, t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * p[i][1] + (t3 - 2 * t2 + t) * h * m[i] + (3 * t2 - 2 * t3) * p[i + 1][1] + (t3 - t2) * h * m[i + 1];
  };
}

/** Half thickness of a fast wing section, 0..1 along it, as a share of its greatest half thickness. */
export const foil = (t: number) => { const u = clamp(t, 0, 1); return u < 0.42 ? Math.pow(Math.sin((u / 0.42) * Math.PI * 0.5), 0.72) : 1 - 0.97 * Math.pow((u - 0.42) / 0.58, 1.7); };

export function jetLayout(d: JetDesign): JetLayout {
  const L = d.length, half = d.width / 2, twin = d.engines === 2;
  const r = clamp(0.56 * Math.sqrt(d.thrust / 106), 0.28, half * (twin ? 0.47 : 0.8)), nl = r * 1.75, end = L - nl, side = twin ? Math.max(r * 1.03, half - r * 1.08) : 0;
  const fore = twin ? clamp(half * 0.5, 0.56, 0.9) : clamp(half * 0.76, 0.5, 0.85);

  const taper = 0.23, b = d.span / 2, root = (2 * d.wing) / (d.span * (1 + taper)), tan = Math.tan((d.sweep * Math.PI) / 180);
  const mac = ((2 / 3) * root * (1 + taper + taper * taper)) / (1 + taper), out = (b * (1 + 2 * taper)) / (3 * (1 + taper));
  const wx = clamp(L * 0.565 - mac / 4 - out * tan, L * 0.2, L * 0.62);
  const wing: Surface = { at: 0, semi: b, root, tip: root * taper, x: wx, lean: b * tan, thick: d.thick };

  const cl = clamp(L * 0.25, 2.6, 3.7), canopy = { x0: L * 0.175, x1: L * 0.175 + cl, half: Math.min(0.46, fore * 0.8), rise: 0.6 };
  const hump = twin ? 0.98 : 0.94, deck = twin ? 0.46 : 0.42, belly = twin ? Math.max(0.72, r * 1.15) : clamp(half * 1.55, 0.95, 1.6), rear = r * 1.1;
  const lip = canopy.x0 + cl * 0.5, joined = Math.min(lip + L * 0.24, end - 1.2);

  const a = curve([[0, 0.012], [L * 0.02, fore * 0.17], [L * 0.07, fore * 0.47], [L * 0.13, fore * 0.76], [L * 0.2, fore * 0.96], [L * 0.27, fore], ...(twin ? [[lip + L * 0.06, fore * 1.06] as [number, number]] : []), [joined - L * 0.02, half], [mix(joined, end, 0.6), half], [end, twin ? side + rear : Math.max(rear, half * 0.92)]]);
  const up = curve([[0, 0.0], [L * 0.02, 0.055], [L * 0.07, 0.17], [L * 0.13, 0.3], [canopy.x0, deck * 0.92], [canopy.x0 + cl * 0.55, deck + 0.06], [canopy.x1 - 0.1, hump], [canopy.x1 + L * 0.06, hump + 0.02], [mix(canopy.x1, end, 0.6), mix(hump, rear, 0.45)], [end, rear]]);
  const down = curve([[0, 0.024], [L * 0.02, 0.13], [L * 0.07, 0.3], [L * 0.13, 0.42], [L * 0.2, 0.5], [lip + L * 0.05, twin ? 0.56 : 0.52], [joined, belly], [mix(joined, end, 0.5), belly * 0.97], [end, rear]]);
  const nu = curve([[0, 2], [canopy.x0, 2.1], [canopy.x1, twin ? 1.75 : 1.6], [mix(canopy.x1, end, 0.5), twin ? 2.4 : 1.7], [end, 2]]);
  const nd = curve([[0, 2], [L * 0.2, 2.2], [joined, twin ? 3.6 : 2.7], [mix(joined, end, 0.6), twin ? 3 : 2.3], [end, 2]]);
  const body = (x: number): BodyShape => ({ a: a(x), up: up(x), down: down(x), nu: nu(x), nd: nd(x), rear: smooth(mix(joined, end, 0.35), end - 0.1, x) });

  const inner = twin ? half * 0.96 : fore * 0.92, strakeOut = clamp(b * 0.36, half * 0.98 + 0.1, half + 0.95), strakeX = clamp(twin ? lip + 0.55 : canopy.x0 + cl * 0.42, 0, wx + strakeOut * tan - 0.4), meet = wx + strakeOut * tan;
  const wingFront = (y: number) => {
    const w = wx + y * tan;
    if (y >= strakeOut) return w;
    const q = clamp((strakeOut - y) / (strakeOut - inner), 0, 1);
    return Math.min(w, mix(meet, strakeX, 1 - Math.pow(1 - q ** 1.5, 0.62)));
  };
  const wingBack = (y: number) => wx + root + y * (tan - (root * (1 - taper)) / b);
  const wingHalf = (x: number, y: number) => {
    const lead = wx + y * tan, chord = wingBack(y) - lead, edge = x - wingFront(y);
    const main = x > lead ? (foil((x - lead) / chord) * d.thick * chord) / 2 : 0, ramp = Math.min(edge * 0.07, 0.055) * smooth(0, 0.35 * chord, wingBack(y) - x);
    const blend = 0.2 * Math.exp(-Math.max(0, y - a(x)) / 0.13) * smooth(0, 1.6, edge) * smooth(-0.1, 1, wingBack(y) - x);
    return Math.hypot(Math.max(main, y < strakeOut + 0.3 ? ramp : 0), blend) + 0.004;
  };

  const surface = (area: number, aspect: number, tap: number, sweep: number, thick: number, at: number, back: number): Surface => {
    const semi = Math.sqrt(area * aspect), c = (2 * area) / (semi * (1 + tap));
    return { at, semi, root: c, tip: c * tap, x: back - c, lean: semi * Math.tan((sweep * Math.PI) / 180), thick };
  };
  const tailArea = (d.tail * d.wing) / 2, ts = clamp(d.sweep, 25, 58);
  const tail = surface(tailArea, 0.86, 0.3, ts, 0.04, half * 0.9, L - nl * 0.42);
  const fins = twin ? 2 : 1, fin = surface((d.tail * d.wing * 0.86) / fins, twin ? 0.86 : 0.98, 0.36, clamp(d.sweep + 5, 35, 58), 0.05, twin ? 0.42 * r : up(end - 1) * 0.62, end - r * 0.25);

  const wide = twin ? (half - fore) / 2 - 0.02 : half * 0.8;
  const intake = { x: lip, x1: joined + L * 0.02, half: wide, top: twin ? 0.34 : -0.62, bottom: -belly, at: twin ? [-(half - wide), half - wide] : [0] };
  const cant = twin ? 0.38 : 0;
  return {
    length: L, half, fore, wing, strake: { x: strakeX, out: strakeOut }, tail, fin, fins, cant, canopy, intake,
    nozzle: { r, length: nl, at: twin ? [-side, side] : [0] },
    stand: belly + 0.92, top: Math.max(fin.at + fin.semi * Math.cos(cant), hump + canopy.rise), body, wingHalf, wingFront, wingBack,
  };
}

/** Distance from the centre line to the skin at an angle (0 = to the side, a quarter turn = straight up). */
export function bodyRadius(b: BodyShape, l: JetLayout, angle: number): number {
  const c = Math.abs(Math.cos(angle)), s = Math.sin(angle), n = s > 0 ? b.nu : b.nd, h = s > 0 ? b.up : b.down;
  if (b.rear === 0) return Math.pow(Math.pow(c / b.a, n) + Math.pow(Math.abs(s) / h, n), -1 / n);
  // The housings: a round one per engine, with a flat shelf between and beside them that carries the tail.
  const R = l.nozzle.r * 1.1, off = Math.abs(l.nozzle.at[0]), hull = Math.pow(Math.pow(c / b.a, n) + Math.pow(Math.abs(s) / h, n), -1 / n);
  const in2 = R * R - (off * s) ** 2, pipe = in2 > 0 ? off * c + Math.sqrt(in2) : 0, sw = off ? off : b.a, shelf = Math.pow((c / sw) ** 2.6 + Math.pow(Math.abs(s) / (off ? R * 0.62 : R * 0.3), 2.6), -1 / 2.6);
  return mix(hull, Math.pow(pipe ** 14 + shelf ** 14, 1 / 14), b.rear);
}

const chordAt = (s: Surface, y: number) => mix(s.root, s.tip, y / s.semi);
/** Cross-section area of one flat surface at a distance from the nose. */
function slice(s: Surface, x: number): number {
  let sum = 0;
  for (let i = 0; i < 16; i++) { const y = ((i + 0.5) / 16) * s.semi, c = chordAt(s, y), t = (x - s.x - (s.lean * y) / s.semi) / c; if (t > 0 && t < 1) sum += foil(t) * s.thick * c; }
  return (sum * s.semi) / 16;
}

/** The round body with the same cross-section area as the whole aircraft at every point. */
export function jetProfile(d: JetDesign): ProfilePoint[] {
  const l = jetLayout(d), n = 120, area: number[] = [], end = l.length - l.nozzle.length;
  for (let i = 0; i <= n; i++) {
    const x = (i / n) * l.length;
    let sum = 0;
    if (x <= end) {
      const b = l.body(x);
      for (let k = 0; k < 48; k++) sum += (bodyRadius(b, l, ((k + 0.5) / 48) * Math.PI * 2) ** 2 * Math.PI) / 48;
      const c = (x - l.canopy.x0) / (l.canopy.x1 - l.canopy.x0);
      if (c > 0 && c < 1) sum += l.canopy.half * l.canopy.rise * 1.4 * Math.sin(Math.PI * c);
      for (let k = 0; k < 24; k++) {
        const y = b.a + ((k + 0.5) / 24) * (l.wing.semi - b.a);
        if (x > l.wingFront(y) && x < l.wingBack(y)) sum += (4 * l.wingHalf(x, y) * (l.wing.semi - b.a)) / 24;
      }
      const q = l.intake;
      if (x > q.x && x < q.x1) sum += q.at.length * 2 * q.half * (q.top - q.bottom) * 0.85 * (1 - smooth(q.x, q.x1, x));
    } else sum = l.nozzle.at.length * Math.PI * (l.nozzle.r * mix(1.06, 0.8, (x - end) / l.nozzle.length)) ** 2;
    area.push(sum + 2 * slice(l.tail, x) + l.fins * slice(l.fin, x));
  }
  let a = area;
  for (let pass = 0; pass < 3; pass++) a = a.map((v, i) => (i === 0 || i === n ? v : (a[i - 1] + 2 * v + a[i + 1]) / 4));
  return a.map((v, i) => ({ x: (i / n) * l.length, r: Math.sqrt(v / Math.PI) }));
}

/** Outlines seen from above, right-hand side, as [distance from nose, distance from centre line]. */
export function jetPlanform(d: JetDesign): { body: [number, number][]; wing: [number, number][]; tail: [number, number][] } {
  const l = jetLayout(d), t = l.tail, ys = Array.from({ length: 13 }, (_, i) => mix(l.fore * 0.92, l.strake.out, i / 12));
  return {
    body: Array.from({ length: 41 }, (_, i) => { const x = (i / 40) * l.length, e = l.length - l.nozzle.length; return [x, x <= e ? l.body(x).a : Math.max(...l.nozzle.at) + l.nozzle.r]; }),
    wing: [...ys.map((y): [number, number] => [l.wingFront(y), y]), [l.wingFront(l.wing.semi), l.wing.semi], [l.wingBack(l.wing.semi), l.wing.semi], [l.wingBack(ys[0]), ys[0]]],
    tail: [[t.x, t.at], [t.x + t.lean, t.at + t.semi], [t.x + t.lean + t.tip, t.at + t.semi], [t.x + t.root, t.at]],
  };
}
