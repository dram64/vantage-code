"""Squeeze the 8.9 million unexplained sightings into one row per telescope, label and night: raw/tracks.npz."""
import datetime as dt
import gzip
import sys

import numpy as np

from fetch import RAW

SKIP_KIND = b'SsRrVvXx'  # satellites, radar, roving observers
SKIP_SITE = (b'C51', b'C57', b'250', b'274')  # telescopes in space
MONTH = {}


def day(line):
    key = line[15:22]
    if key not in MONTH:
        MONTH[key] = dt.date(int(key[:4]), int(key[5:7]), 1).toordinal() + 1721423.5
    return MONTH[key] + float(line[23:32])


def main(out):
    nights, bad = {}, 0
    with gzip.open(RAW / 'itf.txt.gz', 'rb') as f:
        for ln in f:
            if ln[15:19] < b'1990' or ln[14:15] in SKIP_KIND or ln[77:80] in SKIP_SITE:
                continue
            try:
                t = day(ln)
                ra = 15 * (int(ln[32:34]) + int(ln[35:37]) / 60 + float(ln[38:44]) / 3600)
                dec = (int(ln[45:47]) + int(ln[48:50]) / 60 + float(ln[51:56]) / 3600) * (-1 if ln[44:45] == b'-' else 1)
            except ValueError:
                bad += 1
                continue
            try:
                mag = float(ln[65:70])
            except ValueError:
                mag = 0.0
            row = nights.setdefault((ln[5:12], ln[77:80], int(t)), [t, ra, dec, t, ra, dec, 0, 0.0, 0])
            row[3:6] = t, ra, dec
            row[6] += 1
            if mag > 0:
                row[7] += mag
                row[8] += 1
    a = np.array(list(nights.values()), float)
    order = np.argsort((a[:, 0] + a[:, 3]) / 2)
    keys = np.array(list(nights), dtype=object)[order]
    a = a[order]
    with np.errstate(invalid='ignore', divide='ignore'):
        mag = np.where(a[:, 8] > 0, a[:, 7] / a[:, 8], np.nan)
    np.savez(out, t0=a[:, 0], ra0=a[:, 1], de0=a[:, 2], t1=a[:, 3], ra1=a[:, 1] + (a[:, 4] - a[:, 1] + 180) % 360 - 180, de1=a[:, 5],
             n=a[:, 6].astype('i2'), mag=mag, lab=np.array([k[0] for k in keys], 'S7'), obs=np.array([k[1] for k in keys], 'S3'))
    print(len(a), 'tracks,', bad, 'unreadable lines')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else RAW / 'tracks.npz')
