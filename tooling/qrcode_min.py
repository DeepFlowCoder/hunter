#!/usr/bin/env python3
"""qrcode_min.py — a QR code as a module matrix, stdlib only.

Byte mode, error-correction level M, versions 1-9 (up to 178 bytes of
payload): enough for the phone-pairing URL without adding a dependency the
loved-ones bundle would have to carry. The mask is chosen by the spec's
penalty score, so any QR reader accepts the result.

  matrix("https://example.ts.net/emparejar?t=...")  -> list of rows of 0/1 ints
  svg("https://...", scale=4)                        -> inline SVG markup
"""
import html

MAX_VERSION = 9  # versions 1-9 keep an 8-bit byte-count field
# Per version, level M: (ec codewords per block, [(blocks, data codewords per block), ...])
_ECC = {1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]),
        5: (24, [(2, 43)]), 6: (16, [(4, 27)]), 7: (18, [(4, 31)]),
        8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)])}
_ALIGNMENT = {1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30), 6: (6, 34),
              7: (6, 22, 38), 8: (6, 24, 42), 9: (6, 26, 46)}

# GF(256), primitive polynomial 0x11D
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a, b):
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _rs_generator(degree):
    poly = [1]  # highest degree first
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        for j, c in enumerate(poly):
            nxt[j] ^= c
            nxt[j + 1] ^= _mul(c, _EXP[i])
        poly = nxt
    return poly


def _rs_remainder(data, degree):
    gen = _rs_generator(degree)
    rem = [0] * degree
    for byte in data:
        factor = byte ^ rem.pop(0)
        rem.append(0)
        for j in range(degree):
            rem[j] ^= _mul(gen[j + 1], factor)
    return rem


def _capacity(version):
    return sum(blocks * size for blocks, size in _ECC[version][1])


def _data_bits(text):
    payload = text.encode("latin-1")
    version = next((v for v in range(1, MAX_VERSION + 1)
                    if 2 + len(payload) <= _capacity(v)), None)
    if version is None:
        raise ValueError(f"el texto es demasiado largo para un QR legible ({len(payload)} bytes)")
    bits = []
    for value, width in [(0b0100, 4), (len(payload), 8)]:
        bits += [(value >> i) & 1 for i in range(width - 1, -1, -1)]
    for byte in payload:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    room = _capacity(version) * 8
    bits += [0] * min(4, room - len(bits))
    bits += [0] * (-len(bits) % 8)
    n = 0
    while len(bits) < room:
        byte = (0xEC, 0x11)[n % 2]
        n += 1
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    return version, [sum(bits[i + j] << (7 - j) for j in range(8)) for i in range(0, room, 8)]


def _codewords(version, data):
    degree, groups = _ECC[version]
    blocks = []
    pos = 0
    for count, size in groups:
        for _ in range(count):
            blocks.append(data[pos:pos + size])
            pos += size
    out = []
    for i in range(max(len(b) for b in blocks)):
        out += [b[i] for b in blocks if i < len(b)]
    ec = [_rs_remainder(b, degree) for b in blocks]
    for i in range(degree):
        out += [r[i] for r in ec]
    return out


def _bch(value, width, poly):
    rem = value << width
    top = rem.bit_length() - 1
    shift = poly.bit_length() - 1
    for i in range(top, shift - 1, -1):
        if (rem >> i) & 1:
            rem ^= poly << (i - shift)
    return (value << width) | rem


def _matrix_blank(version):
    size = 17 + 4 * version
    modules = [[0] * size for _ in range(size)]
    function = [[False] * size for _ in range(size)]

    def mark(x, y, w, h):
        for dy in range(h):
            for dx in range(w):
                function[y + dy][x + dx] = True

    def finder(cx, cy):
        for dy in range(-1, 8):
            for dx in range(-1, 8):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    inside = 0 <= dx <= 6 and 0 <= dy <= 6
                    dark = inside and max(abs(dx - 3), abs(dy - 3)) != 2
                    modules[y][x] = int(dark)
                    function[y][x] = True

    finder(0, 0)
    finder(size - 7, 0)
    finder(0, size - 7)
    for i in range(8, size - 8):
        modules[6][i] = modules[i][6] = int(i % 2 == 0)
        function[6][i] = function[i][6] = True
    centers = _ALIGNMENT[version]
    n = len(centers)
    for i, cx in enumerate(centers):
        for j, cy in enumerate(centers):
            if (i, j) in ((0, 0), (0, n - 1), (n - 1, 0)):
                continue  # the three finder corners
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    modules[cy + dy][cx + dx] = int(max(abs(dx), abs(dy)) != 1)
            mark(cx - 2, cy - 2, 5, 5)
    mark(8, 0, 1, 9)  # format info, top-left column
    mark(0, 8, 9, 1)  # format info, top-left row
    mark(8, size - 8, 1, 8)  # format info, bottom-left column (incl. dark module)
    mark(size - 8, 8, 8, 1)  # format info, top-right row
    modules[size - 8][8] = 1  # dark module
    if version >= 7:
        bits = _bch(version, 12, 0x1F25)
        for i in range(18):
            bit = (bits >> i) & 1
            a, b = size - 11 + i % 3, i // 3
            modules[b][a] = modules[a][b] = bit
            function[b][a] = function[a][b] = True
    return modules, function


_MASKS = (lambda x, y: (x + y) % 2 == 0,
          lambda x, y: y % 2 == 0,
          lambda x, y: x % 3 == 0,
          lambda x, y: (x + y) % 3 == 0,
          lambda x, y: (x // 3 + y // 2) % 2 == 0,
          lambda x, y: (x * y) % 2 + (x * y) % 3 == 0,
          lambda x, y: ((x * y) % 2 + (x * y) % 3) % 2 == 0,
          lambda x, y: ((x + y) % 2 + (x * y) % 3) % 2 == 0)


def _place_data(modules, function, codewords):
    size = len(modules)
    bits = [(byte >> i) & 1 for byte in codewords for i in range(7, -1, -1)]
    i = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not function[y][x]:
                    modules[y][x] = bits[i] if i < len(bits) else 0
                    i += 1
        right -= 2


def _apply_mask(modules, function, mask):
    size = len(modules)
    out = [row[:] for row in modules]
    for y in range(size):
        for x in range(size):
            if not function[y][x] and _MASKS[mask](x, y):
                out[y][x] ^= 1
    bits = _bch((0b00 << 3) | mask, 10, 0b10100110111) ^ 0x5412  # level M
    for i in range(6):
        out[i][8] = (bits >> i) & 1
    out[7][8] = (bits >> 6) & 1
    out[8][8] = (bits >> 7) & 1
    out[8][7] = (bits >> 8) & 1
    for i in range(9, 15):
        out[8][14 - i] = (bits >> i) & 1
    for i in range(8):
        out[8][size - 1 - i] = (bits >> i) & 1
    for i in range(8, 15):
        out[size - 15 + i][8] = (bits >> i) & 1
    return out


def _penalty(m):
    size = len(m)
    penalty = 0
    for rows in (m, [list(col) for col in zip(*m)]):
        for row in rows:
            run_color, run_len = row[0], 1
            for cell in row[1:] + [-1]:
                if cell == run_color:
                    run_len += 1
                else:
                    if run_len >= 5:
                        penalty += run_len - 2
                    run_color, run_len = cell, 1
            penalty += 40 * (row_str(row).count("10111010000") + row_str(row).count("00001011101"))
    for y in range(size - 1):
        for x in range(size - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                penalty += 3
    dark = sum(sum(row) for row in m)
    penalty += (abs(dark * 20 - size * size * 10) // (size * size)) * 10
    return penalty


def row_str(row):
    return "".join(str(c) for c in row)


def matrix(text, mask=None):
    """-> (rows of 0/1, dark = 1) including no quiet zone; the caller adds it."""
    version, data = _data_bits(text)
    modules, function = _matrix_blank(version)
    _place_data(modules, function, _codewords(version, data))
    if mask is None:
        candidates = [(_penalty(m), i, m) for i in range(8) for m in [_apply_mask(modules, function, i)]]
        return min(candidates, key=lambda c: (c[0], c[1]))[2]
    return _apply_mask(modules, function, mask)


def svg(text, scale=4, border=4):
    """Inline SVG with the spec's quiet zone; dark modules as one path."""
    m = matrix(text)
    size = len(m)
    cells = " ".join(f"M{x + border},{y + border}h1v1h-1z"
                     for y, row in enumerate(m) for x, cell in enumerate(row) if cell)
    side = (size + 2 * border) * scale
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{side}" height="{side}" '
            f'viewBox="0 0 {size + 2 * border} {size + 2 * border}" role="img" '
            f'aria-label="{html.escape(text, quote=True)}">'
            f'<rect width="{size + 2 * border}" height="{size + 2 * border}" fill="#fff"/>'
            f'<path d="{cells}" fill="#000"/></svg>')


if __name__ == "__main__":
    import sys
    print(svg(sys.argv[1] if len(sys.argv) > 1 else "https://example.ts.net/emparejar?t=demo"))
