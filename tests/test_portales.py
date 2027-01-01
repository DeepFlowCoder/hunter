"""Mis portales: what Python may know about a company's sign-in, and the two doors the form window uses for it.

Intent (the approved plan for Mis portales): Hunter's Mac window may type a saved portal password, once per page load, only into the
top frame of the opened role's own https host. Python holds the host, how the password is kept, the email and an outcome
word, never the value (which the window writes to the Keychain itself); each use leaves one line of host, date and outcome,
a wrong password pauses that host, and the files never travel in Tus datos. The Swift side compiles and runs in CI.
"""
import pathlib

import pytest

from tooling import datos_zip, portales, portales_ui, prefill
from tests.support_formulario_ui import credential, win

HOST = "acme.wd1.myworkdayjobs.com"  # a company's own Workday host: the only kind of portal Hunter signs in to
PAGE = f"https://{HOST}/"
SECRET = "Sentinela-Clave-77!"
WORKDAY = "https://acme.wd1.myworkdayjobs.com/en-US/Acme/job/Mexico-City/Analyst_R100"


@pytest.fixture(autouse=True)
def workday(monkeypatch):
    """The fixture role applies at a fictional Workday company (its own page is the sign-in's host)."""
    monkeypatch.setattr(prefill, "apply_url", lambda row: row.get("test_url", WORKDAY))


def ask(running, key, load="L1", url=PAGE, main=True, paso="pedir", **more):
    body = {"key": key, "load": load, "url": url, "main": main, "paso": paso, **more}
    return win(running.app, "/llenar/ventana/entrar", body, cred=credential(running))


def open_role(running, key):
    assert win(running.app, "/llenar/ventana/abrir", {"key": key}, cred=credential(running))[0] == 200


def test_a_host_is_exact_https_and_only_a_company_own_host_is_a_portal():
    assert portales.host_of("https://CapitalOne.wd12.myworkdayjobs.com/en-US/x?y=1") == "capitalone.wd12.myworkdayjobs.com"
    assert portales.company_host("https://CapitalOne.wd12.myworkdayjobs.com/en-US/x") == "capitalone.wd12.myworkdayjobs.com"
    for bad in ["", "http://acme.example.com", "https://user:p@acme.example.com", "https://acme.example.com:8443", "10.0.0.1",
                "localhost", "https://www.linkedin.com/in/x", "linkedin.com", "a b.example.com", "acme..example.com"]:
        with pytest.raises(ValueError):
            portales.host_of(bad)
    for shared in ["https://jobs.lever.co/sample", "job-boards.greenhouse.io", "https://jobs.ashbyhq.com/x", "acme.example.com"]:
        assert portales.host_of(shared)  # a valid host, but one several companies share or Hunter cannot tell whose it is
        with pytest.raises(ValueError):
            portales.company_host(shared)
    with pytest.raises(ValueError):
        portales.account_of('ana@example.com"; rm')


def test_the_portals_offered_are_the_company_hosts_of_roles_in_preparando_with_workday_first():
    rows = [{"key": "a", "status": "To Apply", "test_url": "https://acme.eightfold.ai/careers?domain=acme.example"},
            {"key": "b", "status": "Staged", "test_url": WORKDAY},
            {"key": "c", "status": "Applied", "test_url": "https://other.wd1.myworkdayjobs.com/en-US/O/job/x/Y_R1"},
            {"key": "d", "status": "To Apply", "test_url": "https://jobs.lever.co/sample/abc-123"}]
    assert portales.offered(rows) == [HOST, "acme.eightfold.ai"]  # a shared host (Lever) and a sent role are never offered
    assert portales.entrance(PAGE, rows[1:2])[0] == HOST
    assert portales.entrance("http://" + HOST + "/x", rows[1:2]) is None
    assert portales.entrance("https://sub." + HOST + "/x", rows[1:2]) is None
    assert portales.entrance(PAGE, [rows[2]]) is None


def test_a_saved_portal_keeps_a_host_an_email_and_a_date_and_each_use_one_line_without_the_value():
    portales.remember(HOST, "ana@example.com")
    assert portales.state_of(portales.load()[HOST]) == "disponible" and portales.state_of(None) == "ausente"
    portales.pause(HOST)
    assert portales.load()[HOST]["pausado"] is True and portales.state_of(portales.load()[HOST]) == "pausada"
    portales.remember(HOST, "ana@example.com")  # replacing starts again
    assert "pausado" not in portales.load()[HOST]
    with pytest.raises(ValueError):
        portales.remember("jobs.lever.co", "ana@example.com")
    portales.log_use(HOST, "entro", "2027-01-01")
    assert portales.uses() == [{"host": HOST, "date": "2027-01-01", "outcome": "entro"}]
    with pytest.raises(ValueError):
        portales.log_use(HOST, SECRET)
    portales.forget(HOST)
    assert HOST not in portales.load()
    for name in ("portales.json", "portales_uso.jsonl", "portales.json.corrupt-2027-01-01", "portales_uso.jsonl.corrupt-2027-01-01"):
        assert datos_zip.excluded("data/prellenado/" + name), name


def test_the_door_gives_the_script_only_for_the_opened_roles_own_host_once_per_load_and_only_the_window_asks(running, role):
    portales.remember(HOST, "ana@example.com")
    assert ask(running, role)[0] == 403  # no pass yet: the person has not pressed «Llenar en Hunter»
    open_role(running, role)
    assert win(running.app, "/llenar/ventana/entrar", {"key": role}, cred=None)[0] == 401
    for url, main in [("http://" + HOST + "/x", True), ("https://sub." + HOST + "/x", True), ("https://evil.example/x", True), (PAGE, False)]:
        assert ask(running, role, url=url, main=main)[0] == 403, (url, main)
    status, answer = ask(running, role)
    assert status == 200 and answer["host"] == HOST and answer["estado"] == "disponible" and answer["cuenta"] == "ana@example.com"
    assert answer["script"] == (pathlib.Path(portales_ui.ENTRAR_JS)).read_text(encoding="utf-8")
    assert ask(running, role)[0] == 403  # the same load is asked about while the first look waits
    assert ask(running, role, paso="resultado", outcome="entro")[0] == 200
    assert ask(running, role)[0] == 403  # a use ended: the load is closed
    assert ask(running, role, load="L2")[0] == 200  # a new page load may look again
    assert ask(running, role, load="L3", paso="resultado", outcome="entro")[0] == 403  # nothing waits there


def test_an_entry_changed_after_the_look_is_a_withdrawal_and_nothing_else_is(running, role):
    portales.remember(HOST, "ana@example.com")
    open_role(running, role)
    assert ask(running, role)[1]["estado"] == "disponible"
    portales.pause(HOST)  # another window pauses the entry after the look: the authorization itself is gone
    changed = ask(running, role, paso="reservar", op="entrar", cuenta="ana@example.com")
    assert changed[0] == 403 and changed[1].get("retirada") is True
    nothing = ask(running, role, load="L2", paso="reservar", op="entrar", cuenta="ana@example.com")  # no look of that load
    assert nothing[0] == 403 and "retirada" not in nothing[1]  # refused, and not blamed on the person


def test_a_press_is_reserved_first_and_no_load_window_or_outcome_makes_a_second_try(running, role):
    portales.remember(HOST, "ana@example.com")
    open_role(running, role)
    assert ask(running, role)[1]["estado"] == "disponible"
    refused = ask(running, role, paso="reservar", op="entrar", cuenta="otra@example.com")
    assert refused[0] == 403 and "retirada" not in refused[1]  # only the account differs and nothing changed: a neutral refusal
    assert refused[1]["error"] == "Esa cuenta no es la guardada para este portal."  # with its own cause, never an empty answer
    assert "pausado" not in portales.load()[HOST]
    assert ask(running, role, paso="reservar", op="entrar", cuenta="ana@example.com")[0] == 200
    assert portales.load()[HOST]["pausado"] is True  # paused before the press, whatever happens next
    twice = ask(running, role, paso="reservar", op="entrar", cuenta="ana@example.com")
    assert twice[0] == 403 and "retirada" not in twice[1]  # nothing reserves twice, and that is no withdrawal of the person's
    # no outcome at all (the window died): the next load, another window or a new pass still finds the host paused
    again = ask(running, role, load="L2")[1]
    assert again["estado"] == "pausada" and again["cuenta"] == "" and ask(running, role, load="L2", paso="reservar", op="entrar", cuenta="ana@example.com")[0] == 403
    assert win(running.app, "/llenar/ventana/portal", {"accion": "reanudada", "host": HOST}, cred=credential(running))[0] == 200
    assert portales.state_of(portales.load()[HOST]) == "disponible"


def test_a_password_forgotten_replaced_or_added_while_the_window_waits_is_never_typed(running, role):
    portales.remember(HOST, "ana@example.com")
    open_role(running, role)
    assert ask(running, role)[1]["estado"] == "disponible"
    portales.forget(HOST)  # «Olvidar» pressed while the window waits for Touch ID
    assert ask(running, role, paso="reservar", op="entrar", cuenta="ana@example.com")[0] == 403
    portales.remember(HOST, "ana@example.com")  # saved again: another entry than the one the look saw
    assert ask(running, role, paso="reservar", op="entrar", cuenta="ana@example.com")[0] == 403
    assert "pausado" not in portales.load()[HOST]
    assert ask(running, role, load="L2")[1]["estado"] == "disponible"
    portales.remember(HOST, "ana@example.com")  # replaced after the look
    assert ask(running, role, load="L2", paso="reservar", op="crear", cuenta="ana@example.com")[0] == 403  # a saved host takes no new password
    assert ask(running, role, load="L2", paso="reservar", cuenta="ana@example.com")[0] == 403  # no operation named


def test_a_new_password_is_reserved_only_over_an_absent_entry(running, role):
    portales.remember(HOST, "ana@example.com")
    portales.pause(HOST)
    open_role(running, role)
    assert ask(running, role)[1]["estado"] == "pausada"
    assert ask(running, role, paso="reservar", op="crear", cuenta="ana@example.com")[0] == 403
    assert ask(running, role, paso="reservar", op="entrar", cuenta="ana@example.com")[0] == 403


def test_a_replacement_takes_the_previous_email_from_the_saved_entry_and_a_shared_host_has_none(running, role):
    cred = credential(running)
    assert win(running.app, "/llenar/ventana/portal", {"accion": "preparar", "host": HOST}, cred=cred)[1] == {"anterior": "", "v": ""}
    portales.remember(HOST, "ana@example.com")
    assert win(running.app, "/llenar/ventana/portal", {"accion": "preparar", "host": HOST, "anterior": "otra@example.com"}, cred=cred)[1]["anterior"] == "ana@example.com"
    assert win(running.app, "/llenar/ventana/portal", {"accion": "preparar", "host": "job-boards.greenhouse.io"}, cred=cred)[0] == 422  # shared hosts stay manual
    assert win(running.app, "/llenar/ventana/portal", {"accion": "preparar", "host": HOST}, cred=None)[0] == 401


def test_a_staged_sign_in_stays_manual_and_a_late_word_never_pauses_a_newer_entry(running, role):
    portales.remember(HOST, "ana@example.com")
    open_role(running, role)
    assert ask(running, role)[1]["estado"] == "disponible"
    assert ask(running, role, paso="resultado", outcome="dos_pasos")[0] == 200
    assert portales.load()[HOST]["pausado"] is True  # the password step of the next page finds it paused
    portales.pause(HOST, False)
    open_role(running, role)
    assert ask(running, role, load="L2")[1]["estado"] == "disponible"
    portales.remember(HOST, "bob@example.com")  # replaced while the first attempt's word is still to come
    assert ask(running, role, load="L2", paso="resultado", outcome="error")[0] == 200
    assert "pausado" not in portales.load()[HOST] and portales.load()[HOST]["cuenta"] == "bob@example.com"


def test_a_paused_portal_is_not_absent_and_a_wrong_password_leaves_one_line(running, role):
    portales.remember(HOST, "ana@example.com")
    portales.pause(HOST)
    open_role(running, role)
    assert ask(running, role)[1]["estado"] == "pausada"  # never «ausente»: no password may be made over it
    assert ask(running, role, paso="resultado", outcome="nada")[1] == {"line": ""}
    portales.pause(HOST, False)
    assert ask(running, role, load="L2")[1]["estado"] == "disponible"
    status, answer = ask(running, role, load="L2", paso="resultado", outcome="error")
    assert status == 200 and "no lo intenta de nuevo" in answer["line"].lower()
    assert portales.load()[HOST]["pausado"] is True and [u["outcome"] for u in portales.uses()] == ["error"]


def test_a_look_that_finds_nothing_leaves_no_line_and_a_create_account_page_is_offered_without_a_saved_password(running, role):
    open_role(running, role)
    status, answer = ask(running, role)
    assert status == 200 and answer["estado"] == "ausente" and answer["script"]
    assert ask(running, role, paso="resultado", outcome="nada")[1] == {"line": ""}
    assert portales.uses() == []
    assert ask(running, role, load="L1")[0] == 200  # a second view of the same load (create account after sign in)
    assert ask(running, role, paso="reservar", op="crear", cuenta="ana@example.com")[0] == 200
    assert ask(running, role, paso="resultado", outcome="creada")[0] == 200
    assert [u["outcome"] for u in portales.uses()] == ["creada"]


def test_the_window_notice_of_a_saved_forgotten_or_resumed_item_keeps_no_password_and_the_list_is_only_for_the_window(running, role):
    cred = credential(running)
    notice = {"accion": "guardada", "host": HOST, "cuenta": "ana@example.com", "valor": SECRET, "clave": SECRET}
    assert win(running.app, "/llenar/ventana/portal", notice, cred=None)[0] == 401
    assert win(running.app, "/llenar/ventana/portal", notice, cred=cred)[0] == 200
    assert {k: v for k, v in portales.load()[HOST].items() if k != "v"} == {"cuenta": "ana@example.com", "guardado": portales.today()}
    assert win(running.app, "/llenar/ventana/portal", {**notice, "host": "http://" + HOST}, cred=cred)[0] == 422
    assert win(running.app, "/llenar/ventana/portal", {**notice, "host": "jobs.lever.co"}, cred=cred)[0] == 422  # a shared host
    assert win(running.app, "/llenar/ventana/portal", {"accion": "borrar", "host": HOST}, cred=cred)[0] == 422
    assert win(running.app, "/llenar/ventana/portal", {"accion": "lista"}, cred=None)[0] == 401
    status, listing = win(running.app, "/llenar/ventana/portal", {"accion": "lista"}, cred=cred)
    assert status == 200 and [p["host"] for p in listing["portales"]] == [HOST] and listing["ofrecidos"] == []
    assert win(running.app, "/llenar/ventana/portal", {"accion": "olvidada", "host": HOST}, cred=cred)[0] == 200
    assert portales.load() == {}
    every = "".join(p.read_text(errors="ignore") for p in pathlib.Path(prefill.STATE_DIR).rglob("*") if p.is_file())
    assert SECRET not in every


def test_mis_datos_holds_no_portal_data_for_a_browser_or_the_phone_and_has_no_route_of_its_own(running, role):
    portales.remember(HOST, "ana@example.com")
    portales.log_use(HOST, "entro")
    page = running.browser.get("/prellenado")[2]
    assert "data-portales hidden" in page and "Mis portales" in page and "type=password" in page
    section = page[page.index("data-portales"):page.index("</script>", page.index("data-portales"))]
    assert HOST not in section and "ana@example.com" not in section and "Hunter escribió" not in section  # the window asks for the list itself
    assert "name=clave" not in page and 'name="clave"' not in page  # the value is never a field Hunter's server receives
    assert "1Password" not in page and "referencia" not in page.lower()
    assert portales_ui.Views.routes(None) == []


def test_an_account_that_cannot_be_identified_leaves_its_line_and_never_pauses_the_portal(running, role):
    portales.remember(HOST, "ana@example.com")
    open_role(running, role)
    assert ask(running, role)[1]["estado"] == "disponible"
    status, answer = ask(running, role, paso="resultado", outcome="cuenta_incierta")
    line = answer.get("line", "")
    assert status == 200 and line.startswith("No pude identificar") and "dos pasos" not in line and "entra tú" in line  # what the person reads, worded here and not taken from the table
    assert "pausado" not in portales.load()[HOST]
    open_role(running, role)  # a real two-step page reports another result, and that one pauses it
    assert ask(running, role, load="L2")[1]["estado"] == "disponible"
    assert ask(running, role, load="L2", paso="resultado", outcome="dos_pasos")[0] == 200
    assert portales.load()[HOST]["pausado"] is True
