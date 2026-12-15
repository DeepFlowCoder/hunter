"""Tu copiloto (approved plan, part «hunter-copiloto»; Vision: a question may go to a model, with the person's
own key, as a summary with each job's public company beside a label and contacts as labels, never notes, CV, emails, salary or people's names).
Everything runs on a synthetic search, fake transports and the stub Keychain: no network, no real data."""
import json
import os
import re
import time

import pytest
import yaml

from tooling import copiloto, copiloto_ui, providers, second_reader as sr, ui_base
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_providers import KEY, Store

TODAY = "2026-12-08"
SECRET_NOTE = "mi sueldo actual es 61000 y mi jefa Marta Ibarra no sabe"


def _scored(key, company, title, score, rec, ref=""):
    return {"key": key, "company": company, "title": title, "status": "", "notes_raw": SECRET_NOTE,
            "salary": "MXN 480000", "ref_state": ref,
            "result": {"final_score": score, "recommendation": rec, "profile": "Analítica", "deltas": []}}


@pytest.fixture
def mexico_clock():
    """The card shows a booking in the viewer's own zone, so its 11:00 holds only on a Mexico City clock (CI runs in UTC)."""
    before = os.environ.get("TZ")
    os.environ["TZ"] = "America/Mexico_City"
    time.tzset()
    yield
    if before is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = before
    time.tzset()


@pytest.fixture
def search(env, monkeypatch, mexico_clock):
    """Two roles above the threshold, one below it with a confirmed referral, one applied and late, one
    technical interview booked in two days with three chosen stories."""
    interview = {"key": "i", "company": "Zafiro Labs", "title": "Líder de datos en Zafiro Labs",
                 "status": "Technical", "date_added": "2026-11-20", "folder": str(env.opps / "zafiro")}
    (env.opps / "zafiro").mkdir(parents=True)
    from tooling import prep
    prep.set_agenda(interview, "Technical", "2026-12-10", "11:00", "America/Mexico_City")
    late = {"key": "l", "company": "Cobre Norte", "title": "Analista senior", "status": "Applied",
            "date_added": "2026-11-01", "notes_raw": SECRET_NOTE}
    candidates = [_scored("a", "Marfil SA", "Analista de planeación", 82, "APPLY"),
                  _scored("b", "Ónix Corp", "Gerente de datos", 78, "APPLY"),
                  _scored("c", "Jade Group", "Jefa de operaciones", 66, "CONSIDER", ref="confirmed"),
                  _scored("d", "Ámbar", "Coordinador", 66, "CONSIDER", ref="sent")]
    hist = [{"key": "l", "status": "Applied", "snapshot_date": "2026-11-02", "op": "app-decide"},
            {"key": "i", "status": "Technical", "snapshot_date": "2026-12-01", "op": "app-decide"}]
    return copiloto.situation(candidates, [late, interview], hist, TODAY,
                              lambda row: ["Historia 1", "Historia 2", "Historia 3"] if row["key"] == "i" else [])


def test_the_situation_reads_what_waits_from_the_existing_rules(search):
    assert [c["key"] for c in search["apply"]] == ["a", "b"]  # over the threshold
    assert [c["key"] for c in search["referral"]] == ["c"]  # under it, only with the referral confirmed
    assert [(r["key"], c["label"], c["age"], over) for r, c, over in search["stuck"]] == [("l", "Postulada", 36, 22)]
    assert [(r["key"], when, days, stories) for r, _, when, days, stories in search["interviews"]] == [
        ("i", "jue 10 dic, 11:00", 2, ["Historia 1", "Historia 2", "Historia 3"])]


def test_the_envelope_has_counts_stages_days_scores_titles_profiles_and_public_companies_but_no_private_text(search):
    text, labels = copiloto.envelope(search, "¿Qué hago con Marfil SA hoy?")
    assert text == "\n".join([
        "SITUACIÓN DE LA BÚSQUEDA (cada vacante lleva una etiqueta «vacante» con una letra y cada contacto es una «persona» con un número; no hay nombres de personas)",
        "Hoy: 2026-12-08",
        "Por decidir sobre el umbral de postular: 2",
        "- vacante A · Marfil SA: «Analista de planeación» · perfil «Analítica» · puntaje 82 de 100",
        "- vacante B · Ónix Corp: «Gerente de datos» · perfil «Analítica» · puntaje 78 de 100",
        "Sin decidir, con la referencia confirmada que necesitan para postular: 1",
        "- vacante C · Jade Group: «Jefa de operaciones» · perfil «Analítica» · puntaje 66 de 100 · "
        "debajo del umbral de postular de su perfil · referencia confirmada de persona 1",
        "Vacantes que pasaron el plazo de su etapa: 1",
        "- vacante D · Cobre Norte: «Analista senior» · etapa Postulada · 36 días en la etapa · 22 días después de su plazo",
        "Entrevistas en los próximos 7 días: 1",
        "- vacante E · Zafiro Labs: «Líder de datos en Zafiro Labs» · etapa Técnica · en 2 días · 3 historias elegidas",
        "",
        "PREGUNTA",
        "¿Qué hago con Marfil SA hoy?"])
    for private in ("Ámbar", "Marta", "61000", "480000", "MXN", "sueldo", "Historia 1"):
        assert private not in text
    assert labels.vacancies["a"]["name"] == "Marfil SA · Analista de planeación"
    assert labels.people == {"persona 1": "tu contacto en Jade Group"}


def test_a_long_question_is_cut_and_a_blank_one_asks_what_to_do_today(search):
    assert copiloto.envelope(search, "x" * 500)[0].endswith("PREGUNTA\n" + "x" * copiloto.MAX_QUESTION)
    assert copiloto.envelope(search, "  \n ")[0].endswith("PREGUNTA\n¿Qué hago hoy?")


def test_verify_drops_a_sentence_with_a_figure_a_label_or_a_link_that_the_envelope_never_had(search):
    sent, _ = copiloto.envelope(search)
    answer = {"oraciones": ["Empieza por vacante A: tiene 82 puntos.",
                            "La vacante B suma 95 puntos.",            # 95 was never sent
                            "Escribe a persona 2 hoy.",                # no such person
                            "Mira la vacante Z.",                      # no such vacancy
                            "Abre https://example.com/oferta ahora.",
                            "Tu entrevista de la vacante E es en 2 días.",
                            "La vacante a la que aplicaste puede esperar."],  # «vacante a»: a preposition, not a label
              "vacantes": ["vacante A", "vacante Z", "vacante E", "vacante A", "cualquier cosa"]}
    sentences, vacancies, dropped = copiloto.verify(answer, sent)
    assert sentences == ["Empieza por vacante A: tiene 82 puntos.", "Tu entrevista de la vacante E es en 2 días.",
                         "La vacante a la que aplicaste puede esperar."]
    assert vacancies == ["vacante A", "vacante E"] and dropped == 4


def _api(calls, **answer):
    reply = {"oraciones": ["Empieza por vacante A: tiene 82 puntos.", "Y suma 99 puntos más."],
             "vacantes": ["vacante A"], **answer}

    def call(text, key, **kw):
        calls.append((text, key, kw))
        kw["usage"].update({"input_tokens": 700, "output_tokens": 90})
        return json.dumps(reply)
    return call


def test_a_confirmed_question_sends_exactly_the_reviewed_text_and_puts_names_back_only_on_screen(search):
    keychain = Store()
    snapshot = copiloto.preview(search, "¿Con cuál empiezo?")
    calls = []
    result = copiloto.ask(search, snapshot, True, keychain=keychain, api=_api(calls))
    assert [(t, k) for t, k, _ in calls] == [(snapshot["text"], KEY)]
    assert calls[0][2]["schema"] == copiloto.SCHEMA and calls[0][2]["model"] == "claude-haiku-5-5"
    assert result["sentences"] == ["Empieza por vacante A: tiene 82 puntos."] and result["dropped"] == 1
    page = copiloto_ui.Views.answer(result, snapshot)
    assert "<b>Marfil SA · Analista de planeación</b>" in page and "vacante A" not in page
    assert 'href="/vacante?k=a"' in page and "no se guarda" in page


def test_the_log_keeps_use_and_cost_never_the_question_or_the_answer(search):
    snapshot = copiloto.preview(search, "¿Con cuál empiezo?")
    copiloto.ask(search, snapshot, True, keychain=Store(), api=_api([]))
    log = (sr.DIR / "uso.jsonl").read_text(encoding="utf-8")
    entry = json.loads(log)
    assert entry["via"] == "asistente" and entry["ok"] and entry["input_tokens"] == 700 and entry["output_tokens"] == 90
    for content in ("empiezo", "Marfil", "vacante A", "puntos"):
        assert content not in log
    assert sr.daily_usage()["usd"] == pytest.approx((700 * 0.10 + 90 * 0.50) / 1e6)


def test_nothing_leaves_and_the_key_is_not_read_without_a_confirmed_current_review(search):
    snapshot = copiloto.preview(search, "¿Con cuál empiezo?")
    keychain, calls = Store(), []
    reads = []
    keychain.get = lambda account: reads.append(account) or KEY
    with pytest.raises(copiloto.Unavailable, match="Revisa de nuevo"):
        copiloto.ask(search, snapshot, False, keychain=keychain, api=_api(calls))
    sr.set_selection("asistente", "deepseek", "deepseek-flash")  # another company than the one reviewed
    with pytest.raises(copiloto.Unavailable, match="Revisa de nuevo"):
        copiloto.ask(search, snapshot, True, keychain=keychain, api=_api(calls))
    assert calls == [] and reads == []


def test_an_empty_daily_budget_stops_the_question_before_the_key_is_read(search):
    snapshot = copiloto.preview(search, "¿Con cuál empiezo?")
    sr.set_daily_budget(0)
    reads = []
    keychain = Store()
    keychain.get = lambda account: reads.append(account) or KEY
    with pytest.raises(copiloto.Unavailable, match="presupuesto diario"):
        copiloto.ask(search, snapshot, True, keychain=keychain, api=_api([]))
    assert reads == []


def test_without_a_saved_key_the_question_says_so_and_sends_nothing(search):
    snapshot = copiloto.preview(search, "¿Con cuál empiezo?")
    calls = []
    with pytest.raises(copiloto.Unavailable, match="Falta tu clave de Anthropic"):
        copiloto.ask(search, snapshot, True, keychain=Store(key=""), api=_api(calls))
    assert calls == []


def test_a_reply_outside_the_fixed_shape_is_an_error_and_shows_no_text(search):
    snapshot = copiloto.preview(search, "¿Con cuál empiezo?")
    with pytest.raises(copiloto.Unavailable):
        copiloto.ask(search, snapshot, True, keychain=Store(),
                     api=lambda text, key, **kw: json.dumps({"respuesta": "texto libre"}))


def test_html_in_a_sentence_is_dropped_and_anything_left_is_escaped(search):
    snapshot = copiloto.preview(search, "¿Con cuál empiezo?")
    result = copiloto.ask(search, snapshot, True, keychain=Store(), api=_api(
        [], oraciones=["Mira <b>esto</b> en vacante A.", "Prefiere vacante A & vacante B."], vacantes=[]))
    assert result["sentences"] == ["Prefiere vacante A & vacante B."]
    assert "&amp;" in copiloto_ui.Views.answer(result, snapshot)


def test_the_assistant_is_a_use_with_a_price_a_budgeted_via_and_the_company_named(search):
    assert providers.USES["asistente"]["name"] and "asistente" in sr.BUDGET_VIAS
    assert providers.estimate("asistente", "anthropic", "claude-haiku-5-5") == pytest.approx((900 * 0.10 + 300 * 0.50) / 1e6)
    assert "nunca notas, CV, correos, sueldo ni nombres de personas" in providers.USES["asistente"]["data"]


def test_the_conversation_offers_the_copilot_only_for_what_local_rules_do_not_understand_and_a_question_goes_through_a_review(running):
    b = running.browser
    assert "action=/conversacion" in b.get("/")[2]
    typed = b.post("/conversacion", {"csrf": b.csrf(), "texto": "¿Qué piensas de mi semana?", "panel": "proceso"})[2]
    assert "¿Pregunto al copiloto?" in typed and "action=/copiloto/revisar" in typed
    assert "name=pregunta value=\"¿Qué piensas de mi semana?\"" in typed
    assert [label for _, label in ui_base.NAV] == ["Conversación", "Tu copiloto", "Proceso", "Historial", "Biblioteca"]
    status, _, review = b.post("/copiloto/revisar", {"csrf": b.csrf(), "pregunta": "¿Con cuál empiezo hoy?"})
    assert status == 200 and "Revisar antes de enviar" in review and "Anthropic (EE. UU.)" in review
    assert "Los nombres de las empresas de tus vacantes sí van" in review and "revisa que no lleve nombres de personas" in review
    text = re.search(r"<pre[^>]*>(.*?)</pre>", review, re.S).group(1)
    assert "PREGUNTA\n¿Con cuál empiezo hoy?" in text and "Por decidir sobre el umbral de postular:" in text


def test_confirming_without_a_saved_key_goes_back_home_with_the_reason_and_sends_nothing(running, monkeypatch):
    b = running.browser
    sent = []
    monkeypatch.setattr(providers, "call", lambda *a, **kw: sent.append(a))
    review = b.post("/copiloto/revisar", {"csrf": b.csrf(), "sugerida": "0"})[2]
    token = re.search(r'name=revision value="([^"]+)"', review).group(1)
    status, headers, _ = b.post("/copiloto/preguntar", {"csrf": b.csrf(), "revision": token, "confirmo": "si"})
    assert status == 303 and headers["Location"] == "/" and sent == []
    assert "Falta tu clave de Anthropic" in b.get("/")[2]
    assert b.post("/copiloto/preguntar", {"csrf": b.csrf(), "revision": token, "confirmo": "si"})[0] == 303  # a used review is gone
    assert "La revisión venció" in b.get("/")[2]


def test_settings_lists_the_assistant_next_to_the_other_uses_with_its_company_and_data(running):
    page = running.browser.get("/ajustes/claude")[2]
    assert "Tu copiloto" in page and "Preguntas en la Conversación." in page and "tu pregunta tal como la escribes" in page


def test_labels_are_checked_in_any_capitalization_and_the_envelope_header_is_not_a_label(search):
    sent, _ = copiloto.envelope(search)
    answer = {"oraciones": ["Vacante Z merece una mirada.", "Persona 3 puede ayudarte.", "La vacante X es la clave.",
                            "Vacante A va primero.", "Persona 1 confirmó su referencia."],
              "vacantes": ["Vacante A", "Vacante A", "Vacante Z"]}
    sentences, vacancies, dropped = copiloto.verify(answer, sent)
    assert sentences == ["Vacante A va primero.", "Persona 1 confirmó su referencia."]
    assert vacancies == ["vacante A"] and dropped == 3
    result = {"sentences": sentences, "vacancies": vacancies, "dropped": dropped, "company": "Anthropic",
              "labels": copiloto.envelope(search)[1]}
    page = copiloto_ui.Views.answer(result, {"question": ""})
    assert "<b>Marfil SA · Analista de planeación</b></a> va primero." in page
    assert 'href="/vacante?k=a"' in page.split("<ul>")[1]  # the closing link survives a capitalized label
    assert "<b>tu contacto en Jade Group</b> confirmó su referencia." in page and "Vacante" not in page


def test_a_role_still_preparing_is_not_called_an_application_waiting_for_an_answer(env):
    preparing = {"key": "p", "company": "Lirio", "title": "Analista", "status": "To Apply", "date_added": "2026-11-01"}
    hist = [{"key": "p", "status": "To Apply", "snapshot_date": "2026-11-02", "op": "app-decide"}]
    sit = copiloto.situation([], [preparing], hist, TODAY)
    text = copiloto.envelope(sit)[0]
    assert "Vacantes que pasaron el plazo de su etapa: 1" in text and "etapa Preparando" in text
    assert "Sin respuesta" not in text and "postulación" not in text


@pytest.mark.parametrize("failure", [yaml.YAMLError("bad header"), TypeError("not a mapping"), OSError("gone")])
def test_a_damaged_bank_never_stops_the_home_from_counting_stories(failure, monkeypatch):
    class Prep:
        def assemble(self, row, round_name):
            raise failure
    views = copiloto_ui.Views(type("App", (), {"targets_path": None})(), Prep())
    monkeypatch.setattr(copiloto_ui.core, "find_row", lambda key, targets: {"key": key, "status": "Technical"})
    assert views.stories_for({"key": "i"}) == []


def test_last_search_reads_the_newest_report_name(tmp_path):
    for name in ("2026-12-01-discovery.json", "2026-12-05-discovery.json", "2026-12-07-triage.md"):
        (tmp_path / name).write_text("{}")
    assert copiloto.last_search(str(tmp_path)) == "2026-12-05"
    assert copiloto.last_search(str(tmp_path / "missing")) is None


def test_an_answer_that_names_a_role_label_the_visit_never_had_is_dropped():
    sent = "- vacante A · Marfil SA: «Analista»"
    kept, dropped = copiloto.verify_free("Revisa la vacante A. Revisa la vacante AAA. Revisa la vacante Z.", sent)
    assert kept == ["Revisa la vacante A."] and dropped == 2


def test_a_label_only_the_question_mentioned_is_not_one_the_visit_assigned():
    sent = "PREGUNTA ACTUAL\n¿Existe la vacante AAA?\n- vacante A · Marfil SA: «Analista»"
    answer = "Postúlate a la vacante AAA. Mira la vacante A."
    assert copiloto.verify_free(answer, sent) == (["Postúlate a la vacante AAA. Mira la vacante A."], 0)  # the text alone allows it
    assert copiloto.verify_free(answer, sent, {"vacante A"}) == (["Mira la vacante A."], 1)
    kept, vacancies, dropped = copiloto.verify({"oraciones": ["Postúlate a la vacante AAA."], "vacantes": ["vacante AA"]}, sent, {"vacante A"})
    assert (kept, vacancies, dropped) == ([], [], 1)
    labels = copiloto.Labels()
    labels.vacancy({"key": "k", "company": "c", "title": "t"})
    labels.person_for("c", 0)
    assert labels.known() == {"vacante A", "persona 1"}
