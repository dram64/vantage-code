// Live wind tunnel: the 2D Euler equations, axisymmetric or planar, on a grid fitted to the body.
// Finite volume, MUSCL-Hancock with van Leer's limiter, HLLC flux that softens to HLL across strong shocks.
// Units: body length 1, free-stream density 1, free-stream sound speed 1, so p = 1/1.4 and speed = Mach number.
// Two grids: a blunt nose is wrapped (i = 0 is the axis ahead of it), a sharp one gets upright grid lines
// starting upstream (i = 0 is the inflow). Behind the body its end radius carries on as a sting to the outflow.
#include "core.h"
#include <wasm_simd128.h>

namespace {
constexpr int MI = 512, MJ = 160, PAD = 4, W = MI + 2 * PAD, H = MJ + 2, MP = 512, TABLE = 1024;
constexpr float G = 1.4f, P0 = 1 / 1.4f;
typedef float V __attribute__((vector_size(16)));
typedef int VI __attribute__((vector_size(16)));

using Field = float[H][W];
struct Prim { V r, u, v, p; };

alignas(16) Field w[4];                                  // rho, u, v, p. Row 0 and the last row are ghosts
alignas(16) Field xx, xr, ex, er;                        // index gradients: d(i)/dx, d(i)/dr, d(j)/dx, d(j)/dr
alignas(16) Field inx, inr, inl, jnx, jnr, jnl;          // unit normals and areas of the two families of faces
alignas(16) Field invVol, areaVol, invR;
alignas(16) float mid[2][4][W], si[2][4][W], sj[2][4][W], fj[2][4][W], jump[2][2][W], fi[4][W + 4], wallP[W], drift[W];

double profile_[2 * MP], body[2 * (MP + TABLE)], base[MI + 5][2], state_[16], trace[8];
double nx[MJ + 1][MI + 5], nr[MJ + 1][MI + 5];
float out[MI * MJ * 6], nodes_[(MI + 1) * (MJ + 1) * 2], surface_[2 * MI];
int nBody, ni, nj, wrapped, planar, far, small, steps, sinceStart, restarts, samples, settled, noseCell;
double mach, cfl, simTime, dt, rMax, height, upstream, nextSample, cd, mean, residual;
float rate;

inline V load(const float *p) { return (V)wasm_v128_load(p); }
inline void store(float *p, V a) { wasm_v128_store(p, (v128_t)a); }
inline V all(float a) { return V{a, a, a, a}; }
inline V least(V a, V b) { return a < b ? a : b; }
inline V most(V a, V b) { return a > b ? a : b; }
inline V root(V a) { return (V)wasm_f32x4_sqrt((v128_t)a); }
inline V size(V a) { return (V)wasm_f32x4_abs((v128_t)a); }
/** van Leer's limiter, fading out below 2e-5 so that rounding noise is damped and never steepened. */
inline V limit(V a, V b) {
  const V ab = a * b, sum = a + b;
  return ab > 0.f ? 2 * ab * ab / ((ab + 4e-10f) * (sum + (sum > 0.f ? all(1e-20f) : all(-1e-20f)))) : all(0);
}
inline float top(V a) { return std::fmax(std::fmax(a[0], a[1]), std::fmax(a[2], a[3])); }

/** Flux through a face with unit normal (nx, nr): HLLC (Toro, Spruce and Speares 1994), written in centred form.
 *  `soft` (0 to 1) turns it into plain HLL, on faces that a strong shock runs across, where HLLC grows false bulges (Quirk 1994). */
inline Prim hllc(Prim L, Prim R, V nx, V nr, V soft) {
  const V uL = L.u * nx + L.v * nr, vL = L.v * nx - L.u * nr, uR = R.u * nx + R.v * nr, vR = R.v * nx - R.u * nr;
  const V cL = root(G * L.p / L.r), cR = root(G * R.p / R.r);
  const V sL = least(uL - cL, uR - cR), sR = most(uL + cL, uR + cR);
  const V mL = L.r * (sL - uL), mR = R.r * (sR - uR);
  const V s = (R.p - L.p + mL * uL - mR * uR) / (mL - mR);
  const V eL = L.p / (G - 1) + .5f * L.r * (uL * uL + vL * vL), eR = R.p / (G - 1) + .5f * R.r * (uR * uR + vR * vR);
  const V aL = mL / (sL - s), aR = mR / (sR - s);
  const V eaL = aL * (eL / L.r + (s - uL) * (s + L.p / mL)), eaR = aR * (eR / R.r + (s - uR) * (s + R.p / mR));
  const V ks = size(s);
  const V f0L = L.r * uL, f0R = R.r * uR, f1L = f0L * uL + L.p - P0, f1R = f0R * uR + R.p - P0;
  const V f2L = f0L * vL, f2R = f0R * vR, f3L = uL * (eL + L.p), f3R = uR * (eR + R.p);
  const V span = 1 / (sR - sL);
  const VI right = sL >= 0.f, left = sR <= 0.f;
  const auto pick = [&](V fL, V fR, V qL, V qR, V qaL, V qaR) {
    const V star = .5f * (fL + fR + sL * (qaL - qL) + ks * (qaL - qaR) + sR * (qaR - qR));
    const V plain = (sR * fL - sL * fR + sL * sR * (qR - qL)) * span;
    return right ? fL : left ? fR : star + soft * (plain - star);
  };
  const V f0 = pick(f0L, f0R, L.r, R.r, aL, aR), f1 = pick(f1L, f1R, f0L, f0R, aL * s, aR * s);
  const V f2 = pick(f2L, f2R, L.r * vL, R.r * vR, aL * vL, aR * vR), f3 = pick(f3L, f3R, eL, eR, eaL, eaR);
  return {f0, f1 * nx - f2 * nr, f1 * nr + f2 * nx, f3};
}

inline Prim edge(const float m[4][W], const float s[4][W], int i, float half) {
  return {load(m[0] + i) + half * load(s[0] + i), load(m[1] + i) + half * load(s[1] + i),
          load(m[2] + i) + half * load(s[2] + i), load(m[3] + i) + half * load(s[3] + i)};
}

void fill(float r, float u, float v, float p, int j, int i) { w[0][j][i] = r; w[1][j][i] = u; w[2][j][i] = v; w[3][j][i] = p; }

void ghosts() {
  const float M = float(mach);
  for (int j = 1; j <= nj; j++) {
    for (int g = 1; g <= PAD; g++) {
      if (wrapped) fill(w[0][j][PAD], w[1][j][PAD], -w[2][j][PAD], w[3][j][PAD], j, PAD - g);
      else fill(1, M, 0, P0, j, PAD - g);
    }
    const int e = PAD + ni - 1;
    float r = w[0][j][e], u = w[1][j][e], v = w[2][j][e], p = w[3][j][e];
    const float c = std::sqrt(G * p / r);
    if (u < c) {
      const float out = u + 5 * c, in = M - 5, k = p / std::pow(r, G);
      const float cb = std::fmax(.1f * (out - in), .05f);
      u = .5f * (out + in); r = std::pow(cb * cb / (G * k), 2.5f); p = r * cb * cb / G;
    }
    for (int g = 1; g <= PAD; g++) fill(r, u, v, p, j, e + g);
  }
  for (int i = 0; i < ni + 2 * PAD; i++) {
    for (int k = 0; k < 4; k++) {
      const float a = w[k][1][i], b = w[k][2][i];
      w[k][0][i] = k == 0 || k == 3 ? std::fmax(2 * a - b, .2f * a) : 2 * a - b;
    }
    // Waves leave through the top along Mach lines, so what is just outside is what was a little upstream just inside.
    const float at = i - drift[i];
    const int from = at < PAD ? PAD : int(at);
    const float part = at < PAD ? 0 : at - from, t = far ? 0 : float(clamp(w[2][nj][from] * 50, 0, 1));
    const float free[4] = {1, M, 0, P0};
    for (int k = 0; k < 4; k++) {
      const float in = w[k][nj][from] + part * (w[k][nj][from + 1] - w[k][nj][from]);
      w[k][nj + 1][i] = free[k] + t * (in - free[k]);
    }
  }
}

/** Limited slopes, then the state half a step later. */
void predict(int j, int b, float h) {
  for (int i = PAD; i < PAD + ni; i += 4) {
    V a[4], x[4], y[4];
    for (int k = 0; k < 4; k++) {
      const float *row = w[k][j] + i;
      a[k] = load(row);
      x[k] = limit(a[k] - load(row - 1), load(row + 1) - a[k]);
      y[k] = limit(a[k] - load(w[k][j - 1] + i), load(w[k][j + 1] + i) - a[k]);
      store(si[b][k] + i, x[k]); store(sj[b][k] + i, y[k]);
    }
    const float *p = w[3][j] + i;
    const V above = load(w[3][j + 1] + i), below = load(w[3][j - 1] + i), ahead = load(p - 1), behind = load(p + 1);
    store(jump[b][0] + i, least(all(1), size(behind - ahead) / least(behind, ahead)));
    store(jump[b][1] + i, least(all(1), size(above - below) / least(above, below)));
    const V ax = load(xx[j] + i), ar = load(xr[j] + i), bx = load(ex[j] + i), br = load(er[j] + i);
    const V U = a[1] * ax + a[2] * ar, N = a[1] * bx + a[2] * br;
    const V div = ax * x[1] + ar * x[2] + bx * y[1] + br * y[2] + a[2] * load(invR[j] + i);
    store(mid[b][0] + i, most(a[0] - h * (U * x[0] + N * y[0] + a[0] * div), .3f * a[0]));
    store(mid[b][1] + i, a[1] - h * (U * x[1] + N * y[1] + (ax * x[3] + bx * y[3]) / a[0]));
    store(mid[b][2] + i, a[2] - h * (U * x[2] + N * y[2] + (ar * x[3] + br * y[3]) / a[0]));
    store(mid[b][3] + i, most(a[3] - h * (U * x[3] + N * y[3] + G * a[3] * div), .3f * a[3]));
  }
  for (int k = 0; k < 4; k++) {
    const float s = k == 2 ? -1 : 1;
    mid[b][k][PAD - 1] = wrapped ? s * mid[b][k][PAD] : w[k][j][PAD - 1];
    si[b][k][PAD - 1] = wrapped ? -s * si[b][k][PAD] : 0;
    mid[b][k][PAD + ni] = w[k][j][PAD + ni];
    si[b][k][PAD + ni] = 0;
  }
  jump[b][1][PAD - 1] = jump[b][1][PAD]; jump[b][1][PAD + ni] = 0;
}

/** One step for the whole field. False if any cell went bad. */
bool step() {
  ghosts();
  const float h = float(dt / 2), t = float(dt);
  const V tv = all(t);
  V fastest = all(0), change = all(0);
  VI bad = {0, 0, 0, 0};
  for (int j = 1; j <= nj + 1; j++) {
    const int b = j & 1, a = b ^ 1;
    if (j <= nj) predict(j, b, h);
    else for (int k = 0; k < 4; k++) for (int i = PAD; i < PAD + ni; i++) { mid[b][k][i] = w[k][j][i]; sj[b][k][i] = 0; jump[b][0][i] = 0; }
    for (int i = PAD; i < PAD + ni; i += 4) {
      const V n = load(jnx[j] + i), m = load(jnr[j] + i), l = load(jnl[j] + i) * tv;
      const Prim R = edge(mid[b], sj[b], i, -.5f);
      Prim f;
      if (j == 1) {
        const V p = most(R.p - root(G * R.p * R.r) * (R.u * n + R.v * m), .02f * R.p);
        store(wallP + i, p);
        f = {all(0), (p - P0) * n, (p - P0) * m, all(0)};
      } else f = hllc(edge(mid[a], sj[a], i, .5f), R, n, m, most(load(jump[a][0] + i), load(jump[b][0] + i)));
      store(fj[b][0] + i, f.r * l); store(fj[b][1] + i, f.u * l); store(fj[b][2] + i, f.v * l); store(fj[b][3] + i, f.p * l);
    }
    if (j == 1) continue;
    const int c = j - 1;
    for (int i = PAD; i <= PAD + ni; i += 4) {
      const V l = load(inl[c] + i) * tv;
      const Prim f = hllc(edge(mid[a], si[a], i - 1, .5f), edge(mid[a], si[a], i, -.5f), load(inx[c] + i), load(inr[c] + i),
                          most(load(jump[a][1] + i - 1), load(jump[a][1] + i)));
      store(fi[0] + i, f.r * l); store(fi[1] + i, f.u * l); store(fi[2] + i, f.v * l); store(fi[3] + i, f.p * l);
    }
    for (int i = PAD; i < PAD + ni; i += 4) {
      const V r0 = load(w[0][c] + i), u0 = load(w[1][c] + i), v0 = load(w[2][c] + i), p0 = load(w[3][c] + i), iv = load(invVol[c] + i);
      const auto net = [&](int k) { return (load(fi[k] + i) - load(fi[k] + i + 1) + load(fj[a][k] + i) - load(fj[b][k] + i)) * iv; };
      // Behind a sudden drop at high speed the air all but vanishes: hold it above a thousandth of its first density.
      const V d = net(0), rRaw = r0 + d, r = most(rRaw, all(1e-3f)), ir = 1 / r;
      const V u = (r0 * u0 + net(1)) * ir;
      const V v = (r0 * v0 + net(2) + tv * (load(mid[a][3] + i) - P0) * load(areaVol[c] + i)) * ir;
      const V pRaw = (G - 1) * (p0 / (G - 1) + .5f * r0 * (u0 * u0 + v0 * v0) + net(3) - .5f * r * (u * u + v * v));
      const V p = most(pRaw, all(2e-4f));
      // Bit patterns, because fast-math assumes there are no NaNs: those and infinities top this range, whatever their sign.
      bad |= (((VI)rRaw & 0x7fffffff) > 0x47000000) | (((VI)pRaw & 0x7fffffff) > 0x49000000);
      store(w[0][c] + i, r); store(w[1][c] + i, u); store(w[2][c] + i, v); store(w[3][c] + i, p);
      const V ax = load(xx[c] + i), ar = load(xr[c] + i), bx = load(ex[c] + i), br = load(er[c] + i), cc = G * p * ir;
      fastest = most(fastest, size(u * ax + v * ar) + root(cc * (ax * ax + ar * ar)) + size(u * bx + v * br) + root(cc * (bx * bx + br * br)));
      change += d * d;
    }
  }
  rate = top(fastest);
  residual = std::sqrt((change[0] + change[1] + change[2] + change[3]) / (ni * nj)) / dt;
  return !(bad[0] | bad[1] | bad[2] | bad[3]);
}

double radiusAt(double x) {
  if (x >= 1) return body[2 * nBody - 1];
  int i = 1;
  while (i < nBody - 1 && body[2 * i] < x) i++;
  const double x0 = body[2 * i - 2], x1 = body[2 * i];
  return x1 > x0 ? body[2 * i - 1] + (body[2 * i + 1] - body[2 * i - 1]) * clamp((x - x0) / (x1 - x0), 0, 1) : body[2 * i + 1];
}

/** Scales the profile to unit length, and turns steps too steep for upright grid lines into ramps. */
void shape(int n, double near) {
  const double x0 = profile_[0], L = profile_[2 * n - 2] - x0;
  nBody = 0;
  const auto add = [&](double x, double r) { body[2 * nBody] = x; body[2 * nBody + 1] = r; nBody++; };
  add(0, 0);
  for (int i = 0; i < n; i++) {
    const double x = (profile_[2 * i] - x0) / L, r = std::fmax(profile_[2 * i + 1] / L, 0);
    if (i || r > 0) add(x, r);
  }
  const double rNear = radiusAt(near);
  wrapped = rNear > near;
  int keep = 1;
  double from;
  if (wrapped) {
    while (keep < nBody - 1 && body[2 * keep + 1] > body[2 * keep - 1] && body[2 * keep + 1] - body[2 * keep - 1] > body[2 * keep] - body[2 * keep - 2]) keep++;
    from = body[2 * keep - 2];
  } else from = near;
  static double r[TABLE + 1];
  const double d = (1 - from) / TABLE;
  for (int i = 0; i <= TABLE; i++) r[i] = radiusAt(from + i * d);
  if (wrapped) r[0] = body[2 * keep - 1];
  for (int i = TABLE - 1; i > 0; i--) r[i] = std::fmax(r[i], r[i + 1] - 1.2 * d);
  for (int i = 1; i <= TABLE; i++) r[i] = std::fmax(r[i], r[i - 1] - .7 * d);
  nBody = wrapped ? keep - 1 : 1;
  for (int i = 0; i <= TABLE; i++) add(from + i * d, r[i]);
  rMax = 0;
  for (int i = 0; i < nBody; i++) rMax = std::fmax(rMax, body[2 * i + 1]);
}

/** Lays the points along the axis and body for a cell size. Returns how many cells that takes. */
int lay(double d, double nose, double end) {
  static double up[MI + 5];
  int n = 0;
  if (!wrapped) {
    int k = 0;
    double x = 0, h = d;
    while (x < upstream && k < MI) { x += h; up[k++] = x; h *= far ? 1.07 : 1.05; }
    while (k) { base[n][0] = -up[--k]; base[n++][1] = 0; }
  }
  noseCell = n;
  base[n][0] = 0; base[n][1] = 0;
  double h = nose, x = 0, r = 0;
  int s = 1;
  while (n < MI + 4 && (x < end || n % 4)) {
    double left = h;
    for (;;) {
      const bool sting = s >= nBody;
      const double X = sting ? 1e9 : body[2 * s], R = sting ? r : body[2 * s + 1], l = std::hypot(X - x, R - r);
      if (l > left) { x += (X - x) * left / l; r += (R - r) * left / l; break; }
      left -= l; x = X; r = R; s++;
    }
    n++;
    base[n][0] = x; base[n][1] = r;
    h = x > 1.08 && far ? h * 1.06 : std::fmin(h * 1.04, d);
  }
  return n;
}

void grid(double H) {
  height = H;
  const int cells = small ? 288 : far ? 400 : 480;
  nj = small ? 96 : far ? 120 : 144;
  const double end = far ? 2.2 : 1.32;
  double lo = .5 / cells, hi = 8. / cells;
  const double rTip = radiusAt(.01), noseR = (rTip * rTip + 1e-4) / .02;
  const auto nose = [&](double d) { return wrapped ? clamp(noseR / 8, .5 * d, d) : d; };
  for (int k = 0; k < 40; k++) { const double d = (lo + hi) / 2; (lay(d, nose(d), end) > cells ? lo : hi) = d; }
  ni = lay(hi, nose(hi), end);

  static double angle[MI + 5], next[MI + 5];
  int turn = 0;
  for (int i = 0; i <= ni; i++) {
    const int a = i ? i - 1 : 0, b = i < ni ? i + 1 : ni;
    angle[i] = !wrapped ? PI / 2 : i ? clamp(std::atan2(base[b][1] - base[a][1], base[b][0] - base[a][0]) + PI / 2, PI / 2, PI) : PI;
  }
  if (wrapped) {
    for (int k = 0; k < 60; k++) {
      for (int i = 1; i < ni; i++) next[i] = .25 * angle[i - 1] + .5 * angle[i] + .25 * angle[i + 1];
      for (int i = 1; i < ni; i++) angle[i] = next[i];
    }
    for (int i = 1; i <= ni; i++) { angle[i] = std::fmin(angle[i], angle[i - 1]); if (angle[i] < PI / 2 + .02 && !turn) turn = i; }
    for (int i = turn; i <= ni; i++) angle[i] = PI / 2 + (angle[turn] - PI / 2) * clamp(1 - (i - turn) / 20., 0, 1);
  }
  const double centre = base[turn][0], semi = upstream + centre;
  for (int i = 0; i <= ni; i++) {
    const double x = base[i][0], r = base[i][1], c = i || !wrapped ? std::cos(angle[i]) : -1, s = i || !wrapped ? std::sin(angle[i]) : 0;
    double D = (H - r) / std::fmax(s, 1e-9);
    if (wrapped && x + c * D < centre) {
      const double px = (x - centre) / semi, pr = r / H, qx = c / semi, qr = s / H;
      const double A = qx * qx + qr * qr, B = px * qx + pr * qr, C = px * px + pr * pr - 1;
      D = (-B + std::sqrt(B * B - A * C)) / A;
    }
    const double first = std::fmin(.85 * hi, D / nj);
    double g0 = 1, g1 = 1.3;
    for (int k = 0; k < 50; k++) { const double g = (g0 + g1) / 2; ((g > 1 + 1e-9 ? (std::pow(g, nj) - 1) / (g - 1) : nj) * first > D ? g1 : g0) = g; }
    double t = 0, h = first;
    for (int j = 0; j <= nj; j++) { nx[j][i] = x + c * t; nr[j][i] = r + s * t; t += h; h *= g0; }
    const double k = D / (t - h / g0);
    for (int j = 0; j <= nj; j++) { nx[j][i] = x + (nx[j][i] - x) * k; nr[j][i] = std::fmax(r + (nr[j][i] - r) * k, 0); }
  }

  const auto face = [&](double ax, double ar, double bx, double br, float &n, float &m, float &l) {
    const double dx = br - ar, dr = ax - bx, len = std::hypot(dx, dr);
    n = float(dx / len); m = float(dr / len); l = float(len * (planar ? 1 : (ar + br) / 2));
  };
  for (int j = 0; j <= nj; j++) for (int i = 0; i <= ni; i++) {
    const int J = j + 1, I = i + PAD;
    if (j < nj) face(nx[j][i], nr[j][i], nx[j + 1][i], nr[j + 1][i], inx[J][I], inr[J][I], inl[J][I]);
    if (i < ni) face(nx[j][i + 1], nr[j][i + 1], nx[j][i], nr[j][i], jnx[J][I], jnr[J][I], jnl[J][I]);
    if (j == nj || i == ni) continue;
    const double x[4] = {nx[j][i], nx[j][i + 1], nx[j + 1][i + 1], nx[j + 1][i]}, r[4] = {nr[j][i], nr[j][i + 1], nr[j + 1][i + 1], nr[j + 1][i]};
    double area = 0, moment = 0;
    for (int k = 0; k < 4; k++) {
      const int q = (k + 1) % 4;
      const double z = x[k] * r[q] - x[q] * r[k];
      area += z / 2; moment += z * (r[k] + r[q]) / 6;
    }
    const double vol = planar ? area : moment;
    invVol[J][I] = float(1 / vol);
    areaVol[J][I] = planar ? 0 : float(area / vol);
    invR[J][I] = planar ? 0 : float(area / moment);
    xx[J][I] = float((r[3] + r[2] - r[0] - r[1]) / 2 / area); xr[J][I] = float((x[0] + x[1] - x[3] - x[2]) / 2 / area);
    ex[J][I] = float((r[0] + r[3] - r[1] - r[2]) / 2 / area); er[J][I] = float((x[1] + x[2] - x[0] - x[3]) / 2 / area);
  }
  for (int j = 0; j <= nj; j++) for (int i = 0; i <= ni; i++) {
    nodes_[2 * (j * (ni + 1) + i)] = float(nx[j][i]); nodes_[2 * (j * (ni + 1) + i) + 1] = float(nr[j][i]);
  }
}

void aim();
void start() {
  for (int j = 0; j <= nj + 1; j++) for (int i = 0; i < W; i++) fill(1, float(mach), 0, P0, j, i);
  for (int i = 0; i < W; i++) wallP[i] = P0;
  simTime = 0; sinceStart = 0; samples = 0; settled = 0; nextSample = 0; cd = 0; residual = 0;
  float most = 0;
  for (int j = 1; j <= nj; j++) for (int i = PAD; i < PAD + ni; i++)
    most = std::fmax(most, std::fabs(float(mach) * xx[j][i]) + std::fabs(float(mach) * ex[j][i]) + std::hypot(xx[j][i], xr[j][i]) + std::hypot(ex[j][i], er[j][i]));
  rate = most;
  aim();
}

void aim() {
  for (int i = 0; i < ni; i++) drift[PAD + i] = far ? 0 : float((nr[nj][i] - nr[nj - 1][i]) * std::sqrt(mach * mach - 1) / (nx[nj][i + 1] - nx[nj][i]));
}

/** Pressure drag of the body itself: no sting, no base. */
void drag() {
  double f = 0;
  for (int i = wrapped ? 0 : noseCell; i < ni; i++) {
    const double x0 = base[i][0], x1 = base[i + 1][0], r0 = base[i][1], r1 = base[i + 1][1];
    if (x0 >= 1) break;
    const double share = x1 > 1 ? (1 - x0) / (x1 - x0) : 1;
    f += (wallP[PAD + i] - P0) * (planar ? r1 - r0 : r1 * r1 - r0 * r0) * share;
  }
  cd = rMax > 0 ? f / (.5 * mach * mach * (planar ? rMax : rMax * rMax)) : 0;
}

void report() {
  const double v[16] = {double(ni), double(nj), simTime * mach, double(steps), cd, residual, double(settled), double(restarts),
                        height, upstream, rMax, double(wrapped), double(noseCell), double(nBody), cfl, dt};
  for (int i = 0; i < 16; i++) state_[i] = v[i];
}
} // namespace

/** Room for up to 512 pairs of x and r, nose first. */
EXPORT(profile) double *profile() { return profile_; }

/** Builds the grid for the n points written to profile() and starts from uniform flow. `tall` is the half height wanted, in body lengths. */
EXPORT(setup) void setup(int n, double M, int isPlanar, int isSmall, double tall) {
  mach = M; planar = isPlanar; small = isSmall; far = M < 1.2;
  shape(n < 2 ? 2 : n > MP ? MP : n, small ? .012 : .007);
  const double beta = std::sqrt(std::fmax(M * M - 1, .2));
  upstream = far ? 1.5 : clamp(.3 + .5 * rMax / beta, .3, .8);
  // Tall enough that anything thrown back by the top edge passes behind the body.
  grid(far ? std::fmax(2, 2 * tall) : std::fmax(tall, rMax + std::fmax(.3, (wrapped ? .85 : .65) / std::sqrt(M * M - 1))));
  cfl = .5; restarts = 0; steps = 0;
  start();
  drag();
  report();
}

/** New speed for the same body, blown in over the flow already there. Returns 0 if it needs a new grid, so call setup. */
EXPORT(change_mach) int change_mach(double M) {
  if ((M < 1.2) != bool(far) || (!far && height < rMax + .5 / std::sqrt(M * M - 1))) return 0;
  mach = M; aim(); simTime = 0; samples = 0; settled = 0; nextSample = 0; sinceStart = 0;
  report();
  return 1;
}

EXPORT(run) double run(int count) {
  for (int k = 0; k < count; k++) {
    dt = cfl * clamp(.2 + sinceStart / 80., 0, 1) / rate;
    if (!step()) {
      restarts++;
      cfl = std::fmax(cfl * .6, .05);
      start();
      continue;
    }
    simTime += dt; steps++; sinceStart++;
    if (simTime * mach < nextSample) continue;
    drag();
    trace[samples++ % 8] = cd;
    nextSample += .06;
    double lo = 1e9, hi = -1e9;
    mean = 0;
    for (double c : trace) { lo = std::fmin(lo, c); hi = std::fmax(hi, c); mean += c / 8; }
    settled |= simTime * mach > (far ? 3 : 1.6) && samples > 8 && hi - lo < std::fmax(.01 * std::fabs(cd), .0015);
    // Some slow flows shed for ever: after eight body lengths the recent average is the answer.
    if (simTime * mach > 8) settled = 1;
  }
  drag();
  if (settled) cd = mean;
  report();
  return simTime * mach;
}

/** 0 cells along, 1 cells out, 2 time in body lengths flown, 3 steps, 4 drag coefficient, 5 residual, 6 settled, 7 restarts,
 *  8 half height, 9 upstream reach, 10 largest radius, 11 nose wrapped, 12 first body cell, 13 body points, 14 CFL, 15 time step. */
EXPORT(state) double *state() { return state_; }
/** Grid corners, x and r pairs, (cells along + 1) x (cells out + 1). */
EXPORT(nodes) float *nodes() { return nodes_; }
/** The body as solved, x and r pairs. */
EXPORT(outline) double *outline() { return body; }

/** Six numbers a cell: density gradient along x and r, pressure coefficient, Mach number, and velocity over the free stream's. */
EXPORT(fields) float *fields() {
  ghosts();
  const float q = float(2 / (mach * mach)), im = float(1 / mach);
  float *o = out;
  for (int j = 1; j <= nj; j++) for (int i = PAD; i < PAD + ni; i++, o += 6) {
    const float r = w[0][j][i], u = w[1][j][i], v = w[2][j][i], p = w[3][j][i];
    const float a = .5f * (w[0][j][i + 1] - w[0][j][i - 1]), b = j == nj ? 0 : .5f * (w[0][j + 1][i] - w[0][j - 1][i]);
    o[0] = a * xx[j][i] + b * ex[j][i]; o[1] = a * xr[j][i] + b * er[j][i];
    o[2] = (p - P0) * q; o[3] = std::sqrt((u * u + v * v) * r / (G * p)); o[4] = u * im; o[5] = v * im;
  }
  return out;
}

/** Density, one number a cell. Overwrites what fields() returned. */
EXPORT(density) float *density() {
  for (int j = 0; j < nj; j++) for (int i = 0; i < ni; i++) out[j * ni + i] = w[0][j + 1][PAD + i];
  return out;
}

/** Where along the body, and the pressure coefficient there, for each cell along. */
EXPORT(surface) float *surface() {
  for (int i = 0; i < ni; i++) {
    surface_[2 * i] = float((base[i][0] + base[i + 1][0]) / 2);
    surface_[2 * i + 1] = float((wallP[PAD + i] - P0) * 2 / (mach * mach));
  }
  return surface_;
}
