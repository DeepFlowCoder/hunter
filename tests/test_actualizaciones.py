"""«Buscar versión nueva»: asks GitHub only when pressed and says what it found.

Intent source: the approved plan for sharing Hunter ("Ajustes suma un botón «Buscar versión nueva» que consulta
GitHub solo al presionarlo"). Bodies are shaped like GitHub's real latest-release answer; nothing reaches the network.
"""
import json
import re
import threading


from tooling import actualizaciones
from tooling.version import REPO, VERSION
from tooling import phone
from tests.support_app import Browser


def _release(tag, url=None):
    return json.dumps({"tag_name": tag, "name": f"Hunter {tag}", "draft": False, "prerelease": False,
                       "html_url": url or f"https://github.com/{REPO}/releases/tag/{tag}"}).encode()


def _asks(status, body, seen=None):
    def opener(url, timeout):
        if seen is not None:
            seen.append(url)
        return status, body
    return opener


def test_newer_release_is_offered_with_its_page():
    seen = []
    got = actualizaciones.check(_asks(200, _release("v1.10"), seen), current="1.9")
    assert seen == [f"https://api.github.com/repos/{REPO}/releases/latest"]
    assert got["estado"] == "nueva" and "Hunter 1.10" in got["texto"]  # 1.10 > 1.9 numerically, not as text
    assert got["url"] == f"https://github.com/{REPO}/releases/tag/v1.10"


def test_same_or_older_release_is_up_to_date():
    assert actualizaciones.check(_asks(200, _release("v1.0")), current="1.0")["estado"] == "al-dia"
    assert actualizaciones.check(_asks(200, _release("v0.9")), current="1.0")["estado"] == "al-dia"


def test_no_releases_yet_is_not_an_error():
    assert actualizaciones.check(_asks(404, b""), current="1.0")["estado"] == "sin-versiones"


def test_offline_and_odd_answers_say_so():
    def down(url, timeout):
        raise OSError("sin red")
    assert actualizaciones.check(down)["estado"] == "error"
    assert actualizaciones.check(_asks(403, b""))["estado"] == "error"
    assert actualizaciones.check(_asks(200, b"<html>"))["estado"] == "error"
    assert actualizaciones.check(_asks(200, _release("nightly")))["estado"] == "error"


def test_link_is_always_this_repositorys_release_page():
    got = actualizaciones.check(_asks(200, _release("v2.0", "https://evil.example/hunter.zip")), current="1.0")
    assert got["url"] == f"https://github.com/{REPO}/releases"


def test_ajustes_asks_github_only_on_the_button(running, monkeypatch):
    seen, depths = [], []

    def opener(url, timeout):
        # The lookup waits on the network: it must run with the app lock free.
        lock = running.app.lock
        depths.append(lock.depth if lock.owner == threading.get_ident() else 0)
        return _asks(200, _release("v9.0"), seen)(url, timeout)

    monkeypatch.setattr(actualizaciones, "_open", opener)
    page = running.browser.get("/ajustes")[2]
    assert "Buscar versión nueva" in page and seen == []
    status, _, body = running.browser.post("/ajustes/buscar-version", {"csrf": running.browser.csrf("/ajustes")})
    assert status == 200 and len(seen) == 1
    assert depths == [0], "the version lookup ran under the app lock"
    assert re.search(r'id=version-resultado[^>]*>Hay una versión nueva: Hunter 9\.0', body)
    assert f'href="https://github.com/{REPO}/releases/tag/v9.0"' in body


def test_ajustes_shows_the_version_of_hunter(running):
    """The version the check compares is the one Ajustes shows (AGENTS.md: the visible version is tooling/version.py)."""
    assert re.fullmatch(r"\d+(\.\d+)+(-prueba\.\d+)?", VERSION)
    assert f"<p class=hint id=version>Hunter {VERSION}</p>" in running.browser.get("/ajustes")[2]


def test_the_downloadable_app_never_looks_anything_up_from_the_page(running, monkeypatch):
    """The window answers the button with Sparkle's dialog; the server's route in the app only says where to press."""
    monkeypatch.setenv("HUNTER_ACTUALIZA", "1")
    seen = []
    monkeypatch.setattr(actualizaciones, "_open", _asks(200, _release("v9.0"), seen))
    status, _, body = running.browser.post("/ajustes/buscar-version", {"csrf": running.browser.csrf("/ajustes")})
    assert status == 200 and seen == []
    assert "se hace desde la ventana de Hunter en la Mac" in body


def test_the_phone_gets_a_sentence_and_no_button_in_the_downloadable_app(running, monkeypatch):
    monkeypatch.setenv("HUNTER_ACTUALIZA", "1")
    a = running.app
    b = Browser(a.port)
    b.cookie = f"{a.cookie}={a.new_session(via='phone')}"
    monkeypatch.setattr(phone, "allowed_hosts", lambda cfg, port: {f"127.0.0.1:{port}"})
    page = b.get("/ajustes")[2]
    assert "desde la ventana de Hunter en la Mac" in page and "/ajustes/buscar-version" not in page
    assert "/ajustes/buscar-version" in running.browser.get("/ajustes")[2]  # the Mac keeps its button


def test_a_test_version_is_older_than_the_stable_it_leads_to_and_newer_than_the_one_before():
    """A test version (1.3-prueba.1) running the project check: GitHub's latest is always a stable one."""
    assert actualizaciones.check(_asks(200, _release("v1.3")), current="1.3-prueba.1")["estado"] == "nueva"
    assert actualizaciones.check(_asks(200, _release("v1.2")), current="1.3-prueba.1")["estado"] == "al-dia"
