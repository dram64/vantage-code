// Flies the ten real Saturn V launches and Saturn V's heaviest lift, and writes what the page shows: node lab/flight/run.mjs
import { readFileSync, writeFileSync } from 'node:fs';
import { LB, FT, PSF, saturn } from '../../src/views/lab/flight/apollo.ts';
import { SATURN } from '../../src/views/lab/flight/build.ts';
import { instantiate } from '../../src/views/lab/flight/engine.ts';
import { flightPath, launch, setSky } from '../../src/views/lab/flight/launch.ts';
import { capacity } from '../../src/views/lab/flight/trials.ts';

const file = (p) => new URL(p, import.meta.url), json = (p) => JSON.parse(readFileSync(file(p)));
const round = (v, n = 0) => Number(v.toFixed(n));

export async function compare() {
  const engine = await instantiate(readFileSync(file('../../public/lab/flight/rocket.wasm')));
  const { flights, beforeLiftoff } = json('apollo.json'), air = json('apollo-air.json');
  const rows = flights.map((f) => {
    const craft = saturn(f, beforeLiftoff), day = air[f.name] ?? null, r = f.real;
    setSky(engine, day);
    const l = launch(engine, craft);
    return {
      name: f.name, balloon: day && { day: day.day, hour: day.hour }, orbit: l.end === 'orbit',
      cutoff: [round(l.time, 1), r.cutoff], fuel: [round(craft.stages[2].prop - l.left), round(r.s3used * LB)],
      mach1: [round(l.mach1Time, 1), r.mach1], mach1Height: [round(l.mach1Height), round(r.mach1Alt * FT)],
      push: [round(l.maxQ), round(r.maxqPsf * PSF)], pushTime: [round(l.maxQTime, 1), r.maxq], gees: [round(l.gees[0], 2), r.g1], speed: [round(l.fastest[1]), round(r.v2 * FT)],
      path: f.name === 'Apollo 11' ? flightPath(engine, l.rows).filter((_, i) => i % 5 === 0).map((m) => [round(m.t), round(m.height / 1000, 1), round(m.speed)]) : undefined,
    };
  });
  setSky(engine, null);
  return { flights: rows, lift: { ours: round(capacity(engine, SATURN), 1), real: 129.2 } };
}

if (process.argv[1]?.endsWith('run.mjs')) {
  const { flights, lift } = await compare();
  const out = {
    generated: new Date().toISOString(),
    sources: [
      { name: 'Apollo by the Numbers, NASA SP-2000-4029', url: 'https://ntrs.nasa.gov/citations/20010008244', licence: 'US government work' },
      { name: 'Weather balloons over Cape Canaveral, NOAA IGRA', url: 'https://www.ncei.noaa.gov/products/weather-balloon/integrated-global-radiosonde-archive', licence: 'Public domain, NOAA' },
      { name: 'F-16 wind tunnel tests, NASA TP-1538', url: 'https://ntrs.nasa.gov/citations/19800005879', licence: 'US government work' },
    ],
    limits: [
      'Forces come from the standard formulas engineers use for a first design, not from simulating every swirl of air.',
      'The live wind tunnel solves the air in two dimensions and leaves out friction.',
      'Empty weights are estimated from real vehicles. A real design would be weighed part by part.',
    ],
    flights, lift,
  };
  writeFileSync(file('../../public/lab/flight/results.json'), JSON.stringify(out));
  const off = flights.map((f) => Math.abs(f.cutoff[0] - f.cutoff[1]));
  console.log(flights.map((f) => `${f.name}: ${f.cutoff.join(' / ')}`).join('\n'), '\naverage miss', off.reduce((a, b) => a + b) / off.length, 'worst', Math.max(...off), 'lift', lift);
}
