"""«Mandar a Hunter» from the iPhone's share sheet: POST /api/extensiones/compartir.

Intent (the task's words): the share extension posts {url, text} to a phone route opened only by a request signed
with the extensions key; it calls the capture path outside the app lock; a linkedin.com address is never fetched; other public
https pages are read like ＋; the sheet answers «Lista en Decidir» or why it could not.
"""
import datetime

import pytest

from tooling import app_core, discover, phone, second_reader
from tests.support_app import _db
from tests.support_phone_app import call, pair
from tests.support_discover import fake_client
from tests.support_prefill_pestana import DESCRIPTION, PAGE, posting

SHARE = "/api/extensiones/compartir"
LINKEDIN = "https://www.linkedin.com/jobs/view/7700000001/?trackingId=abc"
LONG_TEXT = ("We are hiring a backend engineer to design services, own their reliability and work with product. "
             "You will write Python, review code and talk to customers about what they need next quarter.")


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: False)


def share(running, app, body, purpose="extensiones"):
    return app.call("POST", SHARE, body, purpose=purpose)


class Asking:
    """Logs every address handed to the page reader before the client's own never-fetch refusal can drop it, so a
    linkedin.com address given to the reader shows here even though no request would follow."""

    def __init__(self, client, asked):
        self._client, self._asked = client, asked

    def __getattr__(self, name):
        method = getattr(self._client, name)
        if name not in {"get_text", "get_json", "post_json", "page"}:
            return method

        def logged(url, *args, **kw):
            self._asked.append(url)
            return method(url, *args, **kw)
        return logged


def serve(running, pages):
    asked = []
    running.app.capture_client_factory = lambda: Asking(
        fake_client(overrides={u: (200, {}, b) for u, b in pages.items()}), asked)
    return asked


def asked_linkedin(calls):
    """Whether any request went to a host discover.is_never_fetch refuses. A company's own board may be asked."""
    return any(discover.is_never_fetch(call) for call in calls)


def roles(running):
    return _db(running, "SELECT key FROM opportunities ORDER BY key")


def test_a_public_page_is_read_like_the_plus_button_outside_the_app_lock(running, monkeypatch):
    _, _, got = pair(running)
    calls = serve(running, {PAGE: posting()})
    depth = []
    real = app_core.capture_one

    def probing(*args, **kw):
        depth.append(running.app.lock.depth)  # 0: the route took no app lock around the page request
        return real(*args, **kw)
    monkeypatch.setattr(app_core, "capture_one", probing)
    status, answer = share(running, got, {"url": PAGE + "#apply", "text": "Program Lead | Fictional Co"})
    assert (status, answer) == (200, {"ok": True, "mensaje": "Lista en Decidir."})
    assert calls == [PAGE] and depth == [0]
    key, = [k for (k,) in roles(running) if "program-lead" in k]
    assert DESCRIPTION in open(app_core.find_row(key, running.targets)["jd_path"], encoding="utf-8").read()
    assert share(running, got, {"url": PAGE}) == (200, {"ok": True, "mensaje": "Ya estaba en Hunter."})


def test_the_address_is_found_in_the_text_when_the_app_sends_only_text(running):
    _, _, got = pair(running)
    serve(running, {PAGE: posting()})
    status, answer = share(running, got, {"text": f"Mira esta vacante {PAGE}."})
    assert (status, answer["ok"]) == (200, True)


@pytest.mark.parametrize("url", [LINKEDIN, "https://linkedin.com/jobs/view/7700000001/"])
def test_a_linkedin_job_is_saved_with_its_text_and_linkedin_is_never_requested(running, url):
    _, _, got = pair(running)
    calls = serve(running, {})
    status, answer = share(running, got, {"url": url, "text": "Backend Engineer en Nuevo Co\n" + LONG_TEXT})
    assert (status, answer) == (200, {"ok": True, "mensaje": "Lista en Decidir."})
    assert not asked_linkedin(calls) and "https://www.linkedin.com/jobs/view/7700000001/" in [k for (k,) in roles(running)]
    row = app_core.find_row("https://www.linkedin.com/jobs/view/7700000001/", running.targets)
    assert LONG_TEXT in open(row["jd_path"], encoding="utf-8").read()


SHORT = [("Backend Engineer en Nuevo Co", ("Backend Engineer", "Nuevo Co")),
         ("Mira esta vacante en LinkedIn", ("Mira esta vacante", "LinkedIn")),
         ("Check out this job at Nuevo Co: Backend Engineer", ("Check out this job", "Nuevo Co: Backend Engineer")),
         ("Mira esta vacante", ("", "")), ("", ("", ""))]
ASK = "Confirma el puesto y la empresa para guardarla."
SAVED_BARE = "Guardada. Nuevo Co usa su propia página: compártela desde «Solicitar»."
JOB = "https://www.linkedin.com/jobs/view/7700000001/"


@pytest.mark.parametrize("text,guess", SHORT)
def test_a_short_linkedin_share_asks_for_puesto_and_empresa_and_saves_nothing_until_confirmed(running, text, guess):
    _, _, got = pair(running)
    calls = serve(running, {})
    before = roles(running)
    status, answer = share(running, got, {"url": LINKEDIN, "text": text})
    assert (status, answer) == (422, {"ok": False, "mensaje": ASK, "pide": {"puesto": guess[0], "empresa": guess[1]}})
    assert not asked_linkedin(calls) and roles(running) == before


@pytest.mark.parametrize("text,guess", SHORT)
def test_every_short_linkedin_share_ends_with_exactly_one_saved_role_even_when_sent_again(running, text, guess):
    _, _, got = pair(running)
    calls = serve(running, {})
    before = roles(running)
    body = {"url": LINKEDIN, "text": text, "puesto": "Backend Engineer", "empresa": "Nuevo Co"}
    assert share(running, got, body) == (200, {"ok": True, "mensaje": SAVED_BARE})
    assert share(running, got, body) == (200, {"ok": True, "mensaje": SAVED_BARE})
    assert not asked_linkedin(calls) and [k for (k,) in roles(running) if (k,) not in before] == [JOB]
    row = app_core.find_row(JOB, running.targets)
    assert (row["title"], row["company"], row["jd_path"] or "") == ("Backend Engineer", "Nuevo Co", "")


def test_the_official_page_shared_later_joins_the_role_a_short_linkedin_share_saved(running):
    _, _, got = pair(running)
    serve(running, {PAGE: posting()})
    before = roles(running)
    body = {"url": LINKEDIN, "text": "Mira esta vacante", "puesto": "Program Lead", "empresa": "Fictional Co"}
    assert share(running, got, body)[1]["mensaje"].startswith("Guardada. Fictional Co usa su propia página")
    assert share(running, got, {"url": PAGE}) == (200, {"ok": True, "mensaje": "Lista en Decidir."})
    key, = [k for (k,) in roles(running) if (k,) not in before]
    assert DESCRIPTION in open(app_core.find_row(key, running.targets)["jd_path"], encoding="utf-8").read()


def test_a_long_linkedin_share_that_names_no_role_asks_for_the_fields_and_keeps_its_text(running):
    _, _, got = pair(running)
    serve(running, {})
    assert share(running, got, {"url": LINKEDIN, "text": LONG_TEXT + " " + LONG_TEXT})[1]["pide"] == {"puesto": "", "empresa": ""}
    body = {"url": LINKEDIN, "text": LONG_TEXT + " " + LONG_TEXT, "puesto": "Backend Engineer", "empresa": "Nuevo Co"}
    assert share(running, got, body) == (200, {"ok": True, "mensaje": "Lista en Decidir."})


@pytest.mark.parametrize("url", ["https://lnkd.in/dAbCd12", "https://www.linkedin.com/in/someone/",
                                 "https://www.linkedin.com/feed/"])
def test_a_short_link_or_a_linkedin_page_that_is_not_a_job_is_refused_without_a_request(running, url):
    _, _, got = pair(running)
    calls = serve(running, {})
    before = roles(running)
    status, answer = share(running, got, {"url": url, "text": ""})
    assert status == 422 and answer["ok"] is False and answer["mensaje"]
    assert calls == [] and roles(running) == before


def test_a_page_hunter_cannot_read_asks_to_paste_the_description(running):
    _, _, got = pair(running)
    serve(running, {PAGE: b"<html><body><h1>Careers</h1><p>Loading...</p></body></html>"})
    before = roles(running)
    status, answer = share(running, got, {"url": PAGE})
    assert (status, answer) == (422, {"ok": False, "mensaje": "Faltan datos de la vacante: abre Hunter y pega su descripción."})
    assert roles(running) == before


@pytest.mark.parametrize("url", ["http://careers.fictional.example/jobs/1", "https://127.0.0.1/jobs/1",
                                 "https://careers.fictional.example:8443/jobs/1", "https://localhost/jobs/1", ""])
def test_only_public_https_pages_are_read_and_nothing_is_requested_for_the_rest(running, url):
    _, _, got = pair(running)
    calls = serve(running, {})
    status, answer = share(running, got, {"url": url})
    assert status == 422 and answer["ok"] is False and answer["mensaje"] and calls == []


@pytest.mark.parametrize("body", [{"url": 5}, {"text": ["a"]}, [], "x"])
def test_a_malformed_share_is_refused(running, body):
    _, _, got = pair(running)
    assert share(running, got, body)[0] == 400


def test_only_a_request_signed_with_the_extensions_key_opens_the_share_route(running):
    _, _, got = pair(running)
    serve(running, {PAGE: posting()})
    body = {"url": PAGE}
    before = roles(running)
    assert share(running, got, body, purpose="app")[0] == 403  # the app key
    assert call(running, "POST", SHARE, body)[0] == 401
    assert call(running, "POST", SHARE, body, headers={"Authorization": "Bearer nope"})[0] == 401
    assert call(running, "POST", SHARE, body, headers={"Cookie": f"{running.app.device_cookie}=nope"})[0] == 401
    assert got.call("GET", SHARE)[0] == 405
    assert call(running, "POST", SHARE, body, host=f"127.0.0.1:{running.app.port}",
                headers={"Authorization": got.last})[0] == 403  # tailnet Host only
    assert roles(running) == before  # none of the refusals saved anything
    # And it opens no screen and none of the other routes.
    assert got.call("POST", "/api/extensiones/frase", body)[0] == 405
    assert call(running, "POST", "/llenar/capturar", body, headers={"Authorization": got.last})[0] != 200
    assert share(running, got, body)[0] == 200
    assert got.resend("POST", SHARE, body)[0] == 403  # the same signed request, sent again
    assert roles(running) != before


def test_a_revoked_or_expired_device_can_no_longer_share(running):
    b, csrf, got = pair(running)
    serve(running, {PAGE: posting()})
    state = phone.load(running.app.phone_state)
    state["devices"][0]["last_seen"] = (datetime.datetime.now() - datetime.timedelta(days=91)).isoformat(timespec="seconds")
    phone.save(state, running.app.phone_state)
    assert share(running, got, {"url": PAGE})[0] == 401  # expired with its device
    state["devices"][0]["last_seen"] = datetime.datetime.now().isoformat(timespec="seconds")
    phone.save(state, running.app.phone_state)
    b.post("/telefono/desvincular", dict(csrf=csrf, id=state["devices"][0]["id"]))
    assert share(running, got, {"url": PAGE})[0] == 401  # revoked with its device


def test_the_ci_server_answers_the_share_journeys_posting_and_nothing_else(running):
    """tests/ios_server.py feeds the XCUITest of ios.yml: its synthetic page client must make that address a role."""
    from tests import ios_server
    _, _, got = pair(running)
    running.app.capture_client_factory = ios_server.synthetic_pages(discover)
    assert share(running, got, {"url": ios_server.SHARE_PAGE}) == (200, {"ok": True, "mensaje": "Lista en Decidir."})
    status, answer = share(running, got, {"url": "https://careers.fictional.example/jobs/other"})
    assert status == 422 and answer["ok"] is False
