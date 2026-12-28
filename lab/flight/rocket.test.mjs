// The compiled rocket engine against real launches and plain physics: node --test lab/flight/
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { SATURN, toCraft } from '../../src/views/lab/flight/build.ts';
import { instantiate } from '../../src/views/lab/flight/engine.ts';
import { rocketLayout } from '../../src/views/lab/flight/shape.ts';
import { launch } from '../../src/views/lab/flight/launch.ts';
import { compare } from './run.mjs';

const engine = await instantiate(readFileSync(new URL('../../public/lab/flight/rocket.wasm', import.meta.url)));
const real = await compare();
const fly = (change = {}) => launch(engine, toCraft({ ...SATURN, ...change }));
const mean = (key) => real.flights.reduce((s, f) => s + Math.abs(f[key][0] / f[key][1] - 1), 0) / real.flights.length;

test('all ten Saturn V launches reach orbit within 7 seconds of the real cutoff', () => {
  for (const f of real.flights) { assert.ok(f.orbit, f.name); assert.ok(Math.abs(f.cutoff[0] - f.cutoff[1]) < 7, `${f.name} ${f.cutoff}`); }
});
test('sound barrier, peak air pressure and stage two speed match on average', () => {
  assert.ok(mean('mach1') < 0.02); assert.ok(mean('mach1Height') < 0.03); assert.ok(mean('push') < 0.05); assert.ok(mean('speed') < 0.005);
});
test('Saturn V lifts what NASA says it could, within 3%', () => assert.ok(Math.abs(real.lift.ours / real.lift.real - 1) < 0.03, String(real.lift.ours)));
test('energy of the final orbit is right for its height', () => {
  const l = fly(), r = 6371000 + l.height;
  assert.ok(Math.abs(l.speed / Math.sqrt(3.986004418e14 / r) - 1) < 1e-3);
});
test('a heavier payload leaves less in the tanks', () => assert.ok(fly({ payload: 100 }).margin < fly({ payload: 60 }).margin));
test('too little thrust never leaves the pad', () => assert.equal(fly({ stages: [{ engine: 'f1', count: 3, propellant: 2107 }, ...SATURN.stages.slice(1)] }).end, 'stuck'));
test('too much thrust low down breaks the hull', () => assert.equal(fly({ stages: [{ engine: 'f1', count: 9, propellant: 1500 }, ...SATURN.stages.slice(1)] }).end, 'crushed'));
test('a drawn Saturn V is as tall as the real one', () => assert.ok(Math.abs(rocketLayout(SATURN).height - 110.6) < 2, String(rocketLayout(SATURN).height)));
