"""Intent (approved plan «Hunter como usuario», part tarjetas-de-decision): every decision Hunter asks for is a
card in the conversation, each button goes through the gate its own screen already has, and nothing is sent.
The choice stays as the person's message and in Historial, and the card closes.

The app tests press a card's button the way a browser does: they read the form the button sits in from the
page and post exactly its fields. Everything runs on the recorded job boards of the other app tests, a
synthetic mail-state file and fake transports: no network, no model, no real data."""
import html
import html.parser
import re
import urllib.parse

import pytest

from tooling import app_core, copiloto, decision_cards, mail_replies, phone, providers, second_reader, workflow
from tooling.decision_cards_html import card_html, day_words, title_of
from tests.test_app import Browser, TODAY, _confirm_referral, _db, _force_recommendation, _key, mac_zone, running  # noqa: F401 (fixtures)
from tests.test_discover import env  # noqa: F401 (fixture)

ROLE = "Senior Program Manager, Operations"  # at Example Co: the one recorded role over the threshold
APPLY = f"¿Postulas a {ROLE} en Example Co?"
MAIL, MAIL_2 = "19b3f0c2a1d4e5f0", "19b3f0c2a1d4e5f1"  # shaped like Gmail message ids


class _Page(html.parser.HTMLParser):
    """A page's cards (<article data-card>) with their title, text, forms and links, and every form of the page."""

    def __init__(self):
        super().__init__()
        self.cards, self.forms = [], []
        self.card = self.form = self.button = self.link = None
        self.title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "article" and "data-card" in a:
            self.card = {"kind": a["data-card"], "title": "", "text": "", "forms": [], "links": []}
            self.cards.append(self.card)
        elif tag == "h2" and self.card is not None:
            self.title = True
        elif tag == "form":
            self.form = {"action": a.get("action"), "method": a.get("method"), "fields": {}, "required": [], "buttons": [],
                         "upload": a.get("data-subida") or a.get("data-carpeta")}  # a picker posts the chosen file from the page's script
            self.forms.append(self.form)
            if self.card is not None:
                self.card["forms"].append(self.form)
        elif tag == "input" and self.form is not None and a.get("name"):
            if a.get("type") != "checkbox":  # a tick travels only when the person makes it
                self.form["fields"][a["name"]] = a.get("value", "")
            if "required" in a:
                self.form["required"].append(a["name"])
        elif tag == "button" and self.form is not None:
            self.button = {"name": a.get("name"), "value": a.get("value", ""), "label": ""}
            self.form["buttons"].append(self.button)
        elif tag == "a" and self.card is not None:
            self.link = {"href": a.get("href"), "label": "", "target": a.get("target"), "rel": a.get("rel")}
            self.card["links"].append(self.link)

    def handle_endtag(self, tag):
        if tag == "article":
            self.card = None
        elif tag == "h2":
            self.title = False
        elif tag == "form":
            self.form = None
        elif tag == "button":
            self.button = None
        elif tag == "a":
            self.link = None

    def handle_data(self, data):
        if self.card is not None:
            self.card["text"] += data
            if self.title:
                self.card["title"] += data
        if self.button is not None:
            self.button["label"] += data
        if self.link is not None:
            self.link["label"] += data


def read(page):
    parser = _Page()
    parser.feed(page)
    return parser


def cards_of(page):
    return read(page).cards


def card(page, title):
    found = [c for c in cards_of(page) if c["title"] == title]
    assert len(found) == 1, [c["title"] for c in cards_of(page)]
    return found[0]


def button(holder, label):
    """(form, button) for the one button with that label among the forms of a card or a page."""
    forms = holder["forms"] if isinstance(holder, dict) else holder.forms
    found = [(f, b) for f in forms for b in f["buttons"] if b["label"] == label]
    assert len(found) == 1, [b["label"] for f in forms for b in f["buttons"]]
    return found[0]


def press(b, holder, label, **typed):
    """What a browser sends on that click: the button's form, with what the person typed or ticked."""
    form, pressed = button(holder, label)
    fields = {**form["fields"], **typed}
    if pressed["name"]:
        fields[pressed["name"]] = pressed["value"]
    assert form["method"] == "post"
    return b.post(form["action"], fields)


def link(c, label):
    found = [a for a in c["links"] if a["label"] == label]
    assert len(found) == 1, [a["label"] for a in c["links"]]
    return found[0]


def labels(c):
    """Every button and link of a card, in reading order of each kind."""
    return [b["label"] for f in c["forms"] for b in f["buttons"]], [a["label"] for a in c["links"]]


def said(page):
    """The person's own messages on the page, as plain text."""
    return [html.unescape(re.sub(r"<[^>]+>", "", m)) for m in re.findall(r'<div class="say me"><p>(.*?)</p></div>', page)]


def status_of(env, key):
    return _db(env, "SELECT status FROM opportunities WHERE key=?", (key,))[0][0]


def k(key):
    return urllib.parse.quote(key, safe="")


def applied(env, title, day="2026-11-18"):
    key = _key(env, title)
    workflow.decide(key, "To Apply", day)
    workflow.transition(key, "Applied", "To Apply", day)
    return key


def mail(key, company, kind, at, mail_id=MAIL):
    """A mail state as mail_replies.process stores it: never a subject or a body."""
    mail_replies.save_events(mail_replies.load_events() + [{"id": mail_id, "company": company, "kind": kind, "at": at, "key": key}])


# ---- «¿Postulas a <puesto> en <empresa>?» ----

def test_postular_goes_through_the_decision_gate_opens_the_case_and_then_asks_if_it_was_sent(running):
    b = running.browser
    key = _key(running, ROLE)
    status, hdrs, _ = press(b, card(b.get("/")[2], APPLY), "Postular")
    assert (status, hdrs["Location"]) == (303, "/vacante?k=" + k(key))
    assert status_of(running, key) == "To Apply"
    assert "Postular en 3 pasos" in b.get(hdrs["Location"])[2]  # the case, with its CV and note steps
    home = b.get("/")[2]
    assert said(home) == ["Decidí postular a Example Co"]
    assert [c["title"] for c in cards_of(home) if c["kind"] in ("apply", "sent")] == [f"¿Enviaste tu postulación a {ROLE} en Example Co?"]
    sent = card(home, f"¿Enviaste tu postulación a {ROLE} en Example Co?")
    assert link(sent, "Continuar postulación")["href"] == "/vacante?k=" + k(key)
    assert press(b, sent, "Sí, la envié")[1]["Location"] == "/"
    assert status_of(running, key) == "Applied"
    home = b.get("/")[2]
    assert said(home) == ["Decidí postular a Example Co", "Postulé a Example Co"]
    assert not [c for c in cards_of(home) if c["kind"] in ("apply", "sent")]  # the card closed
    history = b.get("/?panel=historial")[2]
    assert f"Postular · Example Co · {ROLE}" in history and f"Postulada · Example Co · {ROLE}" in history


def test_a_vacancys_card_leads_with_its_score_reason_and_ruler_and_keeps_its_three_choices(running):
    """Intent (approved redesign of the Conversación): a vacancy's card shows the score, the reason, the score
    ruler with its two thresholds and Postular / Después / Descartar; the first card holds the filled button."""
    b = running.browser
    home = b.get("/")[2]
    piece = home[home.index('<article class="box dcard" data-card=apply id=carta-1 '):].split("</article>")[0]
    # the recorded role: 85 by the rules, title and level at their maximum, geography at zero
    assert '<span class="score a"><span class=visually-hidden>Postular </span>85</span>' in piece
    assert "<p class=why>Encaja por título y nivel. <span class=ojo>Ojo: geografía.</span></p>" in piece
    assert '<div class=ruler role=img aria-label="85 de 100; considerar desde 60, postular desde 75">' in piece
    assert '<i class="ruler-mark is-before" style="left:60%"><b>considerar 60</b></i>' in piece
    assert '<i class="ruler-mark is-after" style="left:75%"><b>75 postular</b></i>' in piece
    assert "Si postulas, Hunter deja listos tu CV y tu nota y te abre la página de la empresa. Tú la envías." in piece
    assert re.findall(r"<summary>([^<]+)</summary>", piece) == ["Después", "Descartar"]
    shown = card(home, APPLY)
    assert labels(shown) == (["Postular", "Guardar fecha", "Sueldo", "Ubicación", "Nivel", "Sector", "No me llama", "Otro motivo"],
                             ["Ver el detalle →"])
    # the page's first card takes the screen's one filled button; the card after it stays tinted
    screen = home.split("<main")[1].split("</main>")[0]
    assert "<button class=p>Postular</button>" in piece
    assert screen.count("class=p>") + screen.count('class="btn p"') == 1 and '<a class="btn t" href=/fuentes>' in screen
    # the whole case is one tap away: the same role, chosen in Decidir
    href = link(shown, "Ver el detalle →")["href"]
    assert href == f"/decidir?vista=todas&caso={k(_key(running, ROLE))}#caso"
    assert f"<h2 id=caso-t>{ROLE}</h2>" in b.get(href.split("#")[0])[2]


def test_despues_asks_for_a_date_and_only_a_day_within_the_pause_is_taken(running):
    b = running.browser
    key = _key(running, ROLE)
    c = card(b.get("/")[2], APPLY)
    form, _ = button(c, "Guardar fecha")
    assert form["required"] == ["vuelve"] and form["fields"]["vuelve"] == "2026-12-02"  # a week ahead is only the offer
    for refused in ("2026-11-25", "2026-11-20", "2026-12-23", "pronto"):  # today, the past, a day past the 27, not a date
        press(b, c, "Guardar fecha", vuelve=refused)
        assert status_of(running, key) == "", refused
    assert "Elige una fecha entre mañana y 27 días para volver a verla." in b.get("/")[2]
    assert press(b, c, "Guardar fecha", vuelve="2026-12-05")[1]["Location"] == "/"
    assert status_of(running, key) == "Hold"
    home = b.get("/")[2]
    assert said(home) == ["Dejé Example Co para el 5 dic 2026"] and not [c for c in cards_of(home) if c["kind"] == "apply"]
    assert "Vuelve el 5 dic" in b.get("/proceso")[2]
    assert f"Example Co ({ROLE}) vuelve el 5 dic" in b.get("/historial")[2]
    assert f"Verla el 5 dic 2026 · Example Co · {ROLE}" in b.get("/?panel=historial")[2]


def test_a_pause_dated_for_another_day_is_not_called_seven_days_afterwards(running):
    # Bug: after «Después» with a chosen day, the role page's history and the laboratory table still said «En 7 días».
    b = running.browser
    key = _key(running, ROLE)
    press(b, card(b.get("/")[2], APPLY), "Guardar fecha", vuelve="2026-12-05")
    assert "<li>25 nov 2026 · En pausa</li>" in b.get("/vacante?k=" + k(key))[2]
    second_reader.set_laboratory(True)
    assert '<td data-label="Decisión">En pausa</td>' in b.get("/comparar")[2]


@pytest.mark.parametrize("tap,reason,message", [("Sueldo", "sueldo", "Descarté Example Co (sueldo)"),
                                                ("No me llama", "no me llama", "Descarté Example Co (no me llama)"),
                                                ("Otro motivo", "", "Descarté Example Co")])
def test_descartar_takes_its_reason_in_one_tap(running, tap, reason, message):
    b = running.browser
    key = _key(running, ROLE)
    assert press(b, card(b.get("/")[2], APPLY), tap)[1]["Location"] == "/"
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("Skipped",)]
    assert _db(running, "SELECT choice, reason FROM app_decisions WHERE key=?", (key,)) == [("Skipped", reason)]
    home = b.get("/")[2]
    assert said(home) == [message] and not [c for c in cards_of(home) if c["kind"] == "apply"]
    assert f"<b>{reason.capitalize() or 'Sin motivo'}:</b> Example Co · {ROLE}" in b.get("/historial")[2]
    assert f"Descartar · Example Co · {ROLE}" + (f" ({reason})" if reason else "") in b.get("/?panel=historial")[2]


def test_a_discard_reason_outside_the_fixed_ones_is_refused(running):
    b = running.browser
    key = _key(running, ROLE)
    form, _ = button(card(b.get("/")[2], APPLY), "Sueldo")
    assert [x["label"] for x in form["buttons"]] == ["Sueldo", "Ubicación", "Nivel", "Sector", "No me llama", "Otro motivo"]
    b.post(form["action"], {**form["fields"], "razon": "porque sí"})
    assert status_of(running, key) == ""


def test_a_role_under_the_threshold_has_no_card_without_a_confirmed_referral_and_needs_its_reason_with_one(running, monkeypatch):
    _force_recommendation(monkeypatch, "CONSIDER", 65.0)
    b = running.browser
    key = _key(running, ROLE)
    home = b.get("/?cartas=30")[2]
    assert not [c for c in cards_of(home) if c["kind"] == "apply"] and "Postular" not in home
    _confirm_referral(b, key)
    shown = [c for c in cards_of(b.get("/?cartas=30")[2]) if c["kind"] == "apply"]
    assert [c["title"] for c in shown] == [APPLY]  # only the role whose referral is confirmed
    form, _ = button(shown[0], "Postular con referencia")
    assert form["required"] == ["motivo"]
    press(b, shown[0], "Postular con referencia", motivo="  ")  # past the form, the gate still asks for the reason
    assert status_of(running, key) == ""
    reason = "Me refirió una persona del equipo de operaciones"
    press(b, shown[0], "Postular con referencia", motivo=reason)
    assert status_of(running, key) == "To Apply"
    assert _db(running, "SELECT reason FROM app_decisions WHERE key=?", (key,)) == [(reason,)]


def test_a_second_role_at_the_same_company_asks_for_the_soft_confirmation(running, monkeypatch):
    _force_recommendation(monkeypatch, "APPLY", 90.0)
    b = running.browser
    first, second = _key(running, ROLE), _key(running, "Backend Engineer")
    assert _db(running, "SELECT company FROM opportunities WHERE key=?", (second,)) == [("Example Co",)]
    b.post("/disposicion", {"csrf": b.csrf(), "k": first, "d": "aplicar"})
    home = b.get("/?cartas=30")[2]
    c = card(home, "¿Postulas a Backend Engineer en Example Co?")
    assert f"Ya elegiste postular a {ROLE} en Example Co el 25 nov 2026." in c["text"]
    assert button(c, "Postular")[0]["required"] == ["misma_empresa"]
    press(b, c, "Postular")  # without the tick
    assert status_of(running, second) == ""
    press(b, c, "Postular", misma_empresa="1")
    assert status_of(running, second) == "To Apply"
    assert button(card(home, "¿Postulas a Head of Operations en DemoOrg?"), "Postular")[0]["required"] == []


# ---- «<empresa> respondió» ----

def test_a_companys_mail_is_a_card_with_its_day_and_ya_respondi_closes_it_keeping_only_states(running):
    b = running.browser
    key = applied(running, ROLE)
    mail(key, "Example Co", "reply", "2026-11-24")
    c = card(b.get("/")[2], "Example Co respondió ayer")
    assert labels(c) == (["Ya respondí"], ["Escribir respuesta", "Abrir Gmail ↗"])
    assert link(c, "Abrir Gmail ↗") == {"href": "https://mail.google.com/mail/#all/" + MAIL, "label": "Abrir Gmail ↗",
                                        "target": "_blank", "rel": "noopener noreferrer"}
    assert press(b, c, "Ya respondí")[1]["Location"] == "/"
    assert mail_replies.load_events() == [{"id": MAIL, "company": "Example Co", "kind": "reply", "at": "2026-11-24",
                                           "key": key, "handled": TODAY, "how": "answered"}]
    home = b.get("/")[2]
    assert said(home)[-1] == "Ya respondí a Example Co" and not [c for c in cards_of(home) if c["kind"] == "reply"]
    assert f"Correo respondido · Example Co · {ROLE}" in b.get("/?panel=historial")[2]


def test_escribir_respuesta_opens_the_reviewed_draft_and_confirming_it_marks_the_mail(running):
    b = running.browser
    key = applied(running, ROLE)
    mail(key, "Example Co", "invite", "2026-11-24")
    href = link(card(b.get("/")[2], "Example Co respondió ayer"), "Escribir respuesta")["href"]
    assert href == f"/mensaje?k={k(key)}&tipo=reply&correo={MAIL}&volver=/"
    status, _, page = b.get(href)
    assert status == 200 and f"gracias por su mensaje sobre {ROLE} en Example Co" in page
    assert f'data-copy-open="https://mail.google.com/mail/#all/{MAIL}"' in page  # copy, then the person's own Gmail
    assert button(read(page), "Revisar lo que se enviará")[0]["action"] == "/borrador/revisar"  # Claude's draft keeps its review
    status, hdrs, _ = press(b, read(page), "Sí, lo envié")
    assert (status, hdrs["Location"]) == (303, "/")
    assert [(e["handled"], e["how"]) for e in mail_replies.load_events()] == [(TODAY, "answered")]
    assert b.get(href)[0] == 400  # that mail no longer waits for an answer
    assert said(b.get("/")[2])[-1] == "Ya respondí a Example Co"


def test_a_forged_reply_confirmation_marks_no_rejection_and_no_other_roles_mail(running):
    b = running.browser
    key, other = applied(running, ROLE), applied(running, "Head of Operations")
    mail(key, "Example Co", "rejection", "2026-11-24")
    mail(other, "DemoOrg", "reply", "2026-11-24", MAIL_2)
    for forged in (MAIL, MAIL_2, ""):
        b.post("/mensaje/confirmar", {"csrf": b.csrf(), "k": key, "tipo": "reply", "accion": "sent", "correo": forged})
    assert not [e for e in mail_replies.load_events() if e.get("handled")]
    assert b.get(f"/mensaje?k={k(key)}&tipo=reply&correo={MAIL}")[0] == 400  # a rejection gets no reply draft


def test_an_invitation_offers_to_prepare_and_a_rejection_only_to_close_through_the_stage_gate(running):
    b = running.browser
    key, other = applied(running, ROLE), applied(running, "Head of Operations")
    mail(key, "Example Co", "invite", "2026-11-24")
    mail(other, "DemoOrg", "rejection", "2026-11-23", MAIL_2)
    home = b.get("/")[2]
    invite, rejection = card(home, "Example Co respondió ayer"), card(home, "DemoOrg respondió el lunes")
    assert labels(invite) == (["Ya respondí"], ["Preparar entrevista", "Escribir respuesta", "Abrir Gmail ↗"])
    assert link(invite, "Preparar entrevista")["href"] == "/preparar?k=" + k(key) and b.get("/preparar?k=" + k(key))[0] == 200
    assert labels(rejection) == (["Cerrar"], ["Abrir Gmail ↗"])
    close, _ = button(rejection, "Cerrar")
    answer, _ = button(invite, "Ya respondí")
    b.post(close["action"], {**close["fields"], "que": "respondido"})  # forged: a rejection is not answered
    b.post(answer["action"], {**answer["fields"], "que": "cerrar"})  # forged: an invitation is not closed
    assert not [e for e in mail_replies.load_events() if e.get("handled")]
    workflow.transition(other, "Phone Screen", "Applied", TODAY)  # the stage moved after the card was drawn
    press(b, rejection, "Cerrar")
    assert status_of(running, other) == "Phone Screen" and not [e for e in mail_replies.load_events() if e.get("handled")]
    assert press(b, card(b.get("/")[2], "DemoOrg respondió el lunes"), "Cerrar")[1]["Location"] == "/"
    assert status_of(running, other) == "Withdrawn"
    assert [(e["id"], e["how"]) for e in mail_replies.load_events() if e.get("handled")] == [(MAIL_2, "closed")]
    home = b.get("/")[2]
    assert said(home).count("Cerré DemoOrg") == 1 and "DemoOrg respondió el lunes" not in [c["title"] for c in cards_of(home)]
    assert "Rechazo cerrado · DemoOrg · Head of Operations" in b.get("/?panel=historial")[2]


# ---- «Siguiente paso» ----

def test_what_is_stuck_comes_with_its_next_step_follow_up_or_close(running, monkeypatch):
    b = running.browser
    key = applied(running, ROLE, "2026-11-09")  # ten business days ended on the 23rd
    c = card(b.get("/")[2], "Siguiente paso: Example Co lleva 16 días en Postulada")
    assert labels(c) == (["Cerrar"], ["Dar seguimiento"])
    href = link(c, "Dar seguimiento")["href"]
    assert href == f"/mensaje?k={k(key)}&tipo=followup&volver=/"
    page = b.get(href)[2]
    assert "quería dar seguimiento a mi proceso" in page
    assert press(b, read(page), "Sí, lo envié")[1]["Location"] == "/"
    home = b.get("/")[2]
    assert said(home)[-1] == "Di seguimiento a Example Co" and not [c for c in cards_of(home) if c["kind"] == "stuck"]
    assert f"Seguimiento enviado · Example Co · {ROLE}" in b.get("/?panel=historial")[2]
    monkeypatch.setattr(app_core, "_today", lambda: "2026-11-30")  # the follow-up's own five days have passed
    again = card(b.get("/")[2], "Siguiente paso: Example Co lleva 21 días en Postulada")
    assert "Diste seguimiento el 25 nov 2026 y sigue sin novedades." in again["text"]
    assert labels(again) == (["Cerrar"], ["Abrir la vacante"])
    workflow.transition(key, "Phone Screen", "Applied", "2026-11-30")
    press(b, again, "Cerrar")  # a card drawn before the stage moved
    assert status_of(running, key) == "Phone Screen"


def test_cerrar_on_a_stuck_role_archives_it_through_the_stage_gate(running):
    b = running.browser
    key = applied(running, ROLE, "2026-11-09")
    assert press(b, card(b.get("/")[2], "Siguiente paso: Example Co lleva 16 días en Postulada"), "Cerrar")[1]["Location"] == "/"
    assert status_of(running, key) == "Withdrawn"
    home = b.get("/")[2]
    assert said(home)[-1] == "Cerré Example Co" and not [c for c in cards_of(home) if c["kind"] == "stuck"]


def test_a_coming_interview_is_a_card_to_prepare_or_practice(running, mac_zone):  # noqa: F811
    b = running.browser
    key = applied(running, ROLE)
    workflow.transition(key, "Phone Screen", "Applied", "2026-11-20")
    form = dict(csrf=b.csrf(), k=key, ronda="Phone Screen", fecha="2026-11-26", hora="10:00", zona="America/Mexico_City")
    assert b.post("/preparar/agenda", form)[0] == 303
    home = b.get("/")[2]
    c = card(home, "Siguiente paso: entrevista con Example Co, mañana, 10:00")
    assert labels(c) == ([], ["Preparar entrevista", "Practicar"])
    assert [a["href"] for a in c["links"]] == ["/preparar?k=" + k(key), "/preparar?k=" + k(key) + "&vista=practicar"]
    assert [b.get(a["href"])[0] for a in c["links"]] == [200, 200]
    assert "Próxima entrevista" not in home  # the card is the interview's one place on the page


# ---- three at a time, nothing sent ----

def test_with_nothing_to_decide_hunter_says_so(running, monkeypatch):
    _force_recommendation(monkeypatch, "SKIP", 0.0)
    running.app.schedule.set_enabled(True)  # the search ran today and repeats every morning: no reminder either
    home = running.browser.get("/")[2]
    assert cards_of(home) == [] and "Nada pide tu atención ahora" in home and "Muéstrame más" not in home


def test_every_card_button_posts_to_its_own_screens_route_and_no_card_reaches_outside_this_mac(running, monkeypatch, mac_zone):  # noqa: F811
    monkeypatch.setattr(providers, "call", lambda *a, **kw: pytest.fail("a card called a model"))
    _force_recommendation(monkeypatch, "APPLY", 90.0)
    b = running.browser
    prepared, stuck, talk = _key(running, ROLE), applied(running, "Head of Operations", "2026-11-09"), applied(running, "Product Designer")
    undecided = b.get("/vacante?k=" + k(prepared))[2]
    b.post("/disposicion", {"csrf": b.csrf(), "k": prepared, "d": "aplicar"})
    workflow.transition(talk, "Phone Screen", "Applied", "2026-11-20")
    b.post("/preparar/agenda", dict(csrf=b.csrf(), k=talk, ronda="Phone Screen", fecha="2026-11-26", hora="10:00", zona="America/Mexico_City"))
    mail(_key(running, "Customer Service Representative"), "SampleCorp", "reply", "2026-11-24")
    requests = len(running.calls)
    shown = cards_of(b.get("/?cartas=30")[2])
    assert {c["kind"] for c in shown} == {"apply", "reply", "sent", "stuck", "interview", "search"}
    assert {f["action"] for c in shown for f in c["forms"]} == {"/disposicion", "/etapa", "/conversacion/correo"}
    # the role's own screen posts its decision and its stage to those same two routes
    assert "/disposicion" in {f["action"] for f in read(undecided).forms}
    assert "/etapa" in {f["action"] for f in read(b.get("/vacante?k=" + k(stuck))[2]).forms}
    outside = [a for c in shown for a in c["links"] if not a["href"].startswith("/")]
    assert [(a["href"], a["target"], a["rel"]) for a in outside] == [("https://mail.google.com/mail/#all/" + MAIL, "_blank", "noopener noreferrer")]
    assert len(running.calls) == requests  # drawing the cards asked nothing of the network


# ---- «Empecemos» (first start) ----

def test_a_first_start_lands_on_the_conversation_with_empecemos_and_crear_mi_perfil_on_the_mac_only(running):
    (running.profiles / "test.yaml").unlink()  # no profile of the person's yet
    a = running.app
    mac = Browser(a.port)
    status, hdrs, _ = mac.get(f"/entrar?t={a.mint_entry()}")
    assert (status, hdrs["Location"]) == (303, "/")
    c = cards_of(mac.get("/")[2])[0]
    assert c["title"] == "Empecemos" and "search" not in {x["kind"] for x in cards_of(mac.get("/?cartas=30")[2])}
    assert [f["upload"] for f in c["forms"]] == ["/ajustes/importar/zip", "/ajustes/importar"]  # the import flow's own two pickers
    assert link(c, "Crear mi perfil")["href"] == "/bienvenida" and mac.get("/bienvenida")[0] == 200
    assert "¿Ya usabas Hunter? Trae tus datos" in mac.get("/")[2]
    pocket = Browser(a.port)
    pocket.cookie = f"{a.cookie}={a.new_session(via='phone')}"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(phone, "allowed_hosts", lambda cfg, port: {f"127.0.0.1:{port}"})
        assert "Empecemos" not in pocket.get("/")[2]
        assert pocket.post("/conversacion/pendientes", {"csrf": a.sessions[pocket.cookie.split("=")[1]]["csrf"]})[0] == 403


# ---- which cards exist (decision_cards.build), on a synthetic search ----

DAY = "2026-12-08"


def _scored(key, company, title, score, rec, ref=""):
    return {"key": key, "company": company, "title": title, "status": "", "ref_state": ref,
            "result": {"final_score": score, "recommendation": rec, "profile": "Analítica"}}


def _role(key, company, status, since):
    return {"key": key, "company": company, "title": "Analista de datos", "status": status, "date_added": since}


def _moved(*rows):
    return [{"key": r["key"], "status": r["status"], "snapshot_date": r["date_added"], "op": "app-stage"} for r in rows]


def _ids(cards):
    return [c["id"] for c in cards]


def _build(candidates=(), rows=(), receipts=(), today=DAY, search=None, setup=None):
    rows, hist = list(rows), _moved(*rows)
    sit = copiloto.situation(list(candidates), rows, hist, today, search=search)
    return decision_cards.build(sit, rows, hist, mail_replies.load_events(), receipts, setup)


def test_only_a_role_over_the_threshold_or_one_under_it_with_a_confirmed_referral_gets_an_apply_card():
    cards = _build([_scored("a", "Marfil SA", "Analista de planeación", 82, "APPLY"),
                    _scored("c", "Jade Group", "Jefa de operaciones", 66, "CONSIDER", ref="confirmed"),
                    _scored("d", "Ámbar", "Coordinador", 66, "CONSIDER", ref="sent"),
                    _scored("e", "Cuarzo", "Vendedor", 20, "SKIP", ref="confirmed")])
    assert [(c["id"], c["referral"]) for c in cards] == [("apply:a", False), ("apply:c", True)]


def test_the_kinds_of_decision_take_turns_and_the_search_reminder_comes_last():
    waiting, preparing, late = _role("m", "Lirio", "Applied", "2026-12-04"), _role("p", "Nácar", "To Apply", "2026-12-07"), _role("l", "Cobre Norte", "Applied", "2026-11-02")
    mail("m", "Lirio", "reply", "2026-12-07")
    cards = _build([_scored("a", "Marfil SA", "Analista de planeación", 82, "APPLY"), _scored("b", "Ónix Corp", "Gerente de datos", 78, "APPLY")],
                   [waiting, preparing, late], search={"last": "2026-12-01", "daily": "on"})
    assert _ids(cards) == ["apply:a", "mail:" + MAIL, "sent:p", "apply:b", "stuck:l", "search"]


def test_a_role_in_progress_has_one_card():
    preparing = _role("p", "Nácar", "To Apply", "2026-11-01")  # weeks past its two days: still the «¿Enviaste…?» question
    answering = _role("m", "Lirio", "Applied", "2026-11-02")  # late and with a mail waiting: the mail's card
    mail("m", "Lirio", "invite", "2026-12-07")
    assert _ids(_build(rows=[preparing, answering])) == ["mail:" + MAIL, "sent:p"]


def test_a_follow_up_already_sent_waits_its_five_days_before_the_role_comes_back():
    late = _role("l", "Cobre Norte", "Applied", "2026-11-02")
    sent = [{"key": "l", "kind": "followup", "stage": "Applied", "since": "2026-11-02", "sent_on": "2026-12-07", "state": "sent"}]
    assert _build(rows=[late], receipts=sent) == []
    assert _build(rows=[late], receipts=sent, today="2026-12-11") == []
    back = _build(rows=[late], receipts=sent, today="2026-12-12")
    assert [(c["id"], c["followed"], c["follow"]) for c in back] == [("stuck:l", "2026-12-07", False)]
    assert [(c["id"], c["followed"], c["follow"]) for c in _build(rows=[late])] == [("stuck:l", "", True)]


def test_a_mail_asks_once_per_role_newest_first_for_fourteen_days_and_never_after_it_is_handled():
    rows = [_role(key, company, "Applied", "2026-11-28") for key, company in
            (("x", "Lirio"), ("y", "Nácar"), ("z", "Ópalo"), ("w", "Turquesa"))]
    mail_replies.save_events([
        {"id": "1", "company": "Lirio", "kind": "reply", "at": "2026-12-01", "key": "x"},
        {"id": "2", "company": "Lirio", "kind": "invite", "at": "2026-12-05", "key": "x"},
        {"id": "3", "company": "Nácar", "kind": "rejection", "at": "2026-12-06", "key": "y"},
        {"id": "4", "company": "Ópalo", "kind": "reply", "at": "2026-11-23", "key": "z"},  # fifteen days ago
        {"id": "5", "company": "Turquesa", "kind": "reply", "at": "2026-12-07", "key": "w", "handled": "2026-12-07", "how": "answered"},
        {"id": "6", "company": "Granate", "kind": "reply", "at": "2026-12-07", "key": ""}])  # no role of the pipeline
    cards = _build(rows=rows)
    assert [(c["id"], c["mail"]["kind"], c["draft"]) for c in cards] == [("mail:3", "rejection", False), ("mail:2", "invite", True)]


def test_an_empty_search_has_no_cards():
    assert _build() == []


def test_a_search_card_appears_when_the_last_search_is_over_two_days_old():
    # Bug: Hunter went seven days without searching and no screen said so.
    assert _build(search={"last": "2026-12-06", "daily": "on"}) == []
    found = _build(search={"last": "2026-12-01", "daily": "on"})
    assert _ids(found) == ["search"] and "hace 7 días" in found[0]["text"] and "apagada" not in found[0]["text"]
    page = card_html(found[0], "token", DAY, 1)
    assert link(card(page, "Buscar vacantes nuevas"), "Ir a Fuentes y conexiones")["href"] == "/fuentes"


def test_a_search_card_appears_when_the_daily_search_is_off_even_if_the_last_one_is_fresh():
    for state in ("off", "unloaded"):
        found = _build(search={"last": DAY, "daily": state})
        assert _ids(found) == ["search"] and "búsqueda diaria está apagada" in found[0]["text"]
    assert _build(search={"last": DAY, "daily": "on"}) == []


def test_a_search_that_ended_today_is_named_today_on_the_search_card():
    # Bug: with the daily search off, a search that ended today read «La última búsqueda terminó hace 0 días».
    found = _build(search={"last": DAY, "daily": "off"})
    assert found[0]["text"].startswith("La última búsqueda terminó hoy y la búsqueda diaria está apagada: ")


def test_set_up_cards_lead_on_a_first_start_and_after_an_import_until_it_is_closed():
    apply = [_scored("a", "Marfil SA", "Analista de planeación", 82, "APPLY")]
    assert _ids(_build(apply, setup={"bring": True, "record": {}})) == ["bring", "apply:a"]
    waiting = _build(apply, setup={"bring": False, "record": {"imported_on": "2026-12-07"}})
    assert _ids(waiting) == ["setup", "apply:a"] and waiting[0]["imported_on"] == "2026-12-07"
    assert _ids(_build(apply, setup={"bring": False, "record": {"imported_on": "2026-12-07", "done_on": "2026-12-08"}})) == ["apply:a"]


@pytest.mark.parametrize("at,words", [("2026-12-08", "hoy"), ("2026-12-07", "ayer"), ("2026-12-04", "el viernes"),
                                      ("2026-12-02", "el miércoles"), ("2026-12-01", "el 1 dic 2026")])
def test_a_mails_day_reads_as_a_person_says_it(at, words):
    assert day_words(at, DAY) == words
    assert title_of({"kind": "reply", "row": {"company": "Lirio"}, "mail": {"at": at}}, DAY) == f"Lirio respondió {words}"
