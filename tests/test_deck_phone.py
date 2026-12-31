"""Por decidir as the iPhone app's native deck: the phone-only JSON route.

Intent source: the request to build Por decidir as a native SwiftUI deck in the iPhone app, fed by a phone-only JSON
route that returns the undecided roles, their order and the fields the web deck shows, built by the same code (never a
second scoring path), and that decides through the existing /disposicion lote so every gate stays on the Mac.
"""
import html
import json
import re
import sqlite3
import urllib.parse

import pytest

from tooling import deck_ui
from tests.support_app import _confirm_referral, _force_recommendation, _key, _unfolded
from tests.support_grouping import _apply_elsewhere
from tests.support_phone import Phone, _mac_on, _pair_by_qr

JSON = {"Accept": "application/json"}


def _paired(running):
    b, csrf = _mac_on(running)
    return b, _pair_by_qr(running, b, csrf)


def _deck(phone, k=None):
    status, headers, text = phone.get("/telefono/decidir.json" + (f"?k={urllib.parse.quote(k, safe='')}" if k else ""))
    assert status == 200 and headers["Content-Type"] == "application/json; charset=utf-8"
    return json.loads(text)


def _text(fragment):
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def _web_cards(b):
    """The cards of the home's Por decidir lane as the Mac draws them: each one's fields, read from its HTML."""
    page = b.get("/?carril=decidir")[2]
    cards = []
    for card in page.split("<article class=deck-card")[1:]:
        card = card.split("</article>")[0]
        head = card.split("<div class=deck-head>")[1].split("</div>")[0]
        chips = card.split("<div class=chips>")[1].split("</div>")[0]
        criteria = card.split("<div class=criteria>")[1].split("</div></div>")[0] if "<div class=criteria>" in card else ""
        ruler = re.search(r'class=ruler role=img aria-label="([^"]+)"', card).group(1)
        meta = re.search(r"<p class=deck-meta>(.*?)</p>", card)
        what = re.search(r"<p class=deck-what>(.*?)</p>", card)
        spans = re.findall(r"<span class=\"?(chip[^\">]*)\"?>(.*?)</span>", chips)[1:]  # the first is the verdict's
        cards.append({
            "ref": re.search(r'data-ref="([^"]+)"', card).group(1),
            "key": html.unescape(re.search(r'data-k="([^"]*)"', card).group(1)),
            "title": _text(re.search(r"<h2 class=deck-title>(.*?)</h2>", head).group(1)),
            "score": int(_text(re.search(r"<span class=\"score [acs]\">(.*)</span>", head).group(1)).split()[-1]),
            "verdict_label": _text(re.search(r"<span class=\"chip[^\"]*\">(.*?)</span>", chips).group(1)),
            "chips": [_text(c) for _, c in spans],
            "warn_chips": [_text(c) for state, c in spans if "is-warn" in state.split()],
            "meta": _text(meta.group(1).replace("<br>", "\n")).split("\n") if meta else [],
            "what": _text(what.group(1)) if what else "",
            "rows": re.findall(r"<span>([^<]*)</span><div class=bar>.*?<span class=\"num[^\"]*\">([^<]*)</span>", criteria),
            "ruler": html.unescape(ruler),
        })
    return cards


def test_the_json_deck_has_the_roles_order_and_fields_of_the_web_deck(running):
    b, phone = _paired(running)
    web, data = _web_cards(b), _deck(phone)
    assert len(web) >= 2
    assert [r["ref"] for r in data["roles"]] == [c["ref"] for c in web]
    assert data["total"] == len(web)
    for card, role in zip(web, data["roles"]):
        assert role["ref"] == deck_ui.ref(role["key"]) and role["key"] == card["key"]
        assert (role["title"], role["score"], role["verdict_label"]) == (card["title"], card["score"], card["verdict_label"])
        assert role["meta"] == card["meta"] and role["what"] == card["what"]
        assert role["chips"] == card["chips"]
        assert [(r["label"], f"{r['points_text']} de {r['max_text']}") for r in role["criteria"]["rows"]] == card["rows"]
        t = role["thresholds"]
        assert card["ruler"].endswith(f"considerar desde {t['consider']:g}, postular desde {t['apply']:g}")
    assert data["wait_ms"] == deck_ui.WAIT_MS


def test_the_json_deck_carries_the_weeks_sentence_and_no_counters(running):
    _, phone = _paired(running)
    data = _deck(phone)
    assert data["week"].startswith(("Vas bien.", "Esta semana", "Semana tranquila"))
    assert set(data) == {"week", "csrf", "wait_ms", "total", "roles"}  # no streaks, counts of decisions or percentages


def test_only_a_paired_phone_session_opens_it(running):
    b, _ = _paired(running)
    status, _, text = b.get("/telefono/decidir.json")  # the Mac's own session
    assert status == 403 and "app del teléfono" in json.loads(text)["error"]
    stranger = Phone(running.app.port)
    assert stranger.get("/telefono/decidir.json")[0] == 403 and "decidir" not in stranger.get("/telefono/decidir.json")[2]


def test_k_asks_for_one_role_and_an_unlisted_role_has_no_card(running):
    _, phone = _paired(running)
    first = _deck(phone)["roles"][0]
    one = _deck(phone, first["key"])
    assert [r["ref"] for r in one["roles"]] == [first["ref"]] and one["roles"][0] == first
    assert _deck(phone, "https://example.invalid/nobody")["roles"] == []


@pytest.mark.parametrize("rec,referral", [("APPLY", False), ("CONSIDER", False), ("CONSIDER", True), ("SKIP", False)])
def test_a_swipe_offers_postular_exactly_when_the_web_gate_does_without_a_reason(running, monkeypatch, rec, referral):
    b, phone = _paired(running)
    _force_recommendation(monkeypatch, rec, {"APPLY": 90, "CONSIDER": 62, "SKIP": 20}[rec])
    if referral:
        _confirm_referral(b, _key(running, "Senior Program Manager, Operations"))
    cards = b.get("/?carril=decidir")[2].split("<article class=deck-card")[1:]
    data = _deck(phone)["roles"]
    assert len(cards) == len(data)
    for card, role in zip(cards, data):
        form = _unfolded(card.split("<div class=deck-form>")[1].split("</article>")[0])
        web_swipe = "value=aplicar" in form and "name=motivo" not in form and "name=misma_empresa" not in form
        assert role["can_apply"] is web_swipe
        assert role["verdict"] == rec
        assert bool(role["gate"]) == (rec != "APPLY")


def test_a_company_already_applied_to_shows_its_badge_and_the_mac_asks_for_the_confirmation(running):
    b, phone = _paired(running)
    _apply_elsewhere(running, "Example Co")
    key = _key(running, "Senior Program Manager, Operations")
    role = next(r for r in _deck(phone)["roles"] if r["key"] == key)
    assert role["chips"][-1] == "Ya postulaste aquí: Earlier Role, 20 nov 2026"
    assert "Ya postulaste a Earlier Role" in role["same_warning"]
    # An entry without the person's yes is refused with the warning first (the app drops that sentence for the card's
    # own warning), and nothing is decided; the sheet's yes is the same entry plus misma_empresa "1".
    answer = _send(phone, {"r": role["ref"], "d": "aplicar", "envio": "e1"})
    refused = answer["resultados"][0]
    assert refused["ok"] is False and refused["mensaje"].startswith(role["same_warning"])
    assert key in {r["key"] for r in _deck(phone)["roles"]}
    yes = _send(phone, {"r": role["ref"], "d": "aplicar", "envio": "e2", "misma_empresa": "1"})["resultados"][0]
    assert yes["ok"] is True
    assert key not in {r["key"] for r in _deck(phone)["roles"]}


def test_the_chips_the_web_draws_as_warnings_are_the_ones_the_app_draws_as_warnings(running):
    """Intent: the iPhone deck draws a posting that may be closed («Puede estar cerrada») in the warning colours the
    web uses. The route names as warnings exactly the chips the web deck draws as warnings."""
    b, phone = _paired(running)
    _apply_elsewhere(running, "Example Co")
    key = _key(running, "Senior Program Manager, Operations")
    con = sqlite3.connect(running.db)
    con.execute("UPDATE discovered SET posted_at = '2026-10-16' WHERE key = ?", (key,))  # 40 days before the search's day
    con.commit()
    con.close()
    web, data = _web_cards(b), _deck(phone)
    assert [r["warn_chips"] for r in data["roles"]] == [c["warn_chips"] for c in web]
    role = next(r for r in data["roles"] if r["key"] == key)
    assert role["warn_chips"] == ["Puede estar cerrada: publicada hace 40 días", role["chips"][-1]]  # and the company's badge
    assert all(r["warn_chips"] == [] for r in data["roles"] if r["key"] != key)


def _send(phone, *entries):
    """The app's request: the session's token and the decisions as one lote, asking for JSON, with no Origin."""
    token = _deck(phone)["csrf"]
    status, headers, text = phone.req("POST", "/disposicion", form={"csrf": token, "lote": json.dumps(entries)},
                                      headers=JSON)
    assert status == 200 and headers["Content-Type"] == "application/json; charset=utf-8"
    return json.loads(text)


def test_decisions_go_as_the_existing_ordered_lote_and_an_envio_is_decided_once(running):
    _, phone = _paired(running)
    first, second = _deck(phone)["roles"][:2]
    batch = [{"r": first["ref"], "d": "descartar", "envio": "a"}, {"r": second["ref"], "d": "despues", "envio": "b"}]
    answer = _send(phone, *batch)
    assert [r["ok"] for r in answer["resultados"]] == [True, True]
    assert _send(phone, *batch) == answer  # the same envio ids: the first answers, nothing is decided twice
    assert {first["key"], second["key"]}.isdisjoint(r["key"] for r in _deck(phone)["roles"])


def test_the_apps_fixture_has_the_fields_the_route_gives(running):
    """The iPhone app's unit tests decode this file (ios/HunterCore/Tests/HunterCoreTests/Fixtures/deck.json): a field
    the route adds, drops or renames must reach the app's decoder in the same change."""
    import pathlib
    fixture = json.loads((pathlib.Path(__file__).resolve().parents[1] / "ios/HunterCore/Tests/HunterCoreTests/Fixtures/deck.json")
                         .read_text(encoding="utf-8"))
    _, phone = _paired(running)
    data = _deck(phone)
    assert set(data) == set(fixture)
    mine, theirs = data["roles"][0], fixture["roles"][0]
    assert set(mine) == set(theirs) and set(mine["criteria"]) == set(theirs["criteria"])
    assert set(mine["criteria"]["rows"][0]) == set(theirs["criteria"]["rows"][0])
    assert set(mine["thresholds"]) == set(theirs["thresholds"])
    assert {type(v).__name__ for v in mine["criteria"]["rows"][0].values()} == {type(v).__name__ for v in theirs["criteria"]["rows"][0].values()}
