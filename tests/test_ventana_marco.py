"""The Mac window's frame: content under a transparent title bar, the sidebar padded for the window buttons and a
top drag strip that lets clicks below reach the page.

Intent source: the approved plan for Hunter's UX audit, section `ventana-mac` (finding sis09): a sidebar window
with a transparent title bar and a full-height sidebar, as in Things, Linear, Notes or Mail. The window still only
shows Hunter and never owns the server.
"""
import os
import shutil
import subprocess
import sys

import pytest

from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_ventana import _remove_harness_plist, harness, run_harness, write_vive  # noqa: F401 (fixture and helpers)

pytestmark = pytest.mark.skipif(not (sys.platform == "darwin" and shutil.which("swiftc")), reason="needs macOS and swiftc")


def _run(harness, running, tmp_path, monkeypatch, nombre=None):  # noqa: A002
    monkeypatch.setenv("HUNTER_ACTUALIZA", "1")
    monkeypatch.setenv("HUNTER_DATOS", str(tmp_path / "datos"))
    (tmp_path / "datos").mkdir()
    link = f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"
    servidor = tmp_path / "servidor"
    servidor.write_text(f'#!/bin/sh\n[ "$1" = "--log" ] && {{ echo "{tmp_path / "app.log"}"; exit 0; }}\n'
                        f'export HUNTER_LOCK="{tmp_path / "vive.lock"}" HUNTER_STOP="{tmp_path / "parar"}"\n'
                        f'VIVE="{write_vive(tmp_path)}"\necho "{link}"\nexec "$VIVE"\n')
    servidor.chmod(0o755)
    got, run = run_harness(harness, "marco", servidor, tmp_path, timeout=90, nombre=nombre)
    subprocess.run(["defaults", "delete", "hunter-harness-" + tmp_path.name], capture_output=True)
    _remove_harness_plist("hunter-harness-" + tmp_path.name)
    return got, run


def test_the_window_draws_the_page_under_a_transparent_titlebar_and_pads_the_sidebar_for_its_buttons(harness, running, tmp_path, monkeypatch):  # noqa: F811
    keep = os.environ.get("HUNTER_MARCO_FOTOS")
    got, run = _run(harness, running, tmp_path, monkeypatch, nombre="marco" if keep else None)
    if keep:
        for sufijo in ("claro", "oscuro", "angosto-claro", "angosto-oscuro"):
            shutil.copy(tmp_path / f"marco-{sufijo}.png", os.path.join(keep, f"ventana-marco-{sufijo}.png"))
    assert got["cargo"] is True
    ventana = got["ventana"]
    assert ventana["fullSize"] is True and ventana["transparente"] is True and ventana["tituloOculto"] is True
    assert ventana["titulo"] == "Hunter"  # kept for the Window menu and Mission Control
    assert "ventana" in got["claseRaiz"].split()
    # The window's user script adds the class and the page pads nav.side 28 px more on top, under the traffic lights;
    # without the class (the browser and the phone) the sidebar keeps its own padding.
    # The title strip (buttons, arrows, title, update control) floats over the page, so the page's own frame starts
    # below its full height at 1280 wide and below 760 wide: nothing of the page sits under the strip.
    import json
    ancho, angosto = json.loads(got["arranqueAncho"]), json.loads(got["arranqueAngosto"])
    assert 0 < got["franjaDeLaVentana"] == got["franjaAngosta"]  # the bar is 38 px on macOS 15 and 40 on macOS 26: the OS draws it
    assert ancho["lateralVisible"] and not ancho["barraVisible"] and angosto["barraVisible"] and not angosto["lateralVisible"]
    assert ancho["app"] == ancho["lateral"] == ancho["desplazado"] >= got["franjaDeLaVentana"]
    assert angosto["barra"] >= got["franjaAngosta"] and angosto["app"] >= got["franjaAngosta"]
    assert got["lateralConClase"] == got["lateralSinClase"] == "16px"  # the strip is the frame's margin, not the sidebar's padding
    arrastre = got["arrastre"]
    assert arrastre["alto"] == 28 and arrastre["ancho"] == arrastre["anchoContenido"]
    assert arrastre["arriba"] is True and arrastre["abajoEsWeb"] is True
    assert run.left  # the window still never owns the server it started
