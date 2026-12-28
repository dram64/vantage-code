// Runs the page's own flight code in Node for test_landing.py: day index and ship in, one line per flight out.
import { readFileSync } from 'node:fs';
import { flyOne, prepare, refine } from '../../src/views/lab/landing/flight.ts';

const root = new URL('../../public/lab/landing/', import.meta.url);
const model = prepare(JSON.parse(readFileSync(new URL('model.json', root))));
const raw = readFileSync(new URL('air.bin', root));
const air = new Int16Array(raw.buffer, raw.byteOffset, raw.length / 2);
const [day, ship] = [Number(process.argv[2]), process.argv[3]];
const n = model.heights.length;
const at = (day * 2 + (ship === 'opportunity' ? 1 : 0)) * 3 * n;
const part = (k, by) => refine(model, Array.from(air.subarray(at + k * n, at + (k + 1) * n), (v) => v / by));
const craft = model.craft[ship];
const out = model.errors.wind.map((_, i) => {
  const p = flyOne(model, craft, [part(0, 1000), part(1, 50), part(2, 50)], i, craft.ground);
  return [p.openT, p.h[p.open] - craft.ground, p.end - p.openT];
});
console.log(JSON.stringify(out));
