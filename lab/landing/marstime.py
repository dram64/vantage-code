"""Mars clock and season (Allison & McEwen 2000, as used by NASA GISS Mars24)."""
from datetime import datetime, timezone

import numpy as np



def mars(utc):
    """UTC datetime -> (Mars Sol Date, solar longitude in degrees)."""
    jd = 2440587.5 + utc.replace(tzinfo=timezone.utc).timestamp() / 86400
    leap = 64.184 if utc < datetime(2005, 12, 31) else 69.184 if utc > datetime(2016, 12, 31) else 65.184
    d = jd + leap / 86400 - 2451545.0
    m = np.radians(19.3871 + 0.52402073 * d)
    fms = 270.3871 + 0.524038496 * d
    pbs = sum(a * np.cos(np.radians(0.985626 * d / t + p)) for a, t, p in (
        (.0071, 2.2353, 49.409), (.0057, 2.7543, 168.173), (.0039, 1.1177, 191.837), (.0037, 15.7866, 21.736),
        (.0021, 2.1354, 15.704), (.0020, 2.4694, 95.528), (.0018, 32.8493, 49.095)))
    v = (10.691 + 3e-7 * d) * np.sin(m) + .623 * np.sin(2 * m) + .05 * np.sin(3 * m) + .005 * np.sin(4 * m) + .0005 * np.sin(5 * m) + pbs
    return (d - 4.5) / 1.0274912517 + 44796.0 - 0.0009626, (fms + v) % 360


def local_true_time(utc, lon):
    msd, ls = mars(utc)
    r = np.radians(ls)
    jd = 2440587.5 + utc.replace(tzinfo=timezone.utc).timestamp() / 86400
    d = jd - 2451545.0 + 7e-4
    fms = 270.3871 + 0.524038496 * d
    v = (ls - fms + 180) % 360 - 180
    eot = 2.861 * np.sin(2 * r) - .071 * np.sin(4 * r) + .002 * np.sin(6 * r) - v
    return ((msd % 1) * 24 + lon / 15 + eot / 15) % 24
