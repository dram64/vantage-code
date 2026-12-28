"""Download the raw mission data and pictures. Safe to stop and restart."""
import gzip
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PDS = "https://atmos.nmsu.edu/PDS/data/"
ROOT = PDS + "mslrem_1001/DATA/"
HUYGENS = PDS + "PDS4/Huygens/hphasi_bundle/DATA/PROFILES/HASI_L4_ATMO_PROFILE_DESCEN.TAB"
RAW = Path(__file__).parent / "raw"
OUT = RAW / "rems"
PICTURES = ("PIA20332", "jsc2004e20304", "PIA07232")
SOLS = range(2050, 2170)


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-reader"}), timeout=120)


def save(url, out):
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(get(url).read())


def picture(name):
    items = json.load(get(f"https://images-api.nasa.gov/asset/{name}"))["collection"]["items"]
    url = next(i["href"] for i in items if "~orig" in i["href"])
    save(url.replace("http:", "https:").replace(" ", "%20"), RAW / "img" / f"{name}_orig.jpg")


def fetch(sol):
    out = OUT / f"{sol}.csv.gz"
    if out.exists():
        return
    block = "SOL_02004_02127" if sol <= 2127 else "SOL_02128_02224"
    folder = f"{ROOT}{block}/SOL{sol:05d}/"
    try:
        names = sorted(set(re.findall(r'href="(RME_\d+RMD[^"]+\.TAB)"', get(folder).read().decode())))
        rows = [line for n in names for i, line in enumerate(get(folder + n)) if i % 5 == 0]
    except OSError as e:
        print(sol, "failed", e, file=sys.stderr)
        return
    tmp = out.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(b"".join(rows)))
    tmp.replace(out)


if __name__ == "__main__":
    save(HUYGENS, RAW / "huygens" / HUYGENS.rsplit("/", 1)[1])
    for name in PICTURES:
        picture(name)
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(fetch, SOLS))
    print(len(list(OUT.glob("*.csv.gz"))), "of", len(SOLS), "sols")
