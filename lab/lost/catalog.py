"""Jonathan McDowell's catalogue of objects around the Sun (hcocat) and in deep space (deepcat), CC-BY."""
import functools
import re

import orbit as o

MONTHS = {m: i + 1 for i, m in enumerate('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split())}


def when(text):
    m = re.match(r'(\d{4}) (\w{3}) +(\d+)(?: (\d\d)(\d\d))?', text)
    if not m:
        return None
    return o.jd(int(m[1]), MONTHS[m[2]], int(m[3])) + (int(m[4]) + int(m[5]) / 60) / 24 if m[4] else o.jd(int(m[1]), MONTHS[m[2]], int(m[3])) + 0.5


def number(text):
    try:
        return float(text)
    except ValueError:
        return None


@functools.cache
def rows(name):
    lines = (o.RAW / f'{name}.tsv').read_text('utf8').splitlines()
    head = [h.strip() for h in lines[0].lstrip('#').split('\t')]
    return [dict(zip(head, (c.strip() for c in ln.split('\t')), strict=False)) for ln in lines[2:]]


def deep_space():
    """Every catalogued launch that left for deep space."""
    out = {}
    for r in rows('deepcat') + rows('hcocat'):
        t = when(r['LDate'])
        if t:
            out.setdefault(r['LDate'], {'launch_jd': t, 'names': []})['names'].append(r['Name'])
    return list(out.values())


def around_sun():
    """One row per object, using its latest entry, for objects last known to be in orbit around the Sun."""
    last = {}
    for r in rows('hcocat'):
        last[r['JCAT']] = r
    return [r for r in last.values() if r['Primary'] == 'Sun']
