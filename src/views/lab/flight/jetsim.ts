import type { JetDesign, Skin } from './designs.ts';
import type { Engine } from './engine.ts';

export type JetInput = keyof JetDesign;
export type NumericInput = Exclude<JetInput, 'skin'>;
export type JetGoal = 'speed' | 'turning' | 'range' | 'climb';
export type SpeedLimit = 'thrust' | 'heat' | 'pressure';
export type ProblemCode = 'tail-small' | 'wing-weak' | 'cannot-take-off' | 'engine-fit' | 'fuel-fit' | 'unsteady' | 'too-fast' | 'stubby' | 'wing-fit';
/** `value` is what the design has, `limit` what it needs: tail ratio, wing thickness, metres of runway, body width in metres, tonnes of fuel, fin size as a share of the wing, lift-off speed in m/s. */
export interface JetProblem { code: ProblemCode; value: number; limit: number }
/** `rate` in degrees per second, `speed` in m/s, `height` in metres. */
export interface Turn { rate: number; g: number; mach: number; speed: number; height: number }

export interface JetResult {
  /** Kilograms. */
  weight: { wing: number; tails: number; body: number; gear: number; engines: number; systems: number; fuel: number; payload: number; empty: number; takeoff: number };
  /** kg per square metre, full tanks. */ wingLoading: number;
  /** Full tanks, sea level, afterburner. */ thrustToWeight: number;
  /** `speed` in m/s. */
  top: { mach: number; speed: number; height: number; limit: SpeedLimit };
  seaLevel: { mach: number; speed: number; limit: SpeedLimit };
  /** Metres. */ ceiling: number;
  /** m/s, full tanks at sea level. */ climb: number;
  sustained: Turn; instant: Turn;
  /** The same turns at 4,500 m, where jets are usually compared. */
  sustainedHigh: Turn; instantHigh: Turn;
  /** Metres, on internal fuel only. */ range: number;
  cruise: { mach: number; height: number };
  /** Metres. */ takeoffRun: number;
  /** m/s, full tanks at sea level. */ stall: number;
  /** Best lift over drag. */ liftToDrag: number;
  zeroLiftDrag: number;
  /** Tail size over the smallest that can still push the nose down at the steepest angle. */ tailAuthority: number;
  /** Degrees. */ maxAngle: number;
  maxLift: number;
  /** Fastest the skin can stand, in the stratosphere. */ skinMach: number;
  /** Tail fin needed to fly straight, as a share of the wing. */ finShare: number;
  problems: JetProblem[];
}

export interface TunnelPoint { alpha: number; cl: number; cd: number; /** Within the angle this jet is allowed to fly at. */ usable: boolean }
/** Drag and thrust in newtons. */
export interface DragPoint { mach: number; friction: number; wave: number; lift: number; trim: number; drag: number; thrustMax: number; thrustDry: number; flyable: boolean }
/** `power[row * cols + col]`: spare power in m/s; NaN where the jet cannot fly. Rows run from the ground up. */
export interface Envelope { mach: number[]; height: number[]; power: Float64Array; cols: number; rows: number }
export type JetRanges = Record<NumericInput, readonly [number, number]> & { skin: readonly Skin[] };
export type Headline = 'speed' | 'turning' | 'range' | 'climb' | 'ceiling';
export type Headlines = Record<Headline, number>;
/** What one small step does to each headline result, as a change in that result's own unit. */
export interface InputEffect { input: NumericInput; step: number; up: Headlines | null; down: Headlines | null; /** Problems the step would cause. */ upBreaks: ProblemCode[]; downBreaks: ProblemCode[] }

export interface JetModel {
  evaluate: (design: JetDesign) => JetResult;
  tunnelSweep: (design: JetDesign, from?: number, to?: number, points?: number) => TunnelPoint[];
  dragCurve: (design: JetDesign, height: number, topMach?: number, points?: number) => DragPoint[];
  envelope: (design: JetDesign, cols?: number, rows?: number) => Envelope;
  /** `keep`: how much of the other headline results the new design must hold on to. */
  improve: (goal: JetGoal, design: JetDesign, options?: { ranges?: Partial<JetRanges>; keep?: number; tries?: number }) => { design: JetDesign; result: JetResult };
  sensitivity: (design: JetDesign) => InputEffect[];
}

const SKINS: readonly Skin[] = ['aluminium', 'titanium', 'steel'];
const STOPS: readonly SpeedLimit[] = ['thrust', 'heat', 'pressure'];
const INPUTS: readonly NumericInput[] = ['wing', 'span', 'sweep', 'thick', 'length', 'width', 'engines', 'thrust', 'fuel', 'tail'];

export const LIMITS: JetRanges = {
  wing: [12, 80], span: [6, 15], sweep: [10, 65], thick: [0.03, 0.1], length: [11, 22], width: [1.1, 4],
  engines: [1, 2], thrust: [20, 160], fuel: [1, 9], tail: [0.08, 0.4], skin: SKINS,
};
const STEPS: Record<NumericInput, number> = { wing: 1, span: 0.25, sweep: 2, thick: 0.002, length: 0.5, width: 0.1, engines: 1, thrust: 5, fuel: 0.2, tail: 0.02 };

/** NASA TP-1538 for the wing and engine; length and body width measured on NASA's three-view drawing. */
export const F16: JetDesign = { wing: 27.87, span: 9.144, sweep: 40, thick: 0.04, length: 14.5, width: 1.5, engines: 1, thrust: 106, fuel: 3.16, tail: 0.21, skin: 'aluminium' };
export const PRESETS: readonly { id: string; name: string; design: JetDesign }[] = [
  { id: 'f16', name: 'F-16 sized', design: F16 },
  { id: 'dart', name: 'Needle', design: { wing: 18, span: 6.7, sweep: 27, thick: 0.034, length: 16.7, width: 1.7, engines: 1, thrust: 75, fuel: 2.6, tail: 0.24, skin: 'aluminium' } },
  { id: 'light', name: 'Lightweight', design: { wing: 18, span: 8.2, sweep: 32, thick: 0.048, length: 14, width: 1.9, engines: 2, thrust: 26, fuel: 2, tail: 0.23, skin: 'aluminium' } },
  { id: 'big', name: 'Big twin', design: { wing: 56, span: 13, sweep: 45, thick: 0.05, length: 19, width: 3, engines: 2, thrust: 106, fuel: 6, tail: 0.19, skin: 'titanium' } },
];

/** F-16 model in NASA's low-speed tunnels, wing only at zero sideslip and tail level: angle, CL, CD, front flaps up then fully down (TP-1538, table III). */
const body = (rows: number[][]) => rows.map(([alpha, cx, cz]) => {
  const s = Math.sin((alpha * Math.PI) / 180), c = Math.cos((alpha * Math.PI) / 180);
  return { alpha, cl: cx * s - cz * c, cd: -cx * c - cz * s };
});
export const F16_TUNNEL = {
  flapsUp: body([[-5, -0.0196, 0.248], [0, -0.0202, -0.1], [5, -0.0033, -0.428], [10, 0.0099, -0.774], [15, 0.0224, -1.139], [20, 0.0221, -1.355], [25, 0.0278, -1.65], [30, 0.0301, -1.883], [35, 0.0305, -2.077]]),
  flapsDown: body([[-5, -0.0784, 0.287], [0, -0.0489, -0.025], [5, -0.0066, -0.367], [10, 0.049, -0.75], [15, 0.1072, -1.112], [20, 0.1283, -1.418], [25, 0.13, -1.658], [30, 0.1536, -2.008], [35, 0.1605, -2.2]]),
};

const headlines = (r: JetResult): Headlines => ({ speed: r.top.mach, turning: r.sustainedHigh.rate, range: r.range, climb: r.climb, ceiling: r.ceiling });

/** Speed of sound in the 1976 standard atmosphere, below 32 km. */
const sound = (h: number) => Math.sqrt(1.4 * 287.05287 * (h < 11000 ? 288.15 - 0.0065 * h : h < 20000 ? 216.65 : 216.65 + 0.001 * (h - 20000)));

export function createJet(engine: Engine): JetModel {
  const { call, f64 } = engine;
  const flat = (d: JetDesign) => [...INPUTS.map((k) => d[k]), SKINS.indexOf(d.skin)];
  const load = (d: JetDesign) => { f64(call.input(), 11).set(flat(d)); return Array.from(f64(call.evaluate(), 56)); };

  const evaluate = (design: JetDesign): JetResult => {
    const v = load(design);
    const turn = (i: number, height: number): Turn => ({ rate: v[i], g: v[i + 1], mach: v[i + 2], speed: v[i + 2] * sound(height), height });
    const found: [ProblemCode, number, number][] = [
      ['tail-small', design.tail, v[40]], ['wing-weak', design.thick, v[41]], ['cannot-take-off', v[35], 2500],
      ['engine-fit', design.width, v[42]], ['fuel-fit', design.fuel, v[43]], ['unsteady', v[48], v[49]], ['too-fast', v[50], v[51]],
      ['stubby', v[52], v[53]], ['wing-fit', v[54], v[55]],
    ];
    return {
      weight: { wing: v[0], tails: v[1], body: v[2], gear: v[3], engines: v[4], systems: v[5], fuel: v[6], payload: v[7], empty: v[8], takeoff: v[9] },
      wingLoading: v[10], thrustToWeight: v[11],
      top: { mach: v[12], speed: v[12] * sound(v[13]), height: v[13], limit: STOPS[v[14]] },
      seaLevel: { mach: v[15], speed: v[15] * sound(0), limit: STOPS[v[16]] },
      ceiling: v[17], climb: v[18],
      sustained: turn(20, 0), instant: turn(23, 0), sustainedHigh: turn(26, 4500), instantHigh: turn(29, 4500),
      range: v[32], cruise: { mach: v[33], height: v[34] }, takeoffRun: v[35], stall: v[36], liftToDrag: v[37], zeroLiftDrag: v[38],
      tailAuthority: v[44], maxAngle: v[45], maxLift: v[46], skinMach: v[47], finShare: v[48],
      problems: found.filter((_, i) => v[39] & (1 << i)).map(([code, value, limit]) => ({ code, value, limit })),
    };
  };

  return {
    evaluate,
    tunnelSweep(design, from = -5, to = 35, points = 41) {
      const max = load(design)[45], o = f64(call.tunnel(from, to, points), points * 3);
      return Array.from({ length: points }, (_, i) => ({ alpha: o[i * 3], cl: o[i * 3 + 1], cd: o[i * 3 + 2], usable: o[i * 3] <= max }));
    },
    dragCurve(design, height, topMach = 2.5, points = 80) {
      load(design);
      const o = f64(call.curve(height, topMach, points), points * 8);
      return Array.from({ length: points }, (_, i) => {
        const [mach, friction, wave, lift, trim, thrustMax, thrustDry, ok] = o.subarray(i * 8, i * 8 + 8);
        return { mach, friction, wave, lift, trim, drag: friction + wave + lift + trim, thrustMax, thrustDry, flyable: ok === 1 };
      });
    },
    envelope(design, cols = 60, rows = 41) {
      load(design);
      const top = 2.6, power = f64(call.envelope(cols, rows, top), cols * rows).slice();
      for (let i = 0; i < power.length; i++) if (power[i] <= -9e8) power[i] = NaN;
      return {
        mach: Array.from({ length: cols }, (_, i) => 0.1 + ((top - 0.1) * i) / (cols - 1)),
        height: Array.from({ length: rows }, (_, i) => Math.floor((i * 40) / (rows - 1)) * 500), power, cols, rows,
      };
    },
    improve(goal, design, { ranges = {}, keep = 0.9, tries = 600 } = {}) {
      const all: JetRanges = { ...LIMITS, engines: [design.engines, design.engines], ...ranges };
      const skins = all.skin.map((s) => SKINS.indexOf(s));
      f64(call.input(), 11).set(flat(design));
      f64(call.ranges(), 22).set([...INPUTS.flatMap((k) => all[k]), Math.min(...skins), Math.max(...skins)]);
      const o = f64(call.improve(['speed', 'turning', 'range', 'climb'].indexOf(goal), keep, tries), 11);
      const next = Object.fromEntries(INPUTS.map((k, i) => [k, o[i]])) as unknown as JetDesign;
      next.skin = SKINS[o[10]];
      return { design: next, result: evaluate(next) };
    },
    sensitivity(design) {
      const from = evaluate(design), base = headlines(from), had = new Set(from.problems.map((p) => p.code));
      const move = (input: NumericInput, by: number): [Headlines | null, ProblemCode[]] => {
        const value = design[input] + by, [lo, hi] = LIMITS[input];
        if (value < lo - 1e-9 || value > hi + 1e-9) return [null, []];
        const r = evaluate({ ...design, [input]: value }), to = headlines(r);
        for (const k of Object.keys(to) as Headline[]) to[k] -= base[k];
        return [to, r.problems.map((p) => p.code).filter((c) => !had.has(c))];
      };
      return INPUTS.filter((k) => k !== 'engines').map((input) => {
        const step = STEPS[input], [up, upBreaks] = move(input, step), [down, downBreaks] = move(input, -step);
        return { input, step, up, down, upBreaks, downBreaks };
      });
    },
  };
}
