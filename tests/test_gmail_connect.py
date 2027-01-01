"""Intent: connecting Gmail ends where the person is, and once Gmail is back nothing still says it is gone.

Google answers «Conectar Gmail» at 127.0.0.1, the Mac Hunter runs on (a Desktop-app credential allows no other
address), so a phone is never sent to a sign-in that cannot come back to it: it is told to connect from the Mac, or how
to make a Web-application credential whose registered tailnet https address brings Google's answer back through it. On the
Mac, Hunter's window runs Google's page in macOS's own sign-in window, never a browser tab no page could close: the
server ends a sign-in the window asked for with the address that closes that window. The window's own page stays, learns
when Google came back (`GET /gmail/estado`) and reloads itself with the result the return left for its session. A search
that asked to reconnect stops asking once Gmail is back, and a new credential (Google's Personal mode, whose access does
not end every 7 days) takes the place of the old one and of its token.
"""
import json
import pathlib
import re
import time
import urllib.parse

from tooling import gmail_alerts as gm
from tests.chrome_pipe import Chrome, needs_chrome
from tests.support_app import Browser
from tests.support_gmail_alerts import CLIENT_JSON, WEB_JSON
from tests.support_inicio import _search
from tests.support_phone import HOST, Phone, _mac_on, _pair_by_qr

PERSONAL_JSON = json.dumps({"installed": {"client_id": "456-personal.apps.googleusercontent.com",
                                          "client_secret": "GOCSPX-otherfakesecret"}})


def _credential(running, text=CLIENT_JSON):
    b = running.browser
    assert b.post("/gmail/cliente", {"csrf": b.csrf("/fuentes"), "texto": text})[0] == 303


def _google_comes_back(running):
    """Google's answer to the newest sign-in, in the person's browser: Google's redirect is cross-site, so no cookie."""
    state = next(reversed(running.app.oauth))
    return Browser(running.app.port).req("GET", f"/?state={state}&code=4/0Aean-made-up&scope={gm.SCOPE}", cookie=False)[2]


def _connect(running):
    assert running.browser.get("/gmail/conectar")[0] == 303
    return _google_comes_back(running)


def test_a_phone_is_told_to_connect_from_the_mac_instead_of_being_sent_where_google_cannot_reach_it(running):
    _credential(running)
    gm.mark_reconnect("Google revoked or expired the access", running.app.gmail_state)
    b = running.browser
    csrf = b.csrf("/fuentes")
    b.post("/telefono/activar", dict(csrf=csrf, host=HOST))
    phone = _pair_by_qr(running, b, csrf)
    for path in ("/", "/fuentes?fuente=gmail"):
        page = phone.get(path)[2]
        assert "Reconecta Gmail" in page and "href=/gmail/conectar" not in page
        assert "desde Hunter en tu Mac" in page and "href=/gmail/guia#telefono" in page
    status, hdrs, _ = phone.get("/gmail/conectar")
    assert status == 303 and hdrs["Location"] == "/fuentes?fuente=gmail" and not running.app.oauth
    assert "Google regresa a tu Mac, no a tu teléfono" in phone.get(hdrs["Location"])[2]
    # the Mac still starts it, and Google's answer comes back to the Mac itself
    status, hdrs, _ = b.get("/gmail/conectar")
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(hdrs["Location"]).query)
    assert status == 303 and query["redirect_uri"] == [f"http://127.0.0.1:{running.app.port}/"]


def _query(location):
    return urllib.parse.parse_qs(urllib.parse.urlsplit(location).query)


def test_a_web_application_credential_connects_gmail_from_the_phone_through_the_macs_tailnet_address(running):
    b, csrf = _mac_on(running)
    guide = b.get("/gmail/guia")[2]  # the two addresses to register, as this Hunter uses them
    assert f"<code>http://127.0.0.1:{running.app.port}/</code>" in guide and f"<code>https://{HOST}/</code>" in guide
    _credential(running, WEB_JSON)
    phone = _pair_by_qr(running, b, csrf)
    assert "href=/gmail/conectar>Conectar Gmail" in phone.get("/fuentes?fuente=gmail")[2]
    status, hdrs, _ = phone.get("/gmail/conectar")
    query = _query(hdrs["Location"])
    assert status == 303 and query["redirect_uri"] == [f"https://{HOST}/"]
    # Google sends the phone's browser to the Mac's tailnet address: a cross-site navigation, so no cookie
    back = Phone(running.app.port).get(f"/?state={query['state'][0]}&code=4/0Aean-made-up&scope={gm.SCOPE}")[2]
    assert "Gmail conectado (test.person@example.com)" in back and "la app de Hunter en tu teléfono" in back
    exchange = [c[3] for c in running.google.calls if c[3].get("grant_type") == "authorization_code"]
    assert exchange[-1]["redirect_uri"] == f"https://{HOST}/"
    assert "Gmail conectado (test.person@example.com)" in phone.get("/fuentes?fuente=gmail")[2]
    # the Mac, with the same credential, still has Google come back to the Mac itself
    status, hdrs, _ = b.get("/gmail/conectar")
    assert status == 303 and _query(hdrs["Location"])["redirect_uri"] == [f"http://127.0.0.1:{running.app.port}/"]


def test_the_mac_page_that_asked_learns_google_came_back_and_shows_what_google_said(running):
    _credential(running)
    gm.mark_reconnect("Google revoked or expired the access", running.app.gmail_state)
    b = running.browser
    assert json.loads(b.get("/gmail/estado")[2]) == {"connected": False, "waiting": False}
    assert b.get("/gmail/conectar")[0] == 303  # Google's page opens elsewhere and this page stays
    assert json.loads(b.get("/gmail/estado")[2]) == {"connected": False, "waiting": True}
    back = _google_comes_back(running)
    assert "Gmail conectado" in back and "Ya puedes cerrar esta pestaña" in back
    assert json.loads(b.get("/gmail/estado")[2]) == {"connected": True, "waiting": False}
    home = b.get("/")[2]
    assert "Gmail conectado (test.person@example.com)" in home and "Reconecta Gmail" not in home


VENTANA = pathlib.Path(__file__).resolve().parent.parent / "tooling" / "ventana"


def test_a_sign_in_hunters_window_asked_for_ends_on_the_address_that_closes_its_sign_in_window(running):
    # What the window's sources say, not this server's constants: the token its requests carry, the one Google page it
    # runs itself and the scheme that closes macOS's sign-in window.
    agent = re.search(r'applicationNameForUserAgent = "([^"]+)"', (VENTANA / "Ventana.swift").read_text()).group(1)
    scheme = re.search(r'static let esquema = "([^"]+)"', (VENTANA / "AccesoDeGoogle.swift").read_text()).group(1)
    runs = re.search(r'url\.host\?\.lowercased\(\) == "([^"]+)".*?url\.path == "([^"]+)"',
                     (VENTANA / "Destino.swift").read_text(), re.S).groups()
    assert "https://%s%s" % runs == gm.AUTH_URL
    _credential(running)
    gm.mark_reconnect("Google revoked or expired the access", running.app.gmail_state)
    b = running.browser
    window = f"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) {agent}"
    assert b.get("/gmail/conectar", headers={"User-Agent": window})[0] == 303
    state = next(reversed(running.app.oauth))
    status, hdrs, _ = Browser(running.app.port).req("GET", f"/?state={state}&code=4/0Aean-made-up&scope={gm.SCOPE}",
                                                    cookie=False, headers={"User-Agent": "Mozilla/5.0 (Macintosh) Safari"})
    assert status == 303 and urllib.parse.urlsplit(hdrs["Location"]).scheme == scheme
    # the window's page, which stayed, then shows what Google said
    assert json.loads(b.get("/gmail/estado")[2]) == {"connected": True, "waiting": False}
    home = b.get("/")[2]
    assert "Gmail conectado (test.person@example.com)" in home and "Reconecta Gmail" not in home


@needs_chrome
def test_hunters_window_reloads_itself_when_google_comes_back(running, tmp_path):
    _credential(running)
    gm.mark_reconnect("Google revoked or expired the access", running.app.gmail_state)
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")
        page.navigate(f"http://127.0.0.1:{running.app.port}/fuentes?fuente=gmail")
        # What Hunter's window does with the press: it asks Hunter for the sign-in, runs Google's page in macOS's
        # sign-in window and stays on its own page.
        link = "document.querySelector('a[href=\"/gmail/conectar\"]')"
        page.eval(f"{link}.addEventListener('click', e => {{ e.preventDefault(); fetch('/gmail/conectar', {{redirect: 'manual'}}); }})")
        page.eval(f"{link}.click()", gesture=True)
        deadline = time.monotonic() + 10
        while not running.app.oauth and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(2.5)  # the page has looked at least once while the sign-in was out
        assert "Reconecta Gmail" in page.eval("document.body.innerText")
        _google_comes_back(running)
        page.wait("document.body.innerText.includes('Gmail conectado (test.person@example.com)')")
        assert "Reconecta Gmail" not in page.eval("document.body.innerText")
    finally:
        chrome.close()


def test_a_search_that_asked_to_reconnect_stops_asking_once_gmail_is_back(running):
    _credential(running)
    _connect(running)
    running.google.refresh_error = "invalid_grant"  # Google ends the access, as it does every 7 days in Testing
    _search(running)
    assert "no pudo leer Gmail" in running.browser.get("/")[2]
    assert "Reconecta Gmail en Fuentes" in running.browser.get("/decidir")[2]
    running.google.refresh_error = None
    _connect(running)
    for path in ("/", "/decidir"):
        page = running.browser.get(path)[2]
        assert "no pudo leer Gmail" not in page and "Reconecta Gmail" not in page


def test_a_new_credential_replaces_the_old_one_and_the_access_google_tied_to_it(running, stub_credential_store):
    _credential(running)
    _connect(running)
    assert "<summary>Cambiar la credencial</summary>" in running.browser.get("/fuentes?fuente=gmail")[2]
    _credential(running)  # the same credential again keeps the access it has
    assert gm.load_state(running.app.gmail_state)["connected"] is True
    assert "job-search-as-a-process.gmail|refresh_token" in stub_credential_store.items()
    _credential(running, PERSONAL_JSON)
    state = gm.load_state(running.app.gmail_state)
    assert state["connected"] is False and not state.get("needs_reconnect") and state["history_id"] == ""
    assert "job-search-as-a-process.gmail|refresh_token" not in stub_credential_store.items()
    page = running.browser.get("/fuentes?fuente=gmail")[2]
    assert "href=/gmail/conectar>Conectar Gmail" in page
    # while Google asks to reconnect, the credential can be changed there too
    _connect(running)
    gm.mark_reconnect("Google revoked or expired the access", running.app.gmail_state)
    assert "<summary>Cambiar la credencial</summary>" in running.browser.get("/fuentes?fuente=gmail")[2]
