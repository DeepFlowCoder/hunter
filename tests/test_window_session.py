"""Hunter's own window changes who holds the session: the window's WebKit, not the person's browser.

These tests pin what still has to work from that browser (the bookmarklet, Gmail's return)
and that no log line carries a one-time entry token or Google's answer to «Conectar Gmail».
"""
import re
import urllib.parse

from tooling import gmail_alerts as gm
from tests.test_app import Browser, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_gmail_alerts import CLIENT_JSON


def _fresh_browser_session(env):
    """The page's «Abrir Hunter en mi navegador» followed by a browser that has no cookie."""
    status, hdrs, _ = env.browser.post("/capturar/navegador", {"csrf": env.browser.csrf()})
    assert status == 303
    link = hdrs["Location"]
    assert re.fullmatch(r"/entrar\?t=[\w-]+", link)
    other = Browser(env.app.port)
    status, _, _ = other.get(link)
    assert status == 303 and other.cookie.startswith(f"busqueda_{env.app.port}=")
    return other, link


def test_the_bookmarklet_works_in_a_browser_after_asking_hunter_for_its_own_link(running):
    assert Browser(running.app.port).get("/capturar?texto=x")[0] == 403  # no session in a clean browser
    other, link = _fresh_browser_session(running)
    status, _, body = other.get("/capturar?texto=https%3A%2F%2Fexample.com%2Fjob")
    assert status == 200 and "Mandar una vacante" in body
    assert Browser(running.app.port).get(link)[0] == 403  # the link was single use


def test_the_capture_page_offers_that_link_only_to_a_session_with_the_csrf_token(running):
    page = running.browser.get("/capturar")[2]
    assert "Abrir Hunter en mi navegador" in page
    assert running.browser.post("/capturar/navegador", {})[0] == 403


def test_request_logs_never_carry_an_entry_token(running, capsys):
    secret = running.app.mint_entry()
    Browser(running.app.port).get(f"/entrar?t={secret}")
    other, link = _fresh_browser_session(running)
    err = capsys.readouterr().err
    assert "GET /entrar?t=…" in err
    assert secret not in err and link.split("=", 1)[1] not in err


def test_the_log_line_of_gmails_return_masks_its_state_and_code(running, capsys):
    b = running.browser
    assert b.post("/gmail/cliente", {"csrf": b.csrf("/fuentes"), "texto": CLIENT_JSON})[0] == 303
    status, hdrs, _ = b.get("/gmail/conectar")
    assert status == 303 and hdrs["Location"].startswith(gm.AUTH_URL)
    state = urllib.parse.parse_qs(urllib.parse.urlsplit(hdrs["Location"]).query)["state"][0]
    code = "4/0AeanS0b-made_up-authorization-code"  # Google's codes hold a slash, sent unescaped
    capsys.readouterr()
    page = b.req("GET", f"/?state={state}&code={code}&scope={gm.SCOPE}", cookie=False)[2]
    assert "Gmail conectado" in page
    exchanged = [form["code"] for _, _, _, form, _ in running.google.calls if form.get("grant_type") == "authorization_code"]
    assert exchanged == [code]  # only the log line is masked, never what goes to Google
    err = capsys.readouterr().err
    assert f'"GET /?state=…&code=…&scope={gm.SCOPE} HTTP/1.1" 200' in err
    assert state not in err and "0AeanS0b" not in err


def test_gmails_return_page_always_offers_the_way_back(running):
    # Google's redirect is cross-site, so the Strict cookie is absent even in a signed-in browser.
    for browser in (running.browser, Browser(running.app.port)):
        running.app.oauth["S"] = ({}, 0)  # expired: the page says so without calling Google
        page = browser.req("GET", "/?state=S", cookie=False)[2]
        assert "Volver a la app" in page and "en su ventana" in page


PHONE = "mac-ejemplo.colas-alfa.ts.net"


def _paired_phone(running):
    b = running.browser
    csrf = b.csrf("/fuentes")
    b.post("/telefono/activar", dict(csrf=csrf, host=PHONE))
    b.post("/telefono/emparejar", dict(csrf=csrf))
    phone = Browser(running.app.port)
    assert phone.get(f"/emparejar?t={running.app.pairing[0]}", host=PHONE)[0] == 303
    return phone


def test_a_paired_phone_can_neither_mint_nor_redeem_a_mac_entry_link(running):
    phone = _paired_phone(running)
    page = phone.get("/capturar", host=PHONE)[2]
    assert "Mandar una vacante" in page and "Abrir Hunter en mi navegador" not in page
    csrf = re.search(r'name=csrf value="?([\w-]+)', page).group(1)
    assert phone.post("/capturar/navegador", {"csrf": csrf}, host=PHONE)[0] == 403
    # a link minted by the Mac session does not become a Mac session through the tailnet host...
    link = running.browser.post("/capturar/navegador", {"csrf": running.browser.csrf()})[1]["Location"]
    assert Browser(running.app.port).get(link, host=PHONE)[0] == 403
    # ...and was not spent by that attempt
    assert Browser(running.app.port).get(link)[0] == 303


def test_the_browsers_link_and_the_launchers_link_do_not_spend_each_other(running):
    launcher = running.app.mint_entry()
    link = running.browser.post("/capturar/navegador", {"csrf": running.browser.csrf()})[1]["Location"]
    assert Browser(running.app.port).get(link)[0] == 303       # the browser's link works...
    assert Browser(running.app.port).get(f"/entrar?t={launcher}")[0] == 303  # ...and the launcher's still does
    other = running.browser.post("/capturar/navegador", {"csrf": running.browser.csrf()})[1]["Location"]
    running.app.mint_entry()                                    # a later launcher link
    assert Browser(running.app.port).get(other)[0] == 303       # does not cancel a pending browser link


def test_a_browser_link_used_twice_or_long_gone_never_spends_the_launchers_pending_link(running):
    launcher = running.app.mint_entry()
    link = running.browser.post("/capturar/navegador", {"csrf": running.browser.csrf()})[1]["Location"]
    assert Browser(running.app.port).get(link)[0] == 303
    assert Browser(running.app.port).get(link)[0] == 403              # replayed
    purged = "/entrar?t=" + "x" * 44                                   # a browser link that is no longer known
    assert Browser(running.app.port).get(purged)[0] == 403
    assert Browser(running.app.port).get(f"/entrar?t={launcher}")[0] == 303  # the launcher's link survived both


def test_a_session_less_browser_is_told_how_to_get_one(running):
    page = Browser(running.app.port).get("/capturar?texto=x")[2]
    assert "Abrir Hunter en mi navegador" in page
