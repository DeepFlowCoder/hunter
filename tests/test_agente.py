"""Tu copiloto's lookups, caps and answer check (approved plan: hunter-copiloto-pestana; Vision: closed lookups, at most
eight per question, notes and minimum salary allowed, never emails or the names of people, the thread in memory only).
A synthetic search with planted names, emails and notes: no real data, no model."""
import os

import pytest

from tooling import agente, copiloto, second_reader as sr

NOTE = "Hablar con Marta Ibarra (marta.ibarra@ejemplo.mx) antes del viernes"
POSTING = "Buscamos analista. Escribe a reclutamiento@marfil.example o con Pedro Salas. Sueldo 70000 MXN."


def _row(key, company, title, **extra):
    return {"key": key, "company": company, "title": title, "status": "", "location": "CDMX", "notes_raw": NOTE, **extra}


class FakeSource:
    """What agente_ui.Source offers, over a synthetic search."""
    def __init__(self):
        self.a = {**_row("a", "Marfil SA", "Analista de planeación"),
                  "result": {"final_score": 82, "profile": "Analítica"}}
        self.b = _row("b", "Ónix Corp", "Gerente de datos", status="Applied")

    def names(self):
        return ["Marta Ibarra", "Pedro Salas"]

    def candidates(self):
        return [self.a]

    def why(self, res):
        return "encaja por título"

    def role(self, key):
        return (self.a, POSTING, self.a["result"]) if key == "a" else (self.b, "Texto de Ónix.", None)

    def stage(self, row):
        return "Postulada" if row.get("status") == "Applied" else "Por decidir"

    def criteria(self, res):
        return "título 20 de 25"

    def deadline(self, row):
        return "Plazo de la etapa: 2026-12-20"

    def in_progress(self):
        return [(self.b, {"age": 4})]

    def next_step(self, row, clock):
        return "esperar respuesta"

    def find(self, words):
        return [self.a, self.b], 2

    def counts(self):
        return "Postuladas: 3"

    def history(self):
        return [({"snapshot_date": "2026-12-01", "status": "Applied", "reason": "me cae mal Pedro Salas"}, self.b)]

    def profiles(self):
        return [("Analítica", {"comp": {"hard_floor": 60000, "currency": "MXN"}})]

    def profile_facts(self, p):
        return ["objetivo analista"]

    def master(self):
        return "Analista con 5 años. Contacto: [email]."

    def stories(self):
        return [{"title": "Reducción de costos", "body": "Ahorré 12 por ciento junto con Marta Ibarra."}]

    def contacts(self, company):
        return ["Directora de datos", "Reclutadora"]

    def card(self, key):
        return {"kind": "apply", "row": self.a} if key == "a" else None


def _tools(cap=agente.MAX_LOOKUPS, **rules):
    labels = copiloto.Labels()
    tools = agente.Tools(FakeSource(), labels, agente.Rules(**rules), cap=cap)
    tools.call("roles_to_decide", {})  # «vacante A» exists from the first list on
    return tools


def _everything(tools):
    for name, args in (("role", {"label": "vacante A"}), ("role", {"label": "vacante A"}), ("roles_in_progress", {}),
                       ("search_roles", {"words": "ónix"}), ("history", {}), ("search_profile", {}), ("master_cv", {}),
                       ("interview_stories", {}), ("contacts", {"company": "Marfil SA"})):
        tools.call(name, args)
    return "\n".join(r["text"] for r in tools.received)


def test_notes_and_the_minimum_salary_go_only_where_the_rule_allows_them():
    allowed = _tools(notes=True, salary=True)
    allowed.call("role", {"label": "vacante A"})
    allowed.call("search_profile", {})
    text = allowed.sent()
    assert "Tus notas: Hablar con una persona" in text and "sueldo mínimo 60000 MXN" in text
    denied = _tools(notes=False, salary=False)
    denied.call("role", {"label": "vacante A"})
    denied.call("search_profile", {})
    denied.call("history", {})
    assert "Tus notas" not in denied.sent() and "sueldo mínimo" not in denied.sent() and "me cae mal" not in denied.sent()
    assert "motivo: me cae mal" not in denied.sent() and "motivo: me cae mal una persona" in allowed.call("history", {})


def test_no_lookup_returns_an_email_or_the_name_of_a_contact():
    text = _everything(_tools(cap=99))  # past the cap so one pass can read every lookup
    for leaked in ("marta.ibarra@ejemplo.mx", "reclutamiento@marfil.example", "Marta Ibarra", "Pedro Salas"):
        assert leaked not in text
    assert "[correo omitido]" in text and "una persona" in text


def test_contacts_come_as_labels_with_their_position_and_a_visit_keeps_the_same_label():
    tools = _tools()
    first = tools.call("contacts", {"company": "Marfil SA"})
    assert first == ("Contactos en esa empresa: 2\n- persona 1 · Directora de datos\n- persona 2 · Reclutadora")
    assert tools.call("contacts", {"company": "Marfil SA"}) == first
    assert tools.labels.people["persona 1"] == "tu contacto en Marfil SA"


def test_the_ninth_lookup_of_a_question_is_refused_and_not_recorded():
    tools = _tools()  # one lookup made
    for _ in range(agente.MAX_LOOKUPS - 1):
        tools.call("counts", {})
    assert tools.count() == agente.MAX_LOOKUPS
    with pytest.raises(ValueError, match="Ya hiciste 8 consultas"):
        tools.call("counts", {})
    assert tools.count() == agente.MAX_LOOKUPS


def test_an_unknown_lookup_or_label_is_an_error_the_model_can_read():
    tools = _tools()
    with pytest.raises(ValueError, match="no existe"):
        tools.call("read_file", {"path": "/etc/passwd"})
    with pytest.raises(ValueError, match="No conozco esa etiqueta"):
        tools.call("role", {"label": "vacante Z"})


def test_a_proposal_is_a_card_the_rules_allow_or_a_listed_view_and_nothing_else():
    tools = _tools()
    tools.call("propose_decision_card", {"label": "vacante A"})
    tools.call("propose_view", {"view": "decidir"})
    assert [p["kind"] for p in tools.proposals] == ["card", "view"] and tools.proposals[1]["href"] == "/decidir"
    with pytest.raises(ValueError, match="Esa vista no existe"):
        tools.call("propose_view", {"view": "ajustes"})
    other = agente.Tools(FakeSource(), tools.labels)
    other.labels.vacancy(FakeSource().b)
    with pytest.raises(ValueError, match="no permiten una tarjeta"):
        other.call("propose_decision_card", {"label": "vacante B"})


def test_the_answer_keeps_only_figures_and_labels_that_were_in_what_left():
    tools = _tools()
    tools.call("role", {"label": "vacante A"})
    sent = "Hoy: 2026-12-14\nPREGUNTA ACTUAL\n¿Cuál?\n" + tools.sent()
    kept, dropped = copiloto.verify_free(
        "**Empieza por vacante A**, tiene 82 de 100 puntos.\n1. Prepárala hoy.\nPromete 99 de 100 en vacante A. "
        "Mira vacante Z. Entra a https://x.example para más.", sent)
    assert kept == ["Empieza por vacante A, tiene 82 de 100 puntos.", "Prepárala hoy."] and dropped == 3


def test_the_thread_lives_in_memory_for_six_turns_and_an_idle_hour_and_writes_no_file(tmp_path):
    clock = [1000.0]
    sess = {}
    thread = agente.thread_of(sess, now=lambda: clock[0])
    assert agente.thread_of(sess) is thread and not thread.full()
    thread.turns = [{"question": "q", "sentences": ["a"]}] * agente.MAX_TURNS
    assert thread.full()
    clock[0] += agente.IDLE_SECONDS - 1
    assert not thread.expired()
    clock[0] += 2
    fresh = agente.thread_of(sess, now=lambda: clock[0])
    assert fresh is not thread and fresh.turns == [] and not fresh.full()
    assert [f for f in os.listdir(sr.DIR)] == [] if sr.DIR.exists() else True  # nothing of the thread was saved


def test_the_daily_brake_counts_questions_per_day_and_the_switch_is_a_saved_setting():
    assert agente.used_today("2026-12-14") == 0 and not agente.activated()
    agente.count_question("2026-12-14")
    agente.count_question("2026-12-14")
    assert agente.used_today("2026-12-14") == 2 and agente.used_today("2026-12-15") == 0
    agente.set_activated(True)
    assert agente.activated()
    agente.set_activated(False)
    assert not agente.activated()
