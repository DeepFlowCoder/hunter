"""The channel of versions (Estable / Prueba) in Ajustes of the downloadable app.

Intent source: the approved plan for the Estable/Prueba channels: the downloaded Hunter lets the person
choose between «Estable» and «Prueba» in Ajustes, only in the downloaded app and not from the phone; the choice lives
in the person's data folder, starts as Estable, and a freshly installed test version starts as Prueba.
"""
import re
import subprocess
from pathlib import Path

import pytest

from tooling import canal, phone
from tooling.version import es_prueba, order_key, sparkle_version
from tests.test_app import Browser, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

ROOT = Path(__file__).resolve().parent.parent
FRASE = ("Estable recibe las versiones publicadas. Prueba recibe también versiones anticipadas. "
         "Cambiar de canal nunca instala una versión anterior.")


@pytest.fixture
def datos(tmp_path, monkeypatch):
    monkeypatch.setenv("HUNTER_DATOS", str(tmp_path))
    return tmp_path


def test_with_no_choice_a_stable_version_starts_in_estable_and_a_test_version_in_prueba(datos):
    assert canal.leer("1.1") == "estable"
    assert canal.leer("1.3-prueba.1") == "prueba"


def test_the_choice_lives_in_the_data_folder_and_wins_over_the_versions_start(datos):
    canal.guardar("prueba")
    assert (datos / "canal-versiones").read_text() == "prueba\n"
    assert canal.leer("1.1") == "prueba"
    canal.guardar("estable")
    assert canal.leer("1.3-prueba.1") == "estable"  # leaving Prueba from a test version sticks across its updates


def test_a_damaged_file_or_a_foreign_word_falls_back_to_the_versions_start(datos):
    (datos / "canal-versiones").write_text("beta\n")
    assert canal.leer("1.1") == "estable" and canal.leer("1.3-prueba.2") == "prueba"
    with pytest.raises(ValueError):
        canal.guardar("beta")


def test_without_a_data_folder_nothing_is_saved(monkeypatch):
    monkeypatch.delenv("HUNTER_DATOS", raising=False)
    assert canal.leer("1.1") == "estable"
    with pytest.raises(OSError):
        canal.guardar("prueba")


def test_the_launcher_hands_the_window_the_choice_or_nothing(datos):
    servidor = ROOT / "tooling" / "ventana" / "servidor.sh"

    def asks():
        return subprocess.run(["sh", str(servidor), "--canal"], env={"DATOS": str(datos), "PATH": "/usr/bin:/bin"},
                              capture_output=True, text=True, check=True).stdout
    assert asks() == ""
    canal.guardar("prueba")
    assert asks() == "prueba\n"


@pytest.mark.parametrize("version,ok", [("1.1", False), ("1.3-prueba.1", True), ("1.3-prueba.12", True),
                                        ("1.3-beta.1", False), ("1.3-prueba", False), ("v1.3", False)])
def test_only_x_y_prueba_n_is_a_test_version(version, ok):
    assert es_prueba(version) is ok


def test_versions_order_the_way_sparkle_will_and_a_test_version_is_older_than_its_stable():
    ordered = ["1.2", "1.3-prueba.1", "1.3-prueba.2", "1.3-prueba.10", "1.3", "1.10-prueba.1", "1.10"]
    assert [order_key(v) for v in ordered] == sorted(order_key(v) for v in ordered)
    assert sparkle_version("1.3-prueba.1") == "1.3.prueba.1" and sparkle_version("1.3") == "1.3"


def _phone_browser(running, monkeypatch):
    a = running.app
    b = Browser(a.port)
    b.cookie = f"{a.cookie}={a.new_session(via='phone')}"
    monkeypatch.setattr(phone, "allowed_hosts", lambda cfg, port: {f"127.0.0.1:{port}"})
    return b


def test_ajustes_of_the_downloaded_app_offers_both_channels_with_the_sentence(running, datos, monkeypatch):
    monkeypatch.setenv("HUNTER_ACTUALIZA", "1")
    monkeypatch.setattr(canal, "VERSION", "1.1")  # a stable version, whatever tooling/version.py holds
    page = running.browser.get("/ajustes")[2]
    assert "Canal de versiones" in page and FRASE in page
    assert re.search(r"<input type=radio name=canal value=estable checked><span>Estable</span>", page)
    assert re.search(r"<input type=radio name=canal value=prueba><span>Prueba</span>", page)
    assert page.index("Hunter 1") < page.index("Canal de versiones") and page.index("Buscar versión nueva") < page.index("Canal de versiones")


def test_choosing_prueba_is_saved_and_shown_checked(running, datos, monkeypatch):
    monkeypatch.setenv("HUNTER_ACTUALIZA", "1")
    status, _, _ = running.browser.post("/ajustes/canal", {"csrf": running.browser.csrf("/ajustes"), "canal": "prueba"})
    assert status in (200, 302, 303)
    assert (datos / "canal-versiones").read_text() == "prueba\n"
    assert re.search(r"value=prueba checked><span>Prueba</span>", running.browser.get("/ajustes")[2])


def test_the_project_install_has_no_channel_and_refuses_one(running, datos):
    page = running.browser.get("/ajustes")[2]
    assert "Canal de versiones" not in page
    status, _, _ = running.browser.post("/ajustes/canal", {"csrf": running.browser.csrf("/ajustes"), "canal": "prueba"})
    assert status == 403 and not (datos / "canal-versiones").exists()


def test_the_phone_neither_sees_nor_sets_the_channel(running, datos, monkeypatch):
    monkeypatch.setenv("HUNTER_ACTUALIZA", "1")
    b = _phone_browser(running, monkeypatch)
    assert "Canal de versiones" not in b.get("/ajustes")[2]
    status, _, _ = b.post("/ajustes/canal", {"csrf": b.csrf("/ajustes"), "canal": "prueba"})
    assert status == 403 and not (datos / "canal-versiones").exists()
