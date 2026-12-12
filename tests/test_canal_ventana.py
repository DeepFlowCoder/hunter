"""«Canal de versiones» in the real window: Hunter's own window (real WKWebView) against the real server.

Intent source: the plan for the Estable/Prueba channels and the owner's wish to see the option as a first-time user
would: both choices drawn side by side, chosen and saved by clicking its elements, kept after the save.
The window is placed off every display (tests/ventana_harness); its picture is drawn from the window's own view.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

from tooling import canal
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_ventana import _remove_harness_plist, harness, run_harness, write_vive  # noqa: F401 (fixtures and helpers)

pytestmark = pytest.mark.skipif(not (sys.platform == "darwin" and shutil.which("swiftc")), reason="needs macOS and swiftc")


def test_the_channel_is_drawn_side_by_side_and_prueba_is_chosen_and_kept_when_its_elements_are_clicked(harness, running, tmp_path, monkeypatch):
    monkeypatch.setenv("HUNTER_ACTUALIZA", "1")
    monkeypatch.setattr(canal, "VERSION", "1.1")  # a stable version, whatever tooling/version.py holds
    monkeypatch.setenv("HUNTER_DATOS", str(tmp_path / "datos"))
    (tmp_path / "datos").mkdir()
    link = f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"
    servidor = tmp_path / "servidor"
    servidor.write_text(f'#!/bin/sh\n[ "$1" = "--log" ] && {{ echo "{tmp_path / "app.log"}"; exit 0; }}\n'
                        f'export HUNTER_LOCK="{tmp_path / "vive.lock"}" HUNTER_STOP="{tmp_path / "parar"}"\n'
                        f'VIVE="{write_vive(tmp_path)}"\necho "{link}"\nexec "$VIVE"\n')
    servidor.chmod(0o755)
    got, _ = run_harness(harness, "canal", servidor, tmp_path, timeout=90, nombre="canal")
    subprocess.run(["defaults", "delete", "hunter-harness-" + tmp_path.name], capture_output=True)
    _remove_harness_plist("hunter-harness-" + tmp_path.name)
    assert got["cargo"] is True and got["enAjustes"] is True, got
    cajas = json.loads(got["cajas"])
    assert [c[0] for c in cajas] == ["Estable", "Prueba"]
    assert cajas[0][2] == cajas[1][2] and cajas[0][1] < cajas[1][1]  # same line, Estable on the left
    assert got["marcado"] == "estable"
    assert got["marcadoDespues"] == "prueba" and got["rutaDespues"] == "/ajustes"
    assert (tmp_path / "datos" / "canal-versiones").read_text() == "prueba\n"
    keep = os.environ.get("HUNTER_CANAL_FOTOS")  # the proof run keeps the two pictures here
    for nombre in ("antes", "despues") if keep else ():
        shutil.copy(tmp_path / f"canal-{nombre}.png", os.path.join(keep, f"ventana-canal-{nombre}.png"))
    assert os.path.getsize(tmp_path / "canal-antes.png") > 10_000 and os.path.getsize(tmp_path / "canal-despues.png") > 10_000
