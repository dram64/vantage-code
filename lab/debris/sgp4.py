"""SGP4 for near-Earth orbits (period under 225 min), written from Vallado et al. 2006, vectorised, WGS-72."""
import numpy as np

MU, RE = 398600.8, 6378.135
KE = 60 / np.sqrt(RE**3 / MU)
J2, J3, J4 = 0.001082616, -0.00000253881, -0.00000165597
TAU = 2 * np.pi
EL = ['n', 'e', 'i', 'raan', 'argp', 'ma', 'bstar']


def sgp4(el, t):
    """Position km and velocity km/s (TEME) t minutes after epoch. `el` holds rev/day and degrees. Bad cases give NaN."""
    n0, e0, i0, node0, w0, m0, bstar = (np.asarray(el[k], float) for k in EL)
    t = np.asarray(t, float)
    n0 = n0 * TAU / 1440
    i0, node0, w0, m0 = (np.radians(x) for x in (i0, node0, w0, m0))
    with np.errstate(all='ignore'):
        cosi, sini = np.cos(i0), np.sin(i0)
        th2 = cosi**2
        x3 = 3 * th2 - 1
        b02 = 1 - e0**2
        b0 = np.sqrt(b02)
        d = 0.75 * J2 * x3 / (b0 * b02)
        a1 = (KE / n0) ** (2 / 3)
        d1 = d / a1**2
        a0 = a1 * (1 - d1**2 - d1 * (1 / 3 + 134 * d1**2 / 81))
        n = n0 / (1 + d / a0**2)
        a = (KE / n) ** (2 / 3)
        po = a * b02
        rp = a * (1 - e0)

        # atmosphere fitting parameter depends on perigee height
        perige = (rp - 1) * RE
        s = np.where(perige < 98, 20.0, np.where(perige < 156, perige - 78, 78.0))
        q4 = ((120 - s) / RE) ** 4
        s = s / RE + 1
        xi = 1 / (a - s)
        eta = a * e0 * xi
        eta2, eeta = eta**2, e0 * eta
        psi2 = np.abs(1 - eta2)
        c = q4 * xi**4
        c1s = c / psi2**3.5
        x2 = 1 - th2
        c2 = c1s * n * (a * (1 + 1.5 * eta2 + eeta * (4 + eta2))
                        + 0.375 * J2 * xi / psi2 * x3 * (8 + 3 * eta2 * (8 + eta2)))
        c1 = bstar * c2
        a3 = -J3 / J2
        c3 = np.where(e0 > 1e-4, -2 * c * xi * (J3 / J2) * n * sini / np.where(e0 > 1e-4, e0, 1), 0)
        c4 = 2 * n * c1s * a * b02 * (
            eta * (2 + 0.5 * eta2) + e0 * (0.5 + 2 * eta2)
            - J2 * xi / (a * psi2) * (-3 * x3 * (1 - 2 * eeta + eta2 * (1.5 - 0.5 * eeta))
                                      + 0.75 * x2 * (2 * eta2 - eeta * (1 + eta2)) * np.cos(2 * w0)))
        c5 = 2 * c1s * a * b02 * (1 + 2.75 * (eta2 + eeta) + eeta * eta2)
        th4 = th2**2
        p1 = 1.5 * J2 / po**2 * n
        p2 = 0.5 * p1 * J2 / po**2
        p3 = -0.46875 * J4 / po**4 * n
        mdot = n + 0.5 * p1 * b0 * x3 + 0.0625 * p2 * b0 * (13 - 78 * th2 + 137 * th4)
        wdot = (-0.5 * p1 * (1 - 5 * th2) + 0.0625 * p2 * (7 - 114 * th2 + 395 * th4)
                + p3 * (3 - 36 * th2 + 49 * th4))
        h1 = -p1 * cosi
        nodedot = h1 + (0.5 * p2 * (4 - 19 * th2) + 2 * p3 * (3 - 7 * th2)) * cosi
        omgcof = bstar * c3 * np.cos(w0)
        xmcof = np.where(e0 > 1e-4, -2 / 3 * c * bstar / np.where(eeta != 0, eeta, 1), 0)
        nodecf = 3.5 * b02 * h1 * c1
        t2cof = 1.5 * c1
        xlcof = 0.25 * a3 * sini * (3 + 5 * cosi) / np.where(np.abs(cosi + 1) > 1.5e-12, 1 + cosi, 1.5e-12)
        aycof = 0.5 * a3 * sini
        delmo = (1 + eta * np.cos(m0)) ** 3
        x7 = 7 * th2 - 1
        low = rp < 220 / RE + 1
        c1_2 = c1**2
        d2 = 4 * a * xi * c1_2
        tmp = d2 * xi * c1 / 3
        d3 = (17 * a + s) * tmp
        d4 = 0.5 * tmp * a * xi * (221 * a + 31 * s) * c1
        t3 = d2 + 2 * c1_2
        t4 = 0.25 * (3 * d3 + c1 * (12 * d2 + 10 * c1_2))
        t5 = 0.2 * (3 * d4 + 12 * c1 * d3 + 6 * d2**2 + 15 * c1_2 * (2 * d2 + c1_2))

        # secular drag and gravity
        mdf, wdf = m0 + mdot * t, w0 + wdot * t
        node = node0 + nodedot * t + nodecf * t**2
        delta = omgcof * t + xmcof * ((1 + eta * np.cos(mdf)) ** 3 - delmo)
        mm = np.where(low, mdf, mdf + delta)
        w = np.where(low, wdf, wdf - delta)
        tempa = 1 - c1 * t - np.where(low, 0, d2 * t**2 + d3 * t**3 + d4 * t**4)
        tempe = bstar * c4 * t + np.where(low, 0, bstar * c5 * (np.sin(mm) - np.sin(m0)))
        templ = t2cof * t**2 + np.where(low, 0, t3 * t**3 + t**4 * (t4 + t * t5))
        am = a * tempa**2
        nm = KE / am**1.5
        em = np.maximum(e0 - tempe, 1e-6)
        bad = (e0 - tempe >= 1) | (e0 - tempe < -0.001) | (am < 0.95) | (TAU / n >= 225)
        mm = mm + n * templ

        # long-period periodics, then Kepler
        axn = em * np.cos(w)
        tk = 1 / (am * (1 - em**2))
        ayn = em * np.sin(w) + tk * aycof
        u = np.mod(mm + w + tk * xlcof * axn, TAU)
        eo = u.copy() if u.ndim else u
        for _ in range(10):
            sn, cs = np.sin(eo), np.cos(eo)
            step = (u - ayn * cs + axn * sn - eo) / (1 - cs * axn - sn * ayn)
            eo = eo + np.clip(step, -0.95, 0.95)
        sn, cs = np.sin(eo), np.cos(eo)
        ecose, esine = axn * cs + ayn * sn, axn * sn - ayn * cs
        el2 = axn**2 + ayn**2
        pl = am * (1 - el2)
        bad |= pl < 0
        rl = am * (1 - ecose)
        rdotl, rvdotl = np.sqrt(am) * esine / rl, np.sqrt(pl) / rl
        betal = np.sqrt(1 - el2)
        k = esine / (1 + betal)
        sinu = am / rl * (sn - ayn - axn * k)
        cosu = am / rl * (cs - axn + ayn * k)
        su = np.arctan2(sinu, cosu)
        sin2u, cos2u = 2 * cosu * sinu, 1 - 2 * sinu**2
        t1 = 0.5 * J2 / pl
        tt2 = t1 / pl
        r = rl * (1 - 1.5 * tt2 * betal * x3) + 0.5 * t1 * x2 * cos2u
        su = su - 0.25 * tt2 * x7 * sin2u
        xn = node + 1.5 * tt2 * cosi * sin2u
        inc = i0 + 1.5 * tt2 * cosi * sini * cos2u
        rdot = rdotl - nm * t1 * x2 * sin2u / KE
        rvdot = rvdotl + nm * t1 * (x2 * cos2u + 1.5 * x3) / KE

        ss, cs, sn, cn, si, ci = np.sin(su), np.cos(su), np.sin(xn), np.cos(xn), np.sin(inc), np.cos(inc)
        uv = np.stack([-sn * ci * ss + cn * cs, cn * ci * ss + sn * cs, si * ss], -1)
        vv = np.stack([-sn * ci * cs - cn * ss, cn * ci * cs - sn * ss, si * cs], -1)
        bad = bad | (r < 1)
        r = np.where(bad, np.nan, r)
        pos = (r * RE)[..., None] * uv
        vel = (rdot[..., None] * uv + rvdot[..., None] * vv) * (RE * KE / 60)
    return pos, vel
