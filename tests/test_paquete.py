"""The extension copy, «Quitar Hunter de esta Mac» and the bundle's Info.plist.

Intent source: the approved plan, piece paquete-limpio: «Quitar Hunter de esta Mac» in Ajustes (apaga la búsqueda
diaria, ofrece borrar sus llaves del llavero con una confirmación, muestra la carpeta de datos, nunca borra los
datos); «Mostrar la carpeta de la extensión» in Mis datos, una copia de extension/ en la carpeta de datos que cada
arranque actualiza; Info.plist con la versión de tooling/version.py, macOS 12, español y es.lproj.
"""
import os
import plistlib
import shutil


from tooling import gmail_alerts, info_plist, paquete, providers
from tooling.version import VERSION, sparkle_version
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_the_extension_copy_follows_the_bundle_at_every_start(tmp_path, monkeypatch):
    datos, raiz = tmp_path / "Mi búsqueda", tmp_path / "app"
    datos.mkdir()
    shutil.copytree(os.path.join(ROOT, "extension"), raiz / "extension")
    monkeypatch.setenv(paquete.DATOS_ENV, str(datos))
    copia = paquete.sync_extension(str(raiz))
    assert copia == str(datos / "Extensión de Chrome")
    assert (datos / "Extensión de Chrome" / "manifest.json").read_bytes() == (raiz / "extension" / "manifest.json").read_bytes()
    # a new version of the app: its file changes, one disappears, and nothing stale stays in the copy
    (raiz / "extension" / "manifest.json").write_text('{"version": "9.9"}')
    (raiz / "extension" / "popup.js").unlink()
    paquete.sync_extension(str(raiz))
    assert (datos / "Extensión de Chrome" / "manifest.json").read_text() == '{"version": "9.9"}'
    assert not (datos / "Extensión de Chrome" / "popup.js").exists()
    assert [p.name for p in datos.iterdir()] == ["Extensión de Chrome"]  # no staging folder left behind


def test_a_project_install_has_no_copy_and_points_at_its_own_extension(tmp_path, monkeypatch):
    monkeypatch.delenv(paquete.DATOS_ENV, raising=False)
    assert paquete.sync_extension() is None
    assert paquete.extension_folder() == os.path.join(ROOT, "extension")


def test_deleting_keys_removes_every_key_hunter_wrote_and_reports_the_rest(stub_credential_store):
    store = stub_credential_store
    gm = gmail_alerts.Keychain()
    gm.set("refresh_token", "tok_12345")
    gmail_alerts.Keychain(service=providers.PROVIDERS["deepseek"]["keychain"][0]).set("api-key", "sk-abcdef123456")
    deleted, absent = paquete.delete_keys()
    assert deleted == ["Gmail: refresh_token", "Llave de DeepSeek"]
    assert "Llave de Anthropic" in absent and "Gmail: client_id" in absent
    assert store.items() == {}


def test_ajustes_offers_quitar_and_it_never_touches_data_or_keys_without_the_checkbox(running, stub_credential_store, tmp_path):
    b = running.browser
    assert "Quitar Hunter de esta Mac" in b.get("/ajustes")[2]
    gmail_alerts.Keychain().set("refresh_token", "tok_12345")
    running.app.schedule.set_enabled(True)
    assert running.app.schedule.status() == "on"
    keep = tmp_path / "data-que-no-se-borra.txt"
    keep.write_text("mi CV")
    status, _, body = b.post("/ajustes/quitar", {"csrf": b.csrf("/ajustes")})
    assert status == 200 and "Búsqueda diaria apagada." in body and "Tus llaves siguen en el Llavero." in body
    assert paquete.data_summary() in body.replace("&#x27;", "'").replace("&amp;", "&")
    assert running.app.schedule.status() == "off"
    assert stub_credential_store.items() and keep.read_text() == "mi CV"


def test_deleting_keys_asks_to_confirm_first_and_deletes_only_after_the_second_tap(running, stub_credential_store):
    b = running.browser
    gmail_alerts.Keychain().set("refresh_token", "tok_12345")
    running.app.schedule.set_enabled(True)
    csrf = b.csrf("/ajustes")
    status, _, body = b.post("/ajustes/quitar", {"csrf": csrf, "llaves": "1"})
    assert status == 200 and "¿Borrar tus llaves del Llavero?" in body and "Gmail: refresh_token" in body
    assert "cuenta de macOS" in body and "cualquier otra Hunter" in body  # the keys belong to the account
    assert stub_credential_store.items() and running.app.schedule.status() == "on"  # nothing happened yet
    status, _, body = b.post("/ajustes/quitar", {"csrf": csrf, "llaves": "1", "confirmar": "1"})
    assert status == 200 and "Llaves borradas del Llavero: Gmail: refresh_token." in body
    assert stub_credential_store.items() == {} and running.app.schedule.status() == "off"


def test_the_folder_buttons_open_the_data_and_the_extension_folders(running, stub_credential_store, monkeypatch):
    monkeypatch.delenv(paquete.DATOS_ENV, raising=False)  # a project install, as this test observes
    b = running.browser
    page = b.get("/prellenado")[2]
    assert "Mostrar la carpeta de la extensión" in page
    assert b.post("/prellenado/extension", {"csrf": b.csrf("/prellenado")})[0] == 303
    assert b.post("/ajustes/quitar/carpeta", {"csrf": b.csrf("/ajustes")})[0] == 303
    assert stub_credential_store.shown() == [os.path.join(ROOT, "extension"), paquete.data_summary()]


def test_open_chrome_button_opens_chrome_on_the_extensions_page_and_the_guide_shows_progress(running, stub_credential_store):
    # Intent: the person asked for an easier install; the approved plan has Hunter open chrome://extensions for them.
    b = running.browser
    page = b.get("/prellenado")[2]
    assert "Abrir Chrome" in page and "Instalar la extensión de Chrome" in page and "Sin emparejar." in page
    assert b.post("/prellenado/chrome", {"csrf": b.csrf("/prellenado")})[0] == 303
    assert stub_credential_store.shown() == ["-a Google Chrome chrome://extensions"]


def test_info_plist_carries_the_version_spanish_minimum_macos_category_and_rights(tmp_path):
    contents = tmp_path / "Contents"
    contents.mkdir()
    info_plist.write(contents, "Hunter", "local.example.hunter", "busqueda")
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    assert info["CFBundleShortVersionString"] == VERSION and info["CFBundleVersion"] == sparkle_version(VERSION)
    assert info["LSMinimumSystemVersion"] == "12.0"
    assert info["CFBundleDevelopmentLocalizations"] == ["es"] and info["CFBundleLocalizations"] == ["es"]
    assert info["LSApplicationCategoryType"].startswith("public.app-category.")
    assert "Copyright" in info["NSHumanReadableCopyright"]
    assert info["CFBundleIdentifier"] == "local.example.hunter" and info["CFBundleExecutable"] == "busqueda"
    strings = (contents / "Resources" / "es.lproj" / "InfoPlist.strings").read_text(encoding="utf-8")
    assert '"CFBundleDisplayName" = "Hunter";' in strings


def test_both_packagers_write_the_plist_through_the_one_script():
    for script in ("empaquetar.sh", "instalar-icono.sh"):
        text = open(os.path.join(ROOT, "tooling", script), encoding="utf-8").read()
        assert 'tooling/info_plist.py "$CONT"' in text, script
