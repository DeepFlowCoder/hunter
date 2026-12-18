"""Nuevas as a deck of swipeable cards.

Intent source: the request to see job opportunities as swipeable cards, and the approved plan of the deck (Nuevas as
the deck): the Nuevas tab draws the deck in the order it always
listed, Todas keeps the list, and every decision is the existing /disposicion route, which keeps every gate and
answers the deck with one short JSON. The deck's decisions travel as one ordered list (`lote`), so those still waiting
when the page closes are decided in the order chosen, each once (the ordered close the deck first left out).
"""
import html
import json
import re
import urllib.parse

from tooling import app_core, deck_ui, outreach
from tests.test_app import _confirm_referral, _db, _force_recommendation, _key, running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)
from tests.test_grouping import _apply_elsewhere

APPLY_ROLE, CONSIDER_ROLE = "Senior Program Manager, Operations", "Operations Manager"
JSON = {"Accept": "application/json"}


def _status(env, key):
    return _db(env, "SELECT status FROM opportunities WHERE key=?", (key,))[0][0] or None


def _db_write(env, sql):
    import sqlite3
    con = sqlite3.connect(env.db)
    con.execute(sql)
    con.commit()
    con.close()


def _send(env, *entries):
    """The deck's request: its decisions in the order chosen, each naming its role by the card's short ref."""
    b = env.browser
    status, hdrs, text = b.post("/disposicion", {"csrf": b.csrf(), "lote": json.dumps(entries)}, headers=JSON)
    assert status == 200 and hdrs["Content-Type"] == "application/json; charset=utf-8"  # never a redirect
    return json.loads(text)


def _decide(env, key, **form):
    """One decision sent as the deck sends it, its result beside the frame's En marcha count."""
    answer = _send(env, {"r": deck_ui.ref(key), **form})
    return {**answer["resultados"][0], "en_marcha": answer["en_marcha"]}


def _card_form(env, title):
    cards = env.browser.get("/decidir")[2].split("<article")[1:]
    card = next(c for c in cards if f"<h2 class=deck-title>{title}</h2>" in c)
    return card.split("<div class=deck-form>")[1].split("</article>")[0]


def test_nuevas_deals_the_roles_as_cards_in_the_order_of_its_old_list(running):
    page = running.browser.get("/decidir")[2]
    deck = page.split("<div class=deck ")[1].split("<script")[0]
    # the higher score first, as the list had it; each card is one role with its own gate form
    assert re.findall(r"<h2 class=deck-title>([^<]+)</h2>", deck) == [APPLY_ROLE, CONSIDER_ROLE]
    assert deck.count("<form class=btns method=post action=/disposicion>") == 2
    first = deck.split("<article")[1]
    head = first.split("<div class=deck-head>")[1].split("</div>")[0]
    assert f"<h2 class=deck-title>{APPLY_ROLE}</h2>" in head and '<span class="score a">' in head
    for part in ("class=deck-meta", "class=deck-what", "Encaja por", "Ver por qué", "class=ruler",
                 "<div class=criteria>"):
        assert part in first, part
    assert "<p class=verdict-num>" not in first
    assert first.index("class=deck-title") < first.index("class=deck-meta") < first.index("class=deck-what") < first.index("class=chips")
    assert first.index("<details class=deck-more>") < first.index("class=ruler") < first.index("<div class=criteria>")
    assert "class=deck-keys" not in page and "8 segundos" not in deck
    assert '<button type=button data-act=descartar aria-keyshortcuts=ArrowLeft><kbd aria-hidden=true>\u2190</kbd> Descartar</button>' in deck
    assert "data-undo hidden aria-keyshortcuts=z>Deshacer</button>" in deck
    assert "class=deck-recover hidden>Retomar la preparación</a>" in deck
    assert "data-row>" not in page and "racha" not in page.lower()
    assert 'aria-current=page href="/decidir?vista=nuevas">Nuevas' in page
    assert "<div class=deck id=deck data-wait=8000>" in page  # each decision waits 8 s before it is sent
    assert 'class="hint deck-touch" hidden>Desliza a la derecha para postular, a la izquierda para descartar.' in deck


def test_todas_keeps_the_list_with_its_case(running):
    page = running.browser.get("/decidir?vista=todas")[2]
    assert "data-row>" in page and "id=deck" not in page and "<article class=deck-card" not in page and '<div class="decide has-case">' in page
    assert "class=deck-notice" in page  # the case has the deck's notice without the deck itself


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
    assert (answer["ok"], answer["mensaje"]) == (False, "No pasa tu puntaje mínimo; ajusta tu perfil antes de postular. "
                                                        "Una referencia confirmada no salta los descalificadores duros.")
    assert _status(running, key) is None
    assert _decide(running, key, d="descartar")["ok"] is True  # setting it aside stays open


def test_right_on_consider_waits_for_a_confirmed_referral_and_then_for_the_one_line_reason(running, monkeypatch):
    _force_recommendation(monkeypatch, "CONSIDER", 68.0)
    key = _key(running, APPLY_ROLE)
    refused = _decide(running, key, d="aplicar", motivo="me la recomendó una colega")
    assert refused["ok"] is False and "Necesitas una referencia confirmada" in refused["mensaje"] and _status(running, key) is None
    form = _card_form(running, APPLY_ROLE)
    assert "value=aplicar" not in form and "/mensaje?k=" in form  # the card has no Postular, and offers Pedir referencia
    _confirm_referral(running.browser, key)
    form = _card_form(running, APPLY_ROLE)
    assert "value=aplicar" in form and "name=motivo" in form  # Postular needs the one-line reason now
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
    assert "Ya postulaste a Earlier Role en Example Co" in cards[1] and "name=misma_empresa" in cards[1]
    refused = _decide(running, key, d="aplicar")
    assert refused["ok"] is False and "Marca «Sí, postular también a esta» para seguir." in refused["mensaje"]
    assert _status(running, key) is None
    assert _decide(running, key, d="aplicar", misma_empresa="1")["ok"] is True
    assert _status(running, key) == "To Apply"


def test_an_unknown_role_or_decision_is_a_json_refusal(running):
    assert _decide(running, "nope", d="aplicar")["mensaje"] == "No encontré esa vacante."
    assert _decide(running, _key(running, APPLY_ROLE), d="borrar")["ok"] is False


def test_a_long_deck_stops_at_sixty_cards_and_offers_the_rest_without_a_count(running, monkeypatch):
    from tests.test_pulido_pantallas import _rows
    rows = _rows(70)
    monkeypatch.setattr(app_core, "queues", lambda *a, **k: ([dict(r) for r in rows], []))
    page = running.browser.get("/decidir")[2]
    assert page.count("<article class=deck-card") == 60
    assert 'href="/decidir?vista=nuevas">Seguir con las siguientes</a>' in page
    assert "Viste las nuevas" not in page and not re.search(r"\d+ de \d+</p>", page)


def test_a_decision_saved_before_a_later_step_failed_is_reported_plainly_and_logged(running, monkeypatch):
    from tooling import applications
    secret = "/".join(("", "Users", "someone", "private", "secret"))

    def broken(*args, **kwargs):
        raise OSError(secret + " [Errno 2] sin espacio")
    monkeypatch.setattr(applications, "prepare", broken)
    key = _key(running, APPLY_ROLE)
    answer = _decide(running, key, d="aplicar")
    assert answer["ok"] is True and answer["aviso"] is True
    assert answer["mensaje"] == (f"Postulación guardada: Example Co — {APPLY_ROLE}. No pude preparar la carpeta; "
                                  "ábrela para intentarlo otra vez.")
    assert secret not in answer["mensaje"] and "sin espacio" not in answer["mensaje"]
    log = (running.tmp_path / "search-errors.log").read_text(encoding="utf-8")
    assert "sin espacio" in log and "[POST /disposicion]" in log
    assert _status(running, key) == "To Apply"  # offering the role again would be refused as already decided


def test_a_valueerror_after_a_saved_apply_keeps_its_words_and_is_not_logged(running, monkeypatch):
    from tooling import applications

    def broken(*args, **kwargs):
        raise ValueError("La variante de CV no es válida; revisa el perfil.")
    monkeypatch.setattr(applications, "prepare", broken)
    key = _key(running, APPLY_ROLE)
    answer = _decide(running, key, d="aplicar")
    assert answer["ok"] is True and answer["aviso"] is True
    assert answer["mensaje"] == f"Postulación guardada: Example Co — {APPLY_ROLE}. La variante de CV no es válida; revisa el perfil."
    log = running.tmp_path / "search-errors.log"
    assert not log.exists() or "La variante de CV" not in log.read_text(encoding="utf-8")
    assert _status(running, key) == "To Apply"


def test_the_gate_sentence_names_the_cause_the_verdict_has(running, monkeypatch):
    from tooling import cards_html
    base = {"recommendation": "CONSIDER", "deltas": []}
    row = {"result": base}
    assert "porque este puntaje está por debajo del umbral" in cards_html.gate_sentence(row)
    related = {"result": {**base, "deltas": [{"name": "adjacent_lane_cap", "points": 0.0}]}}
    assert "porque tu perfil lo lista como puesto afín" in cards_html.gate_sentence(related)
    assert "por debajo" not in cards_html.gate_sentence({**related, "ref_state": "confirmed"})


def test_the_deck_card_leads_with_the_posting_and_keeps_the_ruler_inside_ver_por_que(running):
    from tooling import cards_html
    key = _key(running, APPLY_ROLE)
    jd_path = app_core.find_row(key, running.targets)["jd_path"]
    body = ("Own the operations roadmap for the region and lead the weekly planning cycle with sales and finance. "
            "Build forecasts that hold and coach a team of program managers across three markets. " + "More detail. " * 30)
    with open(jd_path, "w", encoding="utf-8") as f:
        f.write("# Senior Program Manager, Operations — Example Co\n\n- **Location:** Remote - Mexico\n"
                "- **Workplace:** hybrid\n"
                "- **Compensation (published):** USD 120,000 - USD 140,000 per year\n\n---\n\n" + body)
    _db_write(running, "UPDATE opportunities SET type='hybrid', location='Remote - Mexico' WHERE key="
                       "'" + key.replace("'", "''") + "'")
    page = running.browser.get("/decidir")[2]
    card = next(c for c in page.split("<article")[1:] if f"<h2 class=deck-title>{APPLY_ROLE}</h2>" in c)
    head = card.split("<div class=deck-head>")[1].split("</div>")[0]
    assert f"<h2 class=deck-title>{APPLY_ROLE}</h2><span class=\"score " in head
    assert "<p class=deck-meta>Example Co · Remote - Mexico<br>Híbrido · USD 120,000 - USD 140,000 per year</p>" in card
    assert "<p class=deck-what>Own the operations roadmap for the region" in card
    snippet = card.split("<p class=deck-what>")[1].split("</p>")[0]
    assert len(snippet) <= 241 and snippet.endswith(("…", "."))
    assert "class=ruler" in card.split("<details class=deck-more>")[1]
    # only what the posting gives: a remote posting without a place or pay shows just the modality
    meta, what = cards_html.posting_meta(
        {"company": "Acme", "location": "", "type": ""},
        "# T\n\n- **Location:** not published\n- **Workplace:** remote\n"
        "- **Compensation (published):** not published\n\n---\n\nDo the thing. ")
    assert (meta, what) == ("Acme · Remoto", "Do the thing.")
    # the location's own «remote» is not a second modality beside the place it already names
    meta, _ = cards_html.posting_meta({"company": "Acme", "location": "Mexico (remote)", "type": ""},
                                      "# T\n\n- **Location:** Mexico (remote)\n\n---\n\nDo the thing. ")
    assert meta == "Acme · Mexico (remote)"
    # pay is the published field, else one body amount facts reads as salary, never several mentions
    meta, _ = cards_html.posting_meta({"company": "Acme", "location": "", "type": ""},
                                      "# T\n\n- **Compensation (published):** not published\n\n---\n\n"
                                      "Pay: USD 120000-140000 per year. ")
    assert meta == "Acme · 120000 a 140000 USD al año"
    meta, _ = cards_html.posting_meta({"company": "Acme", "location": "", "type": ""},
                                      "# T\n\n- **Compensation (published):** not published\n\n---\n\n"
                                      "Base USD 120000-140000 per year plus a USD 10000 bonus. ")
    assert meta == "Acme"


def test_the_case_and_the_role_page_share_the_decks_gate_and_notice(running):
    key = _key(running, APPLY_ROLE)
    k = urllib.parse.quote(key, safe="")
    case = running.browser.get(f"/decidir?vista=todas&caso={k}")[2]
    section = case.split("<section class=case id=caso")[1].split("</section>")[0]
    assert f'data-disp data-k="{key}"' in section and f'data-ref="{deck_ui.ref(key)}"' in section
    assert "data-wait=8000" in section
    assert "class=deck-notice" in section and "¿Por qué? (opcional)" in section and "name=razon" not in section
    assert "aria-keyshortcuts=z" not in section  # only the deck handles Z
    assert 'name=d value=descartar formnovalidate>Descartar</button>' in section
    vacancy = running.browser.get(f"/vacante?k={k}")[2]
    step = vacancy.split("<section class=box data-disp data-k=")[1].split("</section>")[0]
    assert f'data-ref="{deck_ui.ref(key)}"' in step and "class=deck-notice" in step and "name=razon" not in step
    assert "<b>Descalificadores:</b>" not in step  # the gate is the case's, not a second copy of it
    assert "aria-keyshortcuts=z" not in step


def test_a_link_to_one_roles_case_opens_todas_where_the_case_lives(running):
    key = _key(running, APPLY_ROLE)
    page = running.browser.get(f"/decidir?caso={urllib.parse.quote(key, safe='')}")[2]
    assert "id=deck" not in page and "id=caso-t" in page
    assert "id=deck" in running.browser.get("/decidir")[2]


def test_the_end_of_the_deck_shows_without_javascript_only_when_no_card_is_left(running):
    page = running.browser.get("/decidir")[2]
    assert "class=\"deck-end\"" in page and "deck-end on" not in page
    for role in (APPLY_ROLE, CONSIDER_ROLE):
        assert _decide(running, _key(running, role), d="despues")["ok"] is True
    page = running.browser.get("/decidir")[2]
    assert "deck-end on" in page and "Ver todas" in page


def test_a_resend_gets_the_first_answer_and_another_tabs_decision_is_never_claimed(running, monkeypatch):
    from tooling import applications
    monkeypatch.setattr(applications, "prepare", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    key = _key(running, APPLY_ROLE)
    first = _decide(running, key, d="aplicar", envio="abc")
    assert first["aviso"] is True
    assert _decide(running, key, d="aplicar", envio="abc") == first  # the answer was lost; the warning is not
    other = _decide(running, key, d="descartar", envio="other-tab", razon="sueldo")
    assert other["ok"] is False and "ya tiene una decisión" in other["mensaje"]  # a different send is not «registered»
    assert _status(running, key) == "To Apply"


def _listed_card(env, key):
    """The card Nuevas deals for a role now, as the deck re-reads it by key after a refusal; None when not listed."""
    page = env.browser.get("/decidir?vista=nuevas&k=" + urllib.parse.quote(key, safe=""))[2]
    return page.split("<article")[1].split("</article>")[0] if "<article" in page else None


def test_a_refusal_is_a_short_answer_and_its_card_is_read_by_key_from_nuevas(running, monkeypatch):
    _force_recommendation(monkeypatch, "SKIP", 0.0, ["ubicación fuera de tu lista"])
    key = _key(running, APPLY_ROLE)
    assert _listed_card(running, key) is None  # not listed: nothing to offer again
    _db_write(running, "INSERT INTO captured_roles SELECT key, '2020-01-01', 'manual' FROM opportunities")
    answer = _send(running, {"r": deck_ui.ref(key), "d": "aplicar"})
    assert set(answer) == {"resultados", "en_marcha"} and set(answer["resultados"][0]) == {"ok", "mensaje", "aviso"}
    assert answer["resultados"][0]["ok"] is False
    card = _listed_card(running, key)
    assert f"<h2 class=deck-title>{APPLY_ROLE}</h2>" in card and "No pasa tu puntaje mínimo" in card and "value=aplicar" not in card


def _frame_en_marcha(env):
    """The number the frame draws beside «En marcha» on the page the person sees."""
    page = env.browser.get("/decidir?vista=nuevas")[2]
    return int(re.search(r'<a[^>]* href="/proceso">[^<]*<span class=n>(\d+)</span>', page).group(1))


def _message_without_stage(env):
    """A role with a message of yours and no stage: `in_progress` holds it, the number beside En marcha does not count it."""
    outreach.confirm(_key(env, CONSIDER_ROLE), "referral", "", "", today="2026-11-15")
    assert len(app_core.in_progress()[1]) == app_core.en_marcha_count() + 1


def test_the_answer_carries_the_number_the_frame_draws_beside_en_marcha(running):
    _message_without_stage(running)
    before = _frame_en_marcha(running)
    answer = _decide(running, _key(running, APPLY_ROLE), d="aplicar")
    assert answer["en_marcha"] == before + 1 == _frame_en_marcha(running) and answer["aviso"] is False


def test_without_javascript_discarding_does_not_wait_for_the_same_company_box(running):
    _apply_elsewhere(running, "Example Co")
    form = _card_form(running, APPLY_ROLE)
    assert "name=misma_empresa" in form and "required" in form
    for value in ("descartar", "despues"):
        assert f"name=d value={value} formnovalidate" in form
    assert "value=aplicar formnovalidate" not in form


def test_an_envio_identifies_only_the_send_that_used_it(running):
    key = _key(running, APPLY_ROLE)
    first = _decide(running, key, d="aplicar", envio="r1")
    assert first["ok"] is True
    reused = _decide(running, key, d="descartar", envio="r1")  # same id, another decision: not a resend
    assert (reused["ok"], reused["mensaje"]) == (False, "Ese envío ya se usó para otra decisión.")
    assert _status(running, key) == "To Apply"


def test_a_refusal_for_the_same_company_leaves_a_card_that_can_confirm(running):
    _apply_elsewhere(running, "Example Co")
    answer = _decide(running, _key(running, APPLY_ROLE), d="aplicar")
    card = _listed_card(running, _key(running, APPLY_ROLE))
    assert answer["ok"] is False and "name=misma_empresa" in card
    assert "Ya postulaste a Earlier Role" in html.unescape(card)


def test_the_same_id_with_another_reason_is_not_the_send_that_was_saved(running):
    key = _key(running, APPLY_ROLE)
    assert _decide(running, key, d="descartar", envio="m1", razon="sueldo")["ok"] is True
    other = _decide(running, key, d="descartar", envio="m1", razon="nivel")
    assert other["ok"] is False  # «nivel» was never saved
    assert _db(running, "SELECT reason FROM app_decisions WHERE key=?", (key,))[0][0] == "sueldo"


def test_a_replayed_refusal_stores_no_card_so_the_role_is_read_again(running, monkeypatch):
    _force_recommendation(monkeypatch, "SKIP", 0.0)
    _db_write(running, "INSERT INTO captured_roles SELECT key, '2020-01-01', 'manual' FROM opportunities")
    key = _key(running, APPLY_ROLE)
    first = _decide(running, key, d="aplicar", envio="x1")
    assert first["ok"] is False and "name=d value=descartar" in _listed_card(running, key)
    assert _decide(running, key, d="descartar")["ok"] is True  # another screen decided it meanwhile
    again = _send(running, {"r": deck_ui.ref(key), "d": "aplicar", "envio": "x1"})["resultados"][0]
    assert set(again) == {"ok", "mensaje", "aviso"}  # the replay itself carries no stored card
    assert again["ok"] is False and again["mensaje"] == first["mensaje"] and _listed_card(running, key) is None


def test_a_replayed_answer_counts_en_marcha_now_not_as_it_was(running):
    _message_without_stage(running)
    key = _key(running, APPLY_ROLE)
    first = _decide(running, key, d="aplicar", envio="c1")
    _apply_elsewhere(running, "DemoOrg")  # another screen puts one more role in En marcha meanwhile
    now = _frame_en_marcha(running)
    assert now == first["en_marcha"] + 1
    assert _decide(running, key, d="aplicar", envio="c1")["en_marcha"] == now


def test_a_request_names_its_role_by_the_card_ref_and_the_same_send_met_twice_is_decided_once(running):
    key = _key(running, APPLY_ROLE)
    assert f'data-ref="{deck_ui.ref(key)}"' in running.browser.get("/decidir")[2]

    def send(ref, envio, **extra):
        return _send(running, {"r": ref, "d": "descartar", "envio": envio, **extra})["resultados"][0]
    saved = send(deck_ui.ref(key), "r1")  # no reason field at all
    assert saved["ok"] is True and _status(running, key) == "Skipped"
    # the same send met again with the reason present but empty is that send, not another decision
    assert send(deck_ui.ref(key), "r1", razon="")["mensaje"] == saved["mensaje"]
    assert send("0" * 16, "r2")["ok"] is False  # a ref no role has decides nothing


def test_a_card_is_asked_for_by_key_wherever_it_sits_in_the_deck(running, monkeypatch):
    monkeypatch.setattr(deck_ui, "MAX_CARDS", 1)
    last = _key(running, CONSIDER_ROLE)
    assert f"<h2 class=deck-title>{CONSIDER_ROLE}</h2>" not in running.browser.get("/decidir")[2]  # past the deck's length
    page = running.browser.get("/decidir?vista=nuevas&k=" + urllib.parse.quote(last, safe=""))[2]
    assert page.count("<article") == 1 and f"<h2 class=deck-title>{CONSIDER_ROLE}</h2>" in page
    assert "<article" not in running.browser.get("/decidir?vista=nuevas&k=nope")[2]  # listed no more: an empty deck


def _one_company(env, monkeypatch):
    """Both roles pass and belong to one company where nothing was applied yet, so each card was dealt without the
    same-company box: whichever is decided second meets it."""
    from tests.test_app import _force_recommendation
    _force_recommendation(monkeypatch, "APPLY", 90.0)
    _db_write(env, "UPDATE opportunities SET company = 'Example Co'")
    return _key(env, APPLY_ROLE), _key(env, CONSIDER_ROLE)


def test_a_lote_is_decided_in_the_order_chosen_so_the_first_role_of_a_company_is_the_one_prepared(running, monkeypatch):
    higher, lower = _one_company(running, monkeypatch)
    # Postular on both, the lower-scored one chosen first: the list's order wins, not the deck's or the score's
    applied, asked = _send(running, {"r": deck_ui.ref(lower), "d": "aplicar", "envio": "a"},
                           {"r": deck_ui.ref(higher), "d": "aplicar", "envio": "b"})["resultados"]
    assert applied["ok"] is True and CONSIDER_ROLE in applied["mensaje"] and _status(running, lower) == "To Apply"
    assert asked["ok"] is False and "Marca «Sí, postular también a esta»" in asked["mensaje"]
    assert _status(running, higher) is None


def test_a_lote_carrying_a_send_already_decided_answers_it_from_its_receipt_and_decides_the_rest(running, monkeypatch):
    first, second = _one_company(running, monkeypatch)
    alone = _send(running, {"r": deck_ui.ref(first), "d": "aplicar", "envio": "a"})["resultados"][0]
    # the page closed while that send was on its way, so its last request carries it again, then the next one
    again, then = _send(running, {"r": deck_ui.ref(first), "d": "aplicar", "envio": "a"},
                        {"r": deck_ui.ref(second), "d": "descartar", "envio": "b"})["resultados"]
    assert again == alone and alone["ok"] is True and then["ok"] is True
    assert (_status(running, first), _status(running, second)) == ("To Apply", "Skipped")
    for key in (first, second):
        assert _db(running, "SELECT count(*) FROM app_decisions WHERE key=?", (key,))[0][0] == 1


def test_anything_but_a_lote_of_the_decks_fields_is_refused_and_decides_nothing(running):
    b, key = running.browser, _key(running, APPLY_ROLE)
    entry = {"r": deck_ui.ref(key), "d": "descartar"}
    for lote in ("", "nope", "{}", "[]", json.dumps([entry] * (deck_ui.MAX_CARDS + 1)), json.dumps([{**entry, "k": key}]),
                 json.dumps([{**entry, "razon": 1}]), json.dumps(["descartar"])):
        status, _, _ = b.post("/disposicion", {"csrf": b.csrf(), "lote": lote}, headers=JSON)
        assert status == 400, lote[:40]
    assert _status(running, key) is None
    assert len(_send(running, *[entry] * deck_ui.MAX_CARDS)["resultados"]) == deck_ui.MAX_CARDS  # as long as a deck
    assert _status(running, key) == "Skipped"
