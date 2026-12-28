// Shared by every module: constants, the 1976 US Standard Atmosphere, small helpers. SI units throughout.
#pragma once
#include <cmath>

#define EXPORT(name) extern "C" __attribute__((export_name(#name)))

constexpr double PI = 3.14159265358979323846, G0 = 9.80665, RAIR = 287.05287, GAMMA = 1.4;
constexpr double DEG = PI / 180;

inline double clamp(double x, double lo, double hi) { return x < lo ? lo : x > hi ? hi : x; }

/** Straight-line lookup in a table with rising x. Holds the end values outside it. */
inline double lookup(const double *x, const double *y, int n, double at) {
  if (at <= x[0]) return y[0];
  for (int i = 1; i < n; i++) if (at <= x[i]) return y[i - 1] + (y[i] - y[i - 1]) * (at - x[i - 1]) / (x[i] - x[i - 1]);
  return y[n - 1];
}

struct Air { double T, p, rho, a, mu; };

/** 1976 US Standard Atmosphere to 86 km, then an exponential fade that meets it there. */
inline Air air(double z) {
  constexpr double H[8] = {0, 11000, 20000, 32000, 47000, 51000, 71000, 84852};
  constexpr double L[7] = {-.0065, 0, .001, .0028, 0, -.0028, -.002};
  const double h = 6356766 * z / (6356766 + z), top = h > H[7] ? H[7] : h;
  double T = 288.15, p = 101325;
  for (int i = 0; i < 7 && top > H[i]; i++) {
    const double d = (top < H[i + 1] ? top : H[i + 1]) - H[i];
    if (L[i] == 0) p *= std::exp(-G0 * d / (RAIR * T));
    else { const double T1 = T + L[i] * d; p *= std::pow(T1 / T, -G0 / (RAIR * L[i])); T = T1; }
  }
  if (h > H[7]) p *= std::exp(-(h - H[7]) / 6000);
  return {T, p, p / (RAIR * T), std::sqrt(GAMMA * RAIR * T), 1.458e-6 * T * std::sqrt(T) / (T + 110.4)};
}
