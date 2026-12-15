"""Tu copiloto's lookups, caps and answer check (approved plan: hunter-copiloto-pestana; Vision: closed lookups, at most
eight per question, notes and minimum salary allowed, never emails or the names of people, the thread in memory only).
A synthetic search with planted names, emails and notes: no real data, no model."""
import os
import threading

import types

import pytest

from tooling import agente, copiloto, second_reader as sr

NOTE = "Hay que hablar con Marta Ibarra (marta.ibarra@ejemplo.mx) antes del viernes"
POSTING = "Buscamos analista. Hay contacto en reclutamiento@marfil.example o con Pedro Salas. Hay sueldo de 70000 MXN."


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
        return (self.a, POSTING, self.a["result"]) if key == "a" else (self.b, "Texto de Ónix.", None)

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

    def master(self):
        return "Analista con 5 años. Contacto: [email]."

    def stories(self):
        return [{"title": "Reducción de costos", "body": "Ahorré 12 por ciento junto con Marta Ibarra."}]

    def contacts(self, company):
        return ["Directora de datos", "Reclutadora"]

    def card(self, key):
        return {"kind": "apply", "row": self.a} if key == "a" else None


@pytest.fixture(autouse=True)
def free_text(monkeypatch):
    """Most tests here exercise the deferred free-text lookups; the ones for the shipped step switch it off."""
    monkeypatch.setattr(agente, "FREE_TEXT", True)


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
    assert "Tus notas:" in text and "sueldo mínimo 60000 MXN al año" in text
    denied = _tools(notes=False, salary=False)
    denied.call("role", {"label": "vacante A"})
    denied.call("search_profile", {})
    denied.call("history", {})
    assert "Tus notas" not in denied.sent() and "sueldo mínimo" not in denied.sent() and "me cae mal" not in denied.sent()
    assert "motivo:" not in denied.sent() and "motivo:" in allowed.call("history", {})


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


def test_the_prompt_scrubs_and_omits_the_question_and_the_earlier_turns():
    """Intent: the chosen privacy policy covers what the person typed and the reused answers, not only documents."""
    thread = agente.Thread()
    thread.turns.append({"question": "¿Y Marta Ibarra?", "sentences": ["Escribe a marta@x.mx. Hay una cita con Wendolyne."]})
    names = agente.name_pattern(["Pedro Salas", "Marta Ibarra"])
    text = agente.prompt(thread, "Hay que hablar con Pedro Salas, marta@x.mx y Octavio", "2026-12-15", names)
    for leaked in ("Marta", "Pedro", "marta@x.mx", "Wendolyne", "Octavio"):
        assert leaked not in text
    assert "La persona preguntó: ¿Y una persona?" in text and "Tú contestaste: [correo omitido]" not in text
    assert text.count(agente.OMITTED) >= 2 and text.endswith(agente.OMITTED)


def _source(**attrs):
    from tooling import agente_ui
    src = object.__new__(agente_ui.Source)
    src.__dict__.update(attrs)
    return src


def test_a_role_is_read_only_from_its_own_jd_file_inside_the_opportunities_folder(tmp_path, monkeypatch):
    from tooling import agente_ui, discover
    monkeypatch.setattr(discover, "OPPS_DIR", str(tmp_path / "Opportunities"))
    own = tmp_path / "Opportunities" / "marfil" / "JD.md"
    own.parent.mkdir(parents=True)
    own.write_text("anuncio")
    other = tmp_path / "notas-privadas.md"
    other.write_text("otra cosa")
    elsewhere = tmp_path / "Opportunities" / "marfil" / "CV.md"
    elsewhere.write_text("cv")
    link = tmp_path / "Opportunities" / "ónix" / "JD.md"
    link.parent.mkdir()
    link.symlink_to(other)
    own_of = agente_ui.Source._own_jd
    assert own_of({"jd_path": str(own)}) and not own_of({"jd_path": ""})
    assert not own_of({"jd_path": str(other)}) and not own_of({"jd_path": str(elsewhere)}) and not own_of({"jd_path": str(link)})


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


def test_the_master_cv_leaves_without_its_header_block_even_with_no_mis_datos(tmp_path, monkeypatch):
    from tooling import documents
    (tmp_path / "maestro.md").write_text("# Renata Prueba\nrenata@x.mx · +52 55 1234 5678 · CDMX\n\n## Experiencia\nAnalista en Marfil.\n")
    monkeypatch.setattr(documents, "CV_ROOT", tmp_path)
    cv = _source(mine={}).master()
    assert cv == "## Experiencia\nAnalista en Marfil." and "Renata" not in cv and "1234" not in cv


def test_an_interview_next_step_uses_the_booking_the_stage_and_never_says_to_wait_on_an_offer():
    import datetime as dt
    src = _source(today=dt.date(2026, 12, 15))
    booking = {"date": "2026-12-17", "time": "10:00", "zone": "America/Mexico_City"}
    row = {"status": "Phone Screen"}
    assert "preparar la entrevista" in src.next_step(row, {"booking": booking, "due": "2026-12-24"})
    assert "entrevista" in src.next_step(row, {"booking": {}, "due": ""}) and "sin fecha agendada" in src.next_step(row, {"booking": {}, "due": ""})
    past = {"date": "2026-12-10", "time": "10:00", "zone": "America/Mexico_City"}
    assert "contar cómo te fue" in src.next_step(row, {"booking": past, "due": ""})
    assert "esperar" not in src.next_step({"status": "Offer"}, {"booking": {}, "due": "2026-12-20"})
    assert "plazo normal de la etapa: 2026-12-20" in src.next_step({"status": "Applied"}, {"booking": {}, "due": "2026-12-20"})


def test_a_score_from_the_verified_reading_is_explained_by_that_reading_not_by_the_rules_fractions():
    res = {"final_score": 71, "fractions": {"title": 20}, "dim_max": {"title": 25},
           "fit": {"status": "ok", "responsibilities": [], "new": 0.3, "ideal_new": 30, "filters": []}}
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


def test_a_role_lookup_omits_the_fragments_with_a_name_nobody_saved_and_says_how_many():
    tools = _tools()
    source = tools.source
    original = source.role
    source.role = lambda key: (lambda r: (r[0], r[1] + " Consulta a Wendolyne Treviño para dudas.", r[2]))(original(key))
    text = tools.call("role", {"label": "vacante A"})
    assert "Wendolyne" not in text and agente.OMITTED in text and text.startswith("(Omití")
    assert "Marfil SA" in text  # the structured line keeps the company


def test_a_cut_text_keeps_the_omission_notice_and_gives_no_label_it_no_longer_shows():
    """Intent: the receipt and the visit's labels match the text that was handed over (review round 16)."""
    tools = _tools()
    source = tools.source
    original = source.role
    long_posting = "Hay que hablar con Wendolyne. " + "Hay trabajo de análisis. " * 400
    source.role = lambda key: (lambda r: (r[0], long_posting, r[2]))(original(key))
    text = tools.call("role", {"label": "vacante A"})
    assert len(text) <= agente.MAX_TEXT and text.startswith("(Omití") and "acorté el texto" in text and "Wendolyne" not in text
    base = copiloto.Labels()
    fork = base.fork()
    fork.vacancy(_row("z", "Zeta SA", "Piloto"))
    fork.person_for("Zeta SA", 0)
    fork.prune((set(), set()), base)
    assert fork.vacancies == {} and fork.people == {} and fork.known_people == {}


def test_the_master_cv_loses_its_name_and_contact_lines_before_the_first_section(tmp_path):
    tools = _tools()
    tools.source.master = lambda: "Renata Prueba\nrenata@x.mx · CDMX\n\n## Experiencia\nAnalista en Marfil.\n"
    cv = tools.call("master_cv", {})
    assert "Renata" not in cv and "CDMX" not in cv and "## Experiencia" in cv


def test_a_contact_position_with_a_name_nobody_saved_is_omitted():
    tools = _tools()
    tools.source.contacts = lambda company: ["Directora de datos", "Amiga de Octavio"]
    text = tools.call("contacts", {"company": "Marfil SA"})
    assert "persona 1 · Directora de datos" in text and "Octavio" not in text and "persona 2 · puesto omitido" in text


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

    tools = agente.Tools(Custom(), copiloto.Labels(), agente.Rules(salary=True), cap=agente.MAX_LOOKUPS)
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
            self.a["result"] = {"final_score": 82, "profile": "Quiroz", "fit": {"status": "ok", "new": 0.3, "ideal_new": 30, "responsibilities": [
                {"weight": "central", "quote": "q1", "why": "w", "avoid": ["Quiroz", "Analista"], "strengths": []}]}}

        def why(self, res, item=str):
            return agente_ui.Source.why(self, res, item)

        _caution = agente_ui.Source._caution

        def counts(self, shown=str):
            rows = [{"key": "k", "lane": "Quiroz", "status": "Applied", "score": 80, "title": "T", "company": "C"}]
            return agente_ui.Source.counts(types.SimpleNamespace(rows=rows, hist=[], today="2026-12-01"), shown)

        def profiles(self):
            return [("Analítica", {"aim": {"title_points": {"Quiroz": 3, "Analista": 2}}})]
        profile_facts = agente_ui.Source.profile_facts

    tools = agente.Tools(Custom(), copiloto.Labels(), agente.Rules(), cap=agente.MAX_LOOKUPS)
    listed, counted, profile = (tools.call(n, {}) for n in ("roles_to_decide", "counts", "search_profile"))
    assert "Quiroz" not in listed + counted + profile
    assert "perfil «nombre omitido»" in listed
    assert "lectura del modelo; ojo: toca lo que evitas ((valor omitido), Analista)" in listed  # each value of the list is judged before the wording is formed
    assert "Tipo de puesto «(valor omitido)»" in counted and "Quiroz" not in counted
    assert "títulos (valor omitido), Analista" in profile


def test_a_currency_that_is_not_a_three_letter_code_is_not_confirmed():
    from tooling import agente_ui
    src = agente_ui.Source.__new__(agente_ui.Source)
    assert src.floor({"comp": {"hard_floor": 60000, "currency": "pesos de Quiroz"}}) == "sueldo mínimo 60000 al año (la moneda no está confirmada)"


def test_a_question_with_an_unrecognised_capitalised_word_must_be_reworded_before_anything_is_sent():
    """Policy: a doubtful question is asked again locally, never cut and sent; the suggested ones need no rewording."""
    labels = copiloto.Labels()
    for question in ("¿Qué le digo a Fernando?", "¿Qué opinas de Florencia para la entrevista?", "Alba"):
        assert agente.needs_rewording(question, labels), question
    assert not any(agente.needs_rewording(q, labels) for q in copiloto.SUGGESTED)
    assert not agente.needs_rewording("¿Qué sigue con esa vacante?", labels)


def test_a_lowercase_name_is_not_recognised_and_a_question_keeps_only_its_recognised_fragments():
    """Policy: the question is built from recognised words, not from the absence of a name-like shape; it is asked
    again only when nothing usable remains."""
    labels = copiloto.Labels()
    assert agente.needs_rewording("florencia", labels) and agente.needs_rewording("¿Preparo florencia?", labels)
    assert not agente.needs_rewording("¿Preparo algo? Florencia opina.", labels)
    thread = agente.Thread()
    sent = agente.prompt(thread, "¿Cómo voy? Pregunta a florencia.", "2026-12-01")
    assert "florencia" not in sent and "¿Cómo voy?" in sent and agente.OMITTED in sent
    assert agente.needs_rewording("[correo omitido]", labels) and agente.needs_rewording("???", labels)


def test_a_lowercase_profile_title_is_omitted_before_it_is_formatted():
    """Policy: a profile value the person typed is shown only when recognised, in every list and breakdown."""
    from tooling import agente_ui

    class Custom(FakeSource):
        def profiles(self):
            return [("Analítica", {"aim": {"title_points": {"quiroz": 3, "analista de datos": 2}}})]
        profile_facts = agente_ui.Source.profile_facts
    text = agente.Tools(Custom(), copiloto.Labels()).call("search_profile", {})
    assert "quiroz" not in text and "(valor omitido), analista de datos" in text
    assert text.startswith("(Omití 2 fragmentos")  # the profile's own name is the second


def test_the_notice_counts_values_dropped_by_the_profile_and_position_checks_not_only_free_text():
    from tooling import agente_ui

    class Custom(FakeSource):
        def profiles(self):
            return [("Analítica", {"aim": {"title_points": {"quiroz": 3, "zamora": 2}}})]
        profile_facts = agente_ui.Source.profile_facts
    tools = agente.Tools(Custom(), copiloto.Labels())
    assert tools.call("search_profile", {}).startswith("(Omití 3 fragmentos")  # two titles and the profile name
    assert agente.Tools(FakeSource(), copiloto.Labels()).call("search_profile", {}).startswith("(Omití 1 fragmento ")


def test_one_notice_opens_the_whole_text_and_survives_the_cut():
    tools = _tools()
    source = tools.source
    posting = "Hay que hablar con Wendolyne. " + "Hay trabajo de análisis. " * 400
    original = source.role
    source.role = lambda key: (lambda r: (r[0], posting, r[2]))(original(key))
    cut = tools.call("role", {"label": "vacante A"})
    assert cut.startswith("(Omití") and cut.count("Omití") == 1 and len(cut) <= agente.MAX_TEXT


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


def test_the_notice_survives_notes_that_fill_the_limit_before_the_announcement():
    """Policy: the one notice counts what was omitted before the cut and says when the text was shortened."""
    tools = _tools(notes=True)
    source = tools.source
    original = source.role
    posting = "Hay que hablar con Wendolyne."
    source.role = lambda key: (lambda r: ({**r[0], "notes_raw": "Hay trabajo de análisis. " * 400}, posting, r[2]))(original(key))
    text = tools.call("role", {"label": "vacante A"})
    assert text.startswith("(Omití 1 fragmento") and "acorté el texto por su longitud" in text
    assert text.count("Omití") == 1 and len(text) <= agente.MAX_TEXT and "Wendolyne" not in text


def test_a_position_that_spans_lines_keeps_its_label_when_its_row_is_delivered_whole():
    """Policy: a row is one line, so a position with a line break neither loses «persona 1» nor reuses its number."""
    class Wrapped(FakeSource):
        def contacts(self, company):
            return ["Directora\nde datos", "Reclutadora"]
    tools = agente.Tools(Wrapped(), copiloto.Labels())
    text = tools.call("contacts", {"company": "Marfil SA"})
    assert "- persona 1 · Directora de datos" in text and "- persona 2 · Reclutadora" in text
    assert tools.labels.known() >= {"persona 1", "persona 2"}


def test_a_lookup_whose_free_text_had_no_verifiable_detail_says_so_and_keeps_the_structured_facts():
    """Policy: a posting written only in words Hunter cannot vouch for is not quoted; the answer is partial and the
    lookup says that no free-text detail could be verified."""
    tools = _tools()
    source = tools.source
    original = source.role
    source.role = lambda key: (lambda r: (r[0], "Buscamos a Wendolyne. Trabajarás con Octavio.", r[2]))(original(key))
    text = tools.call("role", {"label": "vacante A"})
    assert "Wendolyne" not in text and "Octavio" not in text and "Marfil SA" in text
    assert "Ningún fragmento de texto libre tuvo detalle verificable" in text.split("\n", 1)[0]
    source.role = lambda key: (lambda r: (r[0], "Hay trabajo de análisis. Buscamos a Wendolyne.", r[2]))(original(key))
    mixed = tools.call("role", {"label": "vacante A"})
    assert "Hay trabajo de análisis" in mixed and "detalle verificable" not in mixed


def test_a_word_that_is_also_a_name_is_never_recognised_on_its_own_even_after_a_role_with_it_was_shown():
    """Policy: «abril» or «Ruby» may be a month, a technology or a person, so a fragment with it is omitted in any case;
    a role that shows it as a company or title does not make it quotable in a question or a note."""
    labels = copiloto.Labels()
    labels.vacancy({"key": "k9", "company": "Abril Capital", "title": "Ruby Developer"})
    for question in ("¿Debo contactar a Abril?", "¿Debo contactar a abril?", "¿Debo contactar a Ruby?"):
        assert agente.needs_rewording(question, labels), question
    text, dropped = agente.omit_typed("Revisa la lista de empresas. Hay que llamar a abril.")
    assert (text, dropped) == (f"Revisa la lista de empresas. {agente.OMITTED}", 1)
    assert agente.omit_typed("¿Qué le digo a Ruby?") == (agente.OMITTED, 1)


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


def test_notes_and_reasons_arrive_as_their_recognised_sentences_only_where_the_rule_allows_them():
    """Policy: the allowed lookup carries each recognised sentence of a note, the denied one carries none."""
    for notes, expected in ((True, "Revisa la lista de empresas"), (False, None)):
        tools = _tools(notes=notes)
        tools.source.a["notes_raw"] = "Revisa la lista de empresas. Hablar con Wendolyne."
        text = tools.call("role", {"label": "vacante A"})
        assert ("Revisa la lista de empresas" in text) == bool(expected) and "Wendolyne" not in text


def test_an_unmarked_cut_says_so_and_the_partial_notice_judges_the_delivered_text():
    """Policy: a text cut to the limit opens with one notice even without omissions, and «no verifiable detail» is judged
    on what was delivered, not on what was read."""
    tools = _tools()
    posting = "Hay trabajo de análisis. " * 400
    tools.source.a["notes_raw"] = ""
    original = tools.source.role
    tools.source.role = lambda key: (lambda r: (r[0], posting, r[2]))(original(key))
    cut = tools.call("role", {"label": "vacante A"})
    assert cut.startswith("(Acorté el texto por su longitud.)") and len(cut) <= agente.MAX_TEXT
    assert "detalle verificable" not in cut
    tools = _tools(notes=True)
    tools.source.a["notes_raw"] = "Hablar con Wendolyne. " * 400
    original = tools.source.role
    tools.source.role = lambda key: (lambda r: (r[0], "Hay trabajo de análisis.", r[2]))(original(key))
    text = tools.call("role", {"label": "vacante A"})
    assert text.startswith("(Omití") and "acorté el texto" in text and "Hay trabajo de análisis" not in text
    assert "Ningún fragmento de texto libre tuvo detalle verificable" in text  # the safe sentence did not fit


def test_the_answer_says_which_delivered_lookup_had_no_verifiable_detail():
    """Policy: the visible answer names a lookup whose free text could not be verified, even if the model says nothing."""
    from tooling import agente_ui
    turn = {"labels": copiloto.Labels(), "question": "¿Qué dice?", "sentences": ["Analista."], "dropped": 0, "lookups": [],
            "proposals": [], "received": [{"label": "el anuncio", "bare": True, "text": "x", "name": "role", "args": {}}],
            "sent": "q", "refused": [], "uncertain": []}
    page = agente_ui.Views._turn(agente_ui.Views, None, turn, "2026-12-15")
    answer = page.split("<div class=said>")[1].split("<details>")[0]  # the receipt below names the lookup anyway
    assert "no pude comprobar ningún texto libre" in answer and "«el anuncio»" in answer
    turn["received"][0]["bare"] = False
    assert "no pude comprobar" not in agente_ui.Views._turn(agente_ui.Views, None, turn, "2026-12-15")


def test_a_reason_in_the_history_is_delivered_as_its_recognised_sentence_only_where_notes_are_allowed():
    """Policy: the history's written reason follows the notes rule and each of its sentences is judged alone."""
    for notes in (True, False):
        tools = _tools(notes=notes)
        original = tools.source.history
        tools.source.history = lambda: [({**h, "reason": "Revisa la lista de empresas. Me cae mal Wendolyne."}, row)
                                        for h, row in original()]
        text = tools.call("history", {})
        assert ("motivo: Revisa la lista de empresas" in text) == notes
        assert "Wendolyne" not in text and ("fragmento omitido" in text) == notes


def test_a_lookup_whose_only_free_text_is_a_masked_email_says_it_had_no_verifiable_detail():
    """Policy: a marker such as the one that hides an email is not detail; the lookup says so even with no other omission."""
    tools = _tools(notes=True)
    tools.source.a["notes_raw"] = "marta.ibarra@ejemplo.mx"
    original = tools.source.role
    tools.source.role = lambda key: (lambda r: (r[0], "", r[2]))(original(key))
    text = tools.call("role", {"label": "vacante A"})
    assert text.startswith("(") and "Ningún fragmento de texto libre tuvo detalle verificable" in text.split("\n", 1)[0]
    assert "ejemplo.mx" not in text


def test_the_posting_is_not_delivered_detail_when_its_words_only_appear_in_the_title_line():
    """Policy: detail is judged where the free text lies, not by finding its words anywhere in the delivered text."""
    tools = _tools(notes=True)
    tools.source.a["notes_raw"] = "Hablar con Wendolyne. " * 400
    original = tools.source.role
    tools.source.role = lambda key: (lambda r: (r[0], "Analista de planeación.", r[2]))(original(key))
    text = tools.call("role", {"label": "vacante A"})
    assert "«Analista de planeación»" in text.split("\n", 2)[1]  # the title line carries the words
    assert "Ningún fragmento de texto libre tuvo detalle verificable" in text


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


def test_a_role_shown_with_a_name_like_word_does_not_make_that_word_quotable_in_the_question_or_the_turns():
    """Policy: the company and title of a role are fields of its row, never a licence to quote the same word elsewhere."""
    thread = agente.Thread()
    thread.labels.vacancy({"key": "k9", "company": "Abril Capital", "title": "Ruby Developer"})
    thread.turns.append({"question": "¿Qué le digo a Ruby? Revisa la lista.", "sentences": ["Habla con Ruby."]})
    sent = agente.prompt(thread, "¿Debo contactar a Ruby? ¿Qué sigue?", "2026-12-15")
    assert "Ruby" not in sent and "Abril" not in sent
    assert "Revisa la lista." in sent and "¿Qué sigue?" in sent


def test_a_history_row_keeps_its_label_when_its_reason_is_delivered_whole():
    """Policy: only the labels of rows delivered whole are given out, and a row with a recognised reason is whole."""
    tools = _tools(notes=True)
    original = tools.source.history
    tools.source.history = lambda: [({**h, "reason": "Revisa la lista de empresas."}, row) for h, row in original()]
    text = tools.call("history", {})
    assert "motivo: Revisa la lista de empresas." in text and "(Ónix Corp)" in text
    assert "b" in tools.labels.vacancies


def test_a_lookup_whose_only_free_text_was_a_known_name_says_it_had_no_verifiable_detail():
    """Policy: a name replaced by «una persona» is no detail; the lookup says so even when no fragment was omitted."""
    tools = _tools(notes=True)
    tools.source.a["notes_raw"] = "Marta Ibarra"
    original = tools.source.role
    tools.source.role = lambda key: (lambda r: (r[0], "", r[2]))(original(key))
    text = tools.call("role", {"label": "vacante A"})
    assert "Marta" not in text
    assert "Ningún fragmento de texto libre tuvo detalle verificable" in text.split("\n", 1)[0]
    assert tools.received[-1]["bare"]


def test_a_region_word_that_is_also_a_given_name_is_not_recognised_but_other_places_are():
    """Policy: «América» may be a person, so a fragment with it is omitted; a plain place stays."""
    labels = copiloto.Labels()
    assert agente.needs_rewording("¿Debo contactar a América?", labels)
    assert agente.omit_typed("Revisa la lista. Hoy es lunes en Monterrey.") == ("Revisa la lista. Hoy es lunes en Monterrey.", 0)
    assert agente.omit_typed("Habla con América.")[1] == 1


def test_a_greeting_beside_a_saved_name_masked_by_the_scrub_asks_for_rewording():
    """Policy: «Hola de nuevo. Marta Ibarra» lost its request to the scrub, so only the greeting is left."""
    labels = copiloto.Labels()
    names = agente.name_pattern(["Marta Ibarra"], [])
    assert agente.needs_rewording("Hola de nuevo. Marta Ibarra", labels, names)
    assert not agente.needs_rewording("Hola de nuevo. ¿Qué vacantes tengo que revisar? Marta Ibarra", labels, names)


def test_a_free_text_sentence_the_limit_cuts_is_not_verifiable_detail():
    """Policy: only a sentence delivered whole counts as detail, so a single cut letter does not."""
    tools = _tools(notes=True)
    tools.source.a["notes_raw"] = ""
    original = tools.source.role
    tools.source.role = lambda key: (lambda r: (r[0], "Revisa la lista de empresas. " * 400, r[2]))(original(key))
    cut_text = tools.call("role", {"label": "vacante A"})
    assert "Ningún fragmento de texto libre tuvo detalle verificable" not in cut_text
    tools.source.role = lambda key: (lambda r: (r[0], "Revisa la lista de empresas " * 300 + ".", r[2]))(original(key))
    assert "Ningún fragmento de texto libre tuvo detalle verificable" in tools.call("role", {"label": "vacante A"})


def test_the_avoid_values_come_with_the_ranked_item_not_from_its_quote():
    """Policy: two responsibilities may share a quote; the caution names the values of the one that ranks first."""
    from tooling import cards_html
    fit = {"status": "ok", "new": 0.3, "ideal_new": 30, "responsibilities": [
        {"weight": "secondary", "quote": "q", "why": "w", "avoid": ["Secundario"], "strengths": ["x"]},
        {"weight": "central", "quote": "q", "why": "w", "avoid": ["Central"], "strengths": []}]}
    res = {"final_score": 70, "fit": fit}
    assert cards_html.caution_avoid(res) == ["Central"]
    assert cards_html.why_parts(res)[1] == "toca lo que evitas (Central)"


def test_the_first_step_reads_no_free_text_and_does_not_offer_the_tools_that_only_hold_it(monkeypatch):
    """Policy: the first step ships with the free-text lookups deferred and every privacy guarantee kept."""
    monkeypatch.setattr(agente, "FREE_TEXT", False)
    tools = _tools(notes=True, salary=True)
    offered = {t["name"] for t in agente.active()}
    assert not offered & {"master_cv", "interview_stories"} and len(offered) == len(agente.TOOLS) - 2
    for name, args in (("role", {"label": "vacante A"}), ("history", {}), ("contacts", {"company": "Marfil SA"}),
                       ("search_profile", {}), ("roles_in_progress", {}), ("counts", {})):
        tools.call(name, args)
    text = tools.sent()
    assert "Tus notas" not in text and "TEXTO DE LA VACANTE" not in text and "Buscamos analista" not in text
    assert "Marta" not in text and "marta.ibarra" not in text and "Pedro" not in text
    assert "Puntaje: 82 de 100" in text and "sueldo mínimo 60000 MXN al año" in text
    with pytest.raises(agente.Refusal, match="no existe"):
        tools.call("master_cv", {})


def test_a_greeting_and_a_connector_left_between_two_masked_saved_names_asks_for_rewording():
    """Intent: «reformular» when nothing usable is left; the connector that remains between two masked names is no request."""
    labels = copiloto.Labels()
    names = agente.name_pattern(["Marta Ibarra", "Ana Vidal"])
    assert agente.needs_rewording("Hola de nuevo. Marta Ibarra y Ana Vidal", labels, names)
    assert not agente.needs_rewording("Hola de nuevo. Revisa mis vacantes y Marta Ibarra", labels, names)


def test_the_catalogue_offers_ten_tools_two_of_them_proposals_and_refuses_the_two_retired_names(monkeypatch):
    """Policy: the first step offers eight lookups and two proposals; the two free-text lookups are not callable."""
    monkeypatch.setattr(agente, "FREE_TEXT", False)
    offered = [t["name"] for t in agente.active()]
    assert len(offered) == 10 and sum(t["name"] in {p["name"] for p in agente.PROPOSALS} for t in agente.active()) == 2
    tools = _tools()
    for retired in ("master_cv", "interview_stories"):
        assert retired not in offered
        with pytest.raises(agente.Refusal, match="no existe"):
            tools.call(retired, {})


def test_the_real_source_leaves_posting_and_contact_positions_out_while_free_text_is_deferred(tmp_path, monkeypatch):
    """Policy: the shipped step reads no posting and no contact position, at the boundary where they are read."""
    from tooling import discover
    monkeypatch.setattr(discover, "OPPS_DIR", str(tmp_path / "Opportunities"))
    jd = tmp_path / "Opportunities" / "marfil" / "JD.md"
    jd.parent.mkdir(parents=True)
    jd.write_text("Texto del anuncio de Marfil.")
    row = {"key": "a", "company": "Marfil SA", "title": "Analista", "jd_path": str(jd), "result": {"final_score": 82}}
    contact = type("Book", (), {"for_role": staticmethod(lambda company: [{"position": "Directora de Marfil"}])})
    src = _source(candidates_=[row], rows=[], profiles_=[], connections=contact)
    monkeypatch.setattr(agente, "FREE_TEXT", False)
    assert src.role("a") == (row, "", {"final_score": 82}) and src.contacts("Marfil SA") == [""]
    monkeypatch.setattr(agente, "FREE_TEXT", True)
    assert src.contacts("Marfil SA") == ["Directora de Marfil"]


def test_a_question_reaches_the_prompt_only_as_hunters_sentences_and_a_name_stays_home(monkeypatch):
    """Policy: with free text deferred the typed words never leave; a topic is a sentence Hunter wrote."""
    monkeypatch.setattr(agente, "FREE_TEXT", False)
    labels = copiloto.Labels()
    assert agente.needs_rewording("¿Debo hablar con Ella Rust?", labels)
    assert not any(agente.needs_rewording(q, labels) for q in copiloto.SUGGESTED)
    thread = agente.Thread()
    thread.labels = labels
    text = agente.prompt(thread, "¿Qué vacantes decido primero, Ella Rust?", "2026-12-15")
    assert text == ("Hoy: 2026-12-15\nPREGUNTA ACTUAL\n"
                    "La persona pregunta por las vacantes que tiene por decidir y cuál conviene priorizar.")


def test_a_label_the_visit_gave_out_is_named_beside_a_topic_and_never_alone(monkeypatch):
    monkeypatch.setattr(agente, "FREE_TEXT", False)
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
    """Intent: the maintainer chose whole rows with a notice when not every count fits (a cut «125» must not read as «12»)."""
    monkeypatch.setattr(agente, "FREE_TEXT", False)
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
