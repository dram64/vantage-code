// Plays the page's landing game in Node for test_landing.py: each try flown by simple rules a careful player would follow.
import { readFileSync } from 'node:fs';
import { advance, begin } from '../../src/views/lab/landing/fall.ts';
import { flyOne, prepare, refine } from '../../src/views/lab/landing/flight.ts';

const root = new URL('../../public/lab/landing/', import.meta.url);
const model = prepare(JSON.parse(readFileSync(new URL('model.json', root))));
const raw = readFileSync(new URL('air.bin', root));
const all = new Int16Array(raw.buffer, raw.byteOffset, raw.length / 2);
const [day, ship] = [Number(process.argv[2]), process.argv[3]];
const n = model.heights.length, from = (day * 2 + (ship === 'opportunity' ? 1 : 0)) * 3 * n;
const part = (k, by) => refine(model, Array.from(all.subarray(from + k * n, from + (k + 1) * n), (v) => v / by));
const craft = model.craft[ship], air = [part(0, 1000), part(1, 50), part(2, 50)];
const out = [];
for (let luck = 0; luck < 160; luck += 8) {
  const s = { model, craft, air, luck, ground: craft.ground, gravity: 3.71 }, path = flyOne(model, craft, air, luck, craft.ground);
  const hang = (rockets) => {
    const f = begin(s, path, 1.5, 13500);
    let still = f.push, at = null;
    while (f.phase !== 'down' && f.phase !== 'crash' && f.time < 400) {
      const open = f.phase === 'fall' && f.time > 1 && f.push < still && f.push <= path.push, fire = rockets && f.phase === 'chute' && f.shieldOff && f.at[1] < 1000;
      still = f.push;
      const side = Math.hypot(f.v[0], f.v[2]), lean = f.phase === 'rockets' && side > 1 ? Math.min(side / 6, 1) / side : 0;
      advance(f, s, { act: open || fire, hold: -f.v[1] > Math.max(Math.sqrt(2 * 3 * Math.max(f.at[1] - 5, 0)), 1.5), east: -f.v[0] * lean, south: -f.v[2] * lean }, 0.02, () => 0);
      if (!rockets && f.phase === 'chute' && at === null && f.at[1] <= model.k.ROCKETS) at = [f.time - f.opened, -f.v[1]];
    }
    return rockets ? [f.ending, f.fuel] : at;
  };
  path.push = craft.q / (2 * model.errors.cd[luck] - 1);
  const [hung, down] = hang(false), [ending, fuel] = hang(true);
  out.push([path.end - path.openT, hung, down, ending, fuel]);
}
process.stdout.write(JSON.stringify(out));
