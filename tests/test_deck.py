"""Nuevas as a deck of swipeable cards.

Intent source: the request to see job opportunities as swipeable cards, and the approved plan of the deck (Nuevas as
the deck): the Nuevas tab draws the deck in the order it always
listed, Todas keeps the list, and every decision is the existing /disposicion route, which keeps every gate and
answers the deck's fetch with one short JSON.
"""
import html
import json
import re

from tooling import app_core
from tests.test_app import _confirm_referral, _db, _force_recommendation, _key, running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)
from tests.test_grouping import _apply_elsewhere

APPLY_ROLE, CONSIDER_ROLE = "Senior Program Manager, Operations", "Operations Manager"
JSON = {"Accept": "application/json"}


def _status(env, key):
    return _db(env, "SELECT status FROM opportunities WHERE key=?", (key,))[0][0] or None


def _decide(env, key, **form):
    b = env.browser
    status, hdrs, text = b.post("/disposicion", {"csrf": b.csrf(), "k": key, **form}, headers=JSON)
    assert status == 200 and hdrs["Content-Type"] == "application/json; charset=utf-8"  # never a redirect
    return json.loads(text)


def test_nuevas_deals_the_roles_as_cards_in_the_order_of_its_old_list(running):
    page = running.browser.get("/decidir")[2]
    deck = page.split("<div class=deck ")[1].split("<script")[0]
    # the higher score first, as the list had it; each card is one role with its own gate form
    assert re.findall(r"<h2 class=deck-title>([^<]+)</h2>", deck) == [APPLY_ROLE, CONSIDER_ROLE]
    assert deck.count("<form class=btns method=post action=/disposicion>") == 2
    first = deck.split("<article")[1]
    for part in ("Ver por qué", "<p class=verdict-num>", "class=ruler", "<div class=criteria>", "Encaja por"):
        assert part in first, part
    assert "data-row>" not in page and "racha" not in page.lower()
    assert 'aria-current=page href="/decidir?vista=nuevas">Nuevas' in page
    assert "<div class=deck id=deck data-wait=8000 " in page  # each decision waits 8 s before it is sent


def test_todas_keeps_the_list_with_its_case(running):
    page = running.browser.get("/decidir?vista=todas")[2]
    assert "data-row>" in page and "class=deck" not in page and '<div class="decide has-case">' in page


def test_an_empty_nuevas_ends_calmly(running, monkeypatch):
    monkeypatch.setattr(app_core, "_today", lambda: "2026-12-30")  # a month later nothing is new
    page = running.browser.get("/decidir")[2]
    assert "No hay nuevas desde ayer. Lo demás puede esperar." in page and "<article" not in page


def test_the_deck_fetch_gets_json_and_postular_never_redirects_to_the_vacancy(running):
    key = _key(running, APPLY_ROLE)
    answer = _decide(running, key, d="aplicar")
    assert answer["ok"] is True and APPLY_ROLE in answer["mensaje"]
    assert _status(running, key) == "To Apply"


def test_a_deck_decision_without_the_json_header_still_redirects_as_before(running):
    b = running.browser
    status, hdrs, _ = b.post("/disposicion", {"csrf": b.csrf(), "k": _key(running, CONSIDER_ROLE), "d": "descartar",
                                              "volver": "/decidir"})
    assert status == 303 and hdrs["Location"] == "/decidir"


def test_left_and_up_are_descartar_with_its_reason_and_en_7_dias(running):
    discard, later = _key(running, APPLY_ROLE), _key(running, CONSIDER_ROLE)
    assert _decide(running, discard, d="descartar", razon="sueldo")["ok"] is True
    assert _decide(running, later, d="despues")["ok"] is True
    assert (_status(running, discard), _status(running, later)) == ("Skipped", "Hold")
    assert _db(running, "SELECT reason FROM app_decisions WHERE key=?", (discard,))[0][0] == "sueldo"


def test_a_role_that_does_not_pass_the_gate_is_refused_with_hunters_sentence(running, monkeypatch):
    _force_recommendation(monkeypatch, "SKIP", 0.0, ["ubicación fuera de tu lista"])
    key = _key(running, APPLY_ROLE)
    answer = _decide(running, key, d="aplicar")
    assert answer == {"ok": False, "mensaje": "No pasa tu compuerta; ajusta tu perfil antes de postular. "
                                              "Una referencia confirmada no salta los descalificadores duros."}
    assert _status(running, key) is None
    assert _decide(running, key, d="descartar")["ok"] is True  # setting it aside stays open


def test_right_on_consider_waits_for_a_confirmed_referral_and_then_for_the_one_line_reason(running, monkeypatch):
    _force_recommendation(monkeypatch, "CONSIDER", 68.0)
    key = _key(running, APPLY_ROLE)
    refused = _decide(running, key, d="aplicar", motivo="me la recomendó una colega")
    assert refused["ok"] is False and "confirmed referral" in refused["mensaje"] and _status(running, key) is None
    page = running.browser.get("/decidir")[2]
    assert 'data-rec=CONSIDER data-ref=""' in page and 'data-ask="/mensaje?k=' in page  # the card can offer Pedir referencia
    _confirm_referral(running.browser, key)
    assert 'data-ref="confirmed"' in running.browser.get("/decidir")[2]
    missing = _decide(running, key, d="aplicar")
    assert missing["ok"] is False and "razón de una línea" in missing["mensaje"] and _status(running, key) is None
    assert _decide(running, key, d="aplicar", motivo="me la recomendó una colega")["ok"] is True
    assert _status(running, key) == "To Apply"


def test_a_company_already_applied_to_asks_before_postular(running):
    _apply_elsewhere(running, "Example Co")
    key = _key(running, APPLY_ROLE)
    cards = html.unescape(running.browser.get("/decidir")[2]).split("<article")[1:]
    # the roles of a company already applied to wait behind the rest, as they did in the list
    assert [APPLY_ROLE in c for c in cards] == [False, True]
    assert 'data-same="Ya postulaste a Earlier Role en Example Co' in cards[1]
    refused = _decide(running, key, d="aplicar")
    assert refused["ok"] is False and "Marca «Sí, postular también a esta» para seguir." in refused["mensaje"]
    assert _status(running, key) is None
    assert _decide(running, key, d="aplicar", misma_empresa="1")["ok"] is True
    assert _status(running, key) == "To Apply"


def test_an_unknown_role_or_decision_is_a_json_refusal(running):
    assert _decide(running, "nope", d="aplicar") == {"ok": False, "mensaje": "No encontré esa vacante."}
    assert _decide(running, _key(running, APPLY_ROLE), d="borrar")["ok"] is False


def test_a_long_deck_stops_at_sixty_cards_and_offers_the_rest_without_a_count(running, monkeypatch):
    from tests.test_pulido_pantallas import _rows
    rows = _rows(70)
    monkeypatch.setattr(app_core, "queues", lambda *a, **k: ([dict(r) for r in rows], []))
    page = running.browser.get("/decidir")[2]
    assert page.count("<article class=deck-card") == 60
    assert 'href="/decidir?vista=nuevas">Seguir con las siguientes</a>' in page
    assert "Viste las nuevas" not in page and not re.search(r"\d+ de \d+</p>", page)
