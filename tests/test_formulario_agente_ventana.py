"""The form window's agent turn (`/llenar/ventana/agente`) and the activation screen (`/formulario/activar`).

Intent (the form agent): after the window's rule fill of a load, the agent gets exactly one turn for that load, only when
the person switched it on; its answer is only `fill` decisions (attachments stay with the rules) that the page applies with its own guards; nothing it
does leaves the app lock held and nothing it receives holds a value of Mis datos. The app runs for real over HTTP with a
made-up person; the model is a scripted stand-in and the key a stub, so nothing reaches the network.
"""
import json

import pytest

from tooling import agente_formulario as agent, app_core, formulario_ui, prefill, providers, second_reader as sr
from tests.support_agente_formulario import FIELDS, script
from tests.support_formulario_ui import credential, win
from tests.support_app import Browser
from tests.support_prefill import ANA, FORM_URL
from tests.test_formulario_ui import RAW

# The ids and names are renumbered so they cannot meet the Greenhouse fixture's own controls.
QUESTIONS = [{**f, "id": "f10" + f["id"][1:], "name": "agent_" + f["name"]} for f in FIELDS if f["id"] in ("f2", "f3", "f4", "f5")]


SCOPE = [q["id"] for q in QUESTIONS]  # what the page reports as inside the application form


def ask(running, key, load="load-1", url=FORM_URL, main=True, cred=None, scope=None):
    return win(running.app, "/llenar/ventana/agente", {"key": key, "load": load, "url": url, "main": main,
                                                         "scope": SCOPE if scope is None else scope},
               cred=cred or credential(running))


def filled(running, key, load="load-1", fields=None):
    body = {"key": key, "load": load, "url": FORM_URL, "main": True, "fields": fields or RAW + QUESTIONS}
    return win(running.app, "/llenar/ventana/llenar", body, cred=credential(running))


@pytest.fixture
def agent_on(running, monkeypatch, role):
    sr.set_selection(agent.USE, "anthropic", "claude-haiku-5-5")
    agent.activate("anthropic", "claude-haiku-5-5", "2026-12-27")
    monkeypatch.setattr(providers, "api_key", lambda provider, keychain=None: "sk-test-stub")
    monkeypatch.setattr(agent, "has_key", lambda provider: True)
    assert open_window(running, role, press(running.browser, role)) == 200  # the visit that opened the form reads its receipts
    return running


def test_without_the_switch_the_fill_does_not_offer_the_agent(running, role):
    running.app.passes.grant(role)
    status, out = filled(running, role)
    assert status == 200 and not out.get("agente")
    assert ask(running, role)[0] == 403


def test_the_agent_gets_one_turn_per_load_after_its_fill_and_its_decisions_are_plain_fills(agent_on, role, monkeypatch):
    running = agent_on
    sent = []
    call = script([("leer_formulario", {})],
                  [("llenar", {"ref": "f102", "fuente": "dato:phone"}), ("llenar", {"ref": "f104", "fuente": "dato:city"}),
                   ("terminar", {})], sent=sent)
    monkeypatch.setattr(providers, "call_tools", call)
    running.app.passes.grant(role)
    status, out = filled(running, role)
    assert status == 200 and out["agente"] is True
    status, answer = ask(running, role)
    assert status == 200 and answer["model"]
    by_id = {f["id"]: f for f in answer["fields"]}
    assert by_id["f102"]["value"] == ANA["phone"] and by_id["f104"]["value"] == ANA["city"]
    assert all(f["origin"] == "agente" and f["action"] == "fill" for f in answer["fields"])
    leaving = json.dumps(sent, ensure_ascii=False)
    for value in (ANA["email"], ANA["phone"], ANA["city"]):
        assert value not in leaving
    assert ask(running, role)[0] == 403  # the one turn of this load is spent


@pytest.mark.parametrize("change, status", [
    ({"load": "load-2"}, 403), ({"main": False}, 403), ({"url": "https://other.example/apply"}, 403), ({"key": "nope"}, 404),
])
def test_a_turn_for_another_load_frame_page_or_role_is_refused_and_spends_nothing(agent_on, role, monkeypatch, change, status):
    running = agent_on
    sent = []
    monkeypatch.setattr(providers, "call_tools", script([("terminar", {})], sent=sent))
    running.app.passes.grant(role)
    assert filled(running, role)[0] == 200
    body = {"key": role, "load": "load-1", "url": FORM_URL, "main": True, "scope": SCOPE, **change}
    assert win(running.app, "/llenar/ventana/agente", body, cred=credential(running))[0] == status
    assert sent == []
    if "key" not in change and "url" not in change:  # another page ends the turn; the other refusals leave it
        assert ask(running, role)[0] == 200  # the refused ask left the load's one turn unspent


def test_the_door_answers_only_the_window_with_its_credential(agent_on, role):
    assert ask(agent_on, role, cred="guess")[0] == 401
    assert win(agent_on.app, "/llenar/ventana/agente", {"key": role}, cred=None)[0] == 401


def test_switched_off_after_the_fill_the_turn_is_refused_and_the_model_never_called(agent_on, role, monkeypatch):
    running = agent_on
    monkeypatch.setattr(providers, "call_tools", lambda *a, **k: pytest.fail("a model call without the switch"))
    running.app.passes.grant(role)
    assert filled(running, role)[1]["agente"] is True
    agent.deactivate()
    assert ask(running, role)[1].get("agente_error", "").startswith("Todavía no activas")


def test_without_activation_the_fill_does_not_offer_the_agent_again(agent_on, role):
    running = agent_on
    agent.deactivate()
    running.app.passes.grant(role)
    out = filled(running, role)[1]
    assert not out.get("agente")


def test_the_activation_screen_names_the_company_the_model_what_it_reads_and_the_cost(running, monkeypatch):
    monkeypatch.setattr(agent, "has_key", lambda provider: True)
    page = running.browser.get("/formulario/activar")[2]
    assert "Anthropic" in page and "Haiku 5.5" in page and "Lee" in page and "Nunca sale" in page
    assert "sin medición del gasto real" in page and "Activar el agente del formulario" in page
    assert agent.any_activated() is False


def test_activating_needs_the_confirmation_and_the_model_shown(running, monkeypatch):
    monkeypatch.setattr(agent, "has_key", lambda provider: True)
    b = running.browser
    csrf = b.csrf("/formulario/activar")
    body = {"csrf": csrf, "proveedor": "anthropic", "modelo": "claude-haiku-5-5"}
    assert b.post("/formulario/activar", body)[0] == 303 and not agent.activated("anthropic", "claude-haiku-5-5")
    assert b.post("/formulario/activar", {**body, "confirmo": "si", "modelo": "claude-sonnet-5-5"})[0] == 303
    assert not agent.any_activated()
    assert b.post("/formulario/activar", {**body, "confirmo": "si"})[0] == 303 and agent.activated("anthropic", "claude-haiku-5-5")
    assert b.post("/perfil/modelo", {"csrf": csrf, "uso": "formulario", "apagar_formulario": "1"})[0] == 303
    assert not agent.any_activated()


def test_a_stop_from_the_page_ends_the_turn_before_any_further_request_and_hands_nothing_back(agent_on, role, monkeypatch):
    # The person touching the page stops the running turn before its next request, never after.
    running = agent_on
    sent = []

    def touched(*args, **kwargs):
        assert win(running.app, "/llenar/ventana/agente", {"key": role, "load": "load-1", "stop": True}, cred=credential(running))[1] == {"stopped": True}
        return script([("leer_formulario", {})], [("terminar", {})], sent=sent)(*args, **kwargs)
    monkeypatch.setattr(providers, "call_tools", touched)
    running.app.passes.grant(role)
    assert filled(running, role)[1]["agente"] is True
    answer = ask(running, role)[1]
    assert "tomaste el control" in answer["agente_error"] and "fields" not in answer
    assert len(sent) == 1  # the first request was already on its way; no second one left


def test_with_the_agent_off_the_fill_prepares_nothing_for_it(running, role, monkeypatch):
    # No agent work (controls, sources, kept data) is done for a person who has not turned the agent on.
    monkeypatch.setattr(agent, "controls", lambda *a, **k: pytest.fail("the agent's catalogue was built while it is off"))
    running.app.passes.grant(role)
    status, out = filled(running, role)
    assert status == 200 and not out.get("agente")


def test_the_claude_plan_is_refused_with_its_reason_and_nothing_to_turn_on(running, monkeypatch):
    monkeypatch.setattr(agent, "has_key", lambda provider: True)
    monkeypatch.setattr(sr, "selection", lambda use: {"provider": "claude_plan", "model": "haiku"})
    page = running.browser.get("/formulario/activar")[2]
    assert agent.plan_reason() in page and "Activar el agente del formulario" not in page


def test_a_pass_the_person_took_back_after_the_fill_ends_the_agents_turn(agent_on, role, monkeypatch):
    running = agent_on
    monkeypatch.setattr(providers, "call_tools", lambda *a, **k: pytest.fail("a model call without a pass"))
    running.app.passes.grant(role)
    assert filled(running, role)[1]["agente"] is True
    running.app.passes.revoke(role)
    assert ask(running, role)[0] == 403


def test_a_page_that_names_no_application_form_gets_no_model_call_and_keeps_the_turn(agent_on, role, monkeypatch):
    running = agent_on
    sent = []
    monkeypatch.setattr(providers, "call_tools", script([("terminar", {})], sent=sent))
    running.app.passes.grant(role)
    assert filled(running, role)[1]["agente"] is True
    assert "no actúa" in ask(running, role, scope=[])[1]["agente_error"] and sent == []
    assert ask(running, role)[0] == 200 and len(sent) == 1  # a later step with a form still gets the one turn


def test_only_the_controls_the_page_put_inside_the_application_form_reach_the_model(agent_on, role, monkeypatch):
    running = agent_on
    sent = []
    monkeypatch.setattr(providers, "call_tools", script([("leer_formulario", {})], [("terminar", {})], sent=sent))
    running.app.passes.grant(role)
    assert filled(running, role)[1]["agente"] is True
    assert ask(running, role, scope=[SCOPE[0]])[0] == 200
    outline = sent[1]["history"][-1]["results"][0]["text"]
    assert SCOPE[0] in outline and not any(f"{other} |" in outline for other in SCOPE[1:])


def test_the_one_turn_of_a_load_is_not_reopened_by_a_second_fill_of_it(agent_on, role, monkeypatch):
    running = agent_on
    monkeypatch.setattr(providers, "call_tools", script([("terminar", {})]))
    running.app.passes.grant(role)
    assert filled(running, role)[1]["agente"] is True
    assert ask(running, role)[0] == 200
    assert not filled(running, role).__getitem__(1).get("agente")
    assert ask(running, role)[0] == 403


def test_data_changed_while_the_model_works_hands_back_nothing(agent_on, role, monkeypatch):
    running = agent_on
    calls = script([("llenar", {"ref": "f102", "fuente": "dato:phone"}), ("terminar", {})])

    def edits_mis_datos(*args, **kwargs):
        reply = calls(*args, **kwargs)
        assert running.browser.post("/prellenado/datos", {"csrf": running.browser.csrf(), **ANA, "city": "Puebla"})[0] == 303
        return reply
    monkeypatch.setattr(providers, "call_tools", edits_mis_datos)
    running.app.passes.grant(role)
    assert filled(running, role)[1]["agente"] is True
    answer = ask(running, role)[1]
    assert "Algo cambió" in answer["agente_error"] and "fields" not in answer


def test_activating_without_a_saved_key_is_refused_even_by_a_posted_form(running, monkeypatch):
    monkeypatch.setattr(agent, "has_key", lambda provider: False)
    sr.set_selection(agent.USE, "anthropic", "claude-haiku-5-5")
    status = running.browser.post("/formulario/activar", {"csrf": running.browser.csrf(), "confirmo": "si",
                                                             "proveedor": "anthropic", "modelo": "claude-haiku-5-5"})[0]
    assert status == 303 and not agent.on_for_selection()


WORKDAY = "https://example.wd1.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0001"


def test_a_later_step_of_the_load_replaces_the_context_of_a_turn_that_was_never_spent(agent_on, role, monkeypatch):
    running = agent_on
    sent = []
    monkeypatch.setattr(prefill, "match", lambda url, rows, sources: next(r for r in rows if r["key"] == role))
    monkeypatch.setattr(providers, "call_tools", script([("llenar", {"ref": "f400", "fuente": "dato:phone"}), ("terminar", {})], sent=sent))
    running.app.passes.grant(role)

    def step(fields):
        return win(running.app, "/llenar/ventana/llenar", {"key": role, "load": "load-1", "url": WORKDAY, "main": True, "fields": fields},
                   cred=credential(running))[1]
    assert step(RAW + QUESTIONS)["agente"] is True
    assert "no actúa" in ask(running, role, url=WORKDAY, scope=[])[1]["agente_error"]
    second = [{**q, "id": "f400" if q["id"] == "f102" else "f4" + q["id"][2:]} for q in QUESTIONS]
    assert step(RAW + second)["agente"] is True
    answer = ask(running, role, url=WORKDAY, scope=[q["id"] for q in second])[1]
    assert [(f["id"], f["value"]) for f in answer["fields"]] == [("f400", ANA["phone"])]


def test_a_proposal_the_window_never_applies_leaves_the_question_pending_in_the_rules_receipt(agent_on, role, monkeypatch):
    # Intent: Por enviar reads the receipt of the rules' fill; the agent's proposals are written only by the page, so a
    # batch the window discards (a touch, a changed page) leaves the question asked there, never marked as filled.
    running = agent_on
    monkeypatch.setattr(providers, "call_tools", script([("llenar", {"ref": "f102", "fuente": "dato:phone"}), ("terminar", {})]))
    running.app.passes.grant(role)
    assert filled(running, role)[1]["agente"] is True
    row = app_core.find_row(role)
    left = lambda: [label for label, _ in prefill.receipts(row)[-1]["left"]]  # noqa: E731
    phone = QUESTIONS[0]["label"]
    assert phone in left()
    answer = ask(running, role)[1]
    assert [f["id"] for f in answer["fields"]] == ["f102"]  # proposed, and the window is the only one that writes it
    assert phone in left() and phone not in prefill.receipts(row)[-1]["filled"]
    # What the person reads: Por enviar says the questions the batch left are still theirs, never «nada pendiente».
    page = running.browser.get("/por-enviar")[2]
    assert "te faltan" in page and "nada pendiente" not in page


def test_a_second_fill_of_the_load_while_its_turn_is_being_accepted_leaves_the_one_turn_alone(agent_on, role, monkeypatch):
    # Intent: one turn per load, with one owner: a later step of the load (Workday) that arrives between the start of the
    # turn and its acceptance neither replaces the entry (two billable turns) nor offers the agent again.
    running = agent_on
    sent, second = [], []
    monkeypatch.setattr(prefill, "match", lambda url, rows, sources: next(r for r in rows if r["key"] == role))
    monkeypatch.setattr(providers, "call_tools", script([("llenar", {"ref": "f102", "fuente": "dato:phone"}), ("terminar", {})], sent=sent))

    def step():
        return win(running.app, "/llenar/ventana/llenar", {"key": role, "load": "load-1", "url": WORKDAY, "main": True, "fields": RAW + QUESTIONS},
                   cred=credential(running))
    real = agent.run

    def run_with_a_fill_in_the_middle(ctx, **kw):
        spend = kw["accepted"]
        kw["accepted"] = lambda: (second.append(step()), spend())[1]
        return real(ctx, **kw)
    monkeypatch.setattr(agent, "run", run_with_a_fill_in_the_middle)
    running.app.passes.grant(role)
    assert step()[1]["agente"] is True
    assert ask(running, role, url=WORKDAY)[0] == 200 and len(sent) == 1
    assert len(second) == 1 and second[0][0] == 200 and not second[0][1].get("agente")
    assert ask(running, role, url=WORKDAY)[0] == 403  # the turn the first request spent is the only one of the load


def test_forty_other_questions_ahead_of_the_application_form_do_not_hide_its_work(agent_on, role, monkeypatch):
    # Intent: the 40-control cut belongs to the application form's own controls, known only when the page reports its scope.
    running = agent_on
    school = [{**QUESTIONS[0], "id": f"f2{i:02d}", "name": f"school_{i}", "label": f"School phone number {i}"}
              for i in range(agent.MAX_CONTROLS)]
    monkeypatch.setattr(providers, "call_tools", script([("terminar", {})]))
    running.app.passes.grant(role)
    assert filled(running, role, fields=RAW + school + QUESTIONS)[1]["agente"] is True


def test_no_typical_cost_is_shown_for_the_agent_until_it_is_measured(running, monkeypatch):
    monkeypatch.setattr(agent, "has_key", lambda provider: True)
    settings = running.browser.get("/ajustes/claude")[2]
    activation = running.browser.get("/formulario/activar")[2]
    assert "sin medir" in settings and "≈ US$" not in activation and "sin medición del gasto real" in activation


def test_a_turn_with_nothing_left_for_the_agent_keeps_the_one_turn_of_the_load(agent_on, role, monkeypatch):
    # Every offered question was answered by the rules: the turn is not spent, so a later step of the load still has it.
    running = agent_on
    sent = []
    monkeypatch.setattr(providers, "call_tools", script([("terminar", {})], sent=sent))
    running.app.passes.grant(role)
    assert filled(running, role)[1]["agente"] is True
    assert "ya cubrieron" in ask(running, role, scope=[RAW[0]["id"]])[1]["agente_error"] and sent == []
    assert ask(running, role)[0] == 200 and len(sent) == 1


def press(browser, role):
    """What the fill button sends before it tells the window to open: the visit's token, or None where nothing is given."""
    status, _, text = browser.post("/formulario/visita", {"csrf": browser.csrf(), "clave": role})
    return json.loads(text)["visita"] if status == 200 else None


def open_window(running, role, token):
    return win(running.app, "/llenar/ventana/abrir", {"key": role, "visita": token}, cred=credential(running))[0]


def reads_receipts(browser):
    return "Lo que recibió el modelo" in browser.get("/formulario/activar")[2]


def marked(mark):
    """The agent's questions with a distinct public word in the city question, so each run's receipt is told by its content."""
    return [{**q, "label": q["label"] + f" ({mark})"} if q["id"] == "f104" else q for q in QUESTIONS]


def shows(browser, mark):
    return mark in browser.get("/formulario/activar")[2]


def test_the_receipt_goes_to_the_visit_whose_press_really_opened_the_window(agent_on, role, monkeypatch):
    # Intent: «Ver lo que recibió el modelo» is read by the visit that opened the form, not by another one of the Mac,
    # also when two visits press at once and the window only honours one of them.
    running = agent_on
    monkeypatch.setattr(providers, "call_tools", script([("leer_formulario", {})], [("terminar", {})], [("leer_formulario", {})], [("terminar", {})]))
    second = Browser(running.app.port)
    assert second.get(f"/entrar?t={running.app.mint_entry()}")[0] == 303
    first_token, second_token = press(running.browser, role), press(second, role)
    assert first_token and second_token and first_token != second_token
    assert open_window(running, role, first_token) == 200  # the window opened for the first press; the second only focused it
    assert filled(running, role, fields=RAW + marked("ALFA"))[1]["agente"] is True and ask(running, role)[0] == 200
    assert shows(running.browser, "ALFA") and not shows(second, "ALFA")
    assert open_window(running, role, second_token) == 200  # a later window opened for the second visit's token
    assert filled(running, role, load="load-2", fields=RAW + marked("ZETA"))[1]["agente"] is True and ask(running, role, load="load-2")[0] == 200
    assert shows(second, "ZETA") and not shows(second, "ALFA")
    assert shows(running.browser, "ALFA") and not shows(running.browser, "ZETA")  # each keeps only its own run


def test_a_window_opened_without_a_valid_press_leaves_the_receipt_to_nobody(agent_on, role, monkeypatch):
    # Intent: a failed registration or a forged token never gives a visit the earlier visit's receipts.
    running = agent_on
    monkeypatch.setattr(providers, "call_tools", script([("leer_formulario", {})], [("terminar", {})]))
    token = press(running.browser, role)
    assert open_window(running, role, token) == 200 and open_window(running, role, token) == 200  # the token is used once
    assert filled(running, role)[1]["agente"] is True and ask(running, role)[0] == 200
    assert not reads_receipts(running.browser)
    assert running.browser.post("/formulario/visita", {"csrf": "forged", "clave": role})[0] == 403
    assert running.browser.post("/formulario/visita", {"csrf": running.browser.csrf(), "clave": "nada"})[0] == 404


def test_the_phone_neither_registers_nor_reads_the_receipts(agent_on, role, monkeypatch):
    running = agent_on
    monkeypatch.setattr(providers, "call_tools", script([("leer_formulario", {})], [("terminar", {})]))
    token = press(running.browser, role)
    assert open_window(running, role, token) == 200
    assert filled(running, role)[1]["agente"] is True and ask(running, role)[0] == 200
    for session in running.app.sessions.values():
        session["via"] = "phone"
    assert not reads_receipts(running.browser)
    assert running.browser.post("/formulario/visita", {"csrf": running.browser.csrf(), "clave": role})[0] == 403


def test_a_press_the_window_never_answered_in_time_gives_no_one_the_receipt(agent_on, role, monkeypatch):
    # Intent: a press that was only focus (never matched with a window) cannot be matched to a later window.
    running = agent_on
    monkeypatch.setattr(providers, "call_tools", script([("leer_formulario", {})], [("terminar", {})]))
    monkeypatch.setattr(formulario_ui, "INTENT_TTL", -1)
    token = press(running.browser, role)
    assert open_window(running, role, token) == 200
    assert filled(running, role)[1]["agente"] is True and ask(running, role)[0] == 200
    assert not reads_receipts(running.browser)


def test_without_a_visit_that_can_read_the_receipt_the_model_is_not_asked(agent_on, role, monkeypatch):
    # Intent: «Ver lo que recibió el modelo» and «solo en la visita que abrió el formulario» hold together: no owner, no request.
    running = agent_on
    sent = []
    monkeypatch.setattr(providers, "call_tools", script([("terminar", {})], sent=sent))
    assert open_window(running, role, "expired") == 200
    assert filled(running, role)[1]["agente"] is True
    error = ask(running, role)[1]["agente_error"]
    assert "visita" in error and "cierra este formulario" in error and sent == []  # the way out that works: rules, or a new open
    assert open_window(running, role, press(running.browser, role)) == 200
    assert filled(running, role, load="load-2")[1]["agente"] is True and ask(running, role, load="load-2")[0] == 200 and len(sent) == 1
