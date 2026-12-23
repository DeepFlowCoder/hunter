"""The iPhone app draws the deck in the Mac's own colours and type.

Intent source: the request that the native deck takes its colours from ui_base's light and dark :root palettes and its
type from the bundled Space Grotesk and JetBrains Mono (tooling/fonts).
"""
import pathlib
import re

from tooling import ui_base

IOS = pathlib.Path(__file__).resolve().parents[1] / "ios"


def _tokens(block):
    return {name: value for name, value in re.findall(r"--([a-z-]+):(#[0-9a-f]{6})", block)}


def test_every_swift_colour_is_the_stylesheets_in_light_and_in_dark():
    light, dark = _tokens(ui_base._LIGHT), _tokens(ui_base._DARK)
    source = (IOS / "Hunter/Palette.swift").read_text(encoding="utf-8")
    table = re.findall(r'\("([a-z-]+)", "([0-9a-f]{6})", "([0-9a-f]{6})"\)', source)
    assert len(table) >= 20
    for name, swift_light, swift_dark in table:
        assert "#" + swift_light == light[name], name
        assert "#" + swift_dark == dark.get(name, light[name]), name  # a token the dark block leaves keeps its light value


def test_the_bundled_faces_are_the_macs_own_registered_by_the_app():
    from fontTools.ttLib import TTFont
    for woff2, ttf, family in (("spacegrotesk-latin", "SpaceGrotesk", "Space Grotesk"),
                               ("jetbrainsmono-normal-latin", "JetBrainsMono", "JetBrains Mono")):
        mine, theirs = TTFont(IOS / f"Hunter/Fonts/{ttf}.ttf"), TTFont(ui_base_font(woff2))
        assert mine.getBestCmap() == theirs.getBestCmap()  # the same glyphs, only the wrapper differs
        assert mine["name"].getDebugName(1) == family
    project = (IOS / "project.yml").read_text(encoding="utf-8")
    assert "UIAppFonts: [SpaceGrotesk.ttf, JetBrainsMono.ttf]" in project


def ui_base_font(name):
    return pathlib.Path(ui_base.__file__).parent / "fonts" / f"{name}.woff2"
