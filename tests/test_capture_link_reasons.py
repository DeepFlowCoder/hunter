"""«Mandar vacante»: the link's own reason beside the link field.

Intent source: the owner's ask that a link Hunter cannot read says why, in a short fixed sentence under the link field
(«No pude abrir el enlace: la página respondió 404 (no existe). Pega su descripción abajo.»), never the page's body,
the address with its parameters or an exception's text, and that the general sentence under Descripción goes away once
each field says its own. Pages and failures are recorded through an injected opener, as tests/test_discover.py does;
nothing reaches the network.
"""
import urllib.error

import pytest

from tooling import capture, discover
from tooling.cards_html import capture_form_html
from tests.support_capture_links import A

URL = "https://jobs.example/p/9?utm_source=mail&token=SECRET-TOKEN"


@pytest.fixture(autouse=True)
def public_host(monkeypatch):
    monkeypatch.setattr(capture.socket, "getaddrinfo", lambda host, *a, **k: [(2, 1, 6, "", (A, 443))])


def opened(opener):
    return discover.PoliteClient(opener=opener, sleep=lambda s: None, clock=lambda: 0.0, retries=0)


def answering(status, body=b""):
    return opened(lambda url, timeout: (status, {}, body))


def failing(error):
    def opener(url, timeout):
        raise error
    return opened(opener)


def resolved(env, http, text=URL, **typed):
    with pytest.raises(capture.NeedsMore) as caught:
        capture.resolve(text, targets_path=env.targets, http=http, **typed)
    return caught.value


@pytest.mark.parametrize("status, said", [
    (404, "la página respondió 404 (no existe)"),
    (403, "la página respondió 403 (no deja leer)"),
    (500, "la página respondió 500 (falló de su lado)"),
    (418, "la página respondió 418"),
])
def test_a_page_that_answers_with_an_error_says_the_code_beside_the_link(env, status, said):
    why = resolved(env, answering(status, b"<html>private body of the error page</html>"))
    assert why.link == f"No pude abrir el enlace: {said}. Pega su descripción abajo."


@pytest.mark.parametrize("error, said", [
    (urllib.error.URLError(TimeoutError("timed out")), "se agotó el tiempo de espera"),
    (TimeoutError("timed out"), "se agotó el tiempo de espera"),
    (ConnectionResetError("reset by peer at 10.0.0.7"), "no se pudo conectar con el sitio"),
])
def test_a_page_that_never_answers_says_the_wait_ran_out_or_the_site_was_not_reached(env, error, said):
    assert resolved(env, failing(error)).link == f"No pude abrir el enlace: {said}. Pega su descripción abajo."


def test_the_reason_never_carries_the_address_the_body_or_the_exceptions_text(env):
    for http in (answering(404, b"<html>SECRET-BODY</html>"), failing(OSError("SECRET-DETAIL /home/x")),
                 answering(200, b"<html><body><div id=root></div><script>x=1</script></body></html>")):
        why = resolved(env, http)
        for shown in (why.link, str(why)):
            assert "SECRET" not in shown and "utm_source" not in shown and "jobs.example" not in shown and "/home" not in shown


def test_a_link_to_a_site_hunter_never_reads_says_so_when_the_role_still_lacks_its_names(env):
    why = resolved(env, answering(200), text="https://www.linkedin.com/jobs/view/555556/")
    assert why.link == "No pude abrir el enlace: Hunter nunca abre linkedin.com. Completa lo que falta abajo."


def test_a_page_with_no_vacancy_text_says_so_beside_the_link(env):
    shell = b"<html><body><div id=root></div><script>window.app = 'x'</script></body></html>"
    why = resolved(env, answering(200, shell))
    assert why.link == "No pude leer el enlace: la página no trae texto de vacante. Pega su descripción abajo."
    assert why.by_field


def test_a_link_that_is_not_a_public_address_says_so(env):
    with pytest.raises(ValueError, match="enlace público"):
        capture.resolve("https://user:pw@jobs.example/p/1", targets_path=env.targets, http=answering(200))


# ---- the form: each reason under its own field ----
def _draft(**over):
    return {"faltan": "1", "title": "", "company": "", "jd": "", "location": "",
            "link_error": "No pude abrir el enlace: la página respondió 404 (no existe). Pega su descripción abajo.",
            "campos": "1", "error": "Completa el puesto y la empresa. Si no se pudo leer el enlace, pega también su descripción.",
            **over}


@pytest.mark.parametrize("prefix", ["capture", "sheet"])
def test_the_link_reason_sits_under_the_link_field_and_the_general_sentence_is_gone(prefix):
    page = capture_form_html("tok", _draft(), "https://jobs.example/p/9", prefix)
    assert page.count("la página respondió 404 (no existe)") == 1
    assert page.index(f"id={prefix}-text-error") < page.index("Completa lo que falta")
    assert f"aria-describedby={prefix}-text-error" in page
    assert "Completa el puesto y la empresa. Si no se pudo" not in page
    assert page.index("Falta el puesto.") < page.index("Falta la empresa.") < page.index("Pega la descripción de la vacante (al menos 80")


def test_a_link_reason_is_drawn_as_an_error_note_not_a_hint():
    page = capture_form_html("tok", _draft(), "https://jobs.example/p/9")
    assert '<p class="flash err" id=capture-text-error>No pude abrir el enlace' in page


def test_a_title_filled_from_the_page_is_asked_to_be_checked_under_its_own_field():
    draft = _draft(title="Analista", company="Empresa Inventada", hinted="title,company",
                   link_error="No pude leer el enlace: la página no trae texto de vacante. Pega su descripción abajo.")
    page = capture_form_html("tok", draft, "https://jobs.example/p/9")
    assert page.count("Llené «Puesto» con el título de la página: revísalo.") == 1
    assert page.count("Llené «Empresa» con el título de la página: revísala.") == 1
    assert page.index("id=capture-title-error") < page.index("id=capture-company-error") < page.index("id=capture-jd-error")
    assert "aria-describedby=capture-title-error" not in page  # a value Hunter filled is not an invalid one


def test_a_reason_without_a_link_error_keeps_going_under_its_field_as_before():
    page = capture_form_html("tok", {"faltan": "1", "title": "A", "company": "B", "jd": "", "error": "Solo una frase."}, "x")
    assert page.count("Solo una frase.") == 1 and "id=capture-jd-error" in page
