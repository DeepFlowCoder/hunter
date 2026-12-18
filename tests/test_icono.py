"""Hunter's one icon: tooling/icono.py is the single source of every surface.

Intent source: the approved plan's icon part ("de una sola fuente (tooling/icono.py) salen el icono de la app, el de
la pestaña del navegador, el de la pantalla de inicio del teléfono con su manifiesto, los de la extensión y el de la
página ... el icono se distingue a 16 px"). Offline: images are drawn and decoded in memory.
"""
import json
import re
import struct
import zlib
from pathlib import Path

from tooling import icono, ui_base
from tests.test_app import _tokens, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_local_fonts import fetch

TAB_DIR = "/assets/icono/"  # the route is pinned by tests/test_app_routes.py
ROOT = Path(__file__).resolve().parents[1]


def decode(data):
    """(width, rows of RGBA tuples) of an 8-bit RGBA PNG, read back independently of icono.png."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    n, = struct.unpack(">I", data[16:20])
    assert data[24:29] == bytes((8, 6, 0, 0, 0))
    idat = b""
    pos = 8
    while pos < len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if kind == b"IDAT":
            idat += data[pos + 8:pos + 8 + size]
        pos += 12 + size
    raw = zlib.decompress(idat)
    stride = 1 + 4 * n
    rows = []
    for j in range(n):
        assert raw[j * stride] == 0  # filter none
        px = raw[j * stride + 1:(j + 1) * stride]
        rows.append([tuple(px[i * 4:i * 4 + 4]) for i in range(n)])
    return n, rows


def test_files_kept_in_the_repository_are_what_the_source_draws():
    for rel, (side, variant) in icono.EN_REPOSITORIO.items():
        assert (ROOT / rel).read_bytes() == icono.png(side, variant), rel + ": run python3 tooling/icono.py --todo"


def test_extension_and_page_point_at_files_that_exist():
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text())
    named = set(manifest["icons"].values()) | set(manifest["action"]["default_icon"].values())
    assert named == {rel.split("extension/")[1] for rel in icono.EN_REPOSITORIO if rel.startswith("extension/")}
    page = (ROOT / "sitio" / "index.html").read_text()
    for rel in icono.EN_REPOSITORIO:
        if rel.startswith("sitio/"):
            assert rel.split("sitio/")[1] in page


def test_app_serves_tab_phone_icons_and_the_manifest_that_names_them(running):
    for name, (side, variant) in icono.SERVIDOS.items():
        status, headers, body = fetch(running.app.port, TAB_DIR + name)
        assert (status, headers["Content-Type"]) == (200, "image/png")
        assert body == icono.png(side, variant)  # the committed file is what the source draws
    assert fetch(running.app.port, TAB_DIR + "otro.png")[0] == 404
    status, headers, body = fetch(running.app.port, "/manifest.webmanifest")
    assert status == 200 and headers["Content-Type"] == "application/manifest+json"
    manifest = json.loads(body)
    assert manifest["name"] == "Hunter" and manifest["display"] == "standalone"
    assert {i["src"].rsplit("/", 1)[1] for i in manifest["icons"]} <= set(icono.SERVIDOS)
    _, _, page = running.browser.get("/decidir")
    assert 'rel=icon type=image/png sizes=32x32 href=/assets/icono/pestana-32.png' in page
    assert "rel=apple-touch-icon" in page and "rel=manifest" in page


def test_installed_phone_app_and_browser_bar_follow_the_apps_palette_in_both_themes(running):
    # Intent: an installed Hunter's splash takes the page colour and its title bar and the browser bar take the top
    # bar's card colour, light and dark, from ui_base.PHONE_COLORS.
    light = _tokens(re.search(r":root\{([^}]*)\}", ui_base.CSS).group(1))
    dark = _tokens(re.search(r"@media \(prefers-color-scheme:dark\)\{:root\{([^}]*)\}", ui_base.CSS).group(1))
    manifest = json.loads(fetch(running.app.port, "/manifest.webmanifest")[2])
    assert (manifest["background_color"], manifest["theme_color"]) == (light["bg"], light["card"])
    page = running.browser.get("/decidir")[2]
    assert f'<meta name=theme-color content="{light["card"]}" media="(prefers-color-scheme: light)">' in page
    assert f'<meta name=theme-color content="{dark["card"]}" media="(prefers-color-scheme: dark)">' in page


def test_icon_reads_at_16px():
    # Distinguishable at 16 px: transparent corners, a body color, and a clearly darker mark inside it.
    n, rows = decode(icono.png(16, "pestana"))
    flat = [p for r in rows for p in r]
    assert rows[0][0][3] == 0
    assert rows[8][1][:3] == icono.BG
    dark = [p for p in flat if p[3] == 255 and sum(p[:3]) < 400]
    assert 20 <= len(dark) <= 120, len(dark)  # a mark, not a blank body or a filled square
    assert icono.INK in {p[:3] for p in dark}  # the thickest strokes keep the full ink at this size


def test_icon_is_the_pages_paper_with_its_forest_green_mark():
    # Intent (the approved design base): the icon is the app's light paper with the mark in its forest green,
    # the same two colours the sidebar's mark takes from the page.
    light = _tokens(re.search(r":root\{([^}]*)\}", ui_base.CSS).group(1))
    assert ("#%02x%02x%02x" % icono.BG, "#%02x%02x%02x" % icono.INK) == (light["bg"], light["bar"])
    n, rows = decode(icono.png(180, "telefono"))
    seen = {p[:3] for r in rows for p in r}
    assert rows[0][0][:3] == icono.BG and icono.INK in seen  # the phone's square is paper edge to edge


def test_app_icon_follows_apples_grid():
    n, rows = decode(icono.png(1024))
    assert rows[50][512][3] == 0 and rows[99][512][3] < 255   # the 100 px margin is empty
    assert rows[512][512][3] == 255 and rows[924][512][3] == 0  # body spans 100..924
