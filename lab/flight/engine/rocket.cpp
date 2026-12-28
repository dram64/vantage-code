// Launch to orbit: a point mass with real engines, drag, wind and staging around a turning Earth,
// plus the loads, balance and heat that decide whether the vehicle survives.
#include "core.h"

constexpr double MU = 3.986004418e14, RE = 6371000, SPIN = 7.2921159e-5, LAT = 28.6 * DEG;
constexpr int STAGES = 3, ROWS = 1400, COLS = 13, LEVELS = 40;

struct Vec { double x, y, z; };
static Vec operator+(Vec a, Vec b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
static Vec operator-(Vec a, Vec b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
static Vec operator*(Vec a, double k) { return {a.x * k, a.y * k, a.z * k}; }
static double dot(Vec a, Vec b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static double len(Vec a) { return std::sqrt(dot(a, a)); }
static Vec cross(Vec a, Vec b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }

/** One stage. Times count from its own ignition; `inboard` engines stop at `tIn`; from `tLow` each engine runs at `low` of full flow. */
struct Stage { double prop, spare, dry, engines, flow, isp, exitArea, tIn, inboard, tLow, low, rise, coast, skirt, tSkirt, length, radius, gimbal; };
/** Everything the flight needs, in the order the page writes it. */
struct Craft {
  double stages, payload, tower, tTower, nose, noseShape, fin, finRoot, finTip, strength, thickAir, orbit, azimuth, tilt, maxQ, side, maxG;
  Stage s[STAGES];
};
static Craft craft;
/** One balloon's reading: height, pressure, temperature, wind toward the east and north. No rows = the standard, windless day. */
static double sky[5][LEVELS];
static int levels = 0;
static double path[ROWS * COLS], result[40];

enum End { ORBIT = 0, STUCK = 1, CRUSHED = 2, TUMBLED = 3, SHORT = 4 };

EXPORT(craft) double *craftPtr() { return &craft.stages; }
EXPORT(sky) double *skyPtr() { return sky[0]; }
EXPORT(setLevels) void setLevels(double n) { levels = (int)n; }
EXPORT(path) double *pathPtr() { return path; }
EXPORT(result) double *resultPtr() { return result; }

/** The air that day; above the balloon it carries on as the standard atmosphere, at the pressure the balloon left it. */
static Air today(double z) {
  Air a = air(z);
  if (levels > 0) {
    const double top = sky[0][levels - 1];
    if (z < top) { a.p = std::exp(lookup(sky[0], sky[1], levels, z)); a.T = lookup(sky[0], sky[2], levels, z); }
    else {
      const double off = clamp(1 - (z - top) / 10000, 0, 1);
      a.p *= std::exp(sky[1][levels - 1]) / air(top).p; a.T += (sky[2][levels - 1] - air(top).T) * off;
    }
    a.rho = a.p / (RAIR * a.T); a.a = std::sqrt(GAMMA * RAIR * a.T); a.mu = 1.458e-6 * a.T * std::sqrt(a.T) / (a.T + 110.4);
  }
  a.rho *= craft.thickAir;
  return a;
}

// ---- Aerodynamics: component build-up after Barrowman 1967 and Niskanen 2013 ----

struct Shape { double cd, cna, cp; };

/** Drag coefficient, lift slope per radian and centre of pressure (metres from the nose) of the stages from `first` up. */
static Shape shape(int first, double M, double reynoldsPerM, double power) {
  const int n = (int)craft.stages;
  double area = 0, at = craft.nose, wet = 0, cna = 0, moment = 0, wave = 0;
  for (int i = first; i < n; i++) if (craft.s[i].radius > area) area = craft.s[i].radius;
  const double R = area; area = PI * R * R;
  const double top = craft.s[n - 1].radius, slim = top / craft.nose, sine = slim / std::sqrt(1 + slim * slim);
  // Nose drag: a cone's above Mach 1.3, faded in from Mach 0.8; rounder noses scale it.
  const double kind = craft.noseShape == 0 ? 1 : craft.noseShape == 1 ? .82 : 1.9;
  auto cone = [&](double s) {
    const double m = M > 1.3 ? M : 1.3, full = 2.1 * s * s + .5 * s / std::sqrt(m * m - 1);
    const double t = clamp((M - .8) / .5, 0, 1);
    return .8 * s * s * (1 - t) + full * t;
  };
  double share = (top * top) / (R * R);
  wave += cone(sine) * kind * share;
  cna += 2 * share; moment += 2 * share * craft.nose * (craft.noseShape == 0 ? .667 : .466);
  wet += PI * top * craft.nose * 1.2;
  double above = top;
  for (int i = n - 1; i >= first; i--) {
    const Stage &s = craft.s[i];
    if (s.radius != above) {
      const double step = (s.radius * s.radius - above * above) / (R * R);
      if (step > 0) wave += cone(.35) * step;
      cna += 2 * step; moment += 2 * step * at;
      above = s.radius;
    }
    wet += 2 * PI * s.radius * s.length; at += s.length;
  }
  const double total = at;
  if (first == 0 && craft.fin > 0) {
    const double r = craft.s[0].radius, cr = craft.finRoot, ct = craft.finTip, sp = craft.fin;
    const double mid = std::sqrt(sp * sp + .25 * (cr - ct) * (cr - ct)), beta = std::sqrt(std::fabs(M * M - 1) > .2 ? std::fabs(M * M - 1) : .2);
    const double sub = (1 + r / (sp + r)) * 16 * (sp / (2 * r)) * (sp / (2 * r)) / (1 + std::sqrt(1 + std::pow(2 * mid / (cr + ct), 2)));
    const double sup = (1 + r / (sp + r)) * 2 * (4 / beta) * sp * (cr + ct) / 2 / area;
    const double f = M > 1.2 && sup < sub ? sup : sub;
    cna += f; moment += f * (total - .55 * cr);
    const double plan = 4 * sp * (cr + ct) / 2;
    wet += 2 * plan;
    if (M > .9) wave += 4 * .05 * .05 / beta * plan / area * clamp((M - .9) / .3, 0, 1);
  }
  const double re = reynoldsPerM * total > 1e5 ? reynoldsPerM * total : 1e5;
  const double friction = .455 / std::pow(std::log10(re), 2.58) / std::pow(1 + .144 * M * M, .65) * wet / area * (1 + .5 / (total / (2 * R)));
  // A burning engine fills most of the empty wake behind the base.
  const double base = (M < 1 ? .12 + .13 * M * M : .25 / M) * (power > 0 ? .5 : 1);
  return {friction + wave + base, cna, moment / cna};
}

/** Centre of mass (metres from the nose) with this much propellant left in the bottom stage. */
static double balance(int first, double left, double tower) {
  const int n = (int)craft.stages;
  double at = craft.nose, m = craft.payload + tower, sum = craft.payload * craft.nose * .75 + tower * craft.nose * .2;
  for (int i = n - 1; i >= first; i--) {
    const Stage &s = craft.s[i];
    const double prop = i == first ? left : s.prop, fill = s.prop > 0 ? prop / s.prop : 0;
    // Two full tanks settle toward the bottom as they drain; engines pull the empty weight aft.
    sum += s.dry * (at + .62 * s.length) + prop * (at + s.length * (.88 - .38 * fill)) + s.skirt * at;
    m += s.dry + prop + s.skirt; at += s.length;
  }
  return sum / m;
}

// ---- Flight ----

struct State { Vec r, v; double m; };
struct Flight {
  State s; double t, burned; int stage; bool skirtOn, towerOn;
  double maxQ, maxQT, maxQAlt, mach1T, mach1Alt, g[STAGES], fast[STAGES], bend, bendT, gimbal, gimbalT, hot, startThrust;
  End end; double endT, endAlt, left, meco;
};
static Vec north, normal, east0;
static double kickNow, slopeA, slopeB, steerT0;
static int rows;

static Vec wind(double z, Vec up) {
  if (levels < 1) return {0, 0, 0};
  const Vec c = cross(north, up), e = c * (1 / len(c)), n = cross(up, e);
  const double fade = clamp(1 - (z - sky[0][levels - 1]) / 15000, 0, 1);
  return e * (fade * lookup(sky[0], sky[3], levels, z)) + n * (fade * lookup(sky[0], sky[4], levels, z));
}

struct Push { double thrust, flow; };
static Push push(const Stage &s, double tau, double p) {
  if (tau < 0) return {0, 0};
  const double on = s.engines - (s.tIn >= 0 && tau >= s.tIn ? s.inboard : 0);
  const double level = s.tLow >= 0 && tau >= s.tLow ? s.low : 1;
  const double flow = on * s.flow * level * (1 + s.rise * tau);
  const double thrust = flow * s.isp * G0 - on * s.exitArea * p;
  return {thrust > 0 ? thrust : 0, flow};
}

struct Look { Vec dir, up; double z, q, M, thrust, flow, drag, speed, angle; };

/** Forces and pointing at one instant. `tau` is time since this stage lit; the first stage lifts, tips over, then follows its own path. */
static Look look(const Flight &f, const State &s, double t, double tau, bool guided) {
  Look o;
  const double r = len(s.r); o.up = s.r * (1 / r); o.z = r - RE;
  const Air a = today(o.z > 0 ? o.z : 0);
  const double rho = o.z < 0 ? 0 : a.rho;
  const Vec ground = s.v - cross(north, s.r) * SPIN, rel = ground - (o.z < 60000 ? wind(o.z, o.up) : Vec{0, 0, 0});
  o.speed = len(ground);
  const double v = len(rel); o.q = .5 * rho * v * v; o.M = v / a.a;
  Push p = push(craft.s[f.stage], tau, a.p);
  // Engines ease off to spare the crew, as Saturn V did by stopping its middle engine early.
  if (craft.maxG > 0 && p.thrust > craft.maxG * G0 * s.m) { const double k = craft.maxG * G0 * s.m / p.thrust; p.thrust *= k; p.flow *= k; }
  o.thrust = p.thrust; o.flow = p.flow;
  const Vec along = [&] { Vec c = cross(normal, o.up); return c * (1 / len(c)); }();
  if (guided) {
    const double k = slopeA + slopeB * (t - steerT0), c = 1 / std::sqrt(1 + k * k);
    o.dir = along * c + o.up * (k * c);
  } else {
    const double rise = dot(ground, o.up), run = dot(ground, along), begin = craft.tilt;
    if (t < begin) o.dir = o.up;
    else {
      const double tip = kickNow * clamp((t - begin) / 12, 0, 1), path = std::atan2(run, rise > .1 ? rise : .1);
      const double lean = path > tip ? path : tip;
      o.dir = o.up * std::cos(lean) + along * std::sin(lean);
    }
  }
  const double flat = v > 1 ? clamp(dot(o.dir, rel) / v, -1, 1) : 1; o.angle = std::acos(flat);
  const Shape sh = o.q > 1 ? shape(f.stage, o.M, rho * v / a.mu, p.thrust) : Shape{0, 2, 0};
  double R = 0; for (int i = f.stage; i < (int)craft.stages; i++) if (craft.s[i].radius > R) R = craft.s[i].radius;
  o.drag = o.q * PI * R * R * sh.cd;
  return o;
}

static State rate(const Flight &f, const State &s, double t, double tau, bool guided) {
  const Look o = look(f, s, t, tau, guided);
  const double r = len(s.r);
  const Vec ground = s.v - cross(north, s.r) * SPIN; const double v = len(ground);
  Vec a = o.up * (-MU / (r * r)) + o.dir * (o.thrust / s.m);
  if (v > 1) a = a - ground * (o.drag / (s.m * v));
  return {s.v, a, -o.flow};
}

static void step(Flight &f, double h, double tau, bool guided) {
  auto plus = [](const State &s, const State &d, double k) { return State{s.r + d.r * k, s.v + d.v * k, s.m + d.m * k}; };
  const State k1 = rate(f, f.s, f.t, tau, guided), k2 = rate(f, plus(f.s, k1, h / 2), f.t + h / 2, tau + h / 2, guided),
    k3 = rate(f, plus(f.s, k2, h / 2), f.t + h / 2, tau + h / 2, guided), k4 = rate(f, plus(f.s, k3, h), f.t + h, tau + h, guided);
  f.s = plus(f.s, {k1.r + (k2.r + k3.r) * 2 + k4.r, k1.v + (k2.v + k3.v) * 2 + k4.v, k1.m + (k2.m + k3.m) * 2 + k4.m}, h / 6);
  f.t += h;
}

static void note(const Flight &f, const Look &o, double gees, double hot, double gimbal) {
  if (rows >= ROWS) return;
  const Vec up0 = Vec{std::cos(LAT), 0, std::sin(LAT)};
  const double turn = SPIN * f.t, c = std::cos(turn), s = std::sin(turn);
  const Vec pad = {up0.x * c, up0.x * s, up0.z};
  double *p = path + COLS * rows++;
  p[0] = f.t; p[1] = o.z; p[2] = RE * std::acos(clamp(dot(o.up, pad), -1, 1)); p[3] = len(f.s.v); p[4] = o.speed; p[5] = f.s.m;
  p[6] = o.q; p[7] = o.M; p[8] = gees; p[9] = std::acos(clamp(dot(o.dir, o.up), -1, 1)); p[10] = gimbal; p[11] = hot; p[12] = f.stage;
}

static Flight begin() {
  Flight f = {};
  north = {0, 0, 1};
  const Vec up = {std::cos(LAT), 0, std::sin(LAT)};
  east0 = {0, 1, 0};
  const Vec n = cross(up, east0), heading = east0 * std::sin(craft.azimuth) + n * std::cos(craft.azimuth);
  normal = cross(up, heading);
  f.s.r = up * RE; f.s.v = cross(north, f.s.r) * SPIN;
  f.s.m = craft.payload + craft.tower;
  for (int i = 0; i < (int)craft.stages; i++) f.s.m += craft.s[i].dry + craft.s[i].prop + craft.s[i].skirt;
  f.towerOn = craft.tower > 0; f.skirtOn = true;
  f.end = SHORT;
  return f;
}

/** The air's hard work on the vehicle: pressure, bending, steering and nose heat. Returns false when it breaks. */
static bool survive(Flight &f, const Look &o, double left, double &gimbal, double &hot) {
  const Air a = today(o.z > 0 ? o.z : 0);
  if (o.q > f.maxQ && f.stage == 0) { f.maxQ = o.q; f.maxQT = f.t; f.maxQAlt = o.z; }
  if (!f.mach1T && o.M >= 1) { f.mach1T = f.t; f.mach1Alt = o.z; }
  // Sutton and Graves 1971 heating at the tip, balanced by the glow of the skin (emissivity 0.8).
  const double tip = craft.s[(int)craft.stages - 1].radius * (craft.noseShape == 2 ? .8 : .15), v = o.M * a.a;
  const double heat = 1.7415e-4 * std::sqrt(a.rho / tip) * v * v * v;
  hot = std::pow(heat / (.8 * 5.670374e-8) + a.T * a.T * a.T * a.T, .25);
  if (hot > f.hot) f.hot = hot;
  gimbal = 0;
  const Stage &s = craft.s[f.stage];
  if (o.q > 200 && o.thrust > 0) {
    const Shape sh = shape(f.stage, o.M, a.rho * v / a.mu, o.thrust);
    double R = 0, L = craft.nose; for (int i = f.stage; i < (int)craft.stages; i++) { if (craft.s[i].radius > R) R = craft.s[i].radius; L += craft.s[i].length; }
    // A sudden 9 m/s gust on top of the day's wind.
    const double angle = o.angle + std::atan2(9., v > 30 ? v : 30), side = o.q * PI * R * R * sh.cna * angle;
    const double cg = balance(f.stage, left, f.towerOn ? craft.tower : 0);
    gimbal = side * (cg - sh.cp) / (o.thrust * (L - cg));
    const double bend = o.q * angle;
    if (bend > f.bend) { f.bend = bend; f.bendT = f.t; }
    if (gimbal > f.gimbal) { f.gimbal = gimbal; f.gimbalT = f.t; }
    if (f.stage == 0 && gimbal > s.gimbal) { f.end = TUMBLED; return false; }
  }
  if (o.q > craft.maxQ * craft.strength || (craft.side > 0 && f.bend > craft.side * craft.strength)) { f.end = CRUSHED; return false; }
  return true;
}

/** Burns the first stage: straight up, a small tip, then a fall sideways that gravity steers. */
static bool boost(Flight &f, bool record) {
  Stage &s = craft.s[0];
  const Look start = look(f, f.s, 0, 0, false);
  f.startThrust = start.thrust / (f.s.m * G0);
  if (f.startThrust <= 1) { f.end = STUCK; return false; }
  const double floor = f.s.m - s.prop + s.spare; bool solo = craft.stages == 1, turned = false;
  double tau = 0; const double h = .25;
  for (int i = 0; i < 6000; i++) {
    const Look o = look(f, f.s, f.t, tau, false);
    const double gees = (o.thrust - o.drag) / (f.s.m * G0); double gimbal, hot;
    if (gees > f.g[0]) f.g[0] = gees;
    if (o.speed > f.fast[0]) f.fast[0] = o.speed;
    const bool ok = survive(f, o, f.s.m - floor + s.spare, gimbal, hot);
    if (record && i % 4 == 0) note(f, o, gees, hot, gimbal);
    if (!ok) { f.endT = f.t; f.endAlt = o.z; return false; }
    if (f.t > 5 && o.z <= 0) { f.end = SHORT; f.endT = f.t; f.endAlt = 0; return false; }
    if (solo && f.maxQ > 0 && o.z > 45000 && o.q < 1500) turned = true;
    if (f.s.m <= floor || turned) break;
    const double room = (f.s.m - floor) / (o.flow > 0 ? o.flow : 1), d = room < h ? room + 1e-9 : h;
    step(f, d, tau, false); tau += d;
  }
  f.burned = tau;
  return true;
}

struct Miss { double alt, climb; };
/** Flies everything after the first stage with the tangent of the pitch angle changing steadily with time. Stops at orbit speed. */
static Miss insert(Flight &f, bool record) {
  const double goal = RE + craft.orbit, speed = std::sqrt(MU / goal);
  const bool solo = craft.stages == 1; int first = solo ? 0 : 1;
  f.meco = 0;
  for (int i = first; i < (int)craft.stages; i++) {
    const Stage &s = craft.s[i]; double tau = solo ? f.burned : -s.coast;
    if (!solo) { f.s.m -= craft.s[i - 1].dry + craft.s[i - 1].spare + (f.skirtOn ? craft.s[i - 1].skirt : 0); f.stage = i; f.skirtOn = true; }
    double mStage = craft.payload + (f.towerOn ? craft.tower : 0) + s.dry + s.skirt * (f.skirtOn ? 1 : 0);
    for (int j = i + 1; j < (int)craft.stages; j++) mStage += craft.s[j].dry + craft.s[j].prop + craft.s[j].skirt;
    double floor = mStage + s.spare; const double h = 1; int k = 0;
    for (int guard = 0; guard < 4000; guard++, k++) {
      if (f.skirtOn && tau >= s.tSkirt && s.skirt > 0) { f.s.m -= s.skirt; floor -= s.skirt; f.skirtOn = false; }
      if (f.towerOn && f.t >= craft.tTower) { f.s.m -= craft.tower; floor -= craft.tower; f.towerOn = false; }
      const Look o = look(f, f.s, f.t, tau, true);
      const double gees = o.thrust / (f.s.m * G0), v = len(f.s.v);
      if (gees > f.g[i]) f.g[i] = gees;
      if (o.speed > f.fast[i]) f.fast[i] = o.speed;
      if (record) note(f, o, gees, 0, 0);
      const double need = speed - v;
      if (need <= 1e-3) { f.end = ORBIT; f.left = f.s.m - floor; f.meco = f.t; goto done; }
      if (record && o.z < 0) { f.endT = f.t; f.endAlt = 0; goto done; }
      const double room = f.s.m - floor;
      if (room <= 1e-6 && tau > 0) break;
      double d = h;
      if (tau < 0) d = -tau < h ? -tau : h;
      else {
        if (room / o.flow < d) d = room / o.flow;
        const double events[] = {s.tIn, s.tLow, s.tSkirt};
        for (double e : events) if (tau < e && tau + d > e) d = e - tau;
        const State g = rate(f, f.s, f.t, tau, true); const double up = dot(g.v, f.s.v) / v;
        if (up > 0 && need / up < d) d = need / up;
      }
      if (d < 1e-6) d = 1e-6;
      step(f, d, tau, true); tau += d;
    }
    f.meco = f.t;
  }
  f.endT = f.t; f.endAlt = len(f.s.r) - RE;
done:
  const Vec up = f.s.r * (1 / len(f.s.r));
  return {len(f.s.r) - goal, dot(f.s.v, up)};
}

static double goodA, goodB;
static double size(Miss m) { return std::fabs(m.alt) / 1000 + std::fabs(m.climb) / 5; }
static Miss trial(const Flight &from, double a, double b) { slopeA = a; slopeB = b; Flight f = from; return insert(f, false); }

/** Newton's method on the two steering numbers, with shorter steps when one does not help, until the flight ends level at the wanted height. */
static double settle(const Flight &from, double &a, double &b) {
  Miss m = trial(from, a, b);
  for (int k = 0; k < 12 && size(m) > .08; k++) {
    const double da = 1e-4, db = 1e-7;
    const Miss ma = trial(from, a + da, b), mb = trial(from, a, b + db);
    const double aa = (ma.alt - m.alt) / da, ab = (mb.alt - m.alt) / db, ca = (ma.climb - m.climb) / da, cb = (mb.climb - m.climb) / db, det = aa * cb - ab * ca;
    if (!(std::fabs(det) > 1e-9)) break;
    double sa = clamp((-m.alt * cb + m.climb * ab) / det, -.6, .6), sb = clamp((-m.climb * aa + m.alt * ca) / det, -.002, .002);
    bool helped = false;
    for (int h = 0; h < 5; h++, sa /= 2, sb /= 2) {
      const Miss t = trial(from, a + sa, b + sb);
      if (size(t) < size(m)) { a += sa; b += sb; m = t; helped = true; break; }
    }
    if (!helped) break;
  }
  return size(m);
}

static bool steer(const Flight &from, Flight &out, bool record) {
  steerT0 = from.t;
  const double guess[4][2] = {{goodA, goodB}, {.45, -.0011}, {.8, -.0016}, {1.3, -.0024}};
  double a = 0, b = 0, off = 1e9;
  for (const auto &g : guess) {
    double x = g[0], y = g[1]; const double d = settle(from, x, y);
    if (d < off) { off = d; a = x; b = y; }
    if (off < 2) break;
  }
  if (off < 2) { goodA = a; goodB = b; }
  slopeA = a; slopeB = b; out = from; const Miss m = insert(out, record);
  if (out.end == ORBIT && size(m) > 8) out.end = SHORT;
  return out.end == ORBIT;
}

/** Speed the rocket still had in its tanks at orbit, or minus what it lacked. */
static double margin(const Flight &f) {
  if (f.end == ORBIT) { const Stage &s = craft.s[f.stage]; return s.isp * G0 * std::log(f.s.m / (f.s.m - f.left)); }
  if (f.end == SHORT) { const double lack = std::sqrt(MU / (RE + craft.orbit)) - len(f.s.v); return -(lack > 1 ? lack : 1) - (f.endAlt < craft.orbit ? (craft.orbit - f.endAlt) * .01 : 0); }
  return -1e4;
}

static Flight fly(double kick, bool record) {
  kickNow = kick; rows = 0;
  Flight f = begin();
  if (!boost(f, record)) return f;
  Flight out; steer(f, out, record);
  return out;
}

/** Tries first-tilt angles and keeps the one that leaves most in the tanks. */
static double best(double &score) {
  double at = 0; score = -1e9;
  auto attempt = [&](double k) { const double s = margin(fly(k, false)); if (s > score) { score = s; at = k; } };
  for (double k = .5; k <= 12; k *= 1.35) attempt(k * DEG);
  for (double w = .16; w > .02; w /= 2) { const double c = at; attempt(c * (1 - w)); attempt(c * (1 + w)); }
  return at;
}

static void report(const Flight &f, double kick) {
  double *o = result;
  *o++ = f.end; *o++ = margin(f); *o++ = kick; *o++ = f.end == ORBIT ? f.meco : f.endT; *o++ = f.end == ORBIT ? len(f.s.r) - RE : f.endAlt;
  *o++ = f.left; *o++ = f.maxQ; *o++ = f.maxQT; *o++ = f.maxQAlt; *o++ = f.mach1T; *o++ = f.mach1Alt; *o++ = f.gimbal; *o++ = f.gimbalT; *o++ = f.bend; *o++ = f.bendT;
  *o++ = f.hot; *o++ = f.startThrust; for (double g : f.g) *o++ = g; for (double v : f.fast) *o++ = v; *o++ = rows; *o++ = f.stage; *o++ = len(f.s.v); *o++ = f.s.m;
}

/** Flies `craft`. With kick 0 it first finds the best tilt. Returns how the flight ended. */
EXPORT(launch) double launch(double kick) {
  goodA = .45; goodB = -.0011;
  double score; if (kick <= 0) kick = best(score);
  const Flight f = fly(kick, true); report(f, kick);
  return f.end;
}
