"""Pull chosen members out of the 3.8 GB mission zip with HTTP range requests.

python fetch.py list            show what is inside
python fetch.py get PATTERN...  fetch members whose name matches any regex
"""
import io
import re
import struct
import sys
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from inflate64 import inflate64

URL = "https://zenodo.org/api/records/15237121/files/ESA-Mission1.zip/content"
RAW = Path(__file__).parent / "raw"
SIZE = 3776246073
TAIL = 4_000_000


def read(start, end):
    """Bytes start..end inclusive."""
    for attempt in range(8):
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": "research-reader", "Range": f"bytes={start}-{end}"})
            with urllib.request.urlopen(req, timeout=120) as r:
                if r.status != 206:
                    raise OSError("server ignored the range request")
                data = r.read()
            if len(data) == end - start + 1:
                return data
        except OSError as e:
            print("retry", attempt, e, flush=True)
            time.sleep(5 * 2**attempt)
    raise SystemExit("download failed")


class Remote(io.RawIOBase):
    """Just enough of a file for zipfile to read the directory."""

    def __init__(self, size):
        self.size, self.pos = size, 0
        self.tail = read(size - TAIL, size - 1)

    def seekable(self):
        return True

    def readable(self):
        return True

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def tell(self):
        return self.pos

    def read(self, n=-1):
        n = self.size - self.pos if n < 0 else n
        a = self.pos - (self.size - TAIL)
        out = self.tail[a : a + n] if a >= 0 else read(self.pos, self.pos + n - 1)
        self.pos += len(out)
        return out


def directory():
    import zipfile

    return zipfile.ZipFile(Remote(SIZE)).infolist()


def fetch(group):
    """Save neighbouring members using a single request."""
    a = group[0].header_offset
    b = max(i.header_offset + 30 + len(i.filename) + 200 + i.compress_size for i in group)
    blob = read(a, min(b, SIZE - 1))
    for info in group:
        out = (RAW / info.filename).resolve()
        if RAW.resolve() not in out.parents:
            raise SystemExit(f"unsafe path {info.filename}")
        at = info.header_offset - a
        name, extra = struct.unpack("<HH", blob[at + 26 : at + 30])
        at += 30 + name + extra
        data = blob[at : at + info.compress_size]
        if info.compress_type == 8:
            data = zlib.decompress(data, -15)
        elif info.compress_type == 9:
            data = inflate64(data)
        if zlib.crc32(data) != info.CRC:
            raise SystemExit(f"bad checksum {info.filename}")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    return group


def missing(info):
    out = RAW / info.filename
    return not (out.exists() and out.stat().st_size == info.file_size)


def groups(infos):
    """Join members that sit side by side, up to 20 MB a request."""
    out = []
    for i in sorted(infos, key=lambda i: i.header_offset):
        if out and i.header_offset + i.compress_size - out[-1][0].header_offset < 20e6:
            out[-1].append(i)
        else:
            out.append([i])
    return out


if __name__ == "__main__":
    files = [i for i in directory() if not i.is_dir()]
    if sys.argv[1] == "list":
        for i in files:
            print(i.compress_size, i.compress_type, i.filename)
    else:
        wanted = [i for i in files if any(re.search(p, i.filename) for p in sys.argv[2:]) and missing(i)]
        with ThreadPoolExecutor(2) as pool:
            for group in pool.map(fetch, groups(wanted)):
                print(len(group), "files up to", group[-1].filename, flush=True)
