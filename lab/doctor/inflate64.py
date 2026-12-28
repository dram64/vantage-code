"""Decoder for "Deflate64", a zip variant Python cannot read (used by one small file here)."""

LEN = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 3]
LEN_BITS = [0] * 8 + [1] * 4 + [2] * 4 + [3] * 4 + [4] * 4 + [5] * 4 + [16]
DIST_BITS = [0, 0] + [b for b in range(15) for _ in (0, 1)]
DIST = [1]
for _b in DIST_BITS[:-1]:
    DIST.append(DIST[-1] + (1 << _b))
ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]


def codes(lengths):
    table, code = {}, 0
    for n in range(1, 16):
        for sym, length in enumerate(lengths):
            if length == n:
                table[n, code] = sym
                code += 1
        code <<= 1
    return table


def inflate64(data):
    pos, out = 0, bytearray()

    def bits(n):
        nonlocal pos
        v = 0
        for i in range(n):
            v |= (data[pos >> 3] >> (pos & 7) & 1) << i
            pos += 1
        return v

    def symbol(table):
        code = 0
        for n in range(1, 16):
            code = code << 1 | bits(1)
            if (n, code) in table:
                return table[n, code]
        raise ValueError("bad code")

    last = 0
    while not last:
        last, kind = bits(1), bits(2)
        if kind == 0:
            pos = (pos + 7) // 8 * 8
            n = bits(16)
            pos += 16
            out += data[pos >> 3 : (pos >> 3) + n]
            pos += n * 8
            continue
        if kind == 1:
            lengths, split = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8 + [5] * 32, 288
        else:
            split, total, n = bits(5) + 257, bits(5) + 1, bits(4) + 4
            total += split
            small = [0] * 19
            for i in ORDER[:n]:
                small[i] = bits(3)
            table, lengths = codes(small), []
            while len(lengths) < total:
                s = symbol(table)
                if s < 16:
                    lengths.append(s)
                elif s == 16:
                    lengths += lengths[-1:] * (3 + bits(2))
                else:
                    lengths += [0] * (3 + bits(3) if s == 17 else 11 + bits(7))
        lit, dist = codes(lengths[:split]), codes(lengths[split:])
        while (s := symbol(lit)) != 256:
            if s < 256:
                out.append(s)
                continue
            n = LEN[s - 257] + bits(LEN_BITS[s - 257])
            d = symbol(dist)
            back = DIST[d] + bits(DIST_BITS[d])
            for _ in range(n):
                out.append(out[-back])
    return bytes(out)
