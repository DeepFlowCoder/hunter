"""Hunter's voice in the profile conversation (tooling/voz.py): what leaves, what is kept of the reply, both transports,
the activation gate, the daily cap and the spend log.

Intent sources: the request that Hunter keep the profile's memory whatever provider answers, and the approved voz-ia
part: a fixed persona prompt, the memory plus the masked CV and the last six turns, notes dropped unless their source is in
the person's words, digits stripped from notes, reply sentences with an unsent figure dropped, activation before any key
read, spend as via «perfil» outside the daily budget, at most 40 answers a day; and the project's promise that the voice
sends no email or phone (AGENTS.md, docs/llm-safety.md). Every text here is synthetic; transports are stand-ins and the
Keychain is the stub, so no network or real credential is touched.
"""
import io
import json
from pathlib import Path

import pytest

from tests import claude_standin
from tooling import claude_code, failures, interview_coach as coach, memoria, pipeline_db, providers
from tooling import second_reader as sr, survey, voz
from tests.support_providers import KEY, Store as _Store

TODAY = "2026-12-15"
SAID = "Quiero analizar datos para decidir mejor y mejorar procesos de operación en 2 años."


class Store(_Store):
    def __init__(self, key=KEY):
        super().__init__(key)
        self.reads = 0

    def get(self, account):
        self.reads += 1
        return super().get(account)


@pytest.fixture(autouse=True)
def private(tmp_path, monkeypatch):
    monkeypatch.setattr(survey, "PATH", str(tmp_path / "private" / "encuesta.json"))
    monkeypatch.setattr(memoria, "PATH", str(tmp_path / "private" / "memoria" / "perfil.json"))
    monkeypatch.setattr(voz.documents, "CV_ROOT", tmp_path / "cv")
    monkeypatch.setattr(voz.datos, "current", lambda: {"first_name": "Marta", "last_name": "Ruiz",
                                                       "email": "marta@example.org", "phone": "555-0100-77"})


def memory(said=SAID, topic="do"):
    memoria.add_message(topic, "text", said, TODAY)
    return memoria.load()


def reply(**over):
    return {"reflexion": ["Quieres decidir con datos."], "seguimiento": "¿Qué tipo de procesos?",
            "notas": [{"text": "Analizar datos para decidir mejor", "source": "analizar datos para decidir mejor"}],
            **over}


def api(calls, raw=None):
    def call(text, key, **kw):
        calls.append((text, key, kw))
        kw["usage"].update({"input_tokens": 3000, "output_tokens": 400})
        return json.dumps(reply() if raw is None else raw)
    return call


def activate(provider="anthropic", model="claude-haiku-5-5"):
    sr.set_selection("perfil", provider, model)
    voz.activate(provider, model, TODAY)


# ---------- what leaves ----------
def test_the_envelope_holds_the_memory_the_masked_cv_the_topic_and_the_last_six_turns_and_no_contact_data(tmp_path):
    (tmp_path / "cv").mkdir()
    (tmp_path / "cv" / "maestro.md").write_text("Marta Ruiz · marta@example.org · 555-0100-77\nAnalista de datos en Acme.\n")
    memoria.add_message("avoid", "text", "Guardias nocturnas", TODAY)
    memoria.confirm(memoria.load(), "avoid", memoria.load()["topics"]["avoid"]["messages"][0]["id"])
    turns = [{"topic": "avoid", "person": f"mensaje {i}", "hunter": f"respuesta {i}"} for i in range(8)]
    text = voz.envelope(memory(), "do", "text", turns)
    assert "Lo que quieres evitar: Guardias nocturnas" in text
    assert "Analista de datos en Acme." in text and "[name]" in text and "[email]" in text and "[phone]" in text
    for private_value in ("Marta", "marta@example.org", "555-0100-77"):
        assert private_value not in text
    assert "mensaje 1" not in text and all(f"mensaje {i}" in text for i in range(2, 8))  # the last six, not eight
    assert "1. " + SAID in text


def test_an_email_or_phone_the_person_typed_leaves_as_a_marker_from_notes_messages_and_turns():
    # Bug: the person's notes, messages and turns went out as typed, so an address or number written there reached the
    # model; only the CV was masked. Mis datos holds marta@example.org and 555-0100-77 (the `private` fixture).
    memoria.add_message("public", "text", "Que me escriban a marta@example.org", TODAY)
    memoria.confirm(memoria.load(), "public", memoria.load()["topics"]["public"]["messages"][0]["id"])
    turns = [{"topic": "avoid", "person": "Nada de llamadas al 555-0100-77 de noche", "hunter": "Entendido."}]
    said = "Quiero analizar datos. Mi otro correo es m.ruiz+empleo@correo.example.com y mi celular +52 81 1234 5678."
    text = voz.envelope(memory(said), "do", "text", turns)
    assert "- Cómo presentarte: Que me escriban a [email]" in text
    assert "Persona (Lo que quieres evitar): Nada de llamadas al [phone] de noche" in text
    assert "1. Quiero analizar datos. Mi otro correo es [correo omitido] y mi celular [teléfono omitido]." in text
    for typed in ("marta@example.org", "m.ruiz+empleo@correo.example.com", "555-0100-77", "81 1234 5678", "+52"):
        assert typed not in text


def test_a_note_already_confirmed_for_the_current_step_is_not_sent_back_as_memory():
    mem = memory()
    memoria.confirm(mem, "do", mem["topics"]["do"]["messages"][0]["id"])
    assert "Lo que quieres hacer:" not in voz.envelope(memoria.load(), "do", "text", [])


# ---------- the reply is never trusted ----------
def test_a_note_whose_source_is_not_in_the_persons_words_is_dropped_and_counted():
    raw = reply(notas=[{"text": "Dirigir una startup de cohetes", "source": "dirigir una startup de cohetes"},
                       {"text": "Analizar datos", "source": "analizar datos"}])
    out = voz.verify(voz._validate(json.dumps(raw)), "texto enviado", [SAID])
    assert [n["text"] for n in out["notas"]] == ["Analizar datos"] and out["dropped"] == 1


def test_a_source_from_another_topic_does_not_back_a_note_for_this_one():
    raw = reply(notas=[{"text": "Guardias nocturnas", "source": "guardias nocturnas"}])
    out = voz.verify(voz._validate(json.dumps(raw)), "x", [SAID])
    assert out["notas"] == [] and out["dropped"] == 1


def test_digits_are_stripped_from_notes_and_the_quote_is_the_persons_own_spelling():
    raw = reply(notas=[{"text": "Decidir mejor en 2 años con 80%", "source": "DECIDIR MEJOR Y MEJORAR PROCESOS"}])
    out = voz.verify(voz._validate(json.dumps(raw)), "x", [SAID])
    assert out["notas"] == [{"text": "Decidir mejor en años con", "quote": "decidir mejor y mejorar procesos"}]


def test_a_reply_sentence_with_a_figure_that_was_not_sent_is_dropped_and_one_with_a_sent_figure_stays():
    sent = "…dijiste 2 años…"
    raw = reply(reflexion=["Hablas de 2 años.", "Suena a un sueldo de 90000.", "Y de 35 puestos."],
                seguimiento="¿Son 50 % o 2 años?")
    out = voz.verify(voz._validate(json.dumps(raw)), sent, [SAID])
    assert out["reflexion"] == ["Hablas de 2 años."] and out["seguimiento"] == "" and out["dropped"] == 3


def test_a_link_in_a_sentence_is_dropped():
    out = voz.verify(voz._validate(json.dumps(reply(reflexion=["Mira https://example.org"]))), "x", [SAID])
    assert out["reflexion"] == [] and out["dropped"] == 1


@pytest.mark.parametrize("step", ["salary", "new"])
def test_numbers_never_take_proposed_notes(step):
    assert not voz.proposes_notes("salary" if step == "salary" else "learn", step)


# ---------- both transports ----------
def anthropic_opener(sent):
    def opener(request, timeout):
        sent.append(json.loads(request.data))
        return io.BytesIO(json.dumps({"stop_reason": "end_turn", "usage": {"input_tokens": 3000, "output_tokens": 400},
                                      "content": [{"type": "text", "text": json.dumps(reply())}]}).encode())
    return opener


def deepseek_opener(sent):
    def opener(request, timeout):
        sent.append(json.loads(request.data))
        return io.BytesIO(json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(reply())}}],
                                      "usage": {"prompt_tokens": 3000, "completion_tokens": 400}}).encode())
    return opener


@pytest.mark.parametrize("provider,model,make,key_of", [
    ("anthropic", "claude-haiku-5-5", anthropic_opener, lambda body: body["messages"][-1]["content"]),
    ("deepseek", "deepseek-flash", deepseek_opener, lambda body: body["messages"][-1]["content"])])
def test_each_provider_gets_the_same_envelope_through_its_own_transport_and_its_reply_is_verified(provider, model, make, key_of):
    activate(provider, model)
    sent = []
    opener = make(sent)

    def transport(text, key, provider="anthropic", **kw):
        return providers.call(text, key, opener, provider=provider, **kw)
    mem = memory()
    out = voz.answer(mem, "do", "text", [], keychain=Store(), api=transport)
    assert key_of(sent[0]) == out["sent"] == voz.envelope(mem, "do", "text", [])
    assert voz.SYSTEM.split(".")[0] in json.dumps(sent[0], ensure_ascii=False)
    assert out["notas"] == [{"text": "Analizar datos para decidir mejor", "quote": "analizar datos para decidir mejor"}]
    assert out["company"] == providers.PROVIDERS[provider]["company"] and out["model"] == model


# ---------- activation, cap and spend ----------
def test_nothing_is_read_or_sent_before_the_provider_and_model_are_activated():
    store, calls = Store(), []
    with pytest.raises(voz.Unavailable, match="Todavía no activas"):
        voz.answer(memory(), "do", "text", [], keychain=store, api=api(calls))
    assert store.reads == 0 and calls == []
    activate()
    sr.set_selection("perfil", "anthropic", "claude-sonnet-5-5")  # another model needs its own activation
    with pytest.raises(voz.Unavailable, match="Todavía no activas"):
        voz.answer(memory(), "do", "text", [], keychain=store, api=api(calls))
    assert store.reads == 0 and calls == []


def test_the_spend_is_logged_as_perfil_outside_the_daily_reading_budget_and_counted():
    activate()
    voz.answer(memory(), "do", "text", [], keychain=Store(), api=api([]))
    line = json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])
    assert line["via"] == "perfil" and line["provider"] == "anthropic" and line["ok"] is True
    assert "perfil" not in sr.BUDGET_VIAS and sr.daily_usage()["calls"] == 0
    count, spent = voz.today_usage(line["at"][:10])
    assert count == 1 and spent == pytest.approx((3000 * 0.10 + 400 * 0.50) / 1e6)


def test_the_forty_first_answer_of_the_day_is_refused_before_any_key_is_read():
    activate()
    for _ in range(voz.DAILY_CAP):
        sr._log_usage({"input_tokens": 1, "output_tokens": 1}, "claude-haiku-5-5", True, via="perfil")
    store, calls = Store(), []
    with pytest.raises(voz.Unavailable, match="tope diario"):
        voz.answer(memory(), "do", "text", [], keychain=store, api=api(calls))
    assert store.reads == 0 and calls == []


def test_no_key_and_a_failed_call_become_a_reason_and_the_failed_call_is_still_logged():
    activate()
    with pytest.raises(voz.Unavailable, match="Falta tu clave de Anthropic"):
        voz.answer(memory(), "do", "text", [], keychain=Store(key=None), api=api([]))

    def failing(text, key, **kw):
        raise coach.APIError("network", "No se pudo conectar con Anthropic (red, DNS o TLS).")
    with pytest.raises(voz.Unavailable, match="No pude conectar con Claude") as exc:
        voz.answer(memory(), "do", "text", [], keychain=Store(), api=failing)
    assert "No se guardó nada" not in str(exc.value)
    assert json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])["ok"] is False


@pytest.mark.parametrize("error", [TypeError("transport() missing 1 required keyword-only argument: 'reasoning'"),
                                   KeyError("system"), AttributeError("'NoneType' object has no attribute 'get'"),
                                   ValueError("Proveedor desconocido.")])
def test_a_code_error_before_the_answer_is_still_unavailable_and_says_hunter_failed(error):
    activate("deepseek", "deepseek-flash")

    def broken(text, key, **kw):
        raise error
    with pytest.raises(voz.Unavailable) as exc:
        voz.answer(memory(), "do", "text", [], keychain=Store(), api=broken)
    assert str(exc.value) == ("No pude consultar DeepSeek. Hunter falló antes de recibir la respuesta; la falla quedó "
                              "anotada en su registro. (internal)")
    assert json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])["error"]["kind"] == "internal"


def test_an_unpriced_model_is_never_called(monkeypatch):
    activate()
    monkeypatch.delitem(providers.PRICES, "claude-haiku-5-5")
    store = Store()
    with pytest.raises(voz.Unavailable, match="no tiene precio"):
        voz.answer(memory(), "do", "text", [], keychain=store, api=api([]))
    assert store.reads == 0


def test_cost_per_conversation_stays_near_the_plans_one_and_a_half_cents():
    assert 0.01 < voz.per_conversation("anthropic", "claude-haiku-5-5") < 0.02
    assert voz.per_conversation("anthropic", "claude-haiku-5-5") < voz.per_conversation("anthropic", "claude-sonnet-5-5")


def test_level_and_places_reach_the_borrador_as_the_persons_own_words_never_hunters_wording():
    memoria.add_message("level", "text", "Gerente, todavía no; busco senior", TODAY)
    memoria.add_message("places", "text", "Remoto o híbrido en Guadalajara", TODAY)
    mem = memoria.load()
    memoria.confirm_proposed(mem, "level", "Evita Gerente por ahora", "senior")
    memoria.confirm_proposed(mem, "places", "Híbrido · Guadalajara", "híbrido en Guadalajara")
    answers = memoria.answers(memoria.load())
    assert answers["level"] == "senior" and answers["places"] == "Guadalajara"


# ---------- the person's own Claude plan ----------
@pytest.fixture
def plan(tmp_path, monkeypatch):
    path = claude_standin.install(tmp_path)
    log = tmp_path / "launches.jsonl"
    monkeypatch.setattr(claude_code, "executable", lambda: path)
    monkeypatch.setenv("STANDIN_LOG", str(log))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("STANDIN_SCRIPT", json.dumps({"answer": json.dumps(reply())}))
    return lambda: claude_standin.read_log(log)


def test_the_plan_accepts_the_profile_voice_and_its_activation_is_its_own():
    assert providers.accepts("claude_plan", "perfil") and not providers.accepts("claude_plan", "cv")
    activate()
    sr.set_selection("perfil", "claude_plan", "sonnet")
    assert not voz.activated("claude_plan", "sonnet") and voz.activated("anthropic", "claude-haiku-5-5")
    voz.activate("claude_plan", "sonnet", TODAY)
    assert voz.activated("claude_plan", "sonnet")
    assert voz.per_answer("claude_plan", "sonnet") == 0.0


def test_while_the_quota_cannot_be_shown_nothing_is_launched_and_the_failure_is_logged(plan):
    sr.set_selection("perfil", "claude_plan", "sonnet")
    voz.activate("claude_plan", "sonnet", TODAY)
    with pytest.raises(voz.Unavailable, match="no puede comprobar"):
        voz.answer(memory(), "do", "text", [])
    assert plan() == []
    line = json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])
    assert line["via"] == "perfil" and line["provider"] == "claude_plan" and line["ok"] is False


def test_with_the_plan_the_same_envelope_goes_without_lookups_and_the_reply_is_verified(plan, monkeypatch):
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")
    sr.set_selection("perfil", "claude_plan", "sonnet")
    voz.activate("claude_plan", "sonnet", TODAY)
    sr._save_state(copiloto={"on": True, "extra_off": True, "account": claude_code.status()["account"]})
    out = voz.answer(memory(), "do", "text", [])
    (launch,) = plan()
    argv = launch["argv"]
    assert launch["stdin"] == out["sent"] and "marta@example.org" not in launch["stdin"]
    assert argv[argv.index("--allowedTools") + 1] == "" and argv[argv.index("--tools") + 1] == ""
    assert out["notas"] == [{"text": "Analizar datos para decidir mejor", "quote": "analizar datos para decidir mejor"}]
    assert out["short"] == providers.PROVIDERS["claude_plan"]["short"]
    line = json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])
    assert line["via"] == "perfil" and line["provider"] == "claude_plan" and line["ok"] is True
    assert voz.today_usage(line["at"][:10]) == (1, 0.0)


def test_an_unconfirmed_account_or_a_malformed_reply_sends_nothing_usable(plan, monkeypatch):
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")
    sr.set_selection("perfil", "claude_plan", "sonnet")
    voz.activate("claude_plan", "sonnet", TODAY)
    with pytest.raises(voz.Unavailable, match="cuenta de Claude Code"):
        voz.answer(memory(), "do", "text", [])  # the tab's confirmation is missing
    assert plan() == []
    sr._save_state(copiloto={"on": True, "extra_off": True, "account": claude_code.status()["account"]})
    monkeypatch.setenv("STANDIN_SCRIPT", json.dumps({"answer": "no es json"}))
    with pytest.raises(voz.Unavailable, match="respuesta inválida"):
        voz.answer(memory(), "do", "text", [])


def test_a_code_error_on_the_way_to_the_plan_leaves_its_trace_and_says_hunter_failed(plan, monkeypatch):
    """Bug guard: a code error on the way to the program (here its runner requires an argument ask_plain does not send)
    read as «El modelo devolvió una respuesta inválida.» with no trace; it says Hunter failed and keeps the trace."""
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")
    sr.set_selection("perfil", "claude_plan", "sonnet")
    voz.activate("claude_plan", "sonnet", TODAY)
    sr._save_state(copiloto={"on": True, "extra_off": True, "account": claude_code.status()["account"]})

    def run(prompt, system, model, url, secret, tool_names, *, budget, **kw):  # an argument no caller sends
        pytest.fail("a runner missing an argument never runs")
    monkeypatch.setattr(claude_code, "run", run)

    with pytest.raises(voz.Unavailable) as failure:
        voz.answer(memory(), "do", "text", [])

    assert str(failure.value) == "Hunter falló antes de recibir la respuesta; la falla quedó anotada en su registro."
    assert plan() == []
    line = json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])
    assert (line["via"], line["provider"], line["ok"], line["error"]["kind"]) == ("perfil", "claude_plan", False,
                                                                                    "internal")
    log = (Path(pipeline_db.DB).parent / failures.LOG_NAME).read_text(encoding="utf-8")
    assert "[model call perfil]" in log and "missing 1 required keyword-only argument: 'budget'" in log
