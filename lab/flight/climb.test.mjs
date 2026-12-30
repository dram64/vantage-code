import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { abortRun, climbAt, indicated, quickestClimb, sound, takeOff } from '../../src/views/lab/flight/climb.ts';
import { instantiate } from '../../src/views/lab/flight/engine.ts';
import { createJet, PRESETS } from '../../src/views/lab/flight/jetsim.ts';

const jet = createJet(await instantiate(readFileSync(new URL('../../public/lab/flight/jet.wasm', import.meta.url))));

test('with the same spare power everywhere, the climb takes energy over power', () => {
  const mach = Array.from({ length: 40 }, (_, i) => 0.3 + i * 0.02), height = Array.from({ length: 30 }, (_, i) => i * 300);
  const path = quickestClimb({ mach, height, cols: 40, rows: 30, power: new Float64Array(1200).fill(20) }), end = path.at(-1);
  const energy = (p) => p.height + p.speed ** 2 / (2 * 9.80665);
  assert.ok(Math.abs(end.t - (energy(end) - energy(path[0])) / 20) < 1);
});

test('every ready-made jet finds a way to its top speed', () => {
  for (const { id, design } of PRESETS) {
    const start = performance.now(), path = quickestClimb(jet.envelope(design)), took = performance.now() - start, top = jet.evaluate(design).top;
    assert.ok(Math.abs(path.at(-1).mach - top.mach) < 0.12, `${id} ${path.at(-1)?.mach} ${top.mach}`);
    assert.ok(path.every((p, i) => p.power > 0 && (!i || p.t > path[i - 1].t)) && took < 400 * (process.env.CI ? 3 : 1), `${id} ${took}`);
    assert.ok(Math.abs(climbAt(path, 1e9).speed - path.at(-1).mach * sound(path.at(-1).height)) < 1e-6);
  }
});

test('the run along the runway leads into the climb without a jump', () => {
  for (const { id, design } of PRESETS) {
    const climb = quickestClimb(jet.envelope(design)), { takeoffRun: run, stall } = jet.evaluate(design), lift = 1.23 * stall, { path, at } = takeOff(climb, run, lift);
    assert.ok(path[0].speed === 0 && path.every((p, i) => !i || (p.t > path[i - 1].t && p.range >= path[i - 1].range)), id);
    const off = climbAt(path, at);
    assert.ok(Math.abs(off.range - run) < 1e-6 && Math.abs(off.speed - lift) < 1e-6 && off.height === 0, id);
    assert.equal(path.at(-1).mach, climb.at(-1).mach);
    assert.ok(path.every((p, i) => !i || p.speed - path[i - 1].speed < 60), id);
  }
});

test('a run that is too long never leaves the ground and stops on the runway', () => {
  for (const run of [2501, 6439, 39299]) {
    const path = abortRun(run, 140, 2500), end = path.at(-1);
    assert.ok(path.every((p, i) => p.height === 0 && p.speed < 140 && (!i || (p.t > path[i - 1].t && p.range >= path[i - 1].range))), String(run));
    assert.ok(Math.abs(end.range - 2500) < 1e-6 && end.speed === 0);
  }
});

test('the airspeed dial agrees with the standard tables', () => {
  const knots = (mach, feet) => indicated(mach, feet * 0.3048) * 1.943844;
  // At sea level the dial shows true speed, on both sides of the speed of sound.
  for (const m of [0.3, 0.9, 1, 1.5, 2]) assert.ok(Math.abs(knots(m, 0) - m * 661.48) < 0.5, `Mach ${m}`);
  // An airliner at Mach 0.80 and 36,000 feet reads about 266 knots.
  assert.ok(Math.abs(knots(0.8, 36000) - 266) < 2, `${knots(0.8, 36000)}`);
});
