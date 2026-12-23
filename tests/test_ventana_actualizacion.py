"""The title bar's «Buscar versión nueva» control, in the real window (tests/ventana_harness).

Intent source: the approved plan for an update control at the top left of the window, right after its title: one
control that runs the menu command, says what the updater knows, is remembered across launches, and is dropped when
the installed version catches up, the channel changes or the offer is skipped. The harness plays Sparkle's delegate
through the same AvisoDeVersion calls Actualizador makes; the real delegate is covered in tests/test_canal_sparkle.py.
"""
import os
import shutil
import subprocess

from tests.test_ventana import (NEEDS_SWIFT, STAYS_ALIVE, _remove_harness_plist, harness, run_harness, site)  # noqa: F401 (fixtures and helpers)


def _run(harness, site, scenario, name=None):
    got, _ = run_harness(harness, scenario, site.servidor(STAYS_ALIVE), site.tmp, timeout=90, nombre=name)
    return got


def _forget(site):
    subprocess.run(["defaults", "delete", "hunter-harness-" + site.tmp.name], capture_output=True)
    _remove_harness_plist("hunter-harness-" + site.tmp.name)


def _keep_pictures(site, names):
    keep = os.environ.get("HUNTER_VERSION_FOTOS")  # the proof run keeps the pictures here
    for n in names if keep else ():
        shutil.copy(site.tmp / f"{n}.png", os.path.join(keep, f"{n}.png"))


@NEEDS_SWIFT
def test_each_state_of_the_control_says_what_the_updater_knows_and_a_click_runs_the_menu_command(harness, site):
    got = _run(harness, site, "version", "version")
    _forget(site)
    assert got["cargo"] and got["enBarra"] == ["atras", "adelante", "titulo", "actualizar", "NSToolbarFlexibleSpaceItem"]
    # no pending offer: quiet, and enabled exactly like the menu command
    assert got["quieto"]["titulo"] == "Buscar versión nueva" and got["quieto"]["activo"] and got["menuActivo"] and not got["quieto"]["flecha"]
    assert got["quieto"]["voz"] == "Buscar versión nueva. Versión instalada 1.4"
    # a click runs buscarVersion once; while Sparkle works the control says so and cannot be pressed again
    assert got["busquedasTrasClic"] == 1
    assert got["buscando"]["titulo"] == "Buscando…" and not got["buscando"]["activo"]
    # found and dismissed with «Recordármelo»: soft green with the arrow, the version, no tag for Estable
    assert got["oferta"]["titulo"] == "Actualizar a 1.5" and got["oferta"]["suave"] and got["oferta"]["flecha"] and got["oferta"]["activo"]
    assert got["oferta"]["voz"] == "Actualizar de 1.4 a 1.5, canal Estable"
    assert got["guardada"] == {"version": "1.5", "mostrada": "1.5", "canal": "", "elegido": ""}
    # the test channel adds its tag, and the label names the channel
    assert got["ofertaPrueba"]["titulo"].startswith("Actualizar a 1.6-prueba.1") and got["ofertaPrueba"]["titulo"].endswith("PRUEBA")
    # «PRUEBA» keeps the label's dynamic colour: fixed while the bar was dark, it came out near white on light mode's soft fill
    assert 0 <= got["ofertaPrueba"]["brilloDelFinalEnClaro"] < 0.3
    assert got["ofertaPrueba"]["voz"] == "Actualizar de 1.4 a 1.6-prueba.1, canal Prueba"
    # a failed check is never «up to date»
    assert got["fallo"]["titulo"] == "Volver a buscar" and got["fallo"]["activo"]
    # skipping goes back to quiet and forgets the offer; so does a check that finds nothing
    assert got["trasOmitir"]["titulo"] == "Buscar versión nueva" and got["guardadaTrasOmitir"] is False
    assert got["sinNovedad"]["titulo"] == "Buscar versión nueva"
    # downloaded and waiting: filled, says it installs on quit and that Hunter turns off first
    assert got["lista"]["titulo"] == "1.5 lista para instalar" and got["lista"]["lleno"] and got["lista"]["activo"]
    assert "al salir de Hunter" in got["lista"]["ayuda"] and "Hunter se apaga antes" in got["lista"]["ayuda"]
    # a click there still opens Sparkle's dialog, and nothing in the control installs anything
    assert got["busquedasAlFinal"] == 7 and got["listaTrasClic"]["titulo"] == "1.5 lista para instalar"
    # while a state page is on screen the control follows the menu command: both off
    assert got["menuEnEstado"] is False and got["controlEnEstado"] is False
    _keep_pictures(site, ["version-quieto", "version-oferta", "version-oferta-prueba", "version-fallo", "version-lista"])


@NEEDS_SWIFT
def test_the_longest_label_fits_at_the_minimum_window_width(harness, site):
    got = _run(harness, site, "version-estrecha", "version")
    _forget(site)
    assert got["cargo"] and got["contenido"] == "480"
    assert got["enVentana"] is True  # not folded into the toolbar's overflow menu
    lo, hi = (int(x) for x in got["marco"].split("-"))
    assert 0 < lo and hi < got["anchoVentana"] - 8
    _keep_pictures(site, ["version-estrecha"])


@NEEDS_SWIFT
def test_an_offer_is_remembered_with_no_network_and_dropped_when_the_installed_version_catches_up(harness, site):
    first = _run(harness, site, "version-recordada")
    assert first["estado"]["titulo"].startswith("Actualizar a 1.6-prueba.1")
    again = _run(harness, site, "version-recordada-guardado")
    assert again["estado"]["titulo"].startswith("Actualizar a 1.6-prueba.1") and again["estado"]["activo"]
    assert again["busquedas"] == 0 and again["guardada"] is True  # shown without asking Sparkle anything
    older = _run(harness, site, "version-anterior-guardado")  # running 1.5, the offer 1.6-prueba.1 is newer: still shown
    assert older["estado"]["titulo"].startswith("Actualizar a 1.6-prueba.1") and older["guardada"] is True
    for scenario in ("version-igual-guardado", "version-superada-guardado"):  # running the offered version, or the stable one after it
        _run(harness, site, "version-recordada")
        gone = _run(harness, site, scenario)
        assert gone["estado"]["titulo"] == "Buscar versión nueva" and gone["guardada"] is False, scenario
    _forget(site)


@NEEDS_SWIFT
def test_a_remembered_offer_is_dropped_by_a_channel_change_in_ajustes(harness, site):
    got = _run(harness, site, "version-canal")
    _forget(site)
    assert got["enAjustes"] and got["igual"].startswith("Actualizar a 1.6-prueba.1")  # same channel: kept
    assert got["cambio"] is True and got["trasCambio"] == "Buscar versión nueva" and got["guardada"] is False


@NEEDS_SWIFT
def test_the_menu_command_and_the_ajustes_button_both_start_one_check_and_the_control_says_so(harness, site):
    got = _run(harness, site, "version-entradas")
    _forget(site)
    assert got["cargo"] and got["menu"] and got["busquedasTrasMenu"] == 1
    assert got["trasMenu"]["titulo"] == "Buscando…" and not got["trasMenu"]["activo"]
    assert got["enAjustes"] and got["botonDeAjustes"] is True  # the page's form never reaches the server: the window answers it
    assert got["trasAjustes"]["titulo"] == "Buscando…" and not got["trasAjustes"]["activo"]
    assert site.posts == []
