// node --test lab/flight/jet.test.mjs   (after node lab/flight/build.mjs jet)
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { instantiate } from '../../src/views/lab/flight/engine.ts';
import { createJet, F16, F16_TUNNEL, LIMITS, PRESETS } from '../../src/views/lab/flight/jetsim.ts';

// Shared CI machines are slower than a desktop, so only the stopwatch limits are looser there.
const SLOW = process.env.CI ? 3 : 1;

const read = (p) => readFileSync(new URL(p, import.meta.url));
const jet = createJet(await instantiate(read('../../public/lab/flight/jet.wasm')));
const { jets } = JSON.parse(read('jets.json'));
const results = (id) => {
  const { design, real } = jets.find((j) => j.id === id), r = jet.evaluate(design);
  return { real, ours: { empty: r.weight.empty, mach: r.top.mach, ceiling: r.ceiling, climb: r.climb } };
};
const off = ({ real, ours }, k) => ours[k] / real[k] - 1;
const near = (got, want, by, what) => assert.ok(Math.abs(got - want) <= by, `${what}: ${got}, wanted ${want} within ${by}`);

test('the F-16 the constants were set on', () => {
  const f = results('f16');
  near(off(f, 'empty'), 0, 0.01, 'empty weight');
  near(off(f, 'mach'), 0, 0.015, 'top speed');
  const ours = jet.tunnelSweep(F16, 0, 30, 7), up = F16_TUNNEL.flapsUp, down = F16_TUNNEL.flapsDown;
  ours.forEach((p, i) => {
    const a = up[i + 1], b = down[i + 1];
    assert.equal(p.alpha, a.alpha);
    near(p.cl, (a.cl + b.cl) / 2, 0.11, `lift at ${p.alpha} degrees`);
  });
  near(ours[0].cd, up[1].cd, 0.001, 'drag at zero angle');
});

// Measured errors, not targets: signed error in empty weight, top Mach, ceiling and climb. A change here means the physics changed.
const BLIND = {
  f104: [0.04, -0.20, -0.02, -0.31], f4: [-0.10, -0.16, 0.12, -0.09], f5: [0.10, -0.33, -0.03, -0.08],
  f15: [0.13, -0.25, 0.04, null], f18: [-0.05, 0.08, 0.29, 0.10], f8: [-0.18, -0.05, 0.07, 0.26],
};
for (const [id, errors] of Object.entries(BLIND)) {
  test(`blind check: ${id}`, () => {
    const r = results(id);
    ['empty', 'mach', 'ceiling', 'climb'].forEach((k, i) => errors[i] !== null && near(off(r, k), errors[i], 0.02, k));
  });
}

test('changes push the right way', () => {
  const at = (change) => jet.evaluate({ ...F16, ...change }), base = at({});
  let last = 0;
  for (let thrust = 60; thrust <= 160; thrust += 10) {
    const m = at({ thrust, width: 2 }).top.mach;
    assert.ok(m >= last - 1e-3, `slower at ${thrust} kN`);
    last = m;
  }
  assert.ok(at({ thick: 0.06 }).top.mach < base.top.mach);
  assert.ok(at({ width: 2 }).top.mach < base.top.mach);
  assert.ok(at({ thick: 0.06 }).weight.wing < base.weight.wing);
  assert.ok(at({ span: 11 }).weight.wing > base.weight.wing);
  assert.ok(at({ span: 11 }).liftToDrag > base.liftToDrag);
  assert.ok(at({ fuel: 4 }).range > base.range);
  assert.ok(at({ wing: 40 }).stall < base.stall);
  assert.ok(at({ skin: 'steel' }).weight.empty > at({ skin: 'titanium' }).weight.empty);
  assert.ok(at({ skin: 'titanium' }).skinMach > base.skinMach);
});

test('what stops it, and what is wrong with it', () => {
  const codes = (change) => jet.evaluate({ ...F16, ...change }).problems.map((p) => p.code);
  assert.deepEqual(codes({}), []);
  assert.deepEqual(codes({ tail: 0.08, sweep: 60 }), ['tail-small']);
  assert.ok(codes({ span: 15, thick: 0.03 }).includes('wing-weak'));
  assert.ok(codes({ thrust: 20, fuel: 6, wing: 14 }).includes('cannot-take-off'));
  assert.ok(codes({ width: 1.1 }).includes('engine-fit'));
  assert.ok(codes({ fuel: 9 }).includes('fuel-fit'));
  assert.equal(jet.evaluate(F16).seaLevel.limit, 'pressure');
  // The engine model runs out of thrust near Mach 2.2, so in practice thrust stops every design just before aluminium overheats.
  const fast = jet.evaluate({ ...F16, wing: 12, span: 6, sweep: 65, thick: 0.03, length: 21, width: 1.64, thrust: 160, fuel: 1 });
  assert.ok(fast.top.mach > 2.1 && fast.top.mach <= fast.skinMach);
  for (const p of PRESETS) assert.deepEqual(jet.evaluate(p.design).problems, [], p.id);
});

test('a body far too big for its wing cannot fly, however strong the engine', () => {
  const whale = { ...F16, wing: 12, span: 6, sweep: 10, thick: 0.03, length: 22, width: 4, tail: 0.3 };
  for (const thrust of [20, 80, 160]) for (const engines of [1, 2]) assert.ok(jet.evaluate({ ...whale, thrust, engines }).problems.some((p) => p.code === 'unsteady'), `${engines} x ${thrust}`);
  assert.ok(jet.evaluate({ ...F16, width: 4, length: 20 }).weight.body > 2 * jet.evaluate(F16).weight.body);
});

test('a big body on stub wings cannot fly, even with the strongest engine', () => {
  for (const width of [2, 2.4, 2.8, 3.2, 4]) for (const wing of [12, 16]) for (const thrust of [120, 160]) for (const length of [18, 22]) {
    const r = jet.evaluate({ ...F16, wing, span: 6, sweep: 25, thick: 0.05, length, width, thrust, fuel: 3, tail: 0.4 });
    assert.ok(r.problems.length, `${width} m wide, ${length} m long, ${wing} m2, ${thrust} kN`);
  }
});

test('every allowed design gives finite, sane numbers', () => {
  let seed = 7;
  const chance = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 3000; i++) {
    const d = {};
    for (const [k, v] of Object.entries(LIMITS)) d[k] = k === 'skin' ? v[Math.floor(chance() * 3)] : k === 'engines' ? 1 + Math.floor(chance() * 2) : v[0] + (v[1] - v[0]) * (i % 5 ? chance() : Math.round(chance()));
    const r = jet.evaluate(d);
    const flat = JSON.stringify(r);
    assert.ok(!flat.includes('null') && !flat.includes('undefined'), JSON.stringify(d));
    assert.ok(r.weight.empty > 1000 && r.weight.empty < 140000 && r.top.mach >= 0 && r.top.mach <= 3.4 && r.ceiling <= 25000 && r.sustained.g <= 9.001, `${JSON.stringify(d)} ${flat}`);
  }
});

test('all but one of the real jets pass their own checks', () => {
  // Our tail sum asks for more than the F-8 really had. It is said on the research page.
  assert.deepEqual(jets.filter((j) => jet.evaluate(j.design).problems.length).map((j) => j.id), ['f8']);
});

test('charts', () => {
  for (const p of jet.dragCurve(F16, 11000, 2.4, 60)) near(p.drag, p.friction + p.wave + p.lift + p.trim, 1e-6, 'drag parts');
  const e = jet.envelope(F16), fly = Array.from(e.power).filter((v) => v > 0).length;
  assert.equal(e.power.length, e.cols * e.rows);
  assert.ok(fly > 500 && Number.isNaN(e.power[0]));
  const edge = jet.dragCurve(F16, 11000, 2.4, 400).filter((p) => p.flyable && p.thrustMax >= p.drag).at(-1).mach;
  near(edge, jet.evaluate(F16).top.mach, 0.02, 'thrust meets drag at top speed');
});

test('improve finds a better jet with no problems, and quickly', () => {
  const pick = { speed: (r) => r.top.mach, turning: (r) => r.sustainedHigh.rate, range: (r) => r.range, climb: (r) => r.climb };
  for (const { id, design } of PRESETS) for (const goal of Object.keys(pick)) {
    const before = jet.evaluate(design), start = performance.now(), { result, design: next } = jet.improve(goal, design);
    const took = performance.now() - start;
    assert.ok(pick[goal](result) > pick[goal](before) * 1.02, `${id} ${goal}`);
    assert.deepEqual(result.problems, [], `${id} ${goal}`);
    for (const k of ['wing', 'span', 'thrust']) assert.ok(next[k] >= LIMITS[k][0] && next[k] <= LIMITS[k][1]);
    assert.ok(took < 600 * SLOW, `${took} ms`);
  }
  const held = jet.improve('climb', F16, { ranges: { thrust: [106, 106], skin: ['aluminium'] } });
  assert.equal(held.design.thrust, 106);
  assert.equal(held.design.skin, 'aluminium');
});

test('sensitivity and speed', () => {
  const s = jet.sensitivity(F16);
  assert.equal(s.length, 9);
  assert.ok(s.find((x) => x.input === 'thrust').up.climb > 0);
  assert.ok(s.find((x) => x.input === 'fuel').up.range > 0);
  const start = performance.now();
  for (let i = 0; i < 200; i++) jet.evaluate({ ...F16, wing: 25 + i / 50 });
  assert.ok((performance.now() - start) / 200 < 5 * SLOW);
});
