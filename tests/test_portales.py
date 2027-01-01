"""Mis portales: what Python may know about a company's sign-in, and the two doors the form window uses for it.

Intent (the approved plan for Mis portales): Hunter's Mac window may type a saved portal password, once per page load, only into the
top frame of the opened role's own https host. Python holds the host, how the password is kept, the email and an outcome
word, never the value (which the window writes to the Keychain itself); each use leaves one line of host, date and outcome,
a wrong password pauses that host, and the files never travel in Tus datos. The Swift side compiles and runs in CI.
"""
import json
import pathlib

import pytest

from tooling import datos_zip, portales, portales_ui, prefill
from tests.support_formulario_ui import credential, win
from tests.support_prefill import FORM_URL

HOST = "job-boards.greenhouse.io"  # the host of the fixture role's own application page
SECRET = "Sentinela-Clave-77!"
WORKDAY = "https://acme.wd1.myworkdayjobs.com/en-US/Acme/job/Mexico-City/Analyst_R100"


def ask(running, key, load="L1", url=FORM_URL, main=True, paso="pedir", **more):
    body = {"key": key, "load": load, "url": url, "main": main, "paso": paso, **more}
    return win(running.app, "/llenar/ventana/entrar", body, cred=credential(running))


def open_role(running, key):
    assert win(running.app, "/llenar/ventana/abrir", {"key": key}, cred=credential(running))[0] == 200


def test_a_host_is_exact_https_and_nothing_else():
    assert portales.host_of("https://CapitalOne.wd12.myworkdayjobs.com/en-US/x?y=1") == "capitalone.wd12.myworkdayjobs.com"
    assert portales.host_of("acme.example.com") == "acme.example.com"
    for bad in ["", "http://acme.example.com", "https://user:p@acme.example.com", "https://acme.example.com:8443", "10.0.0.1",
                "localhost", "https://www.linkedin.com/in/x", "linkedin.com", "a b.example.com", "acme..example.com"]:
        with pytest.raises(ValueError):
            portales.host_of(bad)
    with pytest.raises(ValueError):
        portales.ref_of("op://Personal/Workday")
    with pytest.raises(ValueError):
        portales.account_of('ana@example.com"; rm')


def test_the_portals_offered_are_the_hosts_of_roles_in_preparando_with_workday_first():
    rows = [{"key": "a", "status": "To Apply", "url": FORM_URL},
            {"key": "b", "status": "Staged", "url": WORKDAY},
            {"key": "c", "status": "Applied", "url": "https://jobs.lever.co/sample/abc-123"},
            {"key": "d", "status": "To Apply", "url": FORM_URL}]
    assert portales.offered(rows) == ["acme.wd1.myworkdayjobs.com", HOST]
    assert portales.offered([rows[2]]) == []
    assert portales.entrance(FORM_URL, rows[:1])[0] == HOST
    assert portales.entrance("http://" + HOST + "/x", rows[:1]) is None
    assert portales.entrance("https://sub." + HOST + "/x", rows[:1]) is None
    assert portales.entrance(FORM_URL, [rows[2]]) is None


def test_a_saved_portal_keeps_a_host_a_method_an_email_and_a_date_and_each_use_one_line_without_the_value(tmp_path):
    portales.remember(HOST, "llavero", "ana@example.com")
    portales.remember("acme.example.com", "1password", "ana@example.com", "op://Personal/Acme/password")
    found = portales.load()
    assert found[HOST]["metodo"] == "llavero" and "ref" not in found[HOST]
    assert found["acme.example.com"]["ref"] == "op://Personal/Acme/password"
    portales.pause(HOST)
    assert portales.load()[HOST]["pausado"] is True
    portales.remember(HOST, "llavero", "ana@example.com")  # replacing starts again
    assert "pausado" not in portales.load()[HOST]
    portales.log_use(HOST, "entro", "2027-01-01")
    assert portales.uses() == [{"host": HOST, "date": "2027-01-01", "outcome": "entro"}]
    with pytest.raises(ValueError):
        portales.log_use(HOST, SECRET)
    portales.forget(HOST)
    assert HOST not in portales.load()
    assert datos_zip.excluded("data/prellenado/portales.json") and datos_zip.excluded("data/prellenado/portales_uso.jsonl")


def test_the_door_gives_the_script_only_for_the_opened_roles_own_host_once_per_load_and_only_the_window_asks(running, role):
    portales.remember(HOST, "llavero", "ana@example.com")
    assert ask(running, role)[0] == 403  # no pass yet: the person has not pressed «Llenar en Hunter»
    open_role(running, role)
    assert win(running.app, "/llenar/ventana/entrar", {"key": role}, cred=None)[0] == 401
    for url, main in [("http://" + HOST + "/x", True), ("https://sub." + HOST + "/x", True), ("https://evil.example/x", True), (FORM_URL, False)]:
        assert ask(running, role, url=url, main=main)[0] == 403, (url, main)
    status, answer = ask(running, role)
    assert status == 200 and answer["host"] == HOST and answer["guardada"] is True
    assert answer["metodo"] == "llavero" and answer["cuenta"] == "ana@example.com"
    assert answer["script"] == (pathlib.Path(portales_ui.ENTRAR_JS)).read_text(encoding="utf-8")
    assert ask(running, role)[0] == 403  # the same load is asked about while the first look waits
    assert ask(running, role, paso="resultado", outcome="entro")[0] == 200
    assert ask(running, role)[0] == 403  # a use ended: the load is closed
    assert ask(running, role, load="L2")[0] == 200  # a new page load may look again
    assert ask(running, role, load="L3", paso="resultado", outcome="entro")[0] == 403  # nothing waits there


def test_a_wrong_password_pauses_the_host_and_never_retries_and_each_use_leaves_a_line(running, role):
    portales.remember(HOST, "llavero", "ana@example.com")
    open_role(running, role)
    assert ask(running, role)[1]["guardada"] is True
    status, answer = ask(running, role, paso="resultado", outcome="error")
    assert status == 200 and "no lo intenta de nuevo" in answer["line"].lower()
    assert portales.load()[HOST]["pausado"] is True
    again = ask(running, role, load="L2")[1]
    assert again["guardada"] is False and again["cuenta"] == "" and again["metodo"] == ""  # nothing to type
    assert [u["outcome"] for u in portales.uses()] == ["error"]
    assert running.browser.post("/prellenado/portales/reanudar", {"csrf": running.browser.csrf("/prellenado"), "host": HOST})[0] == 303
    assert "pausado" not in portales.load()[HOST]


def test_a_look_that_finds_nothing_leaves_no_line_and_a_look_at_a_create_account_page_is_offered_without_a_saved_password(running, role):
    open_role(running, role)
    status, answer = ask(running, role)
    assert status == 200 and answer["guardada"] is False and answer["script"]
    assert ask(running, role, paso="resultado", outcome="nada")[1] == {"line": ""}
    assert portales.uses() == []
    assert ask(running, role, load="L1")[0] == 200  # a second view of the same load (create account after sign in)
    assert ask(running, role, paso="resultado", outcome="creada")[0] == 200
    assert [u["outcome"] for u in portales.uses()] == ["creada"]


def test_the_window_notice_of_a_saved_or_forgotten_item_keeps_no_password(running, role):
    cred = credential(running)
    assert win(running.app, "/llenar/ventana/portal", {"accion": "guardada", "host": HOST, "cuenta": "ana@example.com", "valor": SECRET}, cred=None)[0] == 401
    assert win(running.app, "/llenar/ventana/portal", {"accion": "guardada", "host": HOST, "cuenta": "ana@example.com", "valor": SECRET, "clave": SECRET}, cred=cred)[0] == 200
    assert portales.load()[HOST] == {"metodo": "llavero", "cuenta": "ana@example.com", "guardado": portales.today()}
    assert win(running.app, "/llenar/ventana/portal", {"accion": "guardada", "host": "http://" + HOST, "cuenta": "ana@example.com"}, cred=cred)[0] == 422
    assert win(running.app, "/llenar/ventana/portal", {"accion": "borrar", "host": HOST}, cred=cred)[0] == 422
    assert win(running.app, "/llenar/ventana/portal", {"accion": "olvidada", "host": HOST}, cred=cred)[0] == 200
    assert portales.load() == {}
    every = "".join(p.read_text(errors="ignore") for p in pathlib.Path(prefill.STATE_DIR).rglob("*") if p.is_file())
    assert SECRET not in every


def test_mis_datos_lists_portals_hidden_until_the_window_and_keeps_only_a_reference_for_1password(running, role):
    b = running.browser
    page = b.get("/prellenado")[2]
    assert "data-portales hidden" in page and "Mis portales" in page and "type=password" in page
    assert "name=clave" not in page and 'name="clave"' not in page  # the value is never a field Hunter's server receives
    csrf = b.csrf("/prellenado")
    bad = b.post("/prellenado/portales/referencia", {"csrf": csrf, "host": HOST, "cuenta": "ana@example.com", "ref": "https://x"})
    assert bad[0] == 303 and portales.load() == {}
    ok = b.post("/prellenado/portales/referencia", {"csrf": csrf, "host": HOST, "cuenta": "ana@example.com", "ref": "op://Personal/Acme/password"})
    assert ok[0] == 303 and portales.load()[HOST]["ref"] == "op://Personal/Acme/password"
    page = b.get("/prellenado")[2]
    assert HOST in page and "1Password" in page and "guardada" in page
    kept = b.post("/prellenado/portales/olvidar", {"csrf": csrf, "host": HOST})
    assert kept[0] == 303 and portales.load() == {}
    portales.remember(HOST, "llavero", "ana@example.com")
    b.post("/prellenado/portales/olvidar", {"csrf": csrf, "host": HOST})
    assert HOST in portales.load()  # a Keychain item is forgotten from the window, which deletes it
    assert json.loads(json.dumps(portales.load()))
