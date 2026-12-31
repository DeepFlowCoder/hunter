"""«Armar mis listas con IA» (approved plan, part «la IA arma tus listas»; Vision: the answers to questions 1 to 5
may go to a model after an on-screen review, and salary, currency, modality, places and the master CV never do).
Every test runs on fake transports and the stub Keychain: no network, no real credential store."""
import json
import secrets

import pytest
import yaml

from tooling import providers, role_fit, second_reader as sr, state_file, survey, survey_ai
from tests.support_survey import FORM, _Form, _post
from tests.support_providers import KEY, Store as _Store, _response
from tests.support_role_fit import profile

ANSWERS = survey.clean(FORM)


class Store(_Store):
    def __init__(self, key=KEY):
        super().__init__(key)
        self.reads = 0

    def get(self, account):
        self.reads += 1
        return super().get(account)


@pytest.fixture(autouse=True)
def private_survey(tmp_path, monkeypatch):
    monkeypatch.setattr(survey, "PATH", str(tmp_path / "private" / "encuesta.json"))


def answer(**over):
    items = {"do": [{"text": "Análisis de datos para decisiones", "source": "análisis de datos para decisiones"},
                    {"text": "Mejorar procesos", "source": "mejora de procesos"}],
             "avoid": [{"text": "Ventas en frío", "source": "ventas en frío"}],
             "strengths": [{"text": "SQL", "source": "SQL"}, {"text": "Coordinar equipos", "source": "coordinación de equipos"}],
             "learn": [{"text": "Aprendizaje automático aplicado", "source": "aprendizaje automático aplicado"}]}
    return {**items, **over}


def api(calls, raw=None):
    def call(text, key, **kw):
        calls.append((text, key, kw))
        kw["usage"].update({"input_tokens": 1400, "output_tokens": 500})
        return json.dumps(answer() if raw is None else raw)
    return call


def test_the_text_that_leaves_holds_answers_1_to_5_and_never_salary_currency_modality_or_places():
    text = survey_ai.context(ANSWERS)
    for sent in ("análisis de datos para decisiones", "ventas en frío", "coordinación de equipos",
                 "aprendizaje automático aplicado", "senior"):
        assert sent in text
    for kept_home in ("480000", "480,000", "MXN", "hibrido", "CDMX", "remote mexico"):
        assert kept_home not in text


def test_an_answer_with_no_question_1_to_4_has_nothing_to_send():
    with pytest.raises(ValueError, match="al menos una de las preguntas 1 a 4"):
        survey_ai.context({"level": "senior", "salary": 500000})


def test_an_item_whose_source_words_are_not_in_the_answers_is_dropped_and_counted():
    proposed = answer(do=answer()["do"] + [{"text": "Dirigir una startup de cohetes", "source": "dirigir cohetes"}],
                      strengths=[{"text": "Rust", "source": "SQL y Rust"}])
    lists, dropped = survey_ai.verify(survey_ai._validate(json.dumps(proposed)), ANSWERS)
    assert dropped == 2
    assert lists["do"] == ["*Análisis de datos para decisiones", "Mejorar procesos"]
    assert lists["strengths"] == []


def test_top_marks_come_from_the_persons_stars_never_from_the_model():
    proposed = answer(strengths=[{"text": "Python", "source": "Python"}, {"text": "SQL", "source": "SQL"}])
    lists, dropped = survey_ai.verify(survey_ai._validate(json.dumps(proposed)), ANSWERS)
    assert lists["strengths"] == ["Python", "*SQL"] and dropped == 0


def test_review_text_must_still_match_and_be_confirmed_before_any_key_is_read():
    snapshot = survey_ai.preview(ANSWERS)
    store, calls = Store(), []
    for answers, snap, confirmed in ((ANSWERS, snapshot, False), ({**ANSWERS, "do": "otra cosa"}, snapshot, True)):
        with pytest.raises(ValueError, match="Revisa de nuevo"):
            survey_ai.propose(answers, snap, confirmed, keychain=store, api=api(calls))
        assert store.reads == 0
    sr.set_selection("perfil", "deepseek", "deepseek-flash")  # another company than the one reviewed
    with pytest.raises(ValueError, match="Revisa de nuevo"):
        survey_ai.propose(ANSWERS, snapshot, True, keychain=store, api=api(calls))
    assert store.reads == 0 and calls == [] and list(sr._usage_entries()) == []


def test_default_is_anthropic_haiku_and_the_spend_is_logged_outside_the_daily_budget():
    assert sr.selection("perfil") == {"provider": "anthropic", "model": "claude-haiku-5-5"}
    snapshot = survey_ai.preview(ANSWERS)
    assert snapshot["cost"] < 0.01
    calls = []
    saved = survey_ai.propose(ANSWERS, snapshot, True, keychain=Store(), api=api(calls))
    (text, key, kw), = calls
    assert text == snapshot["text"] and key == KEY and kw["model"] == "claude-haiku-5-5"
    assert saved["dropped"] == 0 and saved["lists"]["strengths"] == "*SQL\nCoordinar equipos"
    (entry,) = list(sr._usage_entries())
    assert entry["via"] == "perfil" and entry["via"] not in sr.BUDGET_VIAS and entry["ok"]


def test_deepseek_goes_through_providers_call_with_the_reviewed_text():
    sr.set_selection("perfil", "deepseek", "deepseek-flash")
    snapshot = survey_ai.preview(ANSWERS)
    assert snapshot["provider"] == "deepseek"
    sent = []

    def opener(request, timeout):
        sent.append(json.loads(request.data))
        return _response({"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer())}}],
                          "usage": {"prompt_tokens": 1300, "completion_tokens": 400}})
    saved = survey_ai.propose(ANSWERS, snapshot, True, keychain=Store(),
                              api=lambda text, key, **kw: providers.call(text, key, opener, **kw))
    assert sent[0]["messages"][1]["content"] == snapshot["text"] and sent[0]["model"] == "deepseek-flash"
    assert saved["provider"] == "deepseek" and saved["dropped"] == 0
    (entry,) = list(sr._usage_entries())
    assert entry["provider"] == "deepseek" and entry["via"] == "perfil"


def test_no_key_no_price_and_a_failed_call_say_so_and_store_nothing(monkeypatch):
    snapshot = survey_ai.preview(ANSWERS)
    with pytest.raises(ValueError, match="clave"):
        survey_ai.propose(ANSWERS, snapshot, True, keychain=Store(None), api=api([]))

    def failing(text, key, **kw):
        raise sr.coach.APIError("network", "x")
    with pytest.raises(ValueError, match="No pude consultar"):
        survey_ai.propose(ANSWERS, snapshot, True, keychain=Store(), api=failing)
    assert survey_ai.current(ANSWERS) is None
    monkeypatch.delitem(providers.PRICES, "claude-haiku-5-5")
    with pytest.raises(ValueError, match="no tiene precio"):
        survey_ai.preview(ANSWERS)


def test_the_models_own_star_and_line_breaks_never_make_a_top_item_or_extra_lines():
    proposed = answer(strengths=[{"text": "*Python", "source": "Python"},  # one star
                                 {"text": "SQL\n*Coordinar equipos", "source": "coordinación de equipos"},
                                 {"text": "* *Mejorar procesos", "source": "mejora de procesos"},
                                 {"text": "*\n*SQL", "source": "SQL"}])
    lists, _ = survey_ai.verify(survey_ai._validate(json.dumps(proposed)), ANSWERS)
    assert lists["strengths"] == ["Python", "SQL *Coordinar equipos", "Mejorar procesos", "*SQL"]  # one line each; only SQL keeps a star, the person's
    assert [l for l in lists["strengths"] if l.startswith("*")] == ["*SQL"]


@pytest.mark.parametrize("item", [
    {"text": "Dirigir una startup de cohetes", "source": "de"},          # a loose word of the answers
    {"text": "Ventas internacionales", "source": "ent"},                 # a piece of «ventas»
    {"text": "Dirigir una startup de cohetes", "source": "SQL"},         # a real quote that does not back the text
])
def test_a_made_up_item_with_a_loose_or_unrelated_quote_is_dropped(item):
    lists, dropped = survey_ai.verify(survey_ai._validate(json.dumps(answer(strengths=[item]))), ANSWERS)
    assert lists["strengths"] == [] and dropped == 1


def test_prose_answers_are_split_into_traced_items():
    prose = survey.clean({"q_do": "Quiero analizar datos para decidir mejor y también mejorar procesos de operación.",
                          "q_strengths": "Soy fuerte en SQL, Python y coordinar equipos."})
    raw = answer(do=[{"text": "Analizar datos para decidir", "source": "analizar datos para decidir mejor"},
                     {"text": "Mejorar procesos de operación", "source": "mejorar procesos de operación"},
                     {"text": "Liderar ventas", "source": "liderar ventas"}],
                 strengths=[{"text": "SQL", "source": "SQL"}, {"text": "Coordinar equipos", "source": "coordinar equipos"}],
                 avoid=[], learn=[])
    lists, dropped = survey_ai.verify(survey_ai._validate(json.dumps(raw)), prose)
    assert lists["do"] == ["Analizar datos para decidir", "Mejorar procesos de operación"]
    assert lists["strengths"] == ["SQL", "Coordinar equipos"] and dropped == 1


def test_a_list_the_ai_left_empty_does_not_wipe_the_persons_own_lines(running, monkeypatch):
    b = running.browser
    survey.save_answers(survey.clean(FORM))
    state_file.write(survey_ai.path(), json.dumps({
        "answers_hash": survey_ai.fingerprint(survey.load()), "dropped": 1, "provider": "anthropic",
        "model": "claude-haiku-5-5", "lists": {"do": "Lo que propuso la IA", "avoid": "", "strengths": "", "learn": ""}}))
    page = b.get("/perfil/borrador")[2]
    assert "Lo que propuso la IA" in page and "ventas en frío" in page and "coordinación de equipos" in page


def test_a_proposal_with_nothing_traced_is_refused():
    snapshot = survey_ai.preview(ANSWERS)
    junk = {name: [{"text": "x", "source": "nada de esto"}] for name in role_fit.LISTS}
    with pytest.raises(ValueError, match="ningún elemento"):
        survey_ai.propose(ANSWERS, snapshot, True, keychain=Store(), api=api([], junk))


def test_http_flow_review_then_job_fills_the_draft_and_saves_nothing(running, monkeypatch):
    # Pull request #265's first run failed when the review page's random revision token held «480»: every token made
    # from here on holds it, so the salary check must read the page's words, never its attributes.
    real = secrets.token_urlsafe
    monkeypatch.setattr(secrets, "token_urlsafe", lambda n: real(n)[:-3] + "480")
    b = running.browser
    prof = running.profiles / "test.yaml"
    prof.write_text(yaml.safe_dump(profile()), encoding="utf-8")
    before = prof.read_bytes()
    survey.save_answers(survey.clean(FORM))
    sr.coach.providers.save_key("anthropic", KEY)
    calls = []
    monkeypatch.setattr(sr.coach, "call_api", api(calls))
    draft = b.get("/perfil/borrador")[2]
    assert "Armar mis listas con IA" in draft and "Escribirlas yo" in draft

    review = _post(b, "/perfil/borrador/ia", {})[2]
    assert "Revisar antes de enviar" in review and "claude-haiku-5-5" in review and "Anthropic" in review
    text = _Form.read(review, "/perfil/borrador/ia-armar").text
    assert "análisis de datos para decisiones" in text and "480" not in text and "CDMX" not in text
    assert "US$0.00" in review and "name=confirmo" in review and calls == []
    token = review.split('name=revision value="')[1].split('"')[0]
    assert "480" in token  # the check above did meet a token holding the figure

    status, hdrs, _ = _post(b, "/perfil/borrador/ia-armar", {"revision": token})  # no checkbox: nothing runs
    assert (status, hdrs["Location"]) == (303, "/perfil/borrador") and calls == []

    status, hdrs, _ = _post(b, "/perfil/borrador/ia-armar", {"revision": token, "confirmo": "si"})
    assert (status, hdrs["Location"]) == (303, "/claude")
    job = next(s["llm_job"] for s in running.app.sessions.values() if s.get("llm_job"))
    assert job["done"].wait(3) and "error" not in job
    page = b.get("/perfil/borrador")[2]
    assert "Mejorar procesos" in page and "la app quitó 0 elementos" in page
    assert prof.read_bytes() == before and len(calls) == 1  # nothing saved to a profile
