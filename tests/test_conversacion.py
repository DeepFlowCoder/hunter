"""Intent (approved plan «Hunter como usuario», part conversacion): the home is a conversation with Proceso,
Historial and Biblioteca as views; at most three decision cards at a time; no pending counters; the composer
understands a few phrases by local rules and offers the reviewed copilot for the rest; nothing typed is stored.
The approved redesign of the screen adds: one status sentence, the figures in the panel, four shortcuts over the
field with the short placeholder «Escríbele a Hunter», and «abrir» followed by a role's words lists those roles."""
import re

import pytest

from tooling import conversacion, providers, workflow
from tests.test_app import _db, _force_recommendation, _key, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

ROLES = [{"key": "a", "company": "Acme Corp", "title": "Analista de datos"},
         {"key": "b", "company": "Globex", "title": "Program Manager"},
         {"key": "c", "company": "Initech", "title": "Gerente de programas de datos"}]


@pytest.mark.parametrize("typed,kind", [
    ("¿Cómo voy?", "how"), ("cómo va mi búsqueda", "how"), ("¿Qué sigue?", "next"), ("qué hago hoy", "next"),
    ("buscar Acme", "search"), ("Busca el puesto de datos", "search"), ("abrir Historial", "open"),
    ("ir a la Biblioteca", "open"), ("Proceso", "open"), ("abre mapa", "open"),
    ("¿Qué piensas de mi semana?", "other"), ("abrir la nevera", "other"), ("", "empty")])
def test_local_rules_read_these_phrases_and_leave_the_rest_to_the_copilot(typed, kind):
    assert conversacion.interpret(typed)["kind"] == kind


def test_opening_a_view_names_its_route_and_whether_it_fits_beside_the_conversation():
    assert conversacion.interpret("abrir Historial") == {"kind": "open", "text": "abrir Historial", "label": "Historial",
                                                         "route": "/historial", "panel": True}
    assert conversacion.interpret("abre En curso")["route"] == "/proceso" and not conversacion.interpret("abre En curso")["panel"]


def test_opening_what_is_no_view_keeps_its_words_so_the_roles_they_name_can_be_listed():
    assert conversacion.interpret("Abrir la Senior Program") == {"kind": "other", "text": "Abrir la Senior Program",
                                                                 "what": "senior program"}
    assert "what" not in conversacion.interpret("¿Qué piensas de mi semana?")


def test_a_search_needs_every_word_in_the_company_or_title_and_ignores_accents():
    found, total = conversacion.find_roles(ROLES, "gerente DATOS")
    assert [r["key"] for r in found] == ["c"] and total == 1
    assert conversacion.find_roles(ROLES, "analísta")[1] == 1 and conversacion.find_roles(ROLES, "zzz") == ([], 0)
    assert conversacion.find_roles(ROLES, "datos", limit=1)[1] == 2  # the total counts what the list cut


def test_the_timeline_lists_decisions_events_and_debriefs_newest_first_without_the_apps_own_moves():
    decisions = [{"key": "a", "day": "2026-11-10", "choice": "To Apply", "reason": ""},
                 {"key": "b", "day": "2026-11-12", "choice": "Skipped", "reason": "sueldo"}]
    hist = [{"key": "a", "status": "To Apply", "snapshot_date": "2026-11-10", "op": "app-decision", "company": "Acme Corp", "title": "Analista"},
            {"key": "a", "status": "Applied", "snapshot_date": "2026-11-11", "op": "app-decide", "company": "Acme Corp", "title": "Analista"},
            {"key": "b", "status": "", "snapshot_date": "2026-11-09", "op": "discover", "company": "Globex", "title": "Program Manager"},
            {"key": "c", "status": "Ghosted", "snapshot_date": "2026-11-13", "op": "app-auto-close-30d", "company": "Initech", "title": "x"}]
    out = conversacion.timeline(decisions, hist, [{"key": "a", "saved_on": "2026-11-14"}], ROLES)
    assert [(e["day"], e["kind"]) for e in out] == [("2026-11-14", "debrief"), ("2026-11-12", "decision"),
                                                      ("2026-11-11", "event"), ("2026-11-10", "decision")]
    assert out[1]["text"] == "Descartar · Globex · Program Manager (sueldo)" and out[2]["text"].startswith("Postulada · Acme Corp")


def test_the_timeline_also_lists_a_dated_pause_handled_mail_follow_ups_and_the_import():
    """Intent (part tarjetas-de-decision): what the person chose on a card stays in Historial."""
    decisions = [{"key": "a", "day": "2026-11-10", "choice": "Hold", "reason": ""},
                 {"key": "b", "day": "2026-11-10", "choice": "Hold", "reason": ""}]
    hist = [{"key": "a", "status": "Hold", "snapshot_date": "2026-11-10", "op": "app-decision", "due_on": "2026-11-20"},
            {"key": "b", "status": "Hold", "snapshot_date": "2026-11-10", "op": "app-decision", "due_on": None}]
    mails = [{"id": "1", "company": "Initech", "kind": "reply", "at": "2026-11-11", "key": "c", "handled": "2026-11-12", "how": "answered"},
             {"id": "2", "company": "Initech", "kind": "reply", "at": "2026-11-09", "key": "c", "handled": "2026-11-12", "how": "earlier"},
             {"id": "3", "company": "Globex", "kind": "rejection", "at": "2026-11-12", "key": "b", "handled": "2026-11-13", "how": "closed"},
             {"id": "4", "company": "Acme Corp", "kind": "reply", "at": "2026-11-13", "key": "a"}]
    receipts = [{"key": "c", "kind": "followup", "sent_on": "2026-11-14"}, {"key": "a", "kind": "referral", "sent_on": "2026-11-14"}]
    out = conversacion.timeline(decisions, hist, [], ROLES, mails, receipts, {"imported_on": "2026-11-09", "done_on": "2026-11-15"})
    assert [(e["day"], e["kind"], e["text"]) for e in out] == [
        ("2026-11-15", "setup", "Lo que faltaba en esta Mac, listo"),
        ("2026-11-14", "message", "Seguimiento enviado · Initech · Gerente de programas de datos"),
        ("2026-11-13", "mail", "Rechazo cerrado · Globex · Program Manager"),
        ("2026-11-12", "mail", "Correo respondido · Initech · Gerente de programas de datos"),
        ("2026-11-10", "decision", "Verla el 20 nov 2026 · Acme Corp · Analista de datos"),
        ("2026-11-10", "decision", "Verla en 7 días · Globex · Program Manager"),
        ("2026-11-09", "setup", "Datos importados en esta Mac")]


def test_the_persons_messages_say_each_choice_once_in_the_order_it_was_made():
    """Intent (part tarjetas-de-decision): the choice on a card stays as the person's own message."""
    decisions = [{"key": "a", "day": "2026-11-10", "choice": "To Apply", "reason": ""},
                 {"key": "b", "day": "2026-11-11", "choice": "Hold", "reason": ""},
                 {"key": "c", "day": "2026-11-12", "choice": "Skipped", "reason": "sueldo"},
                 {"key": "d", "day": "2026-11-12", "choice": "Hold", "reason": ""}]
    hist = [{"key": "a", "status": "To Apply", "snapshot_date": "2026-11-10", "op": "app-decision"},
            {"key": "b", "status": "Hold", "snapshot_date": "2026-11-11", "op": "app-decision", "due_on": "2026-11-20"},
            {"key": "d", "status": "Hold", "snapshot_date": "2026-11-12", "op": "app-decision"},
            {"key": "a", "status": "Applied", "snapshot_date": "2026-11-13", "op": "app-stage"},
            {"key": "a", "status": "Phone Screen", "snapshot_date": "2026-11-14", "op": "app-stage"},
            {"key": "e", "status": "Rejected", "snapshot_date": "2026-11-14", "op": "mail-reply"},  # the mail moved it, not the person
            {"key": "g", "status": "Withdrawn", "snapshot_date": "2026-11-15", "op": "app-stage"}]
    mails = [{"id": "1", "key": "f", "handled": "2026-11-15", "how": "answered"},
             {"id": "2", "key": "f", "handled": "2026-11-15", "how": "earlier"},
             {"id": "3", "key": "g", "handled": "2026-11-15", "how": "closed"}]  # the same tap closed the role: said once
    receipts = [{"key": "h", "kind": "followup", "sent_on": "2026-11-16"}, {"key": "a", "kind": "referral", "sent_on": "2026-11-16"}]
    imported = {"imported_on": "2026-11-09", "done_on": "2026-11-17"}
    out = conversacion.messages(decisions, hist, mails, receipts, imported, limit=20)
    assert [(m["day"], m["key"], m["before"], m["after"]) for m in out] == [
        ("2026-11-09", "", "Importé mis datos", ""),
        ("2026-11-10", "a", "Decidí postular a ", ""),
        ("2026-11-11", "b", "Dejé ", " para el 20 nov 2026"),
        ("2026-11-12", "c", "Descarté ", " (sueldo)"),
        ("2026-11-12", "d", "Dejé ", " para dentro de 7 días"),
        ("2026-11-13", "a", "Postulé a ", ""),
        ("2026-11-14", "a", "Pasé ", " a Primera llamada"),
        ("2026-11-15", "g", "Cerré ", ""),
        ("2026-11-15", "f", "Ya respondí a ", ""),
        ("2026-11-16", "h", "Di seguimiento a ", ""),
        ("2026-11-17", "", "Ya puse lo que faltaba en esta Mac", "")]
    assert [m["before"] for m in conversacion.messages(decisions, hist, mails, receipts, imported)] == [
        "Pasé ", "Cerré ", "Ya respondí a ", "Di seguimiento a ", "Ya puse lo que faltaba en esta Mac"]


def test_the_home_opens_with_how_the_search_goes_and_first_calls_with_no_counters_and_no_model(running, monkeypatch):
    monkeypatch.setattr(providers, "call", lambda *a, **kw: pytest.fail("a view called a model"))
    page = running.browser.get("/")[2]
    assert "<h1 class=visually-hidden>Conversación</h1>" in page and "Llegan a primera llamada por tipo de puesto" in page
    assert page.count("<p class=voice>") == 1  # how the search goes, in one sentence
    assert "Muéstrame más" not in page and "<span class=plabel>" not in page and "<aside class=panel" in page
    for path in ("/proceso", "/historial", "/?panel=historial", "/?panel=biblioteca"):
        assert running.browser.get(path)[0] == 200, path


def test_past_decisions_read_as_the_persons_own_messages(running):
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", "2026-11-17")
    page = running.browser.get("/")[2]
    assert '<div class="say me"><p>Decidí postular a <a href=' in page and "Example Co" in page.split('class="say me"')[1]


def test_decision_cards_come_three_at_a_time_with_a_way_to_see_more(running, monkeypatch):
    _force_recommendation(monkeypatch, "APPLY", 90.0)  # the six recorded roles with a description, plus the search reminder
    page = running.browser.get("/")[2]
    assert page.count("data-card=") == 3 and '<a class=btn href="/?cartas=6">Muéstrame más</a>' in page
    page = running.browser.get("/?cartas=6")[2]
    assert page.count("data-card=") == 6 and '<a class=btn href="/?cartas=9">Muéstrame más</a>' in page
    page = running.browser.get("/?cartas=9")[2]
    assert page.count("data-card=") == 7 and "Muéstrame más" not in page


def test_typed_lines_are_answered_locally_and_nothing_typed_is_kept(running):
    b = running.browser
    how = b.post("/conversacion", {"csrf": b.csrf(), "texto": "¿Cómo voy?", "panel": "proceso"})[2]
    assert '<div class="say me"><p>¿Cómo voy?</p></div>' in how and "Ver el Proceso" in how
    found = b.post("/conversacion", {"csrf": b.csrf(), "texto": "buscar Senior Program", "panel": "proceso"})[2]
    assert "Encontré estas:" in found and "Senior Program Manager, Operations" in found
    assert "buscar Senior Program" not in repr(running.app.sessions)
    miss = b.post("/conversacion", {"csrf": b.csrf(), "texto": "buscar zzzz", "panel": "proceso"})[2]
    assert "No encuentro «zzzz»" in miss
    status, headers, _ = b.post("/conversacion", {"csrf": b.csrf(), "texto": "abrir historial", "panel": "proceso"})
    assert (status, headers["Location"]) == (303, "/?panel=historial")
    assert b.post("/conversacion", {"csrf": b.csrf(), "texto": "abrir ajustes"})[1]["Location"] == "/ajustes"
    assert "buscar Senior Program" not in b.get("/")[2]


def test_the_composer_has_four_shortcuts_and_a_short_placeholder(running):
    b = running.browser
    composer = b.get("/")[2].split("<div class=composer>")[1].split("</section>")[0]
    shortcuts, field = composer.split("</form>")[:2]
    # two send their phrase as it is; the other two start a line in the field for the person to finish
    assert re.findall(r"<button ([^>]+)>([^<]+)</button>", shortcuts) == [
        ('name=texto value="¿Cómo voy?"', "¿Cómo voy?"), ('name=texto value="¿Qué sigue?"', "¿Qué sigue?"),
        ('type=button data-fill="buscar "', "Buscar una empresa"), ('type=button data-fill="abrir "', "Abrir una vacante")]
    assert 'placeholder="Escríbele a Hunter"' in field and "<button>Enviar</button>" in field
    assert "id=escribe" in field and "id=escribe" not in shortcuts  # Enter in the field never sends a shortcut
    sent = b.post("/conversacion", {"csrf": b.csrf(), "texto": "¿Qué sigue?", "panel": "proceso"})[2]
    assert '<div class="say me"><p>¿Qué sigue?</p></div>' in sent
    # «abrir » finished with a role's words lists the roles they name; one that names nothing offers the copilot
    found = b.post("/conversacion", {"csrf": b.csrf(), "texto": "abrir Senior Program", "panel": "proceso"})[2]
    reply = re.search(r"<div class=reply\b[^>]*>(.*?)</div>", found, re.S)[1]
    assert "<p>Encontré estas:</p>" in reply and ">Example Co · Senior Program Manager, Operations</a>" in reply
    assert reply.count("<li>") == 1 and "copiloto" not in reply
    miss = b.post("/conversacion", {"csrf": b.csrf(), "texto": "abrir la nevera", "panel": "proceso"})[2]
    assert "«abrir» una vista o una vacante" in miss and "Preguntarle a Tu copiloto" in miss


def test_what_local_rules_do_not_read_offers_the_tab_with_the_line_written_and_sends_nothing(running, monkeypatch):
    monkeypatch.setattr(providers, "call", lambda *a, **kw: pytest.fail("typing must not call a model"))
    monkeypatch.setattr(providers, "call_tools", lambda *a, **kw: pytest.fail("typing must not call a model"))
    b = running.browser
    page = b.post("/conversacion", {"csrf": b.csrf(), "texto": "¿Qué piensas de mi semana?", "panel": "proceso"})[2]
    assert "Preguntarle a Tu copiloto" in page and "action=/copiloto/borrador" in page and "/copiloto/revisar" not in page


def test_proceso_and_historial_each_hold_their_views_and_old_routes_live_inside_them(running):
    b = running.browser
    page = b.get("/proceso")[2]
    assert 'href="/decidir"' in page
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", "2026-11-17")
    workflow.transition(key, "Applied", "To Apply", "2026-11-18")
    assert "href=/embudo" in b.get("/proceso")[2]
    for old, moment in (("/decidir", "/proceso"), ("/embudo", "/historial")):
        assert f'aria-current=page href="{moment}"' in b.get(old)[2], old
    assert '<nav class="segmented views" aria-label="Proceso">' in b.get("/decidir")[2]
    assert '<nav class="segmented views" aria-label="Historial">' in b.get("/embudo")[2]


def test_the_historial_shows_a_decision_as_a_step_in_the_roles_dated_path(running):
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", "2026-11-17")
    page = running.browser.get("/historial")[2]
    assert "<h1>Historial</h1>" in page and "<li>Decidiste postular<time>17 nov</time></li>" in page
    assert "Postular · Example Co" in running.browser.get("/?panel=historial")[2]  # the timeline stays beside the conversation
