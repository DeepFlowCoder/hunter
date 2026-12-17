"""Tu copiloto's lookups, caps and answer check (approved plan: hunter-copiloto-pestana; Vision: closed lookups, at most
eight per question, notes and minimum salary allowed, never emails or the names of people, the thread in memory only).
A synthetic search with planted names, emails and notes: no real data, no model."""
import os
import re
import threading

import types

import pytest

from tooling import agente, copiloto, facts, second_reader as sr, vocabulario

NOTE = "Hay que hablar con Marta Ibarra (marta.ibarra@ejemplo.mx) antes del viernes"
POSTING = "Buscamos analista. Hay contacto en reclutamiento@marfil.example o con Pedro Salas. Hay sueldo de 70000 MXN."
CV = "# Renata Prueba\nrenata@ejemplo.mx\n\nAnalista de datos (2020 - 2026)\n- Tableros en SQL con Marta Ibarra.\n"
STORIES = [{"kind": "story", "title": "Cuando Pedro Salas dudó del tablero", "body": "Marta Ibarra me pidió…",
            "themes": ["datos", "conflicto"], "uses": [{"company": "Ónix Corp"}]}]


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

    def own_names(self):
        return ["Renata Prueba", "Renata", "Prueba"]

    def floor(self, p):
        return "sueldo mínimo 60000 MXN al año"

    @staticmethod
    def interview_stages():
        return {"Phone Screen"}

    def current(self, row):
        return row

    def candidates(self):
        return [self.a]

    def why(self, res, item=str):
        return "encaja por título"

    def role(self, key):
        return (self.a, self.a["result"]) if key == "a" else (self.b, None)

    def stage(self, row):
        return "Postulada" if row.get("status") == "Applied" else "Por decidir"

    def criteria(self, res, item=str):
        return "título 20 de 25"

    def deadline(self, row):
        return "Plazo de la etapa: 2026-12-20"

    def in_progress(self):
        return [(self.b, {"age": 4})]

    def next_step(self, row, clock):
        return "esperar respuesta"

    def find(self, words):
        return [self.a, self.b], 2

    def counts(self, shown=str):
        return "Postuladas: 3"

    def history(self):
        return [({"snapshot_date": "2026-12-01", "status": "Applied", "reason": "me cae mal Pedro Salas"}, self.b)]

    def profiles(self):
        return [("Analítica", {"comp": {"hard_floor": 60000, "currency": "MXN"}})]

    def profile_facts(self, p, shown=str):
        return [f"objetivo {shown('analista')}"]

    def contacts(self, company):
        return [{"name": "Marta Ibarra", "position": "Directora de datos"}, {"name": "Pedro Salas", "position": "Reclutadora"}]

    def posting(self, row):
        return POSTING if row["key"] == "a" else ""

    def notes(self, row):
        return row.get("notes_raw") or ""

    def reason(self, key, day, choice):
        return {("b", "Applied"): "me cae mal Pedro Salas"}.get((key, choice), "")

    def master_cv(self):
        return CV

    def bank(self):
        return STORIES

    def card(self, key):
        return {"kind": "apply", "row": self.a} if key == "a" else None


def _tools(cap=agente.MAX_LOOKUPS):
    labels = copiloto.Labels()
    tools = agente.Tools(FakeSource(), labels, cap=cap)
    tools.call("roles_to_decide", {})  # «vacante A» exists from the first list on
    return tools


def _everything(tools):
    for name, args in (("role", {"label": "vacante A"}), ("role", {"label": "vacante A"}), ("roles_in_progress", {}),
                       ("search_roles", {"words": "ónix"}), ("history", {}), ("search_profile", {}), ("contacts", {"company": "Marfil SA"}),
                       ("master_cv", {}), ("master_cv", {"label": "vacante A"}), ("interview_stories", {}),
                       ("interview_stories", {"label": "vacante A"})):
        tools.call(name, args)
    return "\n".join(r["text"] for r in tools.received)


def test_the_minimum_salary_goes_with_its_profile_and_a_note_or_reason_only_as_catalog_facts():
    allowed = _tools()
    allowed.call("role", {"label": "vacante A"})
    allowed.call("search_profile", {})
    allowed.call("history", {})
    text = allowed.sent()
    assert "sueldo mínimo 60000 MXN al año" in text
    assert "Tus notas no tocan ninguno de los temas que Hunter reconoce (el texto no se envía)." in text
    assert "me cae mal" not in text and "Hay que hablar" not in text and "viernes" not in text


def test_no_lookup_returns_an_email_or_the_name_of_a_contact():
    text = _everything(_tools(cap=99))  # past the cap so one pass can read every lookup
    for leaked in ("marta.ibarra@ejemplo.mx", "reclutamiento@marfil.example", "renata@ejemplo.mx", "Marta", "Ibarra", "Pedro",
                   "Salas", "Renata", "Directora de datos", "Reclutadora", "tablero"):
        assert leaked not in text


def test_contacts_come_as_labels_with_the_kind_of_their_position_and_a_visit_keeps_the_same_label():
    tools = _tools()
    first = tools.call("contacts", {"company": "Marfil SA"})
    assert first == "Contactos en esa empresa: 2\n- persona 1 · puesto: dirección, datos\n- persona 2 · puesto: reclutamiento"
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
    thread.turns, thread.failures = thread.turns[:5], [{"question": "q"}]
    assert thread.full()  # five answers and one kept failure are six deliveries
    thread.failures = []
    assert not thread.full()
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
    agente.set_activated(True, extra_off=True)
    assert agente.activated()
    agente.set_activated(False)
    assert not agente.activated()


# ---- review round
def test_two_lookups_at_the_same_time_cannot_pass_the_cap_or_share_a_label():
    import threading
    labels = copiloto.Labels()
    tools = agente.Tools(FakeSource(), labels, cap=3)
    results = []

    def go():
        try:
            tools.call("roles_to_decide", {})
            results.append("ok")
        except ValueError:
            results.append("refused")
    threads = [threading.Thread(target=go) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("ok") == 3 and tools.count() == 3 and len(tools.received) == 3


def test_a_lookup_that_fails_still_uses_up_one_of_the_eight():
    tools = agente.Tools(FakeSource(), copiloto.Labels(), cap=2)
    with pytest.raises(ValueError):
        tools.call("role", {"label": "vacante Z"})
    tools.call("counts", {})
    with pytest.raises(ValueError, match="Ya hiciste 2"):
        tools.call("counts", {})


def test_after_the_copilot_is_switched_off_no_lookup_reads_anything():
    on = [True]
    tools = agente.Tools(FakeSource(), copiloto.Labels(), allowed=lambda: on[0])
    tools.call("counts", {})
    on[0] = False
    with pytest.raises(ValueError, match="apagó"):
        tools.call("counts", {})
    assert tools.count() == 1


def test_the_persons_own_name_links_and_phones_never_leave_even_with_no_contacts_export():
    class Alone(FakeSource):
        def names(self):
            return []
    tools = agente.Tools(Alone(), copiloto.Labels())
    text = agente.scrub("Renata Prueba vive cerca; Renata escribe a x@y.mx, +52 55 1234 5678, www.ejemplo.mx/renata", tools.names)
    assert text == "una persona vive cerca; una persona escribe a [correo omitido], [teléfono omitido], [enlace omitido]"
    assert agente.scrub("Sueldo 70,000 MXN, rango 100000 - 120000") == "Sueldo 70,000 MXN, rango 100000 - 120000"


def test_a_visit_can_label_more_than_twenty_six_roles_each_with_its_own_label():
    labels = copiloto.Labels()
    made = [labels.vacancy({"key": f"k{i}", "company": "C", "title": "T"})["label"] for i in range(60)]
    assert len(set(made)) == 60 and made[0] == "vacante A" and made[25] == "vacante Z" and made[26] == "vacante AA"
    assert copiloto._VACANCY_LABEL.fullmatch("vacante AB") and copiloto._VACANCY_LABEL.fullmatch("Vacante Z")


def test_the_prompt_sends_the_request_as_hunters_sentences_and_the_earlier_answers_scrubbed_and_omitted():
    """Intent: the chosen privacy policy covers what the person typed and the reused answers, not only documents."""
    thread = agente.Thread()
    thread.turns.append({"question": "¿Y Marta Ibarra? ¿Cómo voy?",
                         "sentences": ["Escribe a marta@x.mx. Hay una cita con Wendolyne."]})
    names = agente.name_pattern(["Pedro Salas", "Marta Ibarra"])
    text = agente.prompt(thread, "Hay que hablar con Pedro Salas, marta@x.mx y Octavio sobre mis vacantes", "2026-12-15", names)
    for leaked in ("Marta", "Pedro", "marta@x.mx", "Wendolyne", "Octavio"):
        assert leaked not in text
    assert "La persona preguntó: La persona pregunta cómo va su búsqueda y qué sigue." in text
    assert "Tú contestaste: [correo omitido]" not in text and agente.OMITTED in text


def _source(**attrs):
    from tooling import agente_ui
    src = object.__new__(agente_ui.Source)
    src.__dict__.update(attrs)
    return src


def test_the_minimum_salary_carries_only_the_currency_its_own_profile_holds_never_one_matched_by_amount():
    """A saved survey with the same amount in another currency is not the profile's confirmation."""
    profile = {"comp": {"hard_floor": 60000}}
    assert _source().floor({"comp": {"hard_floor": 60000, "currency": "mxn"}}) == "sueldo mínimo 60000 MXN al año"
    assert _source().floor(profile) == "sueldo mínimo 60000 al año (la moneda no está confirmada)"
    # three letters are not enough: only a currency Hunter knows is admitted
    assert _source().floor({"comp": {"hard_floor": 60000, "currency": "zzz"}}) == "sueldo mínimo 60000 al año (la moneda no está confirmada)"
    assert not hasattr(_source(), "answers")  # the survey is no source of this lookup


def test_the_profile_lists_the_titles_and_levels_the_person_edits_in_bienvenida():
    facts = _source().profile_facts({"aim": {"primary_target": "analista", "title_points": {"Analista": 25, "Gerente": 15}},
                                     "seniority": {"points": {"Senior": 10}}, "geography": {"tier1": ["CDMX"]}})
    assert "títulos Analista, Gerente" in facts and "niveles Senior" in facts and "lugares CDMX" in facts


def test_an_interview_next_step_is_the_one_proceso_offers_with_the_booking_and_never_says_to_wait_on_an_offer():
    import datetime as dt
    src = _source(today=dt.date(2026, 12, 15), hist=[], saved=[])
    booking = {"date": "2026-12-17", "time": "10:00", "zone": "America/Mexico_City"}
    row = {"key": "k", "status": "Phone Screen"}
    ahead = src.next_step(row, {"booking": booking, "due": "2026-12-24"})
    assert ahead.startswith("Preparar entrevista (entrevista ") and "plazo normal de la etapa: 2026-12-24" in ahead
    assert src.next_step(row, {"booking": {}, "due": ""}) == "Preparar entrevista"
    past = {"date": "2026-12-10", "time": "10:00", "zone": "America/Mexico_City"}
    assert src.next_step(row, {"booking": past, "due": ""}).startswith("¿Cómo te fue? (la entrevista fue ")
    offer = src.next_step({"key": "k", "status": "Offer"}, {"booking": {}, "due": "2026-12-20"})
    assert "esperar" not in offer and offer.startswith("Ver siguiente paso")
    assert src.next_step({"key": "k", "status": "Applied"}, {"booking": {}, "due": "2026-12-20"}).endswith(
        "(plazo normal de la etapa: 2026-12-20)")


def test_a_score_from_the_verified_reading_is_explained_by_that_reading_not_by_the_rules_fractions():
    res = {"final_score": 71, "fractions": {"title": 20}, "dim_max": {"title": 25},
           "fit": {"status": "ok", "criteria": {}, "dropped": [], "filters": []}}
    src = _source()
    assert "de 25" not in src.criteria(res) and src.criteria(res).startswith("puntaje por encaje")
    assert "de 25" in src.criteria({k: v for k, v in res.items() if k != "fit"})


def test_a_proposal_to_prepare_an_interview_needs_a_role_in_an_interview_stage():
    class Prep(FakeSource):
        def __init__(self):
            super().__init__()
            self.b = _row("b", "Ónix Corp", "Gerente", status="Phone Screen")
    tools = agente.Tools(Prep(), copiloto.Labels())
    tools.labels.vacancy(tools.source.a)
    tools.labels.vacancy(tools.source.b)
    tools.call("propose_view", {"view": "preparar", "label": "vacante B"})
    assert tools.proposals == [{"kind": "view", "view": "preparar", "href": "/preparar?k=b", "name": "Preparar entrevista (vacante B)"}]
    with pytest.raises(ValueError, match="no está en una etapa de entrevista"):
        tools.call("propose_view", {"view": "preparar", "label": "vacante A"})


def test_a_proposal_to_prepare_reads_the_stage_the_role_has_now_not_the_one_its_label_was_given_at():
    class Moved(FakeSource):
        now = "Applied"

        def current(self, row):
            return {**row, "status": self.now}
    source = Moved()
    tools = agente.Tools(source, copiloto.Labels())
    tools.labels.vacancy({**source.b, "status": "Phone Screen"})  # labelled while it was in an interview stage
    with pytest.raises(ValueError, match="no está en una etapa de entrevista"):
        tools.call("propose_view", {"view": "preparar", "label": "vacante A"})
    source.now = "Phone Screen"
    tools.call("propose_view", {"view": "preparar", "label": "vacante A"})
    assert tools.proposals[0]["href"] == "/preparar?k=b"


def test_the_errors_returned_to_the_model_are_kept_for_the_receipt():
    tools = agente.Tools(FakeSource(), copiloto.Labels(), cap=1)
    tools.call("counts", {})
    for name, args in (("counts", {}), ("nope", {}), ("role", {"label": "vacante Z"})):
        with pytest.raises(ValueError):
            tools.call(name, args)
    assert [r["text"] for r in tools.refused] == ["Ya hiciste 1 consultas; contesta con lo que ya tienes.",
                                                    "Esa consulta no existe. Usa solo las consultas de la lista.",
                                                    "Ya hiciste 1 consultas; contesta con lo que ya tienes."]
    assert [r["label"] for r in tools.received] == ["los conteos"]


def test_a_typed_line_waiting_for_the_tab_is_dropped_after_the_idle_hour_and_by_the_cleanup():
    class Clock:
        now = 5000.0
    clock = lambda: Clock.now  # noqa: E731
    sess = {}
    agente.keep_draft(sess, "¿Cómo voy?", clock)
    assert agente.take_draft(sess, clock) == "¿Cómo voy?" and "copiloto_borrador" not in sess  # taken once
    agente.keep_draft(sess, "otra", clock)
    Clock.now += agente.IDLE_SECONDS + 1
    assert agente.take_draft(sess, clock) == ""
    agente.keep_draft(sess, "olvidada", clock)
    Clock.now += agente.IDLE_SECONDS + 1
    sessions = {"x": sess}
    agente.expire_threads(sessions, clock)
    assert "copiloto_borrador" not in sess


def test_a_lookup_after_the_attempt_ended_returns_nothing_and_leaves_the_receipt_alone():
    tools = agente.Tools(FakeSource(), copiloto.Labels())
    seen = []
    tools.on_lookup = seen.append
    tools.call("counts", {})
    before = (list(tools.received), list(tools.refused), list(seen))
    tools.close()
    with pytest.raises(agente.Refusal, match="ya terminó"):
        tools.call("counts", {})
    assert (tools.received, tools.refused, seen) == before and tools.count() == 1


def test_an_unknown_lookup_after_the_attempt_ended_is_refused_without_touching_the_receipt():
    tools = agente.Tools(FakeSource(), copiloto.Labels())
    tools.close()
    with pytest.raises(agente.Refusal, match="ya terminó"):
        tools.call("no_such_lookup", {})
    assert tools.refused == []


def test_closing_does_not_wait_for_a_read_and_that_read_returns_nothing():
    import threading
    tools = agente.Tools(FakeSource(), copiloto.Labels())
    reading, release = threading.Event(), threading.Event()
    real = tools._counts

    def slow(**kw):
        reading.set()
        release.wait(5)
        return real(**kw)
    tools._counts = slow
    outcome = {}

    def lookup():
        try:
            outcome["text"] = tools.call("counts", {})
        except agente.Refusal as exc:
            outcome["refused"] = str(exc)
    thread = threading.Thread(target=lookup)
    thread.start()
    assert reading.wait(5)
    closer = threading.Thread(target=tools.close)
    closer.start()
    closer.join(2)
    assert not closer.is_alive() and tools.closed  # revoked while the read is still going
    release.set()
    thread.join(5)
    assert "text" not in outcome and "ya terminó" in outcome["refused"]
    assert tools.received == [] and tools.refused == []


def test_a_switch_turned_off_during_a_read_returns_nothing():
    on = [True]
    tools = agente.Tools(FakeSource(), copiloto.Labels(), allowed=lambda: on[0])
    real = tools._counts

    def switch_off(**kw):
        on[0] = False
        return real(**kw)
    tools._counts = switch_off
    with pytest.raises(agente.Refusal, match="apagó"):
        tools.call("counts", {})
    assert tools.received == []


def test_a_refused_result_leaves_no_label_or_proposal_behind():
    on = [True]
    tools = agente.Tools(FakeSource(), copiloto.Labels(), allowed=lambda: on[0])
    original = tools._propose_decision_card

    def propose_then_off(label):
        out = original(label)
        on[0] = False  # the switch goes off while the proposal is being built
        return out
    tools._propose_decision_card = propose_then_off
    tools.call("roles_to_decide", {})  # hands out «vacante A»
    with pytest.raises(agente.Refusal, match="apagó"):
        tools.call("propose_decision_card", {"label": "vacante A"})
    assert tools.proposals == [] and len(tools.received) == 1


def test_a_lookup_that_hands_out_labels_gives_none_when_refused():
    on = [True]
    tools = agente.Tools(FakeSource(), copiloto.Labels(), allowed=lambda: on[0])
    real = tools._roles_to_decide

    def then_off(**kw):
        out = real(**kw)
        on[0] = False
        return out
    tools._roles_to_decide = then_off
    with pytest.raises(agente.Refusal):
        tools.call("roles_to_decide", {})
    assert tools.labels.vacancies == {} and tools.received == []


def test_an_unexpected_error_releases_the_lookup_lock_once_and_keeps_its_own_message():
    def broken():
        raise KeyError("boom")
    tools = agente.Tools(FakeSource(), copiloto.Labels(), allowed=broken)
    with pytest.raises(KeyError, match="boom"):
        tools.call("counts", {})
    assert tools._lock.acquire(blocking=False)  # free again, not released twice


def test_a_reply_the_program_never_received_leaves_no_receipt_label_or_proposal():
    """Intent: the lookup, its labels and its proposals count only once the reply was written back."""
    tools = agente.Tools(FakeSource(), copiloto.Labels())

    def broken_pipe(text, error):
        raise BrokenPipeError

    with pytest.raises(BrokenPipeError):
        tools.serve("roles_to_decide", {}, broken_pipe)
    assert tools.labels.vacancies == {} and tools.received == []
    assert tools.refused == [] and [r["label"] for r in tools.uncertain] == ["las vacantes por decidir"] \
        and "vacante A" in tools.uncertain[0]["text"]  # kept apart as attempted text, never a figure source
    assert tools.sent() == ""
    tools.uncertain.clear()
    tools.serve("roles_to_decide", {}, lambda text, error: None)  # delivered: «vacante A» exists
    kept = dict(tools.labels.vacancies)
    assert kept and len(tools.received) == 1
    with pytest.raises(BrokenPipeError):
        tools.serve("propose_decision_card", {"label": "vacante A"}, broken_pipe)
    assert tools.proposals == [] and tools.labels.vacancies == kept and len(tools.received) == 1
    tools.serve("propose_decision_card", {"label": "vacante A"}, lambda text, error: None)
    assert [p["kind"] for p in tools.proposals] == ["card"]


def test_a_lookup_labels_nothing_in_the_visit_while_it_is_still_being_read():
    tools = agente.Tools(FakeSource(), copiloto.Labels())
    seen = []

    def write(text, error):
        seen.append(dict(tools.labels.vacancies))  # at the hand-over the visit's labels are still the earlier ones

    tools.serve("roles_to_decide", {}, write)
    assert seen == [{}] and tools.labels.vacancies


def test_free_text_keeps_only_the_fragments_whose_every_word_is_recognised():
    """Policy: a name nobody saved cannot be found, so a fragment is kept only when each of its words is recognised,
    whatever its case; the answer is partial, never a quote on a guess."""
    text = ("Hablé con Roberta Quiñones sobre el puesto. Revisa la lista de empresas. Te reporta octavio.\n"
            "ALBA confirmó la entrevista. Hoy es lunes en Monterrey.")
    out, dropped = agente.omit_typed(text)
    assert dropped == 3
    assert out == (f"{agente.OMITTED} Revisa la lista de empresas. {agente.OMITTED}\n{agente.OMITTED} Hoy es lunes en Monterrey.")
    assert agente.omit_typed("Hay que revisar la lista. Las herramientas son Python y SQL.") == (
        f"Hay que revisar la lista. {agente.OMITTED}", 1)


def test_a_cut_text_keeps_the_notice_and_gives_no_label_it_no_longer_shows():
    """Intent: the receipt and the visit's labels match the text that was handed over (review round 16)."""
    base = copiloto.Labels()
    fork = base.fork()
    fork.vacancy(_row("z", "Zeta SA", "Piloto"))
    fork.person_for("Zeta SA", 0)
    fork.prune((set(), set()), base)
    assert fork.vacancies == {} and fork.people == {} and fork.known_people == {}


def test_a_lookup_that_waited_for_the_switch_past_its_deadline_hands_over_only_the_refusal():
    """Intent: the deadline is judged after the permission is obtained, not before waiting for it (review round 16)."""
    import time
    tools = agente.Tools(FakeSource(), copiloto.Labels())
    tools.deadline = time.monotonic() + 0.3
    agente._handoff.acquire()
    threading.Timer(0.6, agente._handoff.release).start()
    sent = []
    tools.serve("counts", {}, lambda text, error: sent.append((text, error)))
    assert sent == [(agente.LATE, True)] and tools.received == []
    assert [r["text"] for r in tools.refused] == [agente.LATE] and "Postuladas" not in tools.sent()


def test_a_name_that_only_looks_like_a_common_word_is_omitted_at_the_start_of_a_fragment():
    """Intent: omit what cannot be verified safe (review round 17): «Fernando» ends like a gerund, «Asunción» like a noun."""
    for name in ("Fernando confirmó la entrevista", "Asunción confirmó la entrevista", "Soledad confirmó la entrevista"):
        assert agente.omit_typed(name) == (agente.OMITTED, 1)
    assert agente.omit_typed("Hay que revisar la entrevista") == ("Hay que revisar la entrevista", 0)


def test_a_lookup_that_found_the_attempt_closed_while_waiting_for_the_switch_leaves_no_refusal_in_the_receipt():
    """Intent: a finished visit acquires nothing new (review round 17)."""
    tools = agente.Tools(FakeSource(), copiloto.Labels())
    read = tools._read

    def read_then_close(name, args):
        reply = read(name, args)
        tools.close()  # the attempt ends between the read and the hand-over
        return reply
    tools._read = read_then_close
    sent = []
    agente._handoff.acquire()
    try:
        runner = threading.Thread(target=tools.serve, args=("counts", {}, lambda text, error: sent.append((text, error))),
                                  daemon=True)
        runner.start()
        runner.join(5)  # an unbounded wait for the switch would leave it alive here instead of hanging pytest
        assert not runner.is_alive()
    finally:
        agente._handoff.release()
    assert sent == [(agente.CLOSED, True)] and tools.refused == [] and tools.received == []


def test_a_mention_of_a_label_in_free_text_never_gives_it_out_without_its_own_row(monkeypatch):
    """Intent: only delivered facts justify a label (review round 17): a note that says «vacante B» does not give out B."""
    class Noted(FakeSource):
        def candidates(self):
            return [{**_row("a", "Marfil SA", "Analista, vecino de vacante B"), "result": self.a["result"]},
                    {**_row("b", "Ónix Corp", "Gerente"), "result": self.a["result"]}]
    tools = agente.Tools(Noted(), copiloto.Labels())
    text = tools.call("roles_to_decide", {})
    assert "- vacante B · Ónix Corp" in text and tools.labels.known() == {"vacante A", "vacante B"}
    monkeypatch.setattr(agente, "MAX_TEXT", text.split("\n", 1)[1].index("- vacante B") + 10 + agente.NOTICE_ROOM)  # the cut falls inside row B
    cut = agente.Tools(Noted(), copiloto.Labels())
    text = cut.call("roles_to_decide", {})
    assert "vecino de vacante B" in text and "Ónix Corp" not in text and cut.labels.known() == {"vacante A"}


def test_a_write_that_accepted_no_byte_is_kept_as_not_sent_and_any_other_break_as_uncertain():
    """Intent: the receipt tells a reply that certainly did not leave from one that may have (review round 17)."""
    from tooling import agente_ui, claude_code
    tools = agente.Tools(FakeSource(), copiloto.Labels())

    def refuse(text, error):
        raise claude_code.NotSent("nothing was written")

    def half(text, error):
        raise OSError("partly written")
    for write in (refuse, half):
        with pytest.raises(OSError):
            tools.serve("counts", {}, write)
    assert [u["sent"] for u in tools.uncertain] == [False, True] and tools.received == [] and tools.sent() == ""
    page = agente_ui.Views._receipt("pregunta", [], [], tools.uncertain)
    assert page.index("No enviado") < page.index("Entrega incierta") and agente.NOT_SENT in page


def test_a_lookup_cut_to_the_size_limit_gives_out_only_the_labels_its_final_text_shows(monkeypatch):
    """Intent: only delivered facts justify a label (review round 17): a row cut off by the limit keeps none."""
    class Many(FakeSource):
        def candidates(self):
            return [{**_row(k, f"Empresa{k} SA", "Analista"), "result": self.a["result"]} for k in "xyz"]
    monkeypatch.setattr(agente, "MAX_TEXT", 540)
    tools = agente.Tools(Many(), copiloto.Labels())
    text = tools.call("roles_to_decide", {})
    assert len(text) <= 540 and "Empresax" in text and "vacante C" not in tools.labels.known()
    shown = {line.split(" · ")[0].lstrip("- ") for line in text.splitlines() if line.startswith("- ")}
    assert tools.labels.known() == shown and len(shown) < 3


def test_a_custom_profile_name_and_title_are_omitted_from_the_send_while_thresholds_and_the_salary_floor_stay():
    """Policy: omit the doubtful value, keep what Hunter can classify."""
    from tooling import agente_ui

    class Custom(FakeSource):
        def profiles(self):
            return [("Fernanda Quiroz", {"comp": {"hard_floor": 60000, "currency": "MXN"},
                                         "aim": {"title_points": {"Quiroz": 3, "Analista": 2}}})]
        profile_facts = agente_ui.Source.profile_facts  # the real formatter, so a raw interpolation shows up here

    tools = agente.Tools(Custom(), copiloto.Labels(), cap=agente.MAX_LOOKUPS)
    text = tools.call("search_profile", {})
    assert "Fernanda" not in text and "Quiroz" not in text
    assert "nombre omitido" in text and "títulos (valor omitido), Analista" in text
    assert "postular desde" in text and "sueldo mínimo 60000 MXN al año" in text


def test_each_custom_profile_value_is_judged_alone_in_every_list_and_breakdown(monkeypatch):
    """Policy: a doubtful title, lane or profile name is omitted wherever it appears; recognised ones beside it stay."""
    from tooling import agente_ui

    class Custom(FakeSource):
        def __init__(self):
            super().__init__()
            self.a["result"] = {"final_score": 82, "profile": "Quiroz", "fit": {"status": "ok", "filters": [], "dropped": [], "criteria": {"role": {"counted": True, "level": "bajo", "quote": "q1", "why": "Quiroz decide todo", "points": 3}}}}

        def why(self, res, item=str):
            return agente_ui.Source.why(self, res, item)


        def counts(self, shown=str):
            rows = [{"key": "k", "lane": "Quiroz", "status": "Applied", "score": 80, "title": "T", "company": "C"}]
            return agente_ui.Source.counts(types.SimpleNamespace(rows=rows, hist=[], today="2026-12-01"), shown)

        def profiles(self):
            return [("Analítica", {"aim": {"title_points": {"Quiroz": 3, "Analista": 2}}})]
        profile_facts = agente_ui.Source.profile_facts

    tools = agente.Tools(Custom(), copiloto.Labels(), cap=agente.MAX_LOOKUPS)
    listed, counted, profile = (tools.call(n, {}) for n in ("roles_to_decide", "counts", "search_profile"))
    assert "Quiroz" not in listed + counted + profile
    assert "perfil «nombre omitido»" in listed
    assert "lectura del modelo; ojo: rol bajo" in listed  # the model's reason (which names Quiroz) stays on the Mac
    assert "Tipo de puesto «(valor omitido)»" in counted and "Quiroz" not in counted
    assert "títulos (valor omitido), Analista" in profile


def test_a_currency_that_is_not_a_three_letter_code_is_not_confirmed():
    from tooling import agente_ui
    src = agente_ui.Source.__new__(agente_ui.Source)
    assert src.floor({"comp": {"hard_floor": 60000, "currency": "pesos de Quiroz"}}) == "sueldo mínimo 60000 al año (la moneda no está confirmada)"


def test_a_lowercase_profile_title_is_omitted_before_it_is_formatted():
    """Policy: a profile value the person typed is shown only when recognised, in every list and breakdown."""
    from tooling import agente_ui

    class Custom(FakeSource):
        def profiles(self):
            return [("Analítica", {"aim": {"title_points": {"quiroz": 3, "analista de datos": 2}}})]
        profile_facts = agente_ui.Source.profile_facts
    text = agente.Tools(Custom(), copiloto.Labels()).call("search_profile", {})
    assert "quiroz" not in text and "(valor omitido), analista de datos" in text
    assert text.startswith("(Omití 2 valores")  # the profile's own name is the second


def test_the_notice_counts_the_profile_values_the_check_omitted():
    from tooling import agente_ui

    class Custom(FakeSource):
        def profiles(self):
            return [("Analítica", {"aim": {"title_points": {"quiroz": 3, "zamora": 2}}})]
        profile_facts = agente_ui.Source.profile_facts
    tools = agente.Tools(Custom(), copiloto.Labels())
    assert tools.call("search_profile", {}).startswith("(Omití 3 valores")  # two titles and the profile name
    assert agente.Tools(FakeSource(), copiloto.Labels()).call("search_profile", {}).startswith("(Omití 1 valor ")


def test_a_receipt_with_a_delivery_that_did_not_arrive_does_not_present_everything_as_received():
    """Policy: the closed summary of a mixed receipt is neutral; an all-received one keeps its plain title."""
    import types
    from tooling import agente_ui
    views = agente_ui.Views.__new__(agente_ui.Views)
    h = types.SimpleNamespace(sess={"csrf": "t"}, _profiles=lambda: [])
    turn = {"question": "¿Cómo voy?", "sentences": ["Bien."], "dropped": 0, "lookups": [], "sent": "pregunta", "received": [],
            "refused": [], "uncertain": [], "proposals": [], "labels": copiloto.Labels()}
    assert "<summary>Ver lo que recibió el modelo</summary>" in views._turn(h, turn, "2026-12-01")
    turn["uncertain"] = [{"label": "los conteos", "text": "Postuladas: 3", "sent": False}]
    mixed = views._turn(h, turn, "2026-12-01")
    assert "<summary>Ver lo que preparó Hunter y su entrega</summary>" in mixed and "Ver lo que recibió el modelo" not in mixed


def test_a_greeting_beside_an_omitted_request_does_not_count_as_a_question():
    """Policy: only courtesy left after the omission means no usable question remains; a real request beside it does."""
    labels = copiloto.Labels()
    assert agente.needs_rewording("Hola. ¿Qué le digo a florencia?", labels)
    assert agente.needs_rewording("Gracias por favor. ¿Y florencia?", labels)
    assert not agente.needs_rewording("Hola. ¿Cómo voy?", labels)
    assert not agente.needs_rewording("¿Cómo voy? ¿Y florencia?", labels)


def test_a_courtesy_beside_an_omitted_request_asks_for_rewording_and_a_surviving_request_does_not():
    """Policy: with the request omitted, «Gracias por tu ayuda» is not a question."""
    labels = copiloto.Labels()
    assert agente.needs_rewording("Gracias por tu ayuda. ¿Qué le digo a florencia?", labels)
    assert not agente.needs_rewording("Gracias por tu ayuda. ¿Qué vacantes tengo que revisar? ¿Y a florencia?", labels)


def test_the_fixed_score_breakdown_keeps_its_figures_and_only_prose_goes_through_the_value_check():
    """Policy: dimension names and numbers Hunter wrote are facts; the fit reading's prose may quote typed values."""
    tools = _tools()
    tools.source.criteria = lambda res, item=str: "geografía 1 de 2, habilidades 3 de 4, sector 0 de 1"
    assert "geografía 1 de 2, habilidades 3 de 4, sector 0 de 1" in tools.call("role", {"label": "vacante A"})
    tools.source.criteria = lambda res, item=str: f"puntaje por encaje: {item('analista, Quiroz')}"
    assert "puntaje por encaje: analista, (valor omitido)" in tools.call("role", {"label": "vacante A"})
    assert tools._value("analista, Quiroz") == "analista, (valor omitido)"


def test_a_short_greeting_that_asks_nothing_does_not_count_as_a_request_once_the_request_was_dropped():
    """Policy: «Hola de nuevo» beside an omitted request is not a question to send."""
    labels = copiloto.Labels()
    assert agente.needs_rewording("Hola de nuevo. ¿Qué le digo a florencia?", labels)
    assert not agente.needs_rewording("¿Qué sigue?", labels)
    assert not agente.needs_rewording("Hola de nuevo. ¿Qué vacantes tengo que revisar?", labels)


def test_a_request_that_opens_with_a_courtesy_is_a_request_when_it_survives():
    """Policy: «Por favor, revisa vacantes» asks for something; only a courtesy with nothing else in it is dropped with the rest."""
    labels = copiloto.Labels()
    assert not agente.needs_rewording("Por favor, revisa vacantes. ¿Y florencia?", labels)
    assert agente.needs_rewording("Por favor. ¿Y florencia?", labels)


def test_a_caution_for_the_agent_names_the_criterion_never_the_models_reason():
    """Policy: the model's reason and quote are a posting's words; the agent gets Hunter's own wording for the weakest item."""
    from tooling import cards_html
    fit = {"status": "ok", "filters": [], "dropped": [], "criteria": {
        "role": {"counted": True, "level": "bajo", "quote": "lead programs", "why": "Zorbina decide todo", "points": 3},
        "strengths": {"counted": True, "level": "medio", "quote": "sql", "why": "w", "points": 12}}}
    res = {"final_score": 70, "fit": fit}
    assert cards_html.caution_label(res) == "rol bajo"
    assert cards_html.why_parts(res)[1] == "rol bajo: Zorbina decide todo"  # the card on the Mac keeps the reason
    assert cards_html.caution_label({"final_score": 70}) == ""


def test_free_text_reaches_the_model_only_as_catalog_facts_whatever_name_it_holds():
    """Policy: of a posting, a note, a reason, the CV, a story and a contact's position only `facts` leave, so every word
    those lines hold is in the closed vocabulary and no name planted in them gets out."""
    planted = {"Zor" + "bina", "Quil" + "mar", "Ber" + "tilde", "Ocam" + "pio"}
    text = (f"Zor{'bina'} Ocam{'pio'} leads the data team; Quil{'mar'} says SQL, Python and dashboards, 5+ years of experience, "
            f"remote, USD 90,000 per year. Ask Ber{'tilde'} about the interview and the salary.")

    class Planted(FakeSource):
        def posting(self, row):
            return text

        def notes(self, row):
            return text

        def reason(self, key, day, choice):
            return text

        def master_cv(self):
            return text

        def bank(self):
            return [{"kind": "story", "title": text, "body": text, "themes": ["datos", text], "uses": [{"company": text}]}]

        def contacts(self, company):
            return [{"name": "Marta Ibarra", "position": text}]

    tools = agente.Tools(Planted(), copiloto.Labels(), cap=99)
    tools.call("roles_to_decide", {})
    for name, args in (("role", {"label": "vacante A"}), ("history", {}), ("contacts", {"company": "Marfil SA"}),
                       ("master_cv", {}), ("master_cv", {"label": "vacante A"}), ("interview_stories", {}),
                       ("interview_stories", {"label": "vacante A"})):
        tools.call(name, args)
    sent = tools.sent()
    assert not any(word.casefold() in sent.casefold() for word in planted)
    assert "leads" not in sent and "Ask" not in sent
    hunter = [line for r in tools.received[1:] for line in r["text"].split("\n")
              if not line.startswith(("- vacante", "Puntaje", "Contactos en esa empresa", "2026-"))]
    for line in hunter:
        words = re.findall(r"[^\W\d_]+", line.split(" · ")[-1])
        assert all(vocabulario.fold(w) in facts.VOCABULARY for w in words), line
    assert "habilidades: SQL, Python, visualización de datos" in sent and "sueldo publicado: 90000 USD al año" in sent
    assert "- persona 1 · puesto: datos" in sent


def test_a_discard_reason_of_the_closed_list_goes_with_the_decision_and_any_other_reason_stays_home():
    class Decided(FakeSource):
        def history(self):
            return [({"snapshot_date": "2026-12-02", "status": "Skipped"}, self.a),
                    ({"snapshot_date": "2026-12-01", "status": "To Apply"}, self.b)]

        def reason(self, key, day, choice):
            return {("a", "Skipped"): "sueldo", ("b", "To Apply"): "Me lo recomendó Pedro Salas"}[(key, choice)]

    tools = agente.Tools(Decided(), copiloto.Labels())
    tools.call("roles_to_decide", {})
    lines = tools.call("history", {}).split("\n")
    assert lines[0].endswith("· motivo: sueldo")
    assert lines[1].endswith("· con referencia confirmada (su motivo escrito no se envía)")
    assert "Pedro" not in tools.sent()


def test_the_catalogue_offers_twelve_tools_two_of_them_proposals():
    """Policy: ten lookups, among them the master CV and the interview bank as catalog facts, and two proposals."""
    offered = [t["name"] for t in agente.TOOLS]
    assert len(offered) == 12 and len(agente.PROPOSALS) == 2
    assert {"master_cv", "interview_stories"} <= set(offered)
    with pytest.raises(agente.Refusal, match="no existe"):
        _tools().call("read_posting", {})


def test_the_cv_and_the_bank_against_a_role_need_a_label_the_visit_gave_out():
    tools = _tools()
    with pytest.raises(agente.Refusal, match="etiqueta"):
        tools.call("master_cv", {"label": "vacante Z"})
    text = tools.call("interview_stories", {"label": "vacante A"})
    assert text.startswith("- vacante A · Marfil SA: «Analista de planeación»\nTu banco: historias 1,")
    assert "temas que pide la vacante: planeación con datos; historias que cubren alguno: 1." in text


def test_source_reads_only_the_roles_own_posting_inside_opportunities_and_only_the_master_cv(tmp_path, monkeypatch):
    """Policy: a posting comes from the enriched row of the same key, only inside Opportunities and without its header;
    the CV is only `maestro.md`; a reason is the one saved with that decision."""
    from tooling import discover, documents
    opps, cv = tmp_path / "Opportunities", tmp_path / "cv"
    (opps / "Marfil").mkdir(parents=True)
    cv.mkdir()
    (opps / "Marfil" / "JD.md").write_text("Fuente: Pedro Salas\n---\nBuscamos analista con SQL.", encoding="utf-8")
    (tmp_path / "JD.md").write_text("Fuera de Opportunities", encoding="utf-8")
    (cv / "maestro.md").write_text("Analista con SQL", encoding="utf-8")
    (cv / "variante.md").write_text("Otra", encoding="utf-8")
    monkeypatch.setattr(discover, "OPPS_DIR", str(opps))
    monkeypatch.setattr(documents, "CV_ROOT", cv)
    rows = [{"key": "a", "jd_path": str(opps / "Marfil" / "JD.md"), "notes_raw": "nota"},
            {"key": "b", "jd_path": str(tmp_path / "JD.md")}]
    decisions = [{"key": "a", "day": "2026-12-01", "choice": "Skipped", "reason": "nivel"},
                 {"key": "a", "day": "2026-12-03", "choice": "Skipped", "reason": "sueldo"}]
    src = _source(rows=rows, decisions=decisions)
    assert src.posting({"key": "a", "jd_path": str(tmp_path / "JD.md")}) == "Buscamos analista con SQL."
    assert src.posting({"key": "b"}) == "" and src.posting({"key": "z", "jd_path": str(tmp_path / "JD.md")}) == ""
    assert src.notes({"key": "a"}) == "nota"
    assert src.reason("a", "", "Skipped") == "sueldo" and src.reason("a", "2026-12-01", "Skipped") == "nivel"
    assert src.reason("a", "", "To Apply") == ""
    assert src.master_cv() == "Analista con SQL"
    (cv / "maestro.md").unlink()
    assert src.master_cv() == ""


def test_a_question_reaches_the_prompt_only_as_hunters_sentences_and_a_name_stays_home(monkeypatch):
    """Policy: with free text deferred the typed words never leave; a topic is a sentence Hunter wrote."""
    labels = copiloto.Labels()
    assert agente.needs_rewording("¿Debo hablar con Ella Rust?", labels)
    assert not any(agente.needs_rewording(q, labels) for q in copiloto.SUGGESTED)
    thread = agente.Thread()
    thread.labels = labels
    text = agente.prompt(thread, "¿Qué vacantes decido primero, Ella Rust?", "2026-12-15")
    assert text == ("Hoy: 2026-12-15\nPREGUNTA ACTUAL\n"
                    "La persona pregunta por las vacantes que tiene por decidir y cuál conviene priorizar.")


def test_a_label_the_visit_gave_out_is_named_beside_a_topic_and_never_alone(monkeypatch):
    labels = copiloto.Labels()
    labels.vacancy(FakeSource().a)
    assert agente.request_of("¿Qué sigue con vacante A en curso?", labels)[-1] == "Se refiere a: vacante A."
    assert agente.request_of("¿Y vacante A?", labels) == []


def test_a_lookup_longer_than_the_limit_is_cut_at_a_line_so_no_figure_is_split(monkeypatch):
    """Intent: a figure cut in half could read as another figure (review round 24)."""
    monkeypatch.setattr(agente, "MAX_TEXT", 400)
    text = agente._head("\n".join(f"Semana del 2026-11-{d:02d}: {d * 111} postuladas" for d in range(1, 20)), 300)
    assert len(text) <= 300 and text.endswith("postuladas")
    assert all(line.startswith("Semana del") and line.endswith("postuladas") for line in text.splitlines())


def test_counts_longer_than_the_limit_arrive_as_whole_rows_with_the_notice_and_the_receipt_keeps_them(monkeypatch):
    """Intent: the chosen behaviour is whole rows with a notice when not every count fits (a cut «125» must not read as «12»)."""
    monkeypatch.setattr(agente, "MAX_TEXT", 500)

    class Long(FakeSource):
        def counts(self, shown=str):
            return "\n".join(f"Tipo de puesto «Analítica»: {100 + d} postuladas, {d} con primera llamada" for d in range(1, 12))
    tools = agente.Tools(Long(), copiloto.Labels())
    text = tools.call("counts", {})
    rows = [line for line in text.splitlines() if line.startswith("Tipo de puesto")]
    assert "Acorté el texto por su longitud" in text and 0 < len(rows) < 11 and len(text) <= 500
    assert all(line.endswith("con primera llamada") for line in rows)
    assert tools.received[0]["text"] == text


def test_the_two_status_shortcuts_of_the_conversation_are_questions_and_the_refusal_names_the_topics_not_a_person():
    """Intent: «¿Cómo voy?» and «¿Qué sigue?» are the most common questions; the refusal says what Hunter understands."""
    labels = copiloto.Labels()
    for question in ("¿Cómo voy?", "¿Qué sigue?"):
        assert not agente.needs_rewording(question, labels), question
        assert agente.request_of(question, labels) == ["La persona pregunta cómo va su búsqueda y qué sigue."]
    assert "nombre" not in agente.REFORMULATE.lower() and "¿cómo voy?" in agente.REFORMULATE


def test_words_that_name_no_topic_are_given_back_whatever_else_they_say():
    """Intent: the first step sends Hunter's own sentence for a topic, so a question with no topic has nothing to send."""
    labels = copiloto.Labels()
    for question in ("Hola", "Gracias por tu ayuda", "¿Y florencia?", "[correo omitido]", "???"):
        assert agente.needs_rewording(question, labels), question
    assert not agente.needs_rewording("Hola, ¿qué vacantes tengo por decidir?", labels)


def test_questions_about_postings_the_cv_notes_reasons_and_stories_are_understood_as_hunters_sentences():
    """Intent: the free-text topics now have lookups, so a question about them is sent as Hunter's sentence, never refused."""
    labels = copiloto.Labels()
    labels.vacancy(FakeSource().a)
    assert agente.request_of("¿Qué pide vacante A y lo cubre mi CV?", labels) == [
        "La persona pregunta qué pide una vacante según su anuncio y si su CV lo cubre.", "Se refiere a: vacante A."]
    assert agente.request_of("¿Qué dicen mis notas?", labels) == [
        "La persona pregunta qué temas tocan sus notas de una vacante."]
    assert agente.request_of("¿Mis motivos de descarte?", labels) == ["La persona pregunta por los motivos de sus decisiones."]
    assert agente.request_of("¿Tengo una anécdota de liderazgo?", labels) == [
        "La persona pregunta por sus historias de entrevista y qué temas cubren."]
    assert agente.request_of("¿Cuál es la historia de vacante A?", labels) == [
        "La persona pregunta por los últimos cambios de etapa de sus vacantes.",
        "La persona pregunta por sus historias de entrevista y qué temas cubren.", "Se refiere a: vacante A."]
