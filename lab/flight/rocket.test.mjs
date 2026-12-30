// The compiled rocket engine against real launches and plain physics: node --test lab/flight/
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { frame, FRAME, POWER, SATURN, toCraft } from '../../src/views/lab/flight/build.ts';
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
test('too much thrust low down breaks the hull', () => assert.equal(fly({ diameter: 12, stages: [{ engine: 'f1', count: 9, propellant: 1500 }, ...SATURN.stages.slice(1)] }).end, 'crushed'));
test('rockets no one could build are never launched', () => {
  assert.equal(fly({ diameter: 2 }).end, 'crowded');
  assert.equal(fly({ stages: [{ engine: 'j2', count: 9, propellant: 200 }, ...SATURN.stages.slice(2)] }).end, 'nozzle');
  const thin = { nose: 'ogive', fin: 0, payload: 5 };
  assert.equal(fly({ ...thin, diameter: 3, stages: [{ engine: 'f1', count: 1, propellant: 700 }] }).end, 'floppy');
  assert.equal(fly({ strength: 0.6 }).end, 'buckled');
});
test('Saturn V itself is inside every limit of its body, with the margin NASA asked for', () => {
  const f = frame(SATURN, rocketLayout(SATURN), toCraft(SATURN).stages);
  assert.ok(f.cluster < 1 && f.sway > 2 * FRAME.sway && f.sway < 1.3, JSON.stringify(f));
  assert.ok(Math.abs((1.4 * f.squeeze) / FRAME.squeeze - 1) < 0.02, String(f.squeeze));
});
test('no random design that reaches orbit is slimmer than real rockets by much', () => {
  let seed = 11; const chance = () => (seed = (seed * 16807) % 2147483647) / 2147483647, u = (a, b) => a + (b - a) * chance();
  const FUEL = { f1: [200, 4000], j2: [40, 1000], rs25: [80, 1500], rl10: [8, 120] }, ids = Object.keys(POWER);
  let flew = 0;
  for (let i = 0; i < 2500; i++) {
    const stages = Array.from({ length: 1 + Math.floor(chance() * 3) }, (_, k) => { const engine = ids[Math.floor(chance() * 4)], [a, b] = FUEL[engine]; return { engine, count: 1 + Math.floor(chance() * 9), propellant: u(a, k ? (a + b) / 3 : b) }; });
    const d = { diameter: u(2, 15), fin: 0, nose: 'ogive', strength: u(0.6, 2), payload: u(1, 60), stages }, l = launch(engine, toCraft(d));
    if (l.end !== 'orbit') continue;
    flew++;
    // Falcon 9 is about 19 times as tall as it is wide, the slimmest big rocket flying.
    assert.ok(rocketLayout(d).height / d.diameter < 30 && POWER[stages[0].engine].ground, JSON.stringify(d));
  }
  assert.ok(flew > 20, String(flew));
});
test('a drawn Saturn V is as tall as the real one', () => assert.ok(Math.abs(rocketLayout(SATURN).height - 110.6) < 2, String(rocketLayout(SATURN).height)));
