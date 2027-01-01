"""«Llenar en Hunter»: the server's door for Hunter's own form window (/llenar/ventana/*) and the pass it grants.

Intent (the approved plan for the form window): the window fills a role's application page on load only with a pass the
person gave by pressing «Llenar en Hunter», once per role and page load, with the same stage and gate checks and the same
`prefill.plan` as the extension; the window's credential comes only over the launcher pipe, so neither a page nor the
extension nor the phone can ask. Nothing here submits a form.
"""
import base64
import hashlib
import json
import socket
import sqlite3

import pytest

from tooling import app_core, formulario_ui, phone, prefill
from tests.support_app import _db, _post_while_sending, _raw_request
from tests.support_prefill import ANA, FIXTURES, FORM_URL, ext, pair
from tests.support_formulario_ui import PDF, credential, win

RAW = json.loads((FIXTURES / "greenhouse.fields.json").read_text(encoding="utf-8"))


def fill(running, key, load="load-1", url=FORM_URL, cred=None, main=True, confirm=None, fields=RAW):
    body = {"key": key, "load": load, "url": url, "main": main, "fields": fields, **({"confirm": confirm} if confirm else {})}
    return win(running.app, "/llenar/ventana/llenar", body, cred=cred or credential(running))


EMPLOYER = "careers.fictional.example"  # an employer page outside the known systems, off the role's Greenhouse posting


def test_apply_url_is_each_systems_own_form_page():
    row = lambda url: {"key": "k", "url": url, "status": "To Apply"}  # noqa: E731
    cases = {
        "https://jobs.lever.co/samplecorp/AbC-123?lever-source=x": "https://jobs.lever.co/samplecorp/AbC-123/apply",
        "https://jobs.ashbyhq.com/demoorg/5c1e": "https://jobs.ashbyhq.com/demoorg/5c1e/application",
        "https://apply.workable.com/exampleco/j/ABC123DEF4/": "https://apply.workable.com/exampleco/j/ABC123DEF4/apply/",
        FORM_URL + "?gh_src=tracking": FORM_URL,
        "https://boards.greenhouse.io/embed/job_app?for=ExampleCo&token=4001001#x":
            "https://boards.greenhouse.io/embed/job_app?for=ExampleCo&token=4001001",
    }
    for posting, form in cases.items():
        assert prefill.apply_url(row(posting)) == form, posting
        assert prefill.route(form)[0] == prefill.route(posting)[0]
    teamtailor = prefill.apply_url(row("https://careers-page.teamtailor.com/jobs/4521-engineer"))
    eightfold = prefill.apply_url(row("https://example.eightfold.ai/careers/job/9988"))
    for posting, tail in ((teamtailor, "/jobs/4521-engineer/applications/new"), (eightfold, "/careers/job/9988/apply")):
        if posting is not None:  # these hosts are known only through career_sites' own tables
            assert posting.endswith(tail)
    assert prefill.apply_url(row("https://careers.fictional.example/jobs/program-lead?gh_jid=77&utm=x#apply")) == \
        "https://careers.fictional.example/jobs/program-lead?gh_jid=77&utm=x"
    assert prefill.apply_url(row("https://www.linkedin.com/jobs/view/7700000001/")) is None
    assert prefill.apply_url(row("http://jobs.lever.co/samplecorp/abc")) is None


def test_a_pass_is_spent_by_one_page_load_and_only_that_load_may_refill(monkeypatch):
    now = [1000.0]
    passes = prefill.Passes(clock=lambda: now[0])
    assert not passes.take("k", "a") and not passes.again("k", "a")
    passes.grant("k")
    assert passes.expires("k") == 1000.0 + prefill.PASS_TTL
    assert passes.take("k", "a") and not passes.take("k", "a")
    assert passes.again("k", "a") and not passes.again("k", "b") and not passes.again("other", "a")
    passes.grant("k")  # pressing the button again starts over
    assert not passes.again("k", "a") and passes.take("k", "b")
    passes.grant("k")
    now[0] += prefill.PASS_TTL
    assert passes.expires("k") is None and not passes.take("k", "c")
    passes.grant("k")
    passes.revoke("k")
    assert not passes.take("k", "d")


def test_the_door_answers_only_the_window_with_its_credential(running, role, stub_credential_store):
    a = running.app
    cred, before = credential(running), _db(running, "SELECT key, status FROM opportunities ORDER BY key")
    token = pair(running)  # the extension's own token and origin do not open this door
    body = {"key": role}
    assert win(a, "/llenar/ventana/abrir", body, cred=None)[0] == 401
    assert win(a, "/llenar/ventana/abrir", body, cred="guess")[0] == 401
    assert win(a, "/llenar/ventana/abrir", body, cred=token)[0] == 401
    assert win(a, "/llenar/ventana/abrir", body, cred=cred, origin="https://job-boards.greenhouse.io")[0] == 401
    assert win(a, "/llenar/ventana/abrir", body, cred=cred, origin="chrome-extension://" + "p" * 32)[0] == 401
    assert win(a, "/llenar/ventana/abrir", body, cred=cred, host="mac.tailnet.ts.net")[0] == 403
    assert win(a, "/llenar/ventana/abrir", body, cred=cred, ctype="text/plain")[0] == 415
    assert win(a, "/llenar/ventana/abrir", cred=cred, method="GET")[0] == 405
    assert win(a, "/llenar/ventana/otra", body, cred=cred)[0] == 404
    assert ext(a, "/llenar/ventana/abrir", body, token=token)[0] == 401  # the extension has a token and an Origin, never the credential
    assert a.passes.expires(role) is None and _db(running, "SELECT key, status FROM opportunities ORDER BY key") == before
    assert stub_credential_store.calls() == [] and running.calls == []


def test_an_oversized_form_request_reads_the_413_while_its_body_is_still_being_sent(running):
    cred = credential(running)
    payload = json.dumps({"key": "k", "load": "l", "fields": {"texto": "x" * (formulario_ui.MAX_JSON + 1)}}).encode()
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)  # too small to hold the body: the send waits on the server
    s.settimeout(10)
    try:
        s.connect(("127.0.0.1", running.app.port))
        head = (f"POST /llenar/ventana/llenar HTTP/1.1\r\nHost: 127.0.0.1:{running.app.port}\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n"
                f"X-Ventana-Clave: {cred}\r\n\r\n").encode()
        s.sendall(head + payload)
        raw = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            raw += chunk
        status, _, rest = raw.partition(b"\r\n")
        assert b" 413 " in status
        assert json.loads(rest.split(b"\r\n\r\n", 1)[1])["error"] == "El formulario es demasiado grande."
    finally:
        s.close()



@pytest.mark.parametrize("case, status, sentence", [
    ("no credential", 401, "Solo la ventana de Hunter puede usar esta dirección."),
    ("a page's origin", 401, "Solo la ventana de Hunter puede usar esta dirección."),
    ("not json", 415, "Petición no válida."),
    ("tailnet host, phone off", 403, "Esta app solo responde en 127.0.0.1."),
    ("tailnet host, phone on", 403, "El formulario solo responde en 127.0.0.1."),
    ("no such address", 404, "No existe esa dirección."),
])
def test_a_refusal_reaches_the_window_whole_while_the_body_is_still_arriving(running, case, status, sentence):
    # Intent: the window reads each refusal, never a network error. All but the last answer before the body is read,
    # and closing a connection with its body unread resets it. An unknown address is judged after the body is read:
    # that answer must close at once, with nothing left to wait on.
    a = running.app
    if case == "tailnet host, phone on":
        phone.save({"enabled": True, "host": "mac.tailnet.ts.net"}, a.phone_state)
    headers = {"Host": "mac.tailnet.ts.net" if case.startswith("tailnet") else f"127.0.0.1:{a.port}",
               "Content-Type": "text/plain" if case == "not json" else "application/json"}
    if case != "no credential":
        headers[formulario_ui.HEADER] = credential(running)
    if case == "a page's origin":
        headers["Origin"] = "https://job-boards.greenhouse.io"
    path = "/llenar/ventana/otra" if case == "no such address" else "/llenar/ventana/abrir"
    payload = json.dumps({"key": "k", "fields": {"texto": "x" * 250_000}}).encode()
    answer = _post_while_sending(a.port, path, headers, payload)
    assert answer[0] == status and sentence in answer[1].decode("utf-8"), answer[0]

@pytest.mark.parametrize("length", ["-1", "abc"])
def test_a_bad_content_length_gets_a_400_at_once(running, length):
    cred = credential(running)
    status, _, body = _raw_request(running.app.port, (
        f"POST /llenar/ventana/llenar HTTP/1.1\r\nHost: 127.0.0.1:{running.app.port}\r\n"
        f"Content-Type: application/json\r\nContent-Length: {length}\r\n"
        f"X-Ventana-Clave: {cred}\r\n\r\n").encode(), timeout=5)
    assert status == 400 and json.loads(body)["error"] == "Petición no válida."


def test_the_credential_rides_beside_the_entry_link_and_each_mint_adds_one(running):
    a = running.app
    first = credential(running)
    assert a.window_credential_ok(first) and not a.window_credential_ok("") and not a.window_credential_ok(first + "x")
    a.mint_entry()
    second = credential(running)
    assert second != first and a.window_credential_ok(second) and a.window_credential_ok(first)  # an older window keeps working


def test_pressing_the_button_gives_the_page_to_open_and_a_pass_only_for_a_role_being_prepared(running, role):
    a, cred = running.app, credential(running)
    assert win(a, "/llenar/ventana/abrir", {"key": "no-such-role"}, cred=cred)[0] == 404
    ahead = next(key for key, status in _db(running, "SELECT key, status FROM opportunities") if key != role and not status)
    assert win(a, "/llenar/ventana/abrir", {"key": ahead}, cred=cred)[0] == 404  # not decided: nothing to fill
    assert a.passes.expires(ahead) is None
    status, answer = win(a, "/llenar/ventana/abrir", {"key": role}, cred=cred)
    assert status == 200 and answer["url"] == FORM_URL and answer["company"] == "Example Co"
    window_js, workday_js, form_js, advance, bridge = answer["scripts"]
    assert window_js == (prefill.EXTENSION_DIR / "form_window.js").read_text()
    assert workday_js == (prefill.EXTENSION_DIR / "form_workday.js").read_text()
    assert form_js == (prefill.EXTENSION_DIR / "form.js").read_text() and "HunterPuente" in bridge
    assert advance == prefill.EXTENSION_DIR.parent.joinpath("tooling", "avanzar_ventana.js").read_text()  # served before the bridge, whose first fill reads the step from it
    assert bridge == prefill.EXTENSION_DIR.parent.joinpath("tooling", "puente_ventana.js").read_text()
    assert a.passes.expires(role) is not None
    assert "abierto en Hunter" in running.browser.get("/por-enviar")[2]
    sent = running.browser.post("/etapa", {"csrf": running.browser.csrf(), "k": role, "actual": "To Apply", "etapa": "Applied"})
    assert sent[0] == 303
    assert win(a, "/llenar/ventana/abrir", {"key": role}, cred=cred)[0] == 404  # a sent role is never opened this way


def test_the_page_fills_with_a_pass_once_and_writes_the_receipt(running, role, stub_credential_store):
    a, b = running.app, running.browser
    assert fill(running, role)[0] == 403  # no pass: nothing is returned, nothing is recorded
    assert not prefill.receipts(app_core.find_row(role, running.targets))
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    status, answer = fill(running, role)
    assert status == 200 and answer["company"] == "Example Co" and answer["system"] == "greenhouse"
    got = {d["label"]: d for d in answer["fields"]}
    assert got["Email*"]["value"] == "ana@example.com" and got["Resume/CV*"]["action"] == "file"
    assert got["Gender"]["action"] == "leave" and got["What are your salary expectations?"]["action"] == "leave"
    assert base64.b64decode(answer["file"]["data"]) == PDF
    assert not any("extensión instalada" in w for w in answer["warnings"])  # the window has no extension version to compare
    row = app_core.find_row(role, running.targets)
    receipt, = prefill.receipts(row)
    assert receipt["url"] == FORM_URL and "Email*" in receipt["filled"] and ["Gender", "demografica"] in receipt["left"]
    assert fill(running, role)[0] == 403 and fill(running, role, load="load-2")[0] == 403  # spent, and a reload needs a new pass
    assert len(prefill.receipts(row)) == 1
    assert row["status"] == "To Apply"  # nothing here says the person sent it
    assert "Guardar como copia enviada" not in b.get(f"/vacante?k={role}&paso=3")[2]
    assert stub_credential_store.calls() == []


def test_the_window_gets_the_application_address_of_the_chosen_role_and_of_no_other_page(running, role):
    """The form window reads a form only by the chosen role's own application address: a page of another known role that
    is on no list, or outside the known systems, still fills as before but names no address to compare."""
    win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    other = "https://job-boards.greenhouse.io/exampleco/jobs/4009999"
    status, answer = fill(running, role, url=other)
    assert status == 200 and "vacancy" not in answer and answer["fields"]
    win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    page = "https://careers.fictional.example/jobs/program-lead"
    assert "vacancy" not in fill(running, role, url=page, confirm=EMPLOYER, load="load-2")[1]
    win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    assert fill(running, role, load="load-3")[1]["vacancy"] == {"destinations": [FORM_URL]}


def test_another_page_of_the_chosen_role_fills_but_names_no_application_address(running, role):
    """Greenhouse names the role in a contact page's path too: the window may fill it as before, yet only the role's own
    posting or application page identifies the form it may read."""
    win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    status, answer = fill(running, role, url=FORM_URL + "/contact")
    assert status == 200 and answer["fields"] and "vacancy" not in answer


def test_the_roles_own_page_with_another_operation_in_its_query_names_no_application_address(running, role):
    """The page is compared with its whole query: the posting's address plus a query is another page of the same host."""
    win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    status, answer = fill(running, role, url=FORM_URL + "?action=preview")
    assert status == 200 and "vacancy" not in answer


def test_a_failed_read_of_the_roles_own_file_after_the_plan_is_saved_only_withholds_the_address(running, role, monkeypatch):
    win(running.app, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    real, record, saved = prefill.identities, prefill.record, []

    def recorded(*args, **kwargs):
        saved.append(True)
        return record(*args, **kwargs)

    def broken(row, source=None, deep=False):
        if deep and saved:  # the file was readable until the plan's receipt was written
            raise OSError("the description cannot be read")
        return real(row, source, deep)

    monkeypatch.setattr(prefill, "record", recorded)
    monkeypatch.setattr(prefill, "identities", broken)
    status, answer = fill(running, role)
    assert status == 200 and answer["fields"] and "vacancy" not in answer and saved


def test_a_page_of_another_role_or_a_dead_pass_never_fills(running, role, monkeypatch):
    a, cred = running.app, credential(running)
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=cred)
    other = "https://job-boards.greenhouse.io/otherco/jobs/999"
    row = app_core.find_row(role, running.targets)
    with monkeypatch.context() as patched:  # a bare undo() would also drop the fixtures' own patches
        patched.setattr(prefill, "match", lambda url, rows, sources: {**row, "key": "someone-else"})
        status, answer = fill(running, role, url=other)
    assert status == 422 and "otra vacante" in answer["error"]
    assert a.passes.expires(role) is not None  # a refused page does not spend it
    for bad in ("https://www.linkedin.com/jobs/view/1/", "http://job-boards.greenhouse.io/exampleco/jobs/4001001",
                "javascript:alert(1)", "https://127.0.0.1/apply"):
        assert fill(running, role, url=bad)[0] == 422, bad
    assert win(a, "/llenar/ventana/llenar", {"key": role, "url": FORM_URL, "fields": RAW}, cred=cred)[0] == 422  # no load id
    assert a.passes.expires(role) is not None
    a.passes.pending[role] = 0.0  # expired
    assert fill(running, role)[0] == 403


def test_a_page_outside_the_known_systems_gets_only_identity_links_and_the_cv(running, role):
    a = running.app
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    status, answer = fill(running, role, url="https://careers.fictional.example/jobs/program-lead?gh_jid=77",
                          confirm=EMPLOYER)
    assert status == 200 and answer["system"] == prefill.ANY_SYSTEM
    got = {d["label"]: d for d in answer["fields"]}
    assert got["Email*"]["action"] == "fill"
    assert all(d["action"] in {"leave", "fill", "file"} for d in answer["fields"])
    assert not any(d["action"] == "fill" and d.get("reason") in {"autorizacion", "preaviso"} for d in answer["fields"])


def test_the_roles_own_known_form_fills_once_in_a_load_an_unlisted_page_took_first(running, role):
    """A search box above an embedded form must not leave it empty."""
    a = running.app
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    page = "https://careers.fictional.example/jobs/program-lead"
    assert fill(running, role, url=page, confirm=EMPLOYER)[0] == 200
    assert fill(running, role, url=page, confirm=EMPLOYER)[0] == 403  # an unlisted page fills once
    assert fill(running, role, url=FORM_URL)[0] == 200
    assert fill(running, role, url=FORM_URL)[0] == 403  # and the known form once
    assert fill(running, role, url=FORM_URL, load="load-2")[0] == 403  # another load has no pass


def test_a_frame_of_someone_else_never_takes_the_pass_of_a_page_nobody_listed(running, role):
    """Review finding third-party-frame-fill: a chat widget's frame on an employer page must not get the person's data."""
    a = running.app
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    other = "https://careers.fictional.example/jobs/program-lead"
    assert fill(running, role, url="https://widget.fictional.example/chat", main=False)[0] == 403
    assert fill(running, role, url=other, main=False)[0] == 403
    assert a.passes.expires(role) is not None  # the refusal left the pass unspent
    assert fill(running, role, url=other, main=True, confirm=EMPLOYER)[0] == 200


# Intent: the security review's finding that a page outside the known systems took the pass on any https host the
# window reached; such a page now fills on the site of the role's own posting, and anywhere else only after the person
# says yes to that host by name.
def test_a_page_off_the_postings_site_fills_only_after_a_yes_to_that_very_host(running, role):
    a = running.app
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    page = "https://careers.fictional.example/jobs/program-lead"
    status, answer = fill(running, role, url=page)
    assert status == 409 and answer["confirm"] == EMPLOYER and EMPLOYER in answer["error"]
    assert fill(running, role, url=page, confirm="otro.example")[0] == 409  # a yes to another host is no yes to this one
    assert a.passes.expires(role) is not None  # asking spends nothing
    status, answer = fill(running, role, url=page, confirm=EMPLOYER)
    assert status == 200 and answer["system"] == prefill.ANY_SYSTEM


def test_without_a_pass_an_off_site_page_stays_quiet_and_asks_nothing(running, role):
    assert fill(running, role, url="https://careers.fictional.example/jobs/program-lead")[0] == 403


def test_a_page_on_the_site_of_the_roles_official_address_fills_without_asking(running, role, monkeypatch):
    a = running.app
    monkeypatch.setattr(prefill, "_official", lambda row: "https://www.fictional.example/careers/program-lead")
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    status, answer = fill(running, role, url="https://careers.fictional.example/jobs/program-lead")
    assert status == 200 and answer["system"] == prefill.ANY_SYSTEM


def test_a_neighbour_on_a_free_hosting_platform_is_another_site(running, role, monkeypatch):
    a = running.app
    monkeypatch.setattr(prefill, "_official", lambda row: "https://exampleco.github.io/careers")
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=credential(running))
    status, answer = fill(running, role, url="https://someone-else.github.io/apply")
    assert status == 409 and answer["confirm"] == "someone-else.github.io"
    assert fill(running, role, url="https://exampleco.github.io/careers/apply")[0] == 200


@pytest.mark.parametrize("host, owner", [("careers.acme.com.mx", "acme.com.mx"), ("jobs.acme.co.uk", "acme.co.uk"),
                                         ("boards.greenhouse.io", "greenhouse.io"), ("acme.com", "acme.com"),
                                         ("exampleco.github.io", "exampleco.github.io"),
                                         ("bucket.s3.amazonaws.com", "bucket.s3.amazonaws.com")])
def test_the_site_of_a_host_is_the_part_its_owner_registers(host, owner):
    assert prefill.site(host) == owner


def test_workday_steps_refill_only_inside_the_load_that_took_the_pass(running, role, monkeypatch):
    a, cred = running.app, credential(running)
    url = "https://example.wd1.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0001"
    row = app_core.find_row(role, running.targets)
    monkeypatch.setattr(prefill, "match", lambda url, rows, sources: row)
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=cred)
    assert fill(running, role, load="step-load", url=url)[0] == 200
    assert fill(running, role, load="step-load", url=url)[0] == 200  # the next step of the same load
    assert fill(running, role, load="other-load", url=url)[0] == 403
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=cred)
    assert fill(running, role, load="first", url=FORM_URL)[0] == 200
    assert fill(running, role, load="first", url=FORM_URL)[0] == 403  # only Workday repeats


def test_reading_a_workday_summary_without_fields_spends_no_pass_and_leaves_no_receipt(running, role, monkeypatch):
    a, cred = running.app, credential(running)
    base = "https://example.wd1.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0001"
    step, review = base + "/apply/autofillWithResume", base + "/apply/review"
    sqlite3.connect(running.db).execute("UPDATE opportunities SET url=? WHERE key=?", (base, role)).connection.commit()
    row = app_core.find_row(role, running.targets)
    monkeypatch.setattr(prefill, "match", lambda url, rows, sources: row)
    monkeypatch.setattr(prefill, "_official", lambda r: "")
    monkeypatch.setattr(prefill.a, "official_url", lambda r: "")
    read = lambda u=review, load="r-load", main=True: win(a, "/llenar/ventana/llenar", {"key": role, "load": load, "url": u, "main": main, "fields": [], "only": True}, cred=cred)
    assert read()[0] == 403  # no pass yet
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=cred)
    assert read(main=False)[0] == 403 and read(FORM_URL)[0] == 403  # a frame, or a page that is no Workday step, is never read this way
    status, answer = read(step)  # an admitted step address is identified as the chosen application's
    assert status == 200 and answer["fields"] == [] and answer["vacancy"]["page"] == step
    status, answer = read()  # a summary of an address the door does not admit is read, and identified as nothing
    assert status == 200 and answer["fields"] == [] and "page" not in answer.get("vacancy", {}) and not prefill.receipts(row)
    assert fill(running, role, load="another-load", url=step)[0] == 200  # the pass is still there for a different load of the chosen vacancy
    assert len(prefill.receipts(row)) == 1


def test_workday_menus_fill_only_from_a_saved_answer_and_a_robots_field_is_never_listed(running, role, monkeypatch):
    """The window's pass offers a Workday menu only the person's saved answer to that same question, leaves the rest to
    them, and a field that says it is for robots is neither filled nor listed as theirs."""
    a, cred = running.app, credential(running)
    url = "https://example.wd1.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Engineer_JR0001"
    monkeypatch.setattr(prefill, "match", lambda url, rows, sources: app_core.find_row(role, running.targets))
    prefill.save_answer("State", "Nuevo Leon", "all", "choice")
    robots = {"id": "f9", "kind": "text", "type": "text", "name": "website_confirm", "label": "This input is for robots only. Do not fill it in.", "options": []}
    raw = json.loads((FIXTURES / "workday-menus.fields.json").read_text(encoding="utf-8")) + [robots]
    win(a, "/llenar/ventana/abrir", {"key": role}, cred=cred)
    status, answer = fill(running, role, url=url, fields=raw)
    assert status == 200 and answer["system"] == "workday"
    got = {d["label"]: d for d in answer["fields"]}
    assert (got["State"]["action"], got["State"]["value"]) == ("fill", "Nuevo Leon")
    assert got["Country/Territory"]["action"] == got["Phone Device Type"]["action"] == "leave"  # no datum and no saved answer: the person's
    assert not [label for label in got if "robots" in label]
    receipt, = prefill.receipts(app_core.find_row(role, running.targets))
    assert not [label for label, _ in receipt["left"] if "robots" in label] and not [x for x in receipt["filled"] if "robots" in x]


def test_saving_two_workday_questions_from_mis_datos_keeps_both_and_a_selector_of_another_portal_reads_neither(running):
    """The Guardar button carries a pending question's own mark to its answer (`/prellenado/respuesta`): «< 10» and «> 10» stay two answers."""
    menu = lambda n, label: {"id": n, "kind": "menu", "type": "listbox", "name": "", "label": label, "options": []}
    fields = [menu("f1", "Teams of < 10 people?"), menu("f2", "Teams of > 10 people?")]
    prefill.remember(fields, prefill.plan(fields, {**ANA, "answers": []}, "k", "workday"), {"key": "k", "company": "Example"}, "2026-01-01")
    for q, answer in zip(sorted(prefill.pending(), key=lambda x: "<" not in x["question"]), ("Yes", "No")):
        assert running.browser.post("/prellenado/respuesta", {"csrf": running.browser.csrf(), "pid": q["id"], "respuesta": answer, "alcance": "all"})[0] == 303
    answers = prefill.load_data()["answers"]
    assert sorted((x["question"], x["answer"]) for x in answers) == [("Teams of < 10 people?", "Yes"), ("Teams of > 10 people?", "No")]
    select = {"id": "f3", "kind": "select", "type": "select", "name": "", "label": "Teams of < 10 people?", "options": ["Yes", "No"]}
    assert prefill.plan([select], {**ANA, "answers": answers}, "k", "lever")[0]["action"] == "leave"


def test_an_answer_saved_from_a_workday_menu_is_offered_to_no_other_reader_and_a_cut_question_is_never_listed():
    """The form agent and Preparar respuestas read no record marked for a Workday menu; a menu whose label was cut is left to the person, unlisted."""
    from tooling import agente_formulario, drafting
    sources = lambda: [s.label for s in agente_formulario.sources(prefill.load_data(), "k") if s.label == "Do you require visa sponsorship?"]
    prefill.save_answer("Do you require visa sponsorship?", "No", "all", "choice")
    assert sources()  # an ordinary answer to an eligible topic is offered: only the mark explains the absence below
    prefill.delete_answer(prefill.answer_id({"question": "Do you require visa sponsorship?", "scope": "all"}))
    prefill.save_answer("Do you require visa sponsorship?", "No", "all", "choice", exact=True)
    assert not sources()
    prefill.save_answer("Experience with C#?", "No", "all", "choice", exact=True)
    prefill.remember([{"id": "f1", "kind": "text", "type": "text", "name": "", "label": "Experience with C++?", "options": []}], [{"id": "f1", "action": "leave", "reason": "desconocida"}], {"key": "k", "company": "Example"}, "2026-01-01")
    assert [q["question"] for q in drafting.open_questions({"key": "k"})] == ["Experience with C++?"]
    raw = [{"id": f"f{n}", "kind": "menu", "type": "listbox", "name": "email" if n == 1 else "", "label": "Describe your experience with " + "very " * 110 + end, "options": []} for n, end in ((1, "Python"), (2, "Rust"))]
    fields = prefill.descriptors(raw)
    answers = [{"question": f["label"], "answer": "Yes", "scope": "all", "kind": "choice", "exact": True} for f in fields]
    plan = prefill.plan(fields, {**ANA, "answers": answers}, "k", "workday")
    assert all(f["cut"] for f in fields) and [(d["action"], d["reason"]) for d in plan] == [("leave", "recortada")] * 2
    assert all("no pude leer la pregunta completa" in d["note"].lower() and "no la guardo" in d["note"] and "Puedes guardar" not in d["note"] for d in plan)
    prefill.remember(fields, plan, {"key": "k", "company": "Example"}, "2026-01-01")
    assert [x["question"] for x in prefill.pending()] == ["Experience with C++?"]


def test_a_new_ordinary_pending_row_is_never_taken_by_a_workday_menu_and_is_found_again_when_the_workday_row_goes():
    """An ordinary selector's pending row and a Workday menu's row for «Experience with C++», in either order of visit, stay two rows."""
    menu = {"id": "f1", "kind": "menu", "type": "listbox", "name": "", "label": "Experience with C++", "options": []}
    select = {**menu, "kind": "select", "type": "select", "options": ["Yes", "No"]}
    seen = lambda f: prefill.remember([f], [{"id": "f1", "action": "leave", "reason": "desconocida"}], {"key": "k", "company": "Example"}, "2026-01-01")
    legacy = hashlib.sha256(b"experience with c|choice").hexdigest()[:12]  # the id an earlier version gave «Experience with C++»
    prefill._write_pending([{"id": legacy, "question": "Experience with C++", "kind": "choice", "options": [], "key": "old", "company": "Example", "seen_on": "2025-12-01"}])
    seen(menu)
    seen(select)
    assert sorted(bool(x.get("exact")) for x in prefill.pending()) == [False, True] and len({x["id"] for x in prefill.pending()}) == 2
    prefill.drop_pending(next(x["id"] for x in prefill.pending() if x.get("exact")))
    seen(select)
    assert [x.get("exact") for x in prefill.pending()] == [None]
    seen(menu)
    prefill.drop_pending(next(x["id"] for x in prefill.pending() if not x.get("exact")))
    seen(select)
    seen(select)
    assert sorted(bool(x.get("exact")) for x in prefill.pending()) == [False, True]
    assert len({x["id"] for x in prefill.pending()}) == 2
    prefill._write_pending([])
    seen(select)
    seen(menu)
    assert sorted(bool(x.get("exact")) for x in prefill.pending()) == [False, True]


def test_an_earlier_ordinary_pending_text_question_is_updated_when_it_returns_with_another_accent():
    """Outside Workday's menus the earlier version updated «Área preferida» when «Area preferida» came back; it still does, from an unmarked row."""
    legacy = hashlib.sha256(b"area preferida|text").hexdigest()[:12]
    prefill._write_pending([{"id": legacy, "question": "\u00c1rea preferida", "kind": "text", "options": [], "key": "old", "company": "Example", "seen_on": "2025-12-01"}])
    field = {"id": "f1", "kind": "text", "type": "text", "name": "", "label": "Area preferida", "options": []}
    prefill.remember([field], [{"id": "f1", "action": "leave", "reason": "desconocida"}], {"key": "k", "company": "Example"}, "2026-01-01")
    assert [(x["id"], x["question"]) for x in prefill.pending()] == [(legacy, "Area preferida")]


def test_an_earlier_text_pending_question_keeps_its_row_when_it_returns_with_a_required_mark():
    """The earlier version kept «Preferred shift» one row when the page showed «Preferred shift (required)»; it still does."""
    legacy = hashlib.sha256(b"preferred shift|text").hexdigest()[:12]
    prefill._write_pending([{"id": legacy, "question": "Preferred shift", "kind": "text", "options": [], "key": "old", "company": "Example", "seen_on": "2025-12-01"}])
    field = {"id": "f1", "kind": "text", "type": "text", "name": "", "label": "Preferred shift (required)", "options": []}
    prefill.remember([field], [{"id": "f1", "action": "leave", "reason": "desconocida"}], {"key": "k", "company": "Example"}, "2026-01-01")
    assert [(x["id"], x["question"]) for x in prefill.pending()] == [(legacy, "Preferred shift (required)")]


@pytest.mark.parametrize("old, clean, new", [("Preferred shift", "preferred shift", "Preferred shift (required)"),
                                             ("\u00bfQu\u00e9 turno prefieres?", "que turno prefieres", "\u00bfQu\u00e9 turno prefieres? (required)"),
                                             ("Turno", "turno", "Turno (requerido)"), ("Preferred shift", "preferred shift", "Preferred shift Required")])
def test_an_earlier_ordinary_choice_pending_question_keeps_its_row_when_the_page_adds_a_required_mark(old, clean, new):
    """A selector pending before the update (Day or Night) stays one row, with its id, when the page adds a presentation mark."""
    legacy = hashlib.sha256(f"{clean}|choice".encode()).hexdigest()[:12]
    prefill._write_pending([{"id": legacy, "question": old, "kind": "choice", "options": ["Day", "Night"], "key": "old", "company": "Example", "seen_on": "2025-12-01"}])
    field = {"id": "f1", "kind": "select", "type": "select", "name": "", "label": new, "options": ["Day", "Night"]}
    prefill.remember([field], [{"id": "f1", "action": "leave", "reason": "desconocida"}], {"key": "k", "company": "Example"}, "2026-01-01")
    assert [(x["id"], x["question"]) for x in prefill.pending()] == [(legacy, new)]


def test_a_workday_menu_seen_first_after_the_update_leaves_an_earlier_ordinary_selector_row_with_its_options_and_id():
    """The row an earlier version listed for a selector (Day or Night) stays that selector's; Workday's same-worded menu, which has no options, gets its own."""
    legacy = hashlib.sha256(b"preferred shift|choice").hexdigest()[:12]
    prefill._write_pending([{"id": legacy, "question": "Preferred shift", "kind": "choice", "options": ["Day", "Night"], "key": "old", "company": "Example", "seen_on": "2025-12-01"}])
    menu = {"id": "f1", "kind": "menu", "type": "listbox", "name": "", "label": "Preferred shift", "options": []}
    select = {"id": "f1", "kind": "select", "type": "select", "name": "", "label": "Preferred shift", "options": ["Day", "Night"]}
    for field in (menu, select):
        prefill.remember([field], [{"id": "f1", "action": "leave", "reason": "desconocida"}], {"key": "k", "company": "Example"}, "2026-01-01")
    rows = {bool(x.get("exact")): x for x in prefill.pending()}
    assert len(prefill.pending()) == 2 and rows[False]["id"] == legacy and rows[False]["options"] == ["Day", "Night"] and rows[True]["id"] != legacy
