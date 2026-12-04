#!/usr/bin/env python3
"""
icono.py — draws the app icon as a PNG (stdlib only), so no image file is committed.

A rounded square in the report's blue with three score bars, the way a card
on "Hoy" reads. tooling/instalar-icono.sh turns it into an .icns with the
system's sips and iconutil.

  python3 tooling/icono.py --salida icon.png [--lado 1024]
"""
import sys
import zlib
import struct
import argparse

BG = (31, 95, 139)        # --bar, light theme
TRACK = (66, 122, 160)
BAR = (255, 255, 255)
BARS = (0.92, 0.70, 0.48)  # fraction filled, top to bottom


def _inside_rounded(x, y, n, r):
    cx = min(max(x, r), n - 1 - r)
    cy = min(max(y, r), n - 1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def pixels(n):
    """RGBA rows for an n x n icon."""
    margin, radius = round(n * 0.09), round(n * 0.2)
    inner = n - 2 * margin
    bar_h, gap = round(inner * 0.11), round(inner * 0.11)
    left, width = margin + round(inner * 0.18), round(inner * 0.64)
    top = margin + (inner - (3 * bar_h + 2 * gap)) // 2
    rows = []
    for y in range(n):
        row = bytearray()
        for x in range(n):
            if not _inside_rounded(x - margin, y - margin, inner, radius) or not (
                    margin <= x < n - margin and margin <= y < n - margin):
                row += bytes((0, 0, 0, 0))
                continue
            color = BG
            for i, frac in enumerate(BARS):
                y0 = top + i * (bar_h + gap)
                if y0 <= y < y0 + bar_h and left <= x < left + width:
                    color = BAR if x < left + round(width * frac) else TRACK
            row += bytes((*color, 255))
        rows.append(bytes(row))
    return rows


def png(n):
    raw = b"".join(b"\x00" + r for r in pixels(n))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="icono.py")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--lado", type=int, default=1024)
    a = ap.parse_args(argv)
    with open(a.salida, "wb") as f:
        f.write(png(a.lado))
    return 0


if __name__ == "__main__":
    sys.exit(main())
