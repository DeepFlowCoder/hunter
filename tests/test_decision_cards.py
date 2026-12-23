"""Intent (approved plan for the card home, one card per opportunity): what a role in motion asks for is a card in
that role's case in En curso, each button goes through the gate its own screen already has and returns to the same
case, nothing is sent, and the card closes once answered. The set-up cards («Empecemos») sit above the lanes.

The app tests press a card's button the way a browser does: they read the form the button sits in from the
page and post exactly its fields. Everything runs on the recorded job boards of the other app tests, a
synthetic mail-state file and fake transports: no network, no model, no real data."""
import html
import html.parser
import urllib.parse

import pytest

from tooling import app_core, copiloto, decision_cards, drafting, mail_replies, phone, providers, workflow
from tooling.decision_cards_html import card_html, day_words, title_of
from tests.test_app import Browser, TODAY, _db, _key, mac_zone, running  # noqa: F401 (fixtures)
from tests.test_discover import env  # noqa: F401 (fixture)

ROLE = "Senior Program Manager, Operations"  # at Example Co: the one recorded role over the threshold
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
        elif tag in ("h2", "h3") and self.card is not None:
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
        elif tag in ("h2", "h3"):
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


def back(key):
    """Where a role's case sends the person after one of its buttons: the same case in En curso."""
    return "/?carril=curso&k=" + k(key)


def case(b, key):
    """The page of the role's case, opened from its row in En curso."""
    return b.get(back(key))[2]


# ---- «¿Enviaste tu postulación…?» ----

def test_a_role_being_prepared_asks_if_it_was_sent_and_the_answer_goes_through_the_stage_gate(running):
    b = running.browser
    key = _key(running, ROLE)
    workflow.decide(key, "To Apply", TODAY)
    page = case(b, key)
    sent = card(page, f"¿Enviaste tu postulación a {ROLE} en Example Co?")
    assert "<button class=p>Sí, la envié</button>" in page  # the role's first ask holds the screen's one filled button
    assert link(sent, "Continuar postulación")["href"] == "/vacante?k=" + k(key)
    # Inside Hunter's window the stylesheet puts «Continuar postulación» first and filled, keyed on these two classes.
    assert "acts acts-sent" in page and "btn continuar" in page
    assert press(b, sent, "Sí, la envié")[1]["Location"] == back(key)
    assert status_of(running, key) == "Applied"
    assert "Anotado: la enviaste a Example Co." in case(b, key)
    assert not [c for c in cards_of(case(b, key)) if c["kind"] == "sent"]  # the card closed


# ---- «<empresa> respondió» ----

def test_a_companys_mail_is_a_card_with_its_day_and_ya_respondi_closes_it_keeping_only_states(running):
    b = running.browser
    key = applied(running, ROLE)
    mail(key, "Example Co", "reply", "2026-11-24")
    c = card(case(b, key), "Example Co respondió ayer")
    assert labels(c) == (["Ya respondí"], ["Escribir respuesta", "Abrir Gmail ↗"])
    assert link(c, "Abrir Gmail ↗") == {"href": "https://mail.google.com/mail/#all/" + MAIL, "label": "Abrir Gmail ↗",
                                        "target": "_blank", "rel": "noopener noreferrer"}
    assert press(b, c, "Ya respondí")[1]["Location"] == back(key)
    assert mail_replies.load_events() == [{"id": MAIL, "company": "Example Co", "kind": "reply", "at": "2026-11-24",
                                           "key": key, "handled": TODAY, "how": "answered"}]
    assert not [c for c in cards_of(case(b, key)) if c["kind"] == "reply"]


def test_escribir_respuesta_opens_the_reviewed_draft_and_confirming_it_marks_the_mail(running, tmp_path):
    b = running.browser
    key = applied(running, ROLE)
    mail(key, "Example Co", "invite", "2026-11-24")
    drafting.master_path().parent.mkdir(parents=True, exist_ok=True)
    drafting.master_path().write_text("# Ana Ficticia\n- Led a team of 6 analysts across 3 regions.\n")
    (tmp_path / "cv-variants").mkdir(exist_ok=True)  # the running fixture's variant folder
    (tmp_path / "cv-variants" / "Program-Regulated.md").write_text("# Ana Ficticia\n- Led a team of 6 analysts across 3 regions.\n")
    href = link(card(case(b, key), "Example Co respondió ayer"), "Escribir respuesta")["href"]
    assert href == f"/mensaje?k={k(key)}&tipo=reply&correo={MAIL}&volver=" + urllib.parse.quote(back(key), safe="")
    status, _, page = b.get(href)
    assert status == 200 and f"gracias por su mensaje sobre {ROLE} en Example Co" in page
    assert f'data-copy-open="https://mail.google.com/mail/#all/{MAIL}"' in page  # copy, then the person's own Gmail
    review, _ = button(read(page), "Revisar lo que se enviará")  # Claude's draft keeps its review
    assert review["action"] == "/borrador/revisar" and review["fields"]["volver"] == href  # a refused one returns to this mail
    status, hdrs, _ = press(b, read(page), "Sí, lo envié")
    assert (status, hdrs["Location"]) == (303, back(key))
    assert [(e["handled"], e["how"]) for e in mail_replies.load_events()] == [(TODAY, "answered")]
    assert b.get(href)[0] == 400  # that mail no longer waits for an answer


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
    invite, rejection = card(case(b, key), "Example Co respondió ayer"), card(case(b, other), "DemoOrg respondió el lunes")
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
    assert press(b, card(case(b, other), "DemoOrg respondió el lunes"), "Cerrar")[1]["Location"] == back(other)
    assert status_of(running, other) == "Withdrawn"
    assert [(e["id"], e["how"]) for e in mail_replies.load_events() if e.get("handled")] == [(MAIL_2, "closed")]
    assert "DemoOrg respondió el lunes" not in [c["title"] for c in cards_of(b.get("/?carril=curso")[2])]


# ---- «Siguiente paso» ----

def test_what_is_stuck_comes_with_its_next_step_follow_up_or_close(running, monkeypatch):
    b = running.browser
    key = applied(running, ROLE, "2026-11-09")  # ten business days ended on the 23rd
    c = card(case(b, key), "Siguiente paso: Example Co lleva 16 días en Postulada")
    assert labels(c) == (["Cerrar"], ["Dar seguimiento"])
    href = link(c, "Dar seguimiento")["href"]
    assert href == f"/mensaje?k={k(key)}&tipo=followup&volver=" + urllib.parse.quote(back(key), safe="")
    page = b.get(href)[2]
    assert "quería dar seguimiento a mi proceso" in page
    assert press(b, read(page), "Sí, lo envié")[1]["Location"] == back(key)
    assert not [c for c in cards_of(case(b, key)) if c["kind"] == "stuck"]
    monkeypatch.setattr(app_core, "_today", lambda: "2026-11-30")  # the follow-up's own five days have passed
    again = card(case(b, key), "Siguiente paso: Example Co lleva 21 días en Postulada")
    assert "Diste seguimiento el 25 nov 2026 y sigue sin novedades." in again["text"]
    assert labels(again) == (["Cerrar"], ["Abrir la vacante"])
    workflow.transition(key, "Phone Screen", "Applied", "2026-11-30")
    press(b, again, "Cerrar")  # a card drawn before the stage moved
    assert status_of(running, key) == "Phone Screen"


def test_cerrar_on_a_stuck_role_archives_it_through_the_stage_gate(running):
    b = running.browser
    key = applied(running, ROLE, "2026-11-09")
    assert press(b, card(case(b, key), "Siguiente paso: Example Co lleva 16 días en Postulada"), "Cerrar")[1]["Location"] == back(key)
    assert status_of(running, key) == "Withdrawn"
    assert "Anotado: ya no postulas a Example Co." in b.get(back(key))[2]


def test_a_coming_interview_is_a_card_to_prepare_or_practice(running, mac_zone):  # noqa: F811
    b = running.browser
    key = applied(running, ROLE)
    workflow.transition(key, "Phone Screen", "Applied", "2026-11-20")
    form = dict(csrf=b.csrf(), k=key, ronda="Phone Screen", fecha="2026-11-26", hora="10:00", zona="America/Mexico_City")
    assert b.post("/preparar/agenda", form)[0] == 303
    c = card(case(b, key), "Siguiente paso: entrevista con Example Co, mañana, 10:00")
    assert labels(c) == ([], ["Preparar entrevista", "Practicar"])
    assert [a["href"] for a in c["links"]] == ["/preparar?k=" + k(key), "/preparar?k=" + k(key) + "&vista=practicar"]
    assert [b.get(a["href"])[0] for a in c["links"]] == [200, 200]


# ---- nothing sent ----

def test_every_card_button_posts_to_its_own_screens_route_and_no_card_reaches_outside_this_mac(running, monkeypatch, mac_zone):  # noqa: F811
    monkeypatch.setattr(providers, "call", lambda *a, **kw: pytest.fail("a card called a model"))
    b = running.browser
    prepared, stuck, talk = _key(running, ROLE), applied(running, "Head of Operations", "2026-11-09"), applied(running, "Product Designer")
    workflow.decide(prepared, "To Apply", TODAY)
    workflow.transition(talk, "Phone Screen", "Applied", "2026-11-20")
    b.post("/preparar/agenda", dict(csrf=b.csrf(), k=talk, ronda="Phone Screen", fecha="2026-11-26", hora="10:00", zona="America/Mexico_City"))
    answered = applied(running, "Customer Service Representative")
    mail(answered, "SampleCorp", "reply", "2026-11-24")
    requests = len(running.calls)
    shown = [c for key in (prepared, stuck, talk, answered) for c in cards_of(case(b, key))]
    assert {c["kind"] for c in shown} == {"reply", "sent", "stuck", "interview", "search"}  # the search reminder sits above the lane
    assert {f["action"] for c in shown for f in c["forms"]} == {"/etapa", "/conversacion/correo"}
    # the role's own screen posts its stage to that same route
    assert "/etapa" in {f["action"] for f in read(b.get("/vacante?k=" + k(stuck))[2]).forms}
    outside = [a for c in shown for a in c["links"] if not a["href"].startswith("/")]
    assert [(a["href"], a["target"], a["rel"]) for a in outside] == [("https://mail.google.com/mail/#all/" + MAIL, "_blank", "noopener noreferrer")]
    assert len(running.calls) == requests  # drawing the cards asked nothing of the network


# ---- «Empecemos» (first start) ----

def test_a_first_start_lands_on_the_home_with_empecemos_and_crear_mi_perfil_on_the_mac_only(running):
    (running.profiles / "test.yaml").unlink()  # no profile of the person's yet
    a = running.app
    mac = Browser(a.port)
    status, hdrs, _ = mac.get(f"/entrar?t={a.mint_entry()}")
    assert (status, hdrs["Location"]) == (303, "/")
    home = mac.get("/")[2]
    c = cards_of(home)[0]
    assert c["title"] == "Empecemos" and "search" not in {x["kind"] for x in cards_of(home)}
    assert [f["upload"] for f in c["forms"]] == ["/ajustes/importar/zip", "/ajustes/importar"]  # the import flow's own two pickers
    assert link(c, "Crear mi perfil")["href"] == "/bienvenida" and mac.get("/bienvenida")[0] == 200
    assert "¿Ya usabas Hunter? Trae tus datos" in home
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


def test_a_role_waiting_for_a_decision_gets_no_card_since_the_deck_deals_it():
    assert _build([_scored("a", "Marfil SA", "Analista de planeación", 82, "APPLY"),
                   _scored("c", "Jade Group", "Jefa de operaciones", 66, "CONSIDER", ref="confirmed")]) == []


def test_the_kinds_of_decision_take_turns_and_the_search_reminder_comes_last():
    waiting, preparing, late = _role("m", "Lirio", "Applied", "2026-12-04"), _role("p", "Nácar", "To Apply", "2026-12-07"), _role("l", "Cobre Norte", "Applied", "2026-11-02")
    mail("m", "Lirio", "reply", "2026-12-07")
    cards = _build(rows=[waiting, preparing, late], search={"last": "2026-12-01", "daily": "on"})
    assert _ids(cards) == ["mail:" + MAIL, "sent:p", "stuck:l", "search"]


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
    preparing = [_role("p", "Nácar", "To Apply", "2026-12-07")]
    assert _ids(_build(rows=preparing, setup={"bring": True, "record": {}})) == ["bring", "sent:p"]
    waiting = _build(rows=preparing, setup={"bring": False, "record": {"imported_on": "2026-12-07"}})
    assert _ids(waiting) == ["setup", "sent:p"] and waiting[0]["imported_on"] == "2026-12-07"
    assert _ids(_build(rows=preparing, setup={"bring": False, "record": {"imported_on": "2026-12-07", "done_on": "2026-12-08"}})) == ["sent:p"]


@pytest.mark.parametrize("at,words", [("2026-12-08", "hoy"), ("2026-12-07", "ayer"), ("2026-12-04", "el viernes"),
                                      ("2026-12-02", "el miércoles"), ("2026-12-01", "el 1 dic 2026")])
def test_a_mails_day_reads_as_a_person_says_it(at, words):
    assert day_words(at, DAY) == words
    assert title_of({"kind": "reply", "row": {"company": "Lirio"}, "mail": {"at": at}}, DAY) == f"Lirio respondió {words}"
