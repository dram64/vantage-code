// Positions from satellite.js for every orbit in a CelesTrak file, so the test can compare our Python SGP4 with it.
import fs from 'node:fs';
import zlib from 'node:zlib';
import { json2satrec, propagate } from 'satellite.js';

const [head, ...lines] = zlib.gunzipSync(fs.readFileSync(process.argv[2])).toString().trim().split(/\r?\n/).map((l) => l.split(','));
const text = new Set(['OBJECT_NAME', 'OBJECT_ID', 'EPOCH', 'CLASSIFICATION_TYPE']);
const out = [];
for (const line of lines) {
  const omm = Object.fromEntries(line.map((v, i) => [head[i], text.has(head[i]) ? v : Number(v)]));
  const sat = json2satrec(omm);
  for (const day of [0, 1, 7]) {
    const r = propagate(sat, new Date(Date.UTC(2026, 11, 24 + day)));
    if (r) out.push([omm.NORAD_CAT_ID, day, r.position.x, r.position.y, r.position.z]);
  }
}
process.stdout.write(JSON.stringify(out));
