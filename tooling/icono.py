#!/usr/bin/env python3
"""
icono.py — the one source of Hunter's icon (stdlib only; the images are drawn, never committed by hand).

Every size and surface comes from the drawings below: the app icon (.icns via tooling/instalar-icono.sh and
tooling/empaquetar.sh), the iPhone app's icon, the browser-tab, phone home-screen and manifest icons the app serves,
the extension's toolbar icons and the public page's icon. `python3 -m tooling.icono --todo` rewrites the files that
live in the repository (extension/icons, sitio/icono, tooling/iconos, ios/Hunter/Assets.xcassets); tests/test_icono.py
fails when they drift from this file.

Geometry is Apple's icon grid: a 1024 canvas with an 824 body (100 px margin) whose corner radius is 185.
`pestana` surfaces (tab, toolbar, page) fill more of the canvas, because 16 px has no room for a margin;
`telefono` is full-bleed and square, because iOS and Android round it themselves; `iphone` is the same square
without an alpha channel, which App Store Connect refuses in an app icon even when every pixel is opaque (ITMS-90717).
Colors are the app's own light tokens (ui_base.CSS): --bg, the warm paper, for the body and --bar, the forest
green, for the mark and its dot. `svg` writes the same drawing for the page's brand mark, in the page's colours.

  python3 -m tooling.icono --salida icon.png [--lado 1024] [--variante pestana]
  python3 -m tooling.icono --iconset DIR        # the ten sizes iconutil wants
  python3 -m tooling.icono --todo               # the files kept in the repository
"""
import os
import sys
import zlib
import struct
import argparse

BG = (246, 242, 233)   # --bg, light theme
INK = (47, 107, 79)    # --bar, light theme

# Geometry in body coordinates: the body is the unit square, (0, 0) its top-left.
APP_MARGIN = 100 / 1024   # Apple's grid
PESTANA_MARGIN = 0.03
APP_RADIUS = 185 / 824
PESTANA_RADIUS = 0.22
VARIANTES = {"app": (APP_MARGIN, APP_RADIUS), "pestana": (PESTANA_MARGIN, PESTANA_RADIUS), "telefono": (0.0, 0.0),
             "iphone": (0.0, 0.0)}
OPAQUE = {"iphone"}


def _rbox(cx, cy, hw, hh, r):
    def d(x, y):
        qx, qy = abs(x - cx) - hw + r, abs(y - cy) - hh + r
        return (max(qx, 0) ** 2 + max(qy, 0) ** 2) ** 0.5 + min(max(qx, qy), 0) - r
    return d


def _ring(cx, cy, radius, width):
    def d(x, y):
        return abs(((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 - radius) - width / 2
    return d


def _disc(cx, cy, r):
    return _ring(cx, cy, 0, 2 * r)


def _bar(x0, y0, x1, y1):
    """Rounded bar from corner to corner; the round caps are half its short side."""
    hw, hh = (x1 - x0) / 2, (y1 - y0) / 2
    return _rbox(x0 + hw, y0 + hh, hw, hh, min(hw, hh))


def _dibujo():
    """An H whose crossbar runs into a sight: the bar stops at the ring, the dot is the target.

    Shapes in drawing order, each with the colour it takes: "ink" or "bg" (which cuts the bar around the ring)."""
    w, t, r = 0.12, 0.075, 0.17
    return [
        ("bar", (0.16, 0.18, 0.16 + w, 0.82), "ink"),
        ("bar", (0.84 - w, 0.18, 0.84, 0.82), "ink"),
        ("bar", (0.25, 0.5 - t / 2, 0.75, 0.5 + t / 2), "ink"),
        ("disc", (0.5, 0.5, r + t / 2), "bg"),
        ("ring", (0.5, 0.5, r, t), "ink"),
        ("disc", (0.5, 0.5, 0.08), "ink"),
    ]


def svg(bg, ink):
    """The drawing as inline SVG with the `pestana` corners; `bg` and `ink` are CSS colours."""
    def n(v):
        return f"{100 * v:.4g}"
    color = {"bg": bg, "ink": ink}
    out = [f'<rect width="100" height="100" rx="{n(PESTANA_RADIUS)}" fill="{bg}"/>']
    for kind, dims, role in _dibujo():
        if kind == "bar":
            x0, y0, x1, y1 = dims
            out.append(f'<rect x="{n(x0)}" y="{n(y0)}" width="{n(x1 - x0)}" height="{n(y1 - y0)}" '
                       f'rx="{n(min(x1 - x0, y1 - y0) / 2)}" fill="{color[role]}"/>')
        elif kind == "disc":
            cx, cy, radius = dims
            out.append(f'<circle cx="{n(cx)}" cy="{n(cy)}" r="{n(radius)}" fill="{color[role]}"/>')
        else:
            cx, cy, radius, width = dims
            out.append(f'<circle cx="{n(cx)}" cy="{n(cy)}" r="{n(radius)}" fill="none" stroke="{color[role]}" '
                       f'stroke-width="{n(width)}"/>')
    return f'<svg aria-hidden="true" viewBox="0 0 100 100">{"".join(out)}</svg>'


def pixels(n, variante="app"):
    """RGBA rows for an n x n icon; edges are anti-aliased by distance coverage."""
    sdf_of = {"bar": _bar, "disc": _disc, "ring": _ring}
    layers = [(sdf_of[kind](*dims), {"bg": BG, "ink": INK}[role]) for kind, dims, role in _dibujo()]
    margin, radius = VARIANTES[variante]
    body = _rbox(0.5, 0.5, 0.5, 0.5, radius)
    scale = 1 - 2 * margin
    px = 1 / (n * scale)  # one canvas pixel in body units
    rows = []
    for j in range(n):
        row = bytearray()
        by = ((j + 0.5) / n - margin) / scale
        for i in range(n):
            bx = ((i + 0.5) / n - margin) / scale
            cover = min(max(0.5 - body(bx, by) / px, 0.0), 1.0)
            if cover <= 0:
                row += b"\x00\x00\x00\x00"
                continue
            color = BG
            for sdf, ink in layers:
                a = min(max(0.5 - sdf(bx, by) / px, 0.0), 1.0)
                if a > 0:
                    color = tuple(round(c + (k - c) * a) for c, k in zip(color, ink))
            row += bytes((*color, round(255 * cover)))
        rows.append(bytes(row))
    return rows


def png(n, variante="app"):
    rows = []
    for r in pixels(n, variante):
        if variante in OPAQUE:
            r = bytearray(r)
            del r[3::4]
        rows.append(b"\x00" + bytes(r))
    raw = b"".join(rows)
    color_type = 2 if variante in OPAQUE else 6

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, color_type, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# What the app serves, one (side, variant) per file name; app.py and the manifest read this table.
SERVIDOS = {
    "pestana-32.png": (32, "pestana"),
    "pestana-16.png": (16, "pestana"),
    "telefono-180.png": (180, "telefono"),
    "telefono-192.png": (192, "telefono"),
    "telefono-512.png": (512, "telefono"),
}
# What lives in the repository: path relative to the repo root -> (side, variant). The files the app serves are
# kept here too (tooling/iconos), because drawing the 512 px one in Python takes seconds a request cannot wait.
EN_REPOSITORIO = {
    "extension/icons/icon-16.png": (16, "pestana"),
    "extension/icons/icon-32.png": (32, "pestana"),
    "extension/icons/icon-48.png": (48, "pestana"),
    "extension/icons/icon-128.png": (128, "pestana"),
    "sitio/icono/icono-32.png": (32, "pestana"),
    "sitio/icono/icono-180.png": (180, "pestana"),
    # Xcode draws every size the iPhone needs from this one 1024 px image (ios/project.yml names the set AppIcon).
    "ios/Hunter/Assets.xcassets/AppIcon.appiconset/AppIcon.png": (1024, "iphone"),
    **{f"tooling/iconos/{name}": spec for name, spec in SERVIDOS.items()},
}

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def servido(name):
    """PNG bytes of one file the app serves (SERVIDOS)."""
    with open(os.path.join(ROOT, "tooling", "iconos", name), "rb") as f:
        return f.read()


def manifiesto(prefix, background_color, theme_color):
    """The phone's install manifest; `prefix` is where the app serves the icons. app.py hands in the colors
    (ui_base.PHONE_COLORS) because this file stays stdlib-only and may not import a screen module."""
    return {
        "name": "Hunter", "short_name": "Hunter", "lang": "es", "start_url": "/", "scope": "/",
        "display": "standalone", "background_color": background_color, "theme_color": theme_color,
        "icons": [{"src": prefix + f"telefono-{n}.png", "sizes": f"{n}x{n}", "type": "image/png"} for n in (192, 512)],
    }


ICONSET = [(lado * mult, f"icon_{lado}x{lado}{'@2x' if mult == 2 else ''}.png")
           for lado in (16, 32, 128, 256, 512) for mult in (1, 2)]


def _write(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="icono.py")
    ap.add_argument("--salida")
    ap.add_argument("--lado", type=int, default=1024)
    ap.add_argument("--variante", choices=tuple(VARIANTES), default="app")
    ap.add_argument("--iconset")
    ap.add_argument("--todo", action="store_true")
    a = ap.parse_args(argv)
    if a.salida:
        _write(a.salida, png(a.lado, a.variante))
    if a.iconset:
        for lado, name in ICONSET:
            _write(os.path.join(a.iconset, name), png(lado))
    if a.todo:
        for rel, (lado, variante) in EN_REPOSITORIO.items():
            _write(os.path.join(ROOT, rel), png(lado, variante))
    if not (a.salida or a.iconset or a.todo):
        ap.error("pide una salida: --salida, --iconset o --todo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
