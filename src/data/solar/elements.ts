/**
 * JPL "Approximate Positions of the Planets", Table 1 (E.M. Standish & J.G.
 * Williams 1992): Keplerian elements and rates per Julian century, mean
 * ecliptic and equinox J2000, valid 1800–2050 AD.
 * https://ssd.jpl.nasa.gov/planets/approx_pos.html
 * "Earth" is the table's Earth-Moon barycentre row. Pluto: the same table as
 * JPL published it until 2019 (txt/p_elem_t1.txt); JPL has since removed it.
 *
 * Used for orbit outlines, Kepler's third law and Jupiter's mean longitude, and for
 * APPROXIMATE planet positions until the Horizons snapshot exists.
 */

/** a (au), e, I, L, long. perihelion, long. node (deg), then the same six rates per century. */
type Row = readonly [number, number, number, number, number, number, number, number, number, number, number, number];

export const TABLE1: Record<string, Row> = {
  Mercury: [0.38709927, 0.20563593, 7.00497902, 252.2503235, 77.45779628, 48.33076593, 0.00000037, 0.00001906, -0.00594749, 149472.67411175, 0.16047689, -0.12534081],
  Venus: [0.72333566, 0.00677672, 3.39467605, 181.9790995, 131.60246718, 76.67984255, 0.0000039, -0.00004107, -0.0007889, 58517.81538729, 0.00268329, -0.27769418],
  Earth: [1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0, 0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0],
  Mars: [1.52371034, 0.0933941, 1.84969142, -4.55343205, -23.94362959, 49.55953891, 0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343],
  Jupiter: [5.202887, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909, -0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106],
  Saturn: [9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448, -0.0012506, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794],
  Uranus: [19.18916464, 0.04725744, 0.77263783, 313.23810451, 170.9542763, 74.01692503, -0.00196176, -0.00004397, -0.00242939, 428.48202785, 0.40805281, 0.04240589],
  Neptune: [30.06992276, 0.00859048, 1.77004347, -55.12002969, 44.96476227, 131.78422574, 0.00026291, 0.00005105, 0.00035372, 218.45945325, -0.32241464, -0.00508664],
  Pluto: [39.48211675, 0.2488273, 17.14001206, 238.92903833, 224.06891629, 110.30393684, -0.00031596, 0.0000517, 0.00004818, 145.20780515, -0.04062942, -0.01183482],
};

const RAD = Math.PI / 180;

/** Element k (0–5) at T Julian centuries from J2000. */
const at = (r: Row, k: number, T: number) => r[k] + r[k + 6] * T;

/** Mean longitude L (deg) at T centuries from J2000. */
export const meanLongitude = (r: Row, T: number) => at(r, 3, T);

/** Sidereal period in years from the mean-longitude rate. */
export const periodYears = (r: Row) => 36000 / r[9];

/** The orbit at T: a, e, and the rotation from the orbital plane (x to perihelion) to the ecliptic. */
function frame(r: Row, T: number) {
  const a = at(r, 0, T);
  const e = at(r, 1, T);
  const I = at(r, 2, T) * RAD;
  const node = at(r, 5, T) * RAD;
  const w = at(r, 4, T) * RAD - node;
  const [cw, sw, cO, sO, cI, sI] = [Math.cos(w), Math.sin(w), Math.cos(node), Math.sin(node), Math.cos(I), Math.sin(I)];
  const toEcliptic = (x: number, y: number): [number, number, number] => [
    (cw * cO - sw * sO * cI) * x + (-sw * cO - cw * sO * cI) * y,
    (cw * sO + sw * cO * cI) * x + (-sw * sO + cw * cO * cI) * y,
    sw * sI * x + cw * sI * y,
  ];
  return { a, e, toEcliptic };
}

/** n points of the osculating ellipse at T, Sun-centred ecliptic AU. */
export function orbitPoints(r: Row, T: number, n: number): Array<[number, number, number]> {
  const { a, e, toEcliptic } = frame(r, T);
  const b = a * Math.sqrt(1 - e * e);
  return Array.from({ length: n + 1 }, (_, i) => {
    const E = (2 * Math.PI * i) / n;
    return toEcliptic(a * (Math.cos(E) - e), b * Math.sin(E));
  });
}

/** Sun-centred ecliptic position (AU) at T, solving Kepler's equation as JPL's page describes. */
export function position(r: Row, T: number): [number, number, number] {
  const { a, e, toEcliptic } = frame(r, T);
  const M = ((((at(r, 3, T) - at(r, 4, T)) % 360) + 540) % 360 - 180) * RAD;
  let E = M + e * Math.sin(M);
  for (let k = 0; k < 8; k++) E -= (E - e * Math.sin(E) - M) / (1 - e * Math.cos(E));
  return toEcliptic(a * (Math.cos(E) - e), a * Math.sqrt(1 - e * e) * Math.sin(E));
}

const HORIZONS_ID: Record<string, string> = { Mercury: '199', Venus: '299', Earth: '399', Mars: '499', Jupiter: '599', Saturn: '699', Uranus: '799', Neptune: '899', Pluto: '999' };

/**
 * Planets from Table 1 alone, sampled like the snapshot ([d, x, y, z, vx, vy, vz], d = days from J2000)
 * over ±spanDays around d0, so the tab shows planets before `npm run snapshot:jpl` has run.
 * JPL gives their accuracy as 15″ (Mercury) to 600″ (Saturn) over 1800–2050.
 */
export function approxPlanets(d0: number, spanDays: number): Array<{ id: string; name: string; samples: number[] }> {
  return Object.entries(TABLE1).map(([name, r]) => {
    const step = name === 'Mercury' ? 2 : 5;
    const samples: number[] = [];
    for (let d = d0 - spanDays; d <= d0 + spanDays; d += step) {
      const p = position(r, d / 36525);
      const a = position(r, (d - 0.5) / 36525);
      const b = position(r, (d + 0.5) / 36525);
      samples.push(d, ...p, b[0] - a[0], b[1] - a[1], b[2] - a[2]);
    }
    return { id: HORIZONS_ID[name], name, samples };
  });
}
