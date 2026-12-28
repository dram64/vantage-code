"""A small HDF5 header reader: the name, address and size of every plain array in a file."""
import re
import struct

U64 = struct.Struct('<Q')


def messages(get, addr):
    """Every message in a version 2 object header, following continuations."""
    b = get(addr, 64)
    if b[:4] != b'OHDR':
        yield from old_messages(get, addr)
        return
    f = b[5]
    i = 6 + (16 if f & 32 else 0) + (4 if f & 16 else 0)
    w = 1 << (f & 3)
    todo, step = [(addr + i + w, int.from_bytes(b[i:i + w], 'little'))], 6 if f & 4 else 4
    while todo:
        a, n = todo.pop(0)
        c, j = get(a, n), 0
        while j + step <= n:
            kind, size = c[j], struct.unpack('<H', c[j + 1:j + 3])[0]
            m = c[j + step:j + step + size]
            j += step + size
            if kind == 16:
                o, n2 = struct.unpack('<QQ', m[:16])
                todo.append((o + 4, n2 - 8))
            else:
                yield kind, m


def old_messages(get, addr):
    """The same for a version 1 object header (the 1999-2006 files)."""
    b = get(addr, 16)
    assert b[0] == 1
    todo = [(addr + 16, struct.unpack('<I', b[8:12])[0])]
    while todo:
        a, n = todo.pop(0)
        c, j = get(a, n), 0
        while j + 8 <= n:
            kind, size = struct.unpack('<HH', c[j:j + 4])
            m = c[j + 8:j + 8 + size]
            j += 8 + size
            if kind == 16:
                todo.append(struct.unpack('<QQ', m[:16]))
            else:
                yield kind, m


def old_links(get, tree, heap):
    """name -> address from a version 1 group: a tree of symbol tables plus a heap of names."""
    text, out, todo = U64.unpack(get(heap + 24, 8))[0], {}, [tree]
    while todo:
        a = todo.pop()
        b = get(a, 8)
        n = struct.unpack('<H', b[6:8])[0]
        if b[:4] == b'TREE':
            c = get(a + 24, 16 * n)
            todo += [U64.unpack(c[16 * k + 8:16 * k + 16])[0] for k in range(n)]
        else:
            assert b[:4] == b'SNOD'
            for k in range(n):
                off, at = struct.unpack('<QQ', get(a + 8 + 40 * k, 16))
                out[get(text + off, 32).split(b'\0')[0].decode()] = at
    return out


def links(b):
    """name -> object address for each hard link message found in b."""
    out = {}
    for m in re.finditer(rb'\x01([\x00-\x1f])', b):
        f, i = m.group(1)[0], m.end()
        if f & 3:
            continue
        i += (1 if f & 8 else 0) + (8 if f & 4 else 0) + (1 if f & 16 else 0)
        n = b[i] if i < len(b) else 0
        name, a = b[i + 1:i + 1 + n], b[i + 1 + n:i + 9 + n]
        if n and len(a) == 8 and re.fullmatch(rb'[A-Za-z]\w*', name) and 0 < U64.unpack(a)[0] < 5e8:
            out[name.decode()] = U64.unpack(a)[0]
    return out


def named_arrays(get):
    """name -> (address, bytes) for every array stored in one piece."""
    sb = get(0, 96)
    assert sb[:8] == b'\x89HDF\r\n\x1a\n'
    found = {}
    for kind, m in messages(get, U64.unpack(sb[36:44] if sb[8] > 1 else sb[64:72])[0]):
        if kind == 17:
            found |= old_links(get, *struct.unpack('<QQ', m[:16]))
        elif kind == 6:
            found |= links(m)
        elif kind == 2:  # many links: kept in a fractal heap
            heap = U64.unpack(m[2 + (8 if m[1] & 1 else 0):][:8])[0]
            if heap > 5e8:
                continue
            h = get(heap, 146)
            assert h[:4] == b'FRHP'
            width, start = struct.unpack('<HQ', h[110:120])
            bits, _, root, rows = struct.unpack('<HHQH', h[128:142])
            blocks = [(root, start)]
            if rows:
                b = get(root, 13 + (bits + 7) // 8 + 8 * width * rows)
                at = 13 + (bits + 7) // 8
                blocks = [(U64.unpack(b[at + 8 * k:at + 8 * k + 8])[0], start << max(0, k // width - 1)) for k in range(width * rows)]
            for a, n in blocks:
                if a < 5e8:
                    found |= links(get(a, n))
    out = {}
    for name, a in found.items():
        for kind, m in messages(get, a):
            if kind == 8 and m[0] in (3, 4) and m[1] == 1:
                out[name] = struct.unpack('<QQ', m[2:18])
    return out
