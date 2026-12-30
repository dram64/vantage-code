// Fighter-jet sizing and performance, the way a first design study does it. SI units; pounds and feet only inside the FLOPS weight formulas.
// Sources: weights, FLOPS (NASA/TM-2017-219627); thrust and low-speed lift and drag, F-16 (NASA TP-1538); aerodynamics, Raymer,
// "Aircraft Design: A Conceptual Approach" and USAF DATCOM; vortex lift, Polhamus (NASA TN D-3767).
// Only the FIT constants below were adjusted, and only on the F-16. Tail arm, fin size, lift at zero angle, the angle limit and the
// drag-due-to-lift schedule are also read off the F-16. No other jet was used to set a number.
#include "core.h"
#include <initializer_list>

namespace {

constexpr double FIT_WEIGHT = 1.043;    // F-16A empty weight, 6,607 kg
constexpr double FIT_FRICTION = 1.5;  // F-16 zero-lift drag coefficient, 0.0202 (TP-1538)
constexpr double FIT_WAVE = 2.0;      // Raymer's middle value for fighters; it already gave the F-16A's Mach 2.02
constexpr double FIT_VORTEX = .6;     // F-16 lift at 20 to 30 degrees (TP-1538)

constexpr double TAPER = .23, ALPHA_REF = 40 * DEG;
constexpr double G_LIMIT = 9, SAFETY = 1.5, Q_LIMIT = 102100;  // Mach 1.2 at sea level, the F-16's published limit
constexpr double UNSTABLE = .05, SKIN_LIMIT = .15, RUN_LIMIT = 2500;
constexpr double SHELL = 23;                      // kg of fighter fuselage per square metre of its surface: the usual textbook figure, not rechecked at the source
constexpr double OFF = 1.2298;                    // lift-off speed over the slowest it can fly: 1.1 / sqrt(0.8), as in the runway sum
constexpr double FIN_VOLUME = .113;               // F-16, 5.09 m2
constexpr double FIN_SLOPE = 3, STEADY = .1;      // fin lift per radian; least yaw stability, per radian (Raymer, chapter 16)
constexpr double STUB_LOAD = 1200;                 // kg on each square metre of wing outside the body. The F-104, the heaviest loaded of our seven, carries about 900
constexpr double ROOT = .55;                      // longest the wing may be where it joins, as a share of the body
constexpr double TIRES = 225 * .514444;           // fastest the wheels may still be on the ground, m/s: 225 knots. Our own limit, not taken from a data sheet
constexpr double FIN_LIMIT = .3;                  // of the wing; the seven real jets need 0.19 to 0.22 by this sum
constexpr double LB = .45359237, FT = .3048, FT2 = FT * FT, KN_LB = 224.809;

enum Problem { TAIL = 1, WING = 2, TAKEOFF = 4, ENGINE_FIT = 8, FUEL_FIT = 16, UNSTEADY = 32, TOO_FAST = 64, STUBBY = 128, WING_FIT = 256 };
enum Stop { THRUST, HEAT, PRESSURE };
constexpr int INPUTS = 11;

struct Material { double strength, weight, hot; };
// Ultimate strength (Pa), weight of the skin's share of the structure against aluminium, highest skin temperature (K).
constexpr Material SKINS[3] = {{500e6, 1, 400}, {900e6, 1.14, 700}, {1240e6, 1.57, 755}};
constexpr double SKIN_SHARE = .4;

struct Design { double wing, span, sweep, thick, length, width, engines, thrust, fuel, tail, skin; };

constexpr double TM[5] = {.2, .4, .6, .8, 1}, TH[6] = {0, 3048, 6096, 9144, 12192, 15240}, T_STATIC = 106000;
constexpr double T_MAX[5][6] = {{95276, 69834, 49929, 32573, 19727, 11565}, {100970, 74993, 54488, 36269, 22240, 12610},
  {107820, 84112, 61204, 41300, 25354, 14300}, {115959, 93742, 71057, 49440, 30513, 17570}, {128485, 103723, 81398, 59977, 38440, 22494}};
constexpr double T_MIL[5][6] = {{56401, 40699, 28080, 17970, 10987, 6227}, {56089, 41420, 29401, 19082, 11565, 6939},
  {56223, 43764, 31536, 20728, 12632, 7384}, {55111, 45263, 34472, 23663, 14456, 8585}, {51953, 43804, 35806, 27133, 16902, 10275}};

double smooth(double x, double a, double b) { x = clamp((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); }

/** Low-bypass turbofan thrust against sea-level static (Mattingly, Heiser and Pratt, "Aircraft Engine Design", chapter 2).
 *  Used only as a ratio to its own value at Mach 1, to carry NASA's table on to higher speeds. */
double lapse(double M, const Air &a, bool burner) {
  constexpr double TR = 1.07;
  const double ram = 1 + .2 * M * M, theta = a.T / 288.15 * ram, delta = a.p / 101325 * std::pow(ram, 3.5);
  return delta * (1 - (burner ? 3.5 : 3.8) * (theta > TR ? (theta - TR) / theta : 0));
}

/** One height: air, and thrust per newton of static thrust with and without afterburner, Mach 0 to 3.5. */
constexpr int NM = 141, NH = 51;
constexpr double DM = .025, DH = 500;
double RATIO[2][NH][NM];
Air AIR[NH];
double LOG_M[NM], COMPRESS[NM];

double table(const double (&t)[5][6], double M, double z, const Air &a) {
  double row[5];
  for (int i = 0; i < 5; i++) row[i] = lookup(TH, t[i], 6, z);
  if (z > TH[5]) { static const double p = air(TH[5]).p; for (double &r : row) r *= a.p / p; }
  if (M < .2) return row[0] + (row[1] - row[0]) * (M - .2) / .2;
  return lookup(TM, row, 5, M);
}

void prepare() {
  static bool done = false;
  if (done) return;
  done = true;
  for (int i = 0; i < NM; i++) {
    const double M = i * DM;
    LOG_M[i] = std::log10(M < .1 ? .1 : M);
    COMPRESS[i] = std::pow(1 + .144 * M * M, -.65);
  }
  for (int h = 0; h < NH; h++) {
    AIR[h] = air(h * DH);
    for (int b = 0; b < 2; b++) {
      const double at1 = lapse(1, AIR[h], b);
      for (int i = 0; i < NM; i++) {
        const double M = i * DM, t = table(b ? T_MAX : T_MIL, M > 1 ? 1 : M, h * DH, AIR[h]);
        const double r = M > 1 ? lapse(M, AIR[h], b) / at1 : 1;
        RATIO[b][h][i] = t * (r > 0 ? r : 0) / T_STATIC;
      }
    }
  }
}

double between(const double *y, double M) {
  const double x = clamp(M / DM, 0, NM - 1.001);
  const int i = int(x);
  return y[i] + (y[i + 1] - y[i]) * (x - i);
}

struct Part { double wing, tails, body, gear, engines, systems, fuel, payload; };

struct Jet {
  Design d;
  Part part;
  double empty, full, half;                       // kg: no fuel; full tanks; half fuel, used for speed, height and turns
  double AR, cosHalf, mac, root, fin, exposed, height, diameter, bodyArea, wetBody, wetWing, arm, volume, balance, liftShift;
  double share, alphaMax, clMax, vortex, slope0, tailMin, skinUse, hotMach;
  double wave[NM], induced[NM], trim[NM], suction0[NM], suction1[NM], lift[NM], cl[NM];
};

constexpr double CL_CAMBER = .10;  // F-16 lift at zero angle (TP-1538)

/** Lift slope per radian. Raymer 12.6 below Mach 0.85, thin supersonic wing above 1.3, joined by a line. */
double slope(const Jet &j, double M) {
  auto sub = [&](double m) {
    const double b2 = 1 - m * m, t = std::sqrt(1 / (j.cosHalf * j.cosHalf) - 1);
    const double lap = 1 + j.d.width / j.d.span, F = clamp(1.07 * lap * lap * j.exposed / j.d.wing, .6, 1);
    return 2 * PI * j.AR * F / (2 + std::sqrt(4 + j.AR * j.AR * b2 / .9025 * (1 + t * t / b2)));
  };
  auto sup = [&](double m) { const double b = std::sqrt(m * m - 1); return 4 / b * (1 - 1 / (2 * j.AR * b < 2 ? 2 : 2 * j.AR * b)); };
  if (M <= .85) return sub(M);
  if (M >= 1.3) return sup(M);
  const double lo = sub(.85);
  return lo + (sup(1.3) - lo) * (M - .85) / .45;
}

double liftAt(const Jet &j, double a) {
  const double s = std::sin(a), c = std::cos(a);
  return CL_CAMBER + j.slope0 * s * c * c + j.vortex * PI * c * s * (s < 0 ? -s : s);
}

/** Drag due to lift, by how much of the leading-edge suction is kept (Raymer 12.6). Schedule read off TP-1538. */
double liftDrag(const Jet &j, double CL, double M, int i, double f) {
  const double x = (CL < 0 ? -CL : CL) / j.clMax;
  const double s = (x < .45 ? .95 : clamp(.95 - 1.24 * (x - .45), 0, .95)) * (1 - smooth(M, .9, 1.2));
  const double full = j.suction1[i] + (j.suction1[i + 1] - j.suction1[i]) * f, none = j.suction0[i] + (j.suction0[i + 1] - j.suction0[i]) * f;
  return (s * full + (1 - s) * none) * CL * CL;
}

struct Drag { double friction, wave, lift, trim; double sum() const { return friction + wave + lift + trim; } };

Drag drag(const Jet &j, double M, const Air &a, double CL) {
  const double x = clamp(M / DM, 0, NM - 1.001);
  const int i = int(x);
  const double f = x - i, mix = COMPRESS[i] + (COMPRESS[i + 1] - COMPRESS[i]) * f, lm = LOG_M[i] + (LOG_M[i + 1] - LOG_M[i]) * f;
  const double unit = std::log10(a.rho * a.a / a.mu);
  auto cf = [&](double L) { return .455 * std::pow(unit + lm + L, -2.58) * mix; };
  static double lastL = -1, lastC = -1, logL, logC;
  if (lastL != j.d.length) logL = std::log10(lastL = j.d.length);
  if (lastC != j.mac) logC = std::log10(lastC = j.mac);
  // Form factors (Raymer 12.30, 12.31) fade out above Mach 1, where thickness shows up as wave drag instead.
  const double fine = j.d.length / j.diameter, t = j.d.thick, keep = 1 - smooth(M, .9, 1.2);
  const double body = 1 + (60 / (fine * fine * fine) + fine / 400) * keep, wing = 1 + (1.5 * t + 100 * t * t * t * t) * keep;
  Drag out;
  out.friction = FIT_FRICTION * (cf(logL) * body * j.wetBody + cf(logC) * wing * j.wetWing) / j.d.wing;
  const double size = CL < 0 ? -CL : CL, early = M + j.liftShift * (size < 1 ? size : 1);
  out.wave = between(j.wave, M >= 1.05 ? M : early < 1.05 ? early : 1.05);
  out.lift = liftDrag(j, CL, M, i, f);
  out.trim = (j.trim[i] + (j.trim[i + 1] - j.trim[i]) * f) * CL * CL;
  return out;
}

double thrust(const Jet &j, int h, double M, bool burner) { return between(RATIO[burner][h], M) * j.d.engines * j.d.thrust * 1000; }

void shape(Jet &j) {
  const Design &d = j.d;
  const double tanLE = std::tan(d.sweep * DEG), cosLE = std::cos(d.sweep * DEG);
  j.AR = d.span * d.span / d.wing;
  auto line = [&](double x) { return tanLE - 4 * x * (1 - TAPER) / (j.AR * (1 + TAPER)); };
  j.cosHalf = 1 / std::sqrt(1 + line(.4) * line(.4));
  j.root = 2 * d.wing / (d.span * (1 + TAPER));
  j.mac = j.root * 2 / 3 * (1 + TAPER + TAPER * TAPER) / (1 + TAPER);
  const double inside = clamp(d.width / d.span, 0, .8);
  j.exposed = d.wing * (1 - inside * (2 - inside * (1 - TAPER)) / (1 + TAPER));
  // Body height: one engine makes a round body, two make one 0.70 as high as wide (average of four NASA three-view drawings).
  j.height = d.width * (d.engines > 1 ? .70 : 1);
  j.bodyArea = PI / 4 * d.width * j.height;
  j.diameter = std::sqrt(d.width * j.height);
  const double fine = d.length / j.diameter;
  j.wetBody = PI * j.diameter * d.length * std::pow(clamp(1 - 2 / fine, .1, 1), 2. / 3) * (1 + 1 / (fine * fine));
  j.arm = .34 * d.length;                            // F-16: wing to tail
  // A body wants to swing broadside to the wind (Raymer, chapter 16), and the fin must hold it straight. A fat body on a small wing needs a bigger fin.
  const double swing = 1.3 * .7 * j.bodyArea * d.length / (d.wing * d.span) * j.height / d.width, needs = (STEADY + swing) / FIN_SLOPE;
  j.fin = (needs > FIN_VOLUME ? needs : FIN_VOLUME) * d.span * d.wing / j.arm;
  j.wetWing = 2.04 * (j.exposed + d.tail * d.wing + j.fin);
  j.volume = d.tail * j.arm / j.mac;

  j.alphaMax = clamp(15 + d.sweep / 4, 15, 30) * DEG;  // the F-16's 25 degree limit at 40 degrees of sweep
  // The part of the wing buried in the body does not lift. The body around it makes up for some of that, but not on a stubby wing (Raymer, chapter 12).
  j.share = clamp(1.07 * (1 + inside) * (1 + inside) * j.exposed / d.wing, .05, 1);
  const double s = std::sin(d.sweep * DEG) / std::sin(ALPHA_REF);
  j.vortex = clamp(FIT_VORTEX * s * s, 0, 1) * j.share;
  j.slope0 = slope(j, .2) * j.share;
  j.slope0 *= 1 + .9 * (1 - clamp(2 * j.slope0 / (PI * j.AR), 0, .9)) * d.tail;  // the tail lifts too, in the wing's downwash
  j.clMax = liftAt(j, j.alphaMax);

  // Balance. The wing is placed so the jet is 5% unstable in pitch, as a computer-flown fighter is; `balance` is how far the balance
  // point then sits behind the wing's lift. At the steepest angle the tail, itself near its limit, must still push the nose down.
  const double wash = clamp(2 * j.slope0 / (PI * j.AR), 0, .9), holds = .9 * (1 - wash);
  j.balance = UNSTABLE + holds * j.volume;
  j.tailMin = UNSTABLE * j.clMax / clamp(.9 - holds * j.clMax, .1, 1) * j.mac / j.arm;
  j.hotMach = std::sqrt((SKINS[int(d.skin)].hot / 216.65 - 1) / .178);  // recovery factor 0.89, turbulent, in the stratosphere

  // Wave drag. Body: Sears-Haack times FIT_WAVE, less the stream that goes through the engines. Wing and tails: DATCOM 4.1.5.1.
  const double through = .0051 * d.thrust * d.engines, solid = clamp(j.bodyArea - through, .35 * j.bodyArea, j.bodyArea) + .15 * d.thick * d.wing;
  const double sears = 4.5 * PI * solid * solid / (d.length * d.length) * FIT_WAVE;
  const double lifting = (j.exposed + d.tail * d.wing + j.fin) * 16 / 3 * d.thick * d.thick, cot = 1 / clamp(tanLE, .05, 9);
  const double c4 = 1 / std::sqrt(1 + line(.25) * line(.25)), rise = clamp(.87 / c4 - d.thick / (c4 * c4) - .02, .75, .97) - .08;
  auto waveAt = [&](double M) {
    const double b = std::sqrt(M * M - 1);
    const double body = sears * clamp(1 - .386 * std::pow(M - 1.2 > 0 ? M - 1.2 : 0, .57) * (1 - PI * std::pow(d.sweep, .77) / 100), .3, 1);
    return (body + lifting * (cot < 1 / b ? cot : 1 / b)) / d.wing;
  };
  const double top = waveAt(1.2);
  j.liftShift = .1 / (c4 * c4 * c4);  // Korn: lift brings the drag rise on sooner
  for (int i = 0; i < NM; i++) {
    const double M = i * DM;
    j.wave[i] = M >= 1.2 ? waveAt(M) : M >= 1.05 ? top : top * (M < 1 ? .5 * std::pow(clamp((M - rise) / (1 - rise), 0, 1), 2.5) : .5 + (M - 1) * 10);
    const double cl = slope(j, M) * j.share, b2 = M * M - 1;
    j.lift[i] = cl;
    j.suction0[i] = 1 / cl;
    j.suction1[i] = 1 / (PI * j.AR);
    if (M >= 1.2) j.suction0[i] = j.AR * b2 * cosLE / clamp(4 * j.AR * std::sqrt(b2) - 2, .5, 1e9);
    const double load = (j.balance - .2 * smooth(M, .9, 1.3)) / (j.volume < .08 ? .08 : j.volume);
    j.trim[i] = d.tail < .03 ? 0 : load * load * d.tail * (M < 1.2 ? .16 : .16 > std::sqrt(b2) / 4 ? .16 : std::sqrt(b2) / 4);
    const double high = cl * j.alphaMax * .8 + CL_CAMBER, low = j.clMax * (1 - .2 * smooth(M, .6, 1));
    j.cl[i] = low < high ? low : high;
  }
}

/** FLOPS fighter weights (NASA/TM-2017-219627, equations 10, 33 to 37, 47, 51, 59, 63, 64, 72, 76, 88 to 114). */
void weigh(Jet &j, double mach) {
  const Design &d = j.d;
  const Material &skin = SKINS[int(d.skin)];
  const double cover = 1 - SKIN_SHARE + SKIN_SHARE * skin.weight;
  const double S = d.wing / FT2, b = d.span / FT, L = d.length / FT, W = d.width / FT, H = j.height / FT, n = d.engines, T = d.thrust * KN_LB;
  const double ULF = G_LIMIT * SAFETY, flap = S / 3, plan = L * W, fuel = d.fuel * 1000 / LB;
  const double tan75 = std::tan(d.sweep * DEG) - 3 * (1 - TAPER) / (j.AR * (1 + TAPER));
  const double bend = .215 * (.37 + .7 * TAPER) * (b * b / S) * (1 + tan75 * tan75) / d.thick;
  const double W1N = 6.80 * bend * ULF * b / 1e6, W3 = .8 * std::pow(S, 1.2);
  const double tails = .002 * std::pow(d.tail * S, .87) * std::pow(ULF, .66);
  const double fins = .212 * (TAPER + .5) * std::pow(j.fin / FT2, .94) * std::sqrt(1.3) / std::pow(std::cos((d.sweep < 45 ? d.sweep : 45) * DEG), 1.5);
  const double leg = .75 * L;
  const double avionics = .41 * std::pow(L * H, 1.3) * mach;
  const double engines = n * T / 8 + .106 * std::pow(n * T, .55) + .0072 * T * n + 36 * std::pow(fuel, .2) * std::sqrt(5.) * std::pow(n, .4)
    + 1.06 * std::pow(T * n, .23) * std::pow(W + H, 1.4) * std::pow(mach, .83);
  const double steady = .09 * L * H * (3.5 + .15 * n) + .55 * (plan + .27 * S) * (1 + .05 * n) + 10 * std::pow(L + b, .85) * std::pow(mach, .1) * 1.1
    + avionics + 80 * std::pow(mach, .38) * std::pow(L, .25) + .075 * avionics + .37 * n * std::pow(T, .6) * std::pow(mach, .57);
  const double payload = 215 + 11.5 * n * std::pow(T, .2) + .04 * S + .082 * n * std::pow(T, .65);  // pilot, trapped fuel, oil
  double G = 2.2 * fuel + 3 * n * T / 8 + 8000;
  Part p{};
  for (int k = 0; k < 30; k++) {
    const double W2 = .12 * std::pow(flap, .65) * std::pow(G, .62), G3 = std::pow(G, .3);
    p.wing = cover * ((G * W1N + W2 + W3) / (1 + W1N));
    p.tails = cover * (tails * std::pow(G, .66) + fins * G3);
    // FLOPS sizes the body by length and load alone. A wide one still has to be covered, so its surface sets the least it can weigh.
    const double byLoad = .15 * std::pow(L, .9) * std::pow(G, .61) * (1 + .3 * n), byArea = SHELL * j.wetBody / LB;
    p.body = cover * (byLoad > byArea ? byLoad : byArea);
    const double land = G * .94;
    p.gear = .0105 * std::pow(land, .95) * std::pow(leg, .43) + .04 * std::pow(land, .67) * std::pow(.7 * leg, .43);
    p.engines = engines;
    p.systems = steady + 2.95 * std::pow(flap, .45) * std::pow(G, .36);
    const double next = FIT_WEIGHT * (p.wing + p.tails + p.body + p.gear + p.engines + p.systems) + fuel + payload;
    const double step = next - G;
    G = next < 3e5 ? next : 3e5;
    if (step < 1 && step > -1) break;
  }
  const double u = LB * FIT_WEIGHT;
  j.part = {p.wing * u, p.tails * u, p.body * u, p.gear * u, p.engines * u, p.systems * u, d.fuel * 1000, payload * LB};
  j.empty = j.part.wing + j.part.tails + j.part.body + j.part.gear + j.part.engines + j.part.systems;
  j.full = j.empty + j.part.fuel + j.part.payload;
  j.half = j.full - j.part.fuel / 2;

  // How much of the wing's depth its load-carrying skins would fill at the root: bending moment over strength, depth and box width.
  const double depth = .8 * d.thick * j.root, moment = j.full * G0 * ULF / 2 * .42 * (d.span - d.width) / 2;
  j.skinUse = moment / (skin.strength * depth * depth * .5 * j.root);
}

double topMach(const Jet &j, const Air &a, int &why) {
  const double cap = std::sqrt((SKINS[int(j.d.skin)].hot / a.T - 1) / .178), push = std::sqrt(Q_LIMIT / (.7 * a.p));
  why = cap < push ? HEAT : PRESSURE;
  const double m = cap < push ? cap : push;
  return m < 3.4 ? m : 3.4;
}

/** Spare power per unit weight at n g: climb speed in m/s, or how hard the jet can still accelerate. */
double spare(const Jet &j, int h, double M, double mass, double n) {
  const Air &a = AIR[h];
  const double q = .7 * a.p * M * M, CL = n * mass * G0 / (q * j.d.wing);
  if (CL > between(j.cl, M)) return -1e9;
  return (thrust(j, h, M, true) - q * j.d.wing * drag(j, M, a, CL).sum()) / (mass * G0) * M * a.a;
}

/** Fastest level flight at one height, reached by speeding up without a break. */
double fastest(const Jet &j, int h, int &why) {
  int limit;
  const double cap = topMach(j, AIR[h], limit);
  double M = .3;
  while (M < cap && spare(j, h, M, j.half, 1) < 0) M += .05;
  if (M >= cap || M > 1.5) return 0;
  why = THRUST;
  double next = M;
  while (spare(j, h, next = M + .05, j.half, 1) >= 0) { M = next; if (M >= cap) { why = limit; return cap; } }
  double lo = M, hi = next;
  for (int k = 0; k < 14; k++) { const double mid = (lo + hi) / 2; (spare(j, h, mid, j.half, 1) >= 0 ? lo : hi) = mid; }
  if (lo >= cap) { why = limit; return cap; }
  return lo;
}

/** Largest f(x) on a line of samples, sharpened with a golden-section search. */
template <class F> double peak(F f, double lo, double hi, double step, double &at) {
  double best = -1e18;
  at = lo;
  for (double x = lo; x <= hi; x += step) { const double y = f(x); if (y > best) { best = y; at = x; } }
  double a = at - step < lo ? lo : at - step, b = at + step > hi ? hi : at + step;
  for (int k = 0; k < 18; k++) {
    const double p = b - .618034 * (b - a), q = a + .618034 * (b - a);
    if (f(p) > f(q)) b = q; else a = p;
  }
  const double x = (a + b) / 2, y = f(x);
  if (y > best) { best = y; at = x; }
  return best;
}

struct Turn { double rate, g, mach; };

Turn turn(const Jet &j, int h, bool hold) {
  const Air &a = AIR[h];
  int why;
  const double cap = topMach(j, a, why);
  auto g = [&](double M) {
    const double q = .7 * a.p * M * M, reach = q * j.d.wing * between(j.cl, M) / (j.half * G0);
    double hi = reach < G_LIMIT ? reach : G_LIMIT;
    if (hi <= 1 || !hold) return hi;
    if (spare(j, h, M, j.half, hi * .99999) >= 0) return hi;
    double lo = 0;
    for (int k = 0; k < 14; k++) { const double mid = (lo + hi) / 2; (spare(j, h, M, j.half, mid) >= 0 ? lo : hi) = mid; }
    return lo;
  };
  auto rate = [&](double M) { const double n = g(M); return n > 1 ? G0 * std::sqrt(n * n - 1) / (M * a.a) / DEG : 0; };
  double M;
  const double r = peak(rate, .2, cap < 1.6 ? cap : 1.6, .05, M);
  return {r, g(M), M};
}

struct Result {
  double machTop, machHeight, machWhy, seaMach, seaWhy, ceiling, climb, climbMach;
  Turn sustained, instant, sustainedHigh, instantHigh;
  double range, cruiseMach, cruiseHeight, run, stall, glide, drag0;
  double problems, fuelMax, widthMin, thickMin;
};

double ceiling(const Jet &j) {
  double best = 0, last = 0, before = 0;
  for (int h = 0; h < NH; h++) {
    int why;
    double M;
    const double cap = topMach(j, AIR[h], why);
    const double c = peak([&](double m) { return spare(j, h, m, j.half, 1); }, .2, cap, .1, M);
    if (c < .508) {  // 100 feet a minute, the usual definition
      if (h == 0) return 0;
      return last + (before > .508 && c > -1e8 ? (before - .508) / (before - c) * DH : 0);
    }
    before = c; last = best = h * DH;
    if (c > 40) { h += 2; }
  }
  return best;
}

void perform(Jet &j, Result &r) {
  shape(j);
  int why = 0;
  double mach = j.hotMach < 2 ? j.hotMach : 2;
  for (int pass = 0; pass < 3; pass++) {
    weigh(j, mach);
    r.machTop = 0;
    double best = 0;
    int at = 0;
    for (int h = 16; h <= 34; h += 3) { const double m = fastest(j, h, why); if (m > best) { best = m; at = h; r.machWhy = why; } }
    const int mid = at;
    for (int h = mid - 2; h <= mid + 2 && mid; h++) { const double m = fastest(j, h, why); if (m > best + 1e-9) { best = m; at = h; r.machWhy = why; } }
    r.machTop = best;
    r.machHeight = at * DH;
    const double use = best < .8 ? .8 : best;
    if (std::fabs(use - mach) < .005) break;
    mach = use;
  }
  r.seaMach = fastest(j, 0, why);
  r.seaWhy = why;
  if (r.seaMach > r.machTop) { r.machTop = r.seaMach; r.machHeight = 0; r.machWhy = r.seaWhy; }
  r.ceiling = ceiling(j);
  int limit;
  r.climb = peak([&](double M) { return spare(j, 0, M, j.full, 1); }, .2, topMach(j, AIR[0], limit), .05, r.climbMach);
  if (r.climb < 0) r.climb = 0;
  r.sustained = turn(j, 0, true);
  r.instant = turn(j, 0, false);
  r.sustainedHigh = turn(j, 9, true);
  r.instantHigh = turn(j, 9, false);

  // Range on internal fuel: Breguet at the best speed and height the engines can hold without afterburner.
  // Fuel burn (0.9 + 0.30 M) sqrt(theta) per hour, Mattingly; 6% of the fuel kept back; 4.5% of weight for take-off and climb, Raymer.
  const double start = j.full * .955, end = j.full - j.part.fuel * .94;
  r.range = r.cruiseMach = r.cruiseHeight = r.glide = 0;
  for (int h = 10; h <= 30; h += 2) {
    const Air &a = AIR[h];
    const double mass = (start + end) / 2;
    for (double M = .5; M <= .96; M += .03) {
      const double q = .7 * a.p * M * M, CL = mass * G0 / (q * j.d.wing);
      if (CL > .7 * between(j.cl, M)) continue;
      const double CD = drag(j, M, a, CL).sum();
      if (CL / CD > r.glide) r.glide = CL / CD;
      if (q * j.d.wing * CD > thrust(j, h, M, false)) continue;
      const double burn = (.9 + .3 * M) * std::sqrt(a.T / 288.15) / 3600, R = end < start ? M * a.a / burn * CL / CD * std::log(start / end) : 0;
      if (R > r.range) { r.range = R; r.cruiseMach = M; r.cruiseHeight = h * DH; }
    }
  }
  r.drag0 = drag(j, .3, AIR[0], 0).sum();

  const double W = j.full * G0, rho = AIR[0].rho, take = .8 * j.clMax;
  r.stall = std::sqrt(2 * W / (rho * j.d.wing * j.clMax));
  const double lift = 1.1 * std::sqrt(2 * W / (rho * j.d.wing * take)), v = .7 * lift, qS = .5 * rho * v * v * j.d.wing, roll = .1;
  const double push = thrust(j, 0, v / AIR[0].a, true) - qS * (drag(j, v / AIR[0].a, AIR[0], roll).sum() + .02) - .03 * (W - qS * roll);
  r.run = push > 0 ? W * lift * lift / (2 * G0 * push) : 99999;
  if (r.run > 99999) r.run = 99999;

  r.widthMin = 1.15 * j.d.engines * .024 * std::sqrt(j.d.thrust * KN_LB) * 1.026 * FT;  // engine width, Raymer 10.5
  // What is left of the body after the engine, its duct and 2.5 cubic metres of cockpit, 45% of it tanks; plus the wing box.
  const double engine = r.widthMin / 1.15 / j.d.engines;
  const double body = clamp(j.d.length * (.6 * j.bodyArea - .4 * PI / 4 * j.d.engines * engine * engine) - 2.5, 0, 1e9), wing = .54 * j.d.wing * j.d.wing / j.d.span * j.d.thick * .86;
  r.fuelMax = .8 * (.45 * body + .8 * wing);  // tonnes, at 800 kg per cubic metre
  r.thickMin = j.d.thick * std::sqrt(j.skinUse / SKIN_LIMIT);
  r.problems = (j.d.tail < j.tailMin ? TAIL : 0) | (j.skinUse > SKIN_LIMIT ? WING : 0) | (r.run > RUN_LIMIT ? TAKEOFF : 0)
    | (j.d.width < r.widthMin ? ENGINE_FIT : 0) | (j.d.fuel > r.fuelMax ? FUEL_FIT : 0)
    | (j.fin > FIN_LIMIT * j.d.wing ? UNSTEADY : 0) | (r.stall * OFF > TIRES ? TOO_FAST : 0)
    | (j.full > STUB_LOAD * j.exposed ? STUBBY : 0) | (j.root > ROOT * j.d.length ? WING_FIT : 0);
}

Design IN;
double RANGE[INPUTS][2], OUT[4096];
Jet JET;
Result RES;

double headline(const Result &r, int k) {
  switch (k) { case 0: return r.machTop; case 1: return r.sustainedHigh.rate; case 2: return r.range; case 3: return r.climb; default: return r.ceiling; }
}

/** Relative shortfall on every problem, so the search can walk out of trouble. */
double trouble(const Jet &j, const Result &r) {
  auto over = [](double need, double have) { return need > have ? (need - have) / (std::fabs(have) + .01) : 0; };
  return over(j.tailMin, j.d.tail) + over(r.thickMin, j.d.thick) + over(r.run / RUN_LIMIT, 1) + over(r.widthMin, j.d.width) + over(j.d.fuel, r.fuelMax)
    + over(j.fin / (FIN_LIMIT * j.d.wing), 1) + over(r.stall * OFF / TIRES, 1)
    + over(j.full / (STUB_LOAD * j.exposed), 1) + over(j.root / (ROOT * j.d.length), 1);
}

unsigned SEED;
double chance() { SEED ^= SEED << 13; SEED ^= SEED >> 17; SEED ^= SEED << 5; return SEED / 4294967296.; }

}  // namespace

EXPORT(input) double *input() { return &IN.wing; }
EXPORT(ranges) double *ranges() { return &RANGE[0][0]; }

EXPORT(evaluate) double *evaluate() {
  prepare();
  JET.d = IN;
  perform(JET, RES);
  const Result &r = RES;
  const Part &p = JET.part;
  const double W = JET.full * G0, authority = IN.tail / JET.tailMin;
  double *o = OUT;
  for (double v : {p.wing, p.tails, p.body, p.gear, p.engines, p.systems, p.fuel, p.payload, JET.empty, JET.full,
    JET.full / IN.wing, IN.engines * IN.thrust * 1000 / W, r.machTop, r.machHeight, r.machWhy, r.seaMach, r.seaWhy, r.ceiling, r.climb, r.climbMach,
    r.sustained.rate, r.sustained.g, r.sustained.mach, r.instant.rate, r.instant.g, r.instant.mach,
    r.sustainedHigh.rate, r.sustainedHigh.g, r.sustainedHigh.mach, r.instantHigh.rate, r.instantHigh.g, r.instantHigh.mach,
    r.range, r.cruiseMach, r.cruiseHeight, r.run, r.stall, r.glide, r.drag0, r.problems, JET.tailMin, r.thickMin, r.widthMin, r.fuelMax,
    authority, JET.alphaMax / DEG, JET.clMax, JET.hotMach, JET.fin / IN.wing, FIN_LIMIT, r.stall * OFF, TIRES,
    JET.full / JET.exposed, STUB_LOAD, JET.root, ROOT * IN.length}) *o++ = v;
  return OUT;
}

/** Rows of angle, CL, CD at Mach 0.2, for the design given to the last evaluate(). */
EXPORT(tunnel) double *tunnel(double from, double to, double n) {
  double *o = OUT;
  for (int i = 0; i < int(n); i++) {
    const double a = from + (to - from) * i / (n - 1), CL = liftAt(JET, a * DEG);
    *o++ = a; *o++ = CL; *o++ = drag(JET, .2, AIR[0], CL).sum();
  }
  return OUT;
}

/** Rows of Mach, friction, wave, lift, trim drag, full thrust, dry thrust (N), and 1 if the wing can hold the jet up. */
EXPORT(curve) double *curve(double height, double top, double n) {
  const int h = int(clamp(height / DH + .5, 0, NH - 1));
  const Air &a = AIR[h];
  double *o = OUT;
  for (int i = 0; i < int(n); i++) {
    const double M = .2 + (top - .2) * i / (n - 1), qS = .7 * a.p * M * M * JET.d.wing, CL = JET.half * G0 / qS;
    const Drag d = drag(JET, M, a, CL);
    for (double v : {M, d.friction * qS, d.wave * qS, d.lift * qS, d.trim * qS, thrust(JET, h, M, true), thrust(JET, h, M, false), CL <= between(JET.cl, M) ? 1. : 0.}) *o++ = v;
  }
  return OUT;
}

/** Spare power (m/s) at 1 g, heights by rows from the ground up. -1e9 too slow to fly, -2e9 past the heat or pressure limit. */
EXPORT(envelope) double *envelope(double cols, double rows, double machTop) {
  double *o = OUT;
  for (int r = 0; r < int(rows); r++) {
    const int h = r * 40 / int(rows - 1);
    int why;
    const double cap = topMach(JET, AIR[h], why);
    for (int c = 0; c < int(cols); c++) {
      const double M = .1 + (machTop - .1) * c / (cols - 1);
      *o++ = M > cap ? -2e9 : spare(JET, h, M, JET.half, 1);
    }
  }
  return OUT;
}

/** Searches the allowed ranges for the best jet for one goal, holding the other headline results to `keep` of the starting jet's. */
EXPORT(improve) double *improve(double goal, double keep, double tries) {
  prepare();
  static Jet j;
  static Result r;
  const int want = int(goal);
  auto fix = [&](Design &d) {
    double *x = &d.wing;
    for (int i = 0; i < INPUTS; i++) x[i] = clamp(x[i], RANGE[i][0], RANGE[i][1]);
    d.engines = int(d.engines + .5); d.skin = int(d.skin + .5);
  };
  double base[5];
  j.d = IN;
  perform(j, r);
  for (int k = 0; k < 5; k++) base[k] = headline(r, k) > 1e-6 ? headline(r, k) : 1e-6;
  auto score = [&](const Design &d) {
    j.d = d;
    perform(j, r);
    double s = headline(r, want) / base[want] - 20 * trouble(j, r) - (r.problems > 0 ? 1 : 0);
    for (int k = 0; k < 5; k++) if (k != want) { const double f = headline(r, k) / base[k]; if (f < keep) s -= 5 * (keep - f); }
    return s;
  };
  Design best = IN;
  fix(best);
  double top = score(best), step = .25;
  SEED = 2463534242u;
  for (int t = 0; t < int(tries); t++) {
    Design d = best;
    double *x = &d.wing;
    const int moves = 1 + int(chance() * 4);
    for (int m = 0; m < moves; m++) {
      const int i = int(chance() * INPUTS);
      const double span = RANGE[i][1] - RANGE[i][0];
      x[i] += i == 6 || i == 10 ? (chance() < .5 ? -1 : 1) : (chance() + chance() + chance() - 1.5) * 1.33 * step * span;
    }
    fix(d);
    const double s = score(d);
    if (s > top) { top = s; best = d; step = clamp(step * 1.3, .004, .3); } else step = clamp(step * .985, .004, .3);
  }
  for (int i = 0; i < INPUTS; i++) OUT[i] = (&best.wing)[i];
  return OUT;
}
