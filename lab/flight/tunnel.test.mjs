// The wind tunnel against exact and published answers: node --test lab/flight/tunnel.test.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads';

const G = 1.4, RAD = Math.PI / 180;
const cone = (deg) => [[0, 0], [1, Math.tan(deg * RAD)]];
const roundNose = (length) => [...Array.from({ length: 121 }, (_, i) => [1 - Math.cos(i / 120 * Math.PI / 2), Math.sin(i / 120 * Math.PI / 2)]), [length, 1]];

if (!isMainThread) {
  const { points, mach, planar = 0, small = 0, tall = .45, time, then } = workerData;
  const { instance } = await WebAssembly.instantiate(readFileSync(new URL('../../public/lab/flight/tunnel.wasm', import.meta.url)), {});
  const t = instance.exports, floats = (p, n) => new Float32Array(t.memory.buffer, p, n);
  t._initialize?.();
  new Float64Array(t.memory.buffer, t.profile(), 1024).set(points.flat());
  t.setup(points.length, mach, planar, small, tall);
  const state = () => new Float64Array(t.memory.buffer, t.state(), 16);
  let settledAt = 0;
  const go = () => { while (state()[2] < time) { t.run(50); if (state()[6] && !settledAt) settledAt = state()[2]; } };
  go();
  if (then) { if (!t.change_mach(then)) throw new Error('needs a new grid'); go(); }
  const s = [...state()], [ni, nj] = s;
  parentPort.postMessage({
    ni, nj, cd: s[4], restarts: s[7], first: s[12], settledAt,
    rho: floats(t.density(), ni * nj).slice(), nodes: floats(t.nodes(), 2 * (ni + 1) * (nj + 1)).slice(),
    surface: floats(t.surface(), 2 * ni).slice(), fields: floats(t.fields(), 6 * ni * nj).slice(),
  });
}

const fly = (workerData) => new Promise((ok, bad) => new Worker(new URL(import.meta.url), { workerData }).once('message', ok).once('error', bad));
const middle = (f, i, j) => [0, 1].map((k) => [[i, j], [i + 1, j], [i, j + 1], [i + 1, j + 1]].reduce((s, [a, b]) => s + f.nodes[2 * (b * (f.ni + 1) + a) + k] / 4, 0));
const near = (name, ours, exact, percent) => {
  const off = (ours / exact - 1) * 100;
  console.log(`${name}: ours ${ours.toFixed(4)}, reference ${exact.toFixed(4)}, off by ${off.toFixed(2)}%`);
  assert.ok(Math.abs(off) < percent, `${name} off by ${off.toFixed(2)}%`);
};
const meanCp = (f, from, to) => {
  const at = [];
  for (let i = f.first; i < f.ni; i++) if (f.surface[2 * i] > from && f.surface[2 * i] < to) at.push(f.surface[2 * i + 1]);
  return at.reduce((a, b) => a + b, 0) / at.length;
};

/** Deflection behind a plane shock at angle b: NACA Report 1135, eq. 138. */
const turned = (M, b) => Math.atan(2 / Math.tan(b) * ((M * Math.sin(b)) ** 2 - 1) / (M * M * (G + Math.cos(2 * b)) + 2));
const weakest = (M, turn) => {
  let lo = Math.asin(1 / M) + 1e-6, hi = lo;
  while (turn(hi) < turn(hi + 1e-3) && turn(hi) >= 0 && hi < 1.5) hi += 1e-3;
  return (angle) => { let a = lo, b = hi; for (let k = 0; k < 50; k++) { const m = (a + b) / 2; if (turn(m) > angle) b = m; else a = m; } return a; };
};

/** Marches the Taylor-Maccoll equation in from a cone shock at angle b to the surface: [cone angle, pressure coefficient]. */
function behindConeShock(M, b) {
  const d = turned(M, b), Mn = (M * Math.sin(b)) ** 2, M2 = Math.sqrt((1 + .2 * Mn) / (G * Mn - .2)) / Math.sin(b - d);
  const speed = 1 / Math.sqrt(5 / (M2 * M2) + 1), h = -2e-4;
  const slope = (t, a, c) => { const k = .2 * (1 - a * a - c * c); return [c, (c * c * a - k * (2 * a + c / Math.tan(t))) / (k - c * c)]; };
  let t = b, vr = speed * Math.cos(b - d), vt = -speed * Math.sin(b - d), was = [t, vr, vt];
  while (vt < 0) {
    was = [t, vr, vt];
    const a = slope(t, vr, vt), b2 = slope(t + h / 2, vr + h / 2 * a[0], vt + h / 2 * a[1]), c = slope(t + h / 2, vr + h / 2 * b2[0], vt + h / 2 * b2[1]), e = slope(t + h, vr + h * c[0], vt + h * c[1]);
    vr += h / 6 * (a[0] + 2 * b2[0] + 2 * c[0] + e[0]); vt += h / 6 * (a[1] + 2 * b2[1] + 2 * c[1] + e[1]); t += h;
  }
  const f = was[2] / (was[2] - vt), angle = was[0] + f * h, v = was[1] + f * (vr - was[1]);
  const loss = (1.2 * Mn / (1 + .2 * Mn)) ** 3.5 * (1 + 7 / 6 * (Mn - 1)) ** -2.5;
  return [angle, (loss * ((1 + .2 * M * M) * (1 - v * v)) ** 3.5 - 1) * 2 / (G * M * M)];
}

if (isMainThread) test('wind tunnel', { concurrency: 6 }, async (t) => {
  const jobs = [];
  const check = (name, body) => jobs.push(t.test(name, { timeout: process.env.CI ? 180000 : 60000 }, body));

  check('uniform flow stays uniform with no body', async () => {
    const f = await fly({ points: [[0, 0], [1, 0]], mach: 2, time: 1 });
    let worst = 0;
    for (const r of f.rho) worst = Math.max(worst, Math.abs(r - 1));
    console.log(`free stream: largest density error ${worst.toExponential(1)}`);
    assert.ok(worst < 2e-4);
  });

  for (const [M, deg] of [[2, 10], [3, 15], [4, 20]]) check(`wedge, Mach ${M}, ${deg} degrees`, async () => {
    const f = await fly({ points: cone(deg), mach: M, planar: 1, tall: .9, time: 3 });
    const beta = weakest(M, (b) => turned(M, b))(deg * RAD), Mn = (M * Math.sin(beta)) ** 2;
    const jump = 6 * Mn / (Mn + 5), xs = [], rs = [];
    for (let i = f.first; i < f.ni; i++) {
      const [x] = middle(f, i, 0);
      if (x < .25 || x > .75) continue;
      for (let j = f.nj - 2; j > 0; j--) {
        const a = f.rho[j * f.ni + i], b = f.rho[(j + 1) * f.ni + i], half = (1 + jump) / 2;
        if (a < half) continue;
        const p = middle(f, i, j), q = middle(f, i, j + 1), k = (a - half) / (a - b);
        xs.push(p[0] + k * (q[0] - p[0])); rs.push(p[1] + k * (q[1] - p[1]));
        break;
      }
    }
    const mx = xs.reduce((a, b) => a + b) / xs.length, mr = rs.reduce((a, b) => a + b) / rs.length;
    const slope = xs.reduce((s, x, i) => s + (x - mx) * (rs[i] - mr), 0) / xs.reduce((s, x) => s + (x - mx) ** 2, 0);
    near(`wedge M${M} ${deg}deg shock angle`, Math.atan(slope) / RAD, beta / RAD, 1);
    near(`wedge M${M} ${deg}deg pressure coefficient`, meanCp(f, .3, .9), 7 / 6 * (Mn - 1) * 2 / (G * M * M), 1);
  });

  for (const [M, deg, small] of [[1.5, 10], [2, 12], [3, 15], [4, 20], [2, 12, 1]]) check(`cone, Mach ${M}, ${deg} degrees${small ? ', phone grid' : ''}`, async () => {
    const f = await fly({ points: cone(deg), mach: M, small, time: 3 });
    const b = weakest(M, (a) => behindConeShock(M, a)[0])(deg * RAD), cp = behindConeShock(M, b)[1];
    near(`cone M${M} ${deg}deg${small ? ' phone grid' : ''} pressure coefficient`, meanCp(f, .3, .9), cp, 1.5);
    near(`cone M${M} ${deg}deg${small ? ' phone grid' : ''} drag coefficient`, f.cd, cp, 1.5);
  });

  // The same equations solved for a sphere: Van Dyke and Gordon, NASA TR R-1 (1959), table III, gamma 1.4.
  const vanDyke = { 2: .340, 3: .213, 4: .174, 6: .148 };
  // A fit to wind-tunnel photographs, itself up to 9% away from that table: F. S. Billig, Shock-wave shapes around spherical- and cylindrical-nosed bodies, J. Spacecraft Rockets 4 (1967) 822, doi 10.2514/3.28969.
  for (const M of [2, 3, 4, 6]) check(`sphere, Mach ${M}`, async () => {
    const f = await fly({ points: roundNose(4), mach: M, time: 3 });
    const jump = 6 * M * M / (M * M + 5), half = (1 + jump) / 2;
    let j = f.nj - 1;
    while (f.rho[j * f.ni] < half) j--;
    const p = middle(f, 0, j)[0], q = middle(f, 0, j + 1)[0], a = f.rho[j * f.ni], b = f.rho[(j + 1) * f.ni];
    const gap = -(p + (a - half) / (a - b) * (q - p)) * 4;
    near(`sphere M${M} shock standoff over radius, Van Dyke and Gordon`, gap, vanDyke[M], 3);
    near(`sphere M${M} shock standoff over radius, Billig fit`, gap, .143 * Math.exp(3.24 / (M * M)), 10);
    const pitot = (1.2 * M * M) ** 3.5 * (6 / (7 * M * M - 1)) ** 2.5;
    near(`sphere M${M} nose pressure coefficient`, f.surface[1], (pitot - 1) * 2 / (G * M * M), 2);
  });

  check('a change of speed on the fly ends where a fresh start does', async () => {
    const [a, b] = await Promise.all([fly({ points: cone(12), mach: 4, then: 2, time: 3, small: 1 }), fly({ points: cone(12), mach: 2, time: 3, small: 1 })]);
    near('drag after a change of speed', a.cd, b.cd, .5);
  });

  const awkward = {
    step: [[0, 0], [.2, .03], [.5, .03], [.5, .07], [1, .07]], 'flat front': [[0, .1], [1, .1]], 'closed tail': [[0, 0], [.3, .05], [.7, .05], [1, 0]],
    'sudden drop': [[0, 0], [.2, .1], [.6, .1], [.6, .03], [1, .03]], 'thin and blunt': roundNose(30), 'steep cone': cone(40),
  };
  for (const [name, points] of Object.entries(awkward)) check(`never blows up: ${name}`, async () => {
    for (const mach of [.5, .95, 1.3, 6]) {
      const f = await fly({ points, mach, small: 1, time: 1.2 });
      console.log(`${name}, Mach ${mach}: drag ${f.cd.toFixed(3)}, restarts ${f.restarts}`);
      assert.ok(f.rho.every((r) => r > 0 && r < 50) && Number.isFinite(f.cd) && f.restarts < 4);
    }
  });
  await Promise.all(jobs);
});
