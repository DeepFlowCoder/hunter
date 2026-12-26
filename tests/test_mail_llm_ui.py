"""The turn-on screen and the settings row of the «correo» use.

Intent sources: the maker's words (one model use chosen per use in Ajustes → Claude y gastos, off until the person turns it
on, on a screen naming the company, the model and what it reads) and the approved plan's part modelo-lee-correo. The app
runs for real over HTTP with made-up data; no model is called."""
from tooling import gmail_alerts, mail_llm, providers, second_reader as sr
from tests.support_gmail_alerts import _connected


def fuentes(running):
    return running.browser.get("/fuentes?fuente=gmail")[2]


def connect(running):
    _connected(running.google, running.app.gmail_state)


def test_the_use_has_its_row_in_ajustes_with_a_picker_and_is_off(running):
    page = running.browser.get("/ajustes/claude")[2]
    row = next(r for r in page.split("<div class=mrow>") if "<b>Leer correos de tu proceso</b>" in r)
    assert "Apagado" in row and "Anthropic (EE. UU.)</b> recibe:" in row and "Haiku 5.5" in row
    assert 'name=uso value="correo"' in row and "claude_plan|haiku" in row and "deepseek|deepseek-flash" in row
    assert "Apagar la lectura del correo" not in page


def test_fuentes_names_the_company_the_model_and_what_it_reads_before_anything_is_on(running):
    connect(running)
    page = fuentes(running)
    assert "relee una vez los correos de proceso que ya tiene guardados" in page
    assert "Leer con Anthropic" in page and mail_llm.activated("anthropic", "claude-haiku-5-5") is False
    assert "Anthropic (EE. UU.)" in page and "Haiku 5.5" in page
    assert providers.USES[mail_llm.USE]["data"].split(";")[0] in page and "por correo" in page


def test_a_claude_plan_choice_says_it_spends_the_plans_limit_not_the_daily_cap(running):
    connect(running)
    sr.set_selection(mail_llm.USE, "claude_plan", "haiku")
    page = fuentes(running)
    assert "No cuesta por correo: gasta del límite incluido de tu plan" in page and "No tiene precio conocido" not in page


def test_pressing_the_switch_turns_it_on_for_exactly_the_model_shown_and_ajustes_can_turn_it_off(running):
    connect(running)
    b = running.browser
    csrf = b.csrf("/fuentes?fuente=gmail")
    assert b.post("/gmail/modelo", {"csrf": csrf, "estado": "on", "proveedor": "anthropic", "modelo": "claude-haiku-5-5"})[0] == 303
    assert mail_llm.activated("anthropic", "claude-haiku-5-5")
    marked = running.app.gmail_state
    assert gmail_alerts.shown_state(marked)["model_reread"] is True and gmail_alerts.shown_state(marked)["recheck"] is True
    assert "Encendido con Anthropic (EE. UU.)" in fuentes(running)
    assert "Apagar la lectura del correo" in b.get("/ajustes/claude")[2]
    assert b.post("/gmail/modelo", {"csrf": csrf, "estado": "off"})[0] == 303
    assert mail_llm.any_activated() is False and "model_reread" not in gmail_alerts.shown_state(marked)
    assert b.post("/gmail/modelo", {"csrf": csrf, "estado": "on", "proveedor": "anthropic", "modelo": "claude-haiku-5-5"})[0] == 303
    assert b.post("/perfil/modelo", {"csrf": csrf, "uso": "correo", "apagar_correo": "1"})[0] == 303
    assert mail_llm.any_activated() is False


def test_a_choice_changed_since_the_page_was_drawn_refuses_to_turn_on(running):
    connect(running)
    b = running.browser
    csrf = b.csrf("/fuentes?fuente=gmail")
    sr.set_selection(mail_llm.USE, "deepseek", "deepseek-flash")
    assert b.post("/gmail/modelo", {"csrf": csrf, "estado": "on", "proveedor": "anthropic", "modelo": "claude-haiku-5-5"})[0] == 303
    assert mail_llm.any_activated() is False
    page = fuentes(running)
    assert "Cambió el modelo del correo" in page
    assert "DeepSeek (Hangzhou, China)" in page and "Leer con DeepSeek" in page


def test_the_last_read_says_how_many_mails_the_model_read_and_why_the_rules_read_the_rest(running):
    connect(running)
    sr._save_state(correo_resumen={"day": "2026-12-22", "model": 3, "rules": 2, "reason": "El presupuesto diario no alcanza."})
    mail_llm.activate("anthropic", "claude-haiku-5-5", "2026-12-22")
    page = fuentes(running)
    assert "3 con el modelo, 2 con las reglas" in page and "El presupuesto diario no alcanza." in page
