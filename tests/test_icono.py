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
from tests.support_app import _tokens
from tests.support_local_fonts import fetch

TAB_DIR = "/assets/icono/"  # the route is pinned by tests/test_app_routes.py
ROOT = Path(__file__).resolve().parents[1]


def decode(data):
    """(width, rows of RGBA tuples) of an 8-bit RGBA PNG, read back independently of icono.png."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    n, = struct.unpack(">I", data[16:20])
    assert data[24:29] == bytes((8, 6, 0, 0, 0))
    raw = zlib.decompress(b"".join(data[p + 8:p + 8 + s] for p, s, k in _chunks(data) if k == b"IDAT"))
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
    # Distinguishable at 16 px: transparent corners, a dark green body, a paper card on it and the H cut through
    # the card, so some row runs paper, green, paper.
    n, rows = decode(icono.png(16, "pestana"))
    assert rows[0][0][3] == 0
    red, green, blue, _ = rows[8][1]
    assert green > max(red, blue) and red + green + blue < 400
    paper = [[sum(p[:3]) > 600 for p in r] for r in rows]
    assert 15 <= sum(map(sum, paper)) <= 80  # a card, not a speck or the whole square
    cut = [r for r, row in zip(paper, rows) if any(r[i] and r[k] and sum(row[j][:3]) < 400
                                                   for i in range(n) for j in range(i + 1, n) for k in range(j + 1, n))]
    assert len(cut) >= 3, cut  # the H's posts cross several of the card's rows


def test_icon_is_the_pages_forest_green_with_its_paper_card():
    # Intent: the icon takes the page's own two colours, as the sidebar's mark does: its forest green for the body,
    # lit brighter at the top, and its light paper for the card.
    light = _tokens(re.search(r":root\{([^}]*)\}", ui_base.CSS).group(1))
    assert ("#%02x%02x%02x" % icono.BG, "#%02x%02x%02x" % icono.INK) == (light["bg"], light["bar"])
    n, rows = decode(icono.png(180, "telefono"))
    assert rows[0][0][:3] == icono.INK_TOP and rows[n - 1][0][:3] == icono.INK  # green edge to edge, lit at the top
    assert sum(icono.INK_TOP) > sum(icono.INK)
    assert rows[round(0.26 * n)][round(0.53 * n)][:3] == icono.BG  # the front card's paper above the H


def test_app_icon_follows_apples_grid():
    n, rows = decode(icono.png(1024))
    assert rows[50][512][3] == 0 and rows[99][512][3] < 255   # the 100 px margin is empty
    assert rows[512][512][3] == 255 and rows[924][512][3] == 0  # body spans 100..924


def test_iphone_app_icon_is_what_app_store_connect_accepts():
    # Bug guarded: App Store Connect refused the first TestFlight upload (90713 CFBundleIconName missing, 90022 no
    # 120 px icon) because the app had no asset catalog; an icon with an alpha channel is refused too (ITMS-90717).
    import yaml
    app = yaml.safe_load((ROOT / "ios" / "project.yml").read_text(encoding="utf-8"))["targets"]["Hunter"]
    assert app["sources"] == ["Hunter"]  # the asset catalog below is inside the app's sources
    name = app["settings"]["base"]["ASSETCATALOG_COMPILER_APPICON_NAME"]
    iconset = ROOT / "ios" / "Hunter" / "Assets.xcassets" / f"{name}.appiconset"
    images = json.loads((iconset / "Contents.json").read_text())["images"]
    assert [(i["idiom"], i["platform"], i["size"]) for i in images] == [("universal", "ios", "1024x1024")]
    data = (iconset / images[0]["filename"]).read_bytes()
    width, height, depth, color_type = struct.unpack(">IIBB", data[16:26])
    assert (width, height, depth, color_type) == (1024, 1024, 8, 2)  # RGB: no alpha channel
    raw = zlib.decompress(b"".join(data[p + 8:p + 8 + s] for p, s, k in _chunks(data) if k == b"IDAT"))
    stride = 1 + 3 * 1024
    assert tuple(raw[1:4]) == icono.INK_TOP  # green to the very corner: iOS rounds it
    card = raw[266 * stride + 1 + 3 * 542:266 * stride + 4 + 3 * 542]
    assert tuple(card) == icono.BG  # the front card's paper above the H


def _chunks(data):
    pos = 8
    while pos < len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        yield pos, size, kind
        pos += 12 + size
