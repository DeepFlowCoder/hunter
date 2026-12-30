import base64
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import urllib.parse

import pytest
import yaml

from tooling import app as appmod, applications, career_sites, documents, drafting, phone, prefill, respuestas_datos
from tooling import app_core
from tests.support_app import Browser, _post_while_sending
from tests.support_discover import TODAY
from tests.support_drafting import OUTPUT, Store, fake_api
from tests.support_prefill import ANA, EXTENSION, FIXTURES, FORM_URL, ORIGIN, code, ext, fields, pair, postular


def by_label(decisions):
    return {d["label"]: d for d in decisions}


# ---- which form, which role ----

def test_route_accepts_exact_ats_urls_and_never_linkedin():
    assert prefill.route("https://jobs.lever.co/samplecorp/AbC-123/apply") == ("lever", "samplecorp", "abc-123")
    assert prefill.route("https://boards.greenhouse.io/embed/job_app?for=ExampleCo&token=4001001") == (
        "greenhouse", "exampleco", "4001001")
    assert prefill.route("https://jobs.ashbyhq.com/demoorg/5c1e/application?utm=x") == ("ashby", "demoorg", "5c1e")
    assert prefill.route(FORM_URL) == ("greenhouse", "exampleco", "4001001")
    for bad in ("https://www.linkedin.com/jobs/view/123/", "http://jobs.lever.co/samplecorp/abc",
                "https://jobs.lever.co.evil.example/samplecorp/abc", "https://example.com/jobs/1",
                "https://boards.greenhouse.io/embed/job_app?for=x", "javascript:alert(1)", ""):
        with pytest.raises(ValueError):
            prefill.route(bad)


def test_route_reads_the_five_new_systems_from_exact_hosts_only():
    assert prefill.route("https://apply.workable.com/exampleco/j/ABC123DEF4/apply/") == ("workable", "exampleco", "abc123def4")
    assert prefill.route("https://apply.workable.com/exampleco/j/ABC123DEF4/") == ("workable", "exampleco", "abc123def4")
    posting = "https://salesforce.wd12.myworkdayjobs.com/en-US/External_Career_Site/job/Mexico-City/Engineer_JR0001"
    wanted = ("workday", "salesforce", "engineer_jr0001")  # a known tenant keeps its board name
    assert prefill.route(posting) == wanted
    assert prefill.route(posting + "/apply") == wanted
    assert prefill.route(posting + "/apply/applyManually?source=x") == wanted
    assert prefill.route("https://innovamat.teamtailor.com/jobs/5551234-product-manager/applications/new") == (
        "teamtailor", "innovamat.teamtailor.com", "5551234")
    assert prefill.route("https://careers.innovamat.com/jobs/5551234-product-manager") == (
        "teamtailor", "careers.innovamat.com", "5551234")
    assert prefill.route("https://bitso.bamboohr.com/careers/42") == ("bamboohr", "bitso.bamboohr.com", "42")
    assert prefill.route("https://mercadolibre.eightfold.ai/careers/job/9001/apply?domain=mercadolibre.com") == (
        "eightfold", "mercadolibre.eightfold.ai", "9001")
    for bad in ("https://myworkdayjobs.com/en-US/Site/job/x/y_1", "https://evil.example/myworkdayjobs.com/job/x/y_1",
                "https://salesforce.wd12.myworkdayjobs.com.evil.example/en-US/Site/job/x/y_1",
                "https://salesforce.wd12.myworkdayjobs.com/en-US/Site/job",
                "https://apply.workable.com/exampleco/", "https://x.bamboohr.com/careers/list",
                "https://x.teamtailor.com/jobs", "https://x.eightfold.ai/careers", "http://x.bamboohr.com/careers/42",
                "https://x.bamboohr.com:8443/careers/42", "https://www.linkedin.com/jobs/view/42"):
        with pytest.raises(ValueError):
            prefill.route(bad)


def test_match_needs_the_exact_role_in_a_preparing_or_sent_stage():
    rows = [{"key": "a", "url": FORM_URL, "status": "To Apply"},
            {"key": "b", "url": "https://jobs.lever.co/samplecorp/abc", "status": "Applied"}]
    assert prefill.match(FORM_URL + "?gh_src=x", rows, {})["key"] == "a"
    sources = {"c": {"source": "ashby", "board": "DemoOrg", "external_id": "5C1E"}}
    rows.append({"key": "c", "url": "", "status": "Staged"})
    assert prefill.match("https://jobs.ashbyhq.com/demoorg/5c1e/application", rows, sources)["key"] == "c"
    assert prefill.match("https://jobs.lever.co/samplecorp/abc/apply", rows, {})["key"] == "b"  # sent: the caller warns
    rows[1]["status"] = "Paused"
    with pytest.raises(LookupError, match="en pausa"):
        prefill.match("https://jobs.lever.co/samplecorp/abc/apply", rows, {})
    with pytest.raises(LookupError, match="no está en tu lista"):
        prefill.match("https://job-boards.greenhouse.io/exampleco/jobs/999", rows, {})


# ---- field by field (descriptors recorded from the synthetic pages) ----

def test_greenhouse_fills_own_data_and_leaves_sensitive_questions_blank():
    data = {**ANA, "answers": []}
    got = by_label(prefill.plan(fields("greenhouse"), data, "k", "greenhouse", note="Nota.", pdf=True))
    filled = {label: d.get("value") for label, d in got.items() if d["action"] == "fill"}
    assert filled == {"First Name*": "Ana", "Last Name*": "Ficticia", "Preferred First Name": "Anita",
                      "Email*": "ana@example.com", "Phone": "+52 55 0000 0000",
                      "Location (City)": "Ciudad de México, México", "LinkedIn Profile": ANA["linkedin"],
                      "Website": ANA["portfolio"], "What is your notice period?": "2 semanas",
                      "Work authorization status": ANA["work_authorization"]}
    assert got["Resume/CV*"]["action"] == "file"
    assert "lista" in got["Location (City)"]["note"]
    reasons = {label: d["reason"] for label, d in got.items() if d["action"] == "leave"}
    assert reasons == {"Cover Letter": "nota_pdf",
                       "Will you now or in the future require visa sponsorship to work in the United States?*": "elegibilidad",
                       "What are your salary expectations?": "sueldo",
                       "Did you use AI tools to help write this application?": "ia",
                       "How did you hear about this job?": "desconocida",
                       "Gender": "demografica", "Are you Hispanic/Latino?": "demografica",
                       "Veteran Status": "demografica", "Disability Status": "demografica",
                       "I agree to receive SMS updates about my application": "consentimiento"}


def test_lever_maps_its_field_names_and_puts_the_note_in_additional_information():
    got = by_label(prefill.plan(fields("lever"), {**ANA, "answers": []}, "k", "lever", note="Nota aprobada.", pdf=True))
    assert got["Full name✱"]["value"] == "Ana Ficticia"
    assert got["Current location"]["value"] == ANA["city"]
    assert got["GitHub URL"]["value"] == ANA["github"] and got["Portfolio URL"]["value"] == ANA["portfolio"]
    assert got["Additional information"]["value"] == "Nota aprobada."
    assert got["Resume/CV✱ ATTACH RESUME/CV"]["action"] == "file"
    assert {got[x]["reason"] for x in ("Pronouns", "What is your gender identity?", "Race")} == {"demografica"}
    assert got["Are you legally authorized to work in Mexico?✱"]["reason"] == "elegibilidad"
    assert got["Yes, SampleCorp can contact me about future job opportunities."]["reason"] == "consentimiento"
    assert got["Current company"]["reason"] == got["Why do you want to join SampleCorp?"]["reason"] == "desconocida"


def test_ashby_marks_button_questions_and_never_answers_them():
    got = by_label(prefill.plan(fields("ashby"), {**ANA, "answers": []}, "k", "ashby", pdf=True))
    assert got["Name"]["value"] == "Ana Ficticia" and got["Phone"]["value"] == ANA["phone"]
    assert got["Resume"]["action"] == "file" and got["Cover Letter"]["reason"] == "nota_pdf"
    assert got["Are you legally authorized to work in the United States?"]["reason"] == "elegibilidad"
    assert got["Can we contact you on WhatsApp about this role?"]["reason"] == "consentimiento"
    assert got["Expected compensation"]["reason"] == "sueldo" and got["Pronouns"]["reason"] == "demografica"


def test_menus_and_yes_no_buttons_take_only_mis_datos_or_a_saved_answer_for_that_same_question():
    sponsorship = "Will you now or in the future require visa sponsorship to work in the United States?"
    data = {**ANA, "answers": [
        {"question": sponsorship, "answer": "No", "scope": "all", "kind": "choice"},
        {"question": "Do you require relocation assistance?", "answer": "yes", "scope": "all", "kind": "choice"},
        {"question": "How did you hear about Stripe?", "answer": "Referral", "scope": "other-role", "kind": "choice"},
        {"question": "Gender", "answer": "Female", "scope": "all", "kind": "choice"},
        {"question": "Can we send you SMS updates about your application?", "answer": "Yes", "scope": "all", "kind": "choice"}]}
    got = by_label(prefill.plan(fields("greenhouse-menus"), data, "k", "greenhouse"))
    assert got["Location (City)"]["value"] == ANA["city"]  # Mis datos, to be matched against the menu's own options
    assert got[sponsorship]["value"] == "No"
    assert got["Do you require relocation assistance?"]["value"] == "Yes"  # the form's own option text
    assert got["Are you located in the European Union?"]["reason"] == "desconocida"
    assert got["How did you hear about Stripe?"]["reason"] == "desconocida"  # saved for another role only
    assert got["Gender"]["reason"] == "demografica"
    assert got["Can we send you SMS updates about your application?"]["reason"] == "consentimiento"
    blank = by_label(prefill.plan(fields("greenhouse-menus"), {**ANA, "answers": []}, "k", "greenhouse"))
    assert blank[sponsorship]["reason"] == "elegibilidad" and blank["Do you require relocation assistance?"]["reason"] == "elegibilidad"


def test_each_new_system_maps_its_own_field_names():
    data = {**ANA, "answers": []}
    for system, label, value in (("workable", "First name", "Ana"), ("workable", "Address", ANA["city"]),
                                 ("workday", "First Name", "Ana"), ("workday", "Phone Number", ANA["phone"]),
                                 ("teamtailor", "LinkedIn", ANA["linkedin"]), ("bamboohr", "City", ANA["city"]),
                                 ("bamboohr", "Website, Blog, or Portfolio", ANA["portfolio"]),
                                 ("eightfold", "Phone number", ANA["phone"])):
        got = by_label(prefill.plan(fields(system), data, "k", system, pdf=True))
        assert got[label]["value"] == value, (system, label)
    for system, label in (("workable", "Resume"), ("workday", "Resume/CV"), ("teamtailor", "Resume"),
                          ("bamboohr", "Resume"), ("eightfold", "Resume")):
        assert by_label(prefill.plan(fields(system), data, "k", system, pdf=True))[label]["which"] == "resume"
    assert by_label(prefill.plan(fields("workday"), data, "k", "workday"))["Are you legally authorized to work in Mexico?"][
        "reason"] == "elegibilidad"
    assert by_label(prefill.plan(fields("eightfold"), data, "k", "eightfold"))["Notice period"]["value"] == "2 semanas"


def test_the_cover_letter_file_takes_the_approved_note_pdf_only():
    for system, label in (("greenhouse", "Cover Letter"), ("workable", "Cover letter"), ("teamtailor", "Cover letter"),
                          ("bamboohr", "Cover Letter"), ("ashby", "Cover Letter")):
        with_pdf = by_label(prefill.plan(fields(system), {**ANA, "answers": []}, "k", system, pdf=True, note_pdf=True))
        assert with_pdf[label]["action"] == "file" and with_pdf[label]["which"] == "note", system
        assert sum(d["action"] == "file" for d in with_pdf.values()) == 2  # the CV goes to its own input
        without = by_label(prefill.plan(fields(system), {**ANA, "answers": []}, "k", system, pdf=True))
        assert without[label]["reason"] == "nota_pdf" and "aprobada" in without[label]["note"], system
        why = by_label(prefill.plan(fields(system), {**ANA, "answers": []}, "k", system, pdf=True,
                                    note_reason="La nota aprobada ya no se verifica contra tu CV maestro."))[label]
        assert why["note"] == "La nota aprobada ya no se verifica contra tu CV maestro.", system


def test_saved_answers_fill_only_the_same_question_and_never_sensitive_ones():
    sponsorship = "Will you now or in the future require visa sponsorship to work in the United States?"
    data = {**ANA, "answers": [
        {"question": sponsorship, "answer": "no", "scope": "all", "kind": "choice"},
        {"question": "How did you hear about this job?", "answer": "Company website", "scope": "other-role", "kind": "text"},
        {"question": "What are your salary expectations?", "answer": "100", "scope": "all", "kind": "text"},
        {"question": "Did you use AI tools to help write this application?", "answer": "No", "scope": "all", "kind": "choice"},
        {"question": "Gender", "answer": "Female", "scope": "all", "kind": "choice"}]}
    got = by_label(prefill.plan(fields("greenhouse"), data, "k", "greenhouse", pdf=False, pdf_reason="Sin PDF."))
    assert got[sponsorship + "*"]["value"] == "No"  # the form's own option text
    assert got["How did you hear about this job?"]["reason"] == "desconocida"  # saved for another role only
    assert [got[x]["reason"] for x in ("What are your salary expectations?",
                                       "Did you use AI tools to help write this application?", "Gender")] == [
        "sueldo", "ia", "demografica"]
    assert got["Resume/CV*"] == {"id": "f6", "label": "Resume/CV*", "action": "leave", "reason": "sin_pdf", "note": "Sin PDF."}
    data["answers"][0]["answer"] = "Maybe"
    assert by_label(prefill.plan(fields("greenhouse"), data, "k", "greenhouse"))[sponsorship + "*"]["reason"] == "opcion"


def test_missing_personal_data_is_left_and_the_note_needs_approval():
    got = by_label(prefill.plan(fields("lever"), {"answers": []}, "k", "lever", note=None,
                                note_reason="No hay nota aprobada."))
    assert got["Email✱"]["reason"] == "sin_dato"
    assert got["Additional information"]["note"] == "No hay nota aprobada."


def test_unlabelled_fields_use_only_email_and_tel_types_and_one_resume_upload():
    raw = [{"id": "f0", "kind": "text", "type": "email", "name": "x", "label": ""},
           {"id": "f1", "kind": "text", "type": "tel", "name": "y", "label": "Emergency contact phone"},
           {"id": "f2", "kind": "file", "type": "file", "name": "a", "label": "Upload your resume"},
           {"id": "f3", "kind": "file", "type": "file", "name": "b", "label": "Resume"}]
    got = prefill.plan(prefill.descriptors(raw), {**ANA, "answers": []}, "k", "greenhouse", pdf=True)
    assert [d["action"] for d in got] == ["fill", "leave", "file", "leave"]
    assert got[3]["reason"] == "otro_cv"
    with pytest.raises(ValueError):
        prefill.descriptors([{"id": "<script>", "kind": "text"}])
    with pytest.raises(ValueError):
        prefill.descriptors([{"id": f"f{i}"} for i in range(prefill.MAX_FIELDS + 1)])


# ---- the person's data and answers ----

def test_data_is_validated_and_stays_in_the_private_file():
    with pytest.raises(ValueError, match="email"):
        prefill.save_data({**ANA, "email": "no-at-sign"})
    with pytest.raises(ValueError, match="https"):
        prefill.save_data({**ANA, "portfolio": "javascript:alert(1)"})
    prefill.save_data(ANA)
    assert prefill.load_data() == {**ANA, "answers": []}
    assert oct(prefill.DATA_PATH.stat().st_mode & 0o777) == "0o600"
    with pytest.raises(ValueError, match="motivación"):
        prefill.save_answer("Why do you want to join SampleCorp?", "Porque sí.", "all", "text")
    prefill.save_answer("Why do you want to join SampleCorp?", "Porque sí.", "role-1", "text")
    saved = prefill.save_answer("Are you legally authorized to work in Mexico?", "Yes", "all", "choice")
    assert len(prefill.load_data()["answers"]) == 2
    prefill.delete_answer(prefill.answer_id(saved))
    assert [a["question"] for a in prefill.load_data()["answers"]] == ["Why do you want to join SampleCorp?"]


# ---- the one PDF and the approved note ----

def test_only_a_pdf_is_uploaded_and_the_role_pdf_wins(prepared):
    _, row, _ = prepared
    variants = Path(applications.VARIANTS_DIR)
    assert prefill.choose_pdf(row, "AI-Builder")[0] is None  # .md and .docx are never uploaded
    (variants / "AI-Builder.pdf").write_bytes(b"%PDF-variant")
    path, source = prefill.choose_pdf(row, "AI-Builder")
    assert path.read_bytes() == b"%PDF-variant" and "variante AI-Builder" in source
    root = documents.role_root(row)
    (root / "CV" / "not-a-pdf.pdf").write_bytes(b"PK zip")
    (root / "CV" / "linked.pdf").symlink_to(variants / "AI-Builder.pdf")
    assert prefill.choose_pdf(row, "AI-Builder")[0].read_bytes() == b"%PDF-variant"
    (root / "CV" / "CV_Fictional_AI-Builder.pdf").write_bytes(b"%PDF-tailored")
    path, source = prefill.choose_pdf(row, "AI-Builder")
    assert path.read_bytes() == b"%PDF-tailored" and source.endswith("CV/CV_Fictional_AI-Builder.pdf")
    assert prefill.upload_name({"first_name": "Ána María", "last_name": "Ficticia"}) == "CV_Ana_Maria_Ficticia.pdf"


def test_note_is_offered_only_when_approved_and_still_traced(drafted):
    _, row, result = drafted
    assert prefill.approved_note(row, result)[0] is None
    snapshot = drafting.preview(row, result, "application")
    saved = drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=Store(), api=fake_api(OUTPUT, []))
    traced = saved["output"]["cover_note"].replace(" Llevo 10 años liderando equipos.", "")
    drafting.edit(row, result, saved["id"], "note", traced)
    relative = drafting.approve_note(row, result, saved["id"], TODAY)
    text, reason = prefill.approved_note(row, result)
    assert reason is None and "resolved 40% of tickets" in text
    approved = documents.role_root(row) / relative
    approved.write_text(approved.read_text() + "Llevo 10 años liderando equipos.\n")
    text, reason = prefill.approved_note(row, result)
    assert text is None and "ya no se verifica" in reason


# ---- the extension's door in the app ----


def test_pairing_is_single_use_bound_to_the_extension_origin(running, stub_credential_store):
    a, b = running.app, running.browser
    assert b.post("/prellenado/emparejar", {})[0] == 403  # needs the session's CSRF token
    assert ext(a, "/llenar/emparejar", {"code": "ABCD-EFGH"})[0] == 403
    b.post("/prellenado/emparejar", {"csrf": b.csrf()})
    page = b.get("/prellenado")[2]
    code = "".join(re.search(r">([A-Z0-9]{4})-([A-Z0-9]{4})<", page).groups())
    assert ext(a, "/llenar/emparejar", {"code": "WRONGONE"})[0] == 403
    assert ext(a, "/llenar/emparejar", {"code": code})[0] == 403  # a wrong try spent it
    token = pair(running)
    state = json.loads((prefill.STATE_DIR / "navegador.json").read_text())
    assert state["origin"] == ORIGIN and token not in json.dumps(state)
    assert state["token_sha256"] == hashlib.sha256(token.encode()).hexdigest()
    assert "Extensión emparejada" in b.get("/prellenado")[2]
    other = "chrome-extension://" + "p" * 32
    assert ext(a, "/llenar/vacante", {"url": FORM_URL}, token=token, origin=other)[0] == 401
    assert ext(a, "/llenar/vacante", {"url": FORM_URL}, token="guess")[0] == 401
    b.post("/prellenado/desvincular", {"csrf": b.csrf()})
    assert ext(a, "/llenar/vacante", {"url": FORM_URL}, token=token)[0] == 401
    assert running.calls == [] and stub_credential_store.calls() == []


def test_the_door_refuses_pages_other_hosts_and_non_json(running):
    a = running.app
    token = pair(running)
    body = {"url": FORM_URL}
    assert ext(a, "/llenar/vacante", body, token=token, origin=None)[0] == 403
    assert ext(a, "/llenar/vacante", body, token=token, origin="https://job-boards.greenhouse.io")[0] == 403
    assert ext(a, "/llenar/vacante", body, token=token, origin="null")[0] == 403
    assert ext(a, "/llenar/vacante", body, token=token, host="mac.tailnet.ts.net")[0] == 403
    assert ext(a, "/llenar/vacante", body, token=token, ctype="text/plain")[0] == 415
    assert ext(a, "/llenar/vacante", token=token, method="GET")[0] == 405
    assert ext(a, "/llenar/otra", body, token=token)[0] == 404
    status, answer = ext(a, "/llenar/vacante", {"url": "https://www.linkedin.com/jobs/view/1/"}, token=token)
    assert status == 422 and "nunca LinkedIn" in answer["error"]


@pytest.mark.parametrize("case, status, sentence", [
    ("no origin", 403, "Solo la extensión de Hunter puede usar esta dirección."),
    ("not json", 415, "Petición no válida."),
    ("tailnet host, phone off", 403, "Esta app solo responde en 127.0.0.1."),
    ("tailnet host, phone on", 403, "El prellenado solo responde en 127.0.0.1."),
    ("unpaired token", 401, "La extensión no está emparejada con esta app."),
])
def test_a_refusal_reaches_the_extension_whole_while_the_body_is_still_arriving(running, case, status, sentence):
    # Intent: the extension reads each refusal's sentence, never a network error. These refusals answer before the
    # body is read, and closing a connection with its body unread resets it. The unpaired token is judged after the
    # body is read: that answer must close at once, with nothing left to wait on.
    a = running.app
    if case == "tailnet host, phone on":
        phone.save({"enabled": True, "host": "mac.tailnet.ts.net"}, a.phone_state)
    headers = {"Host": "mac.tailnet.ts.net" if case.startswith("tailnet") else f"127.0.0.1:{a.port}",
               "Content-Type": "text/plain" if case == "not json" else "application/json", "X-Prellenado-Token": "guess"}
    if case != "no origin":
        headers["Origin"] = ORIGIN
    payload = json.dumps({"url": FORM_URL, "texto": "x" * 250_000}).encode()
    answer = _post_while_sending(a.port, "/llenar/vacante", headers, payload)
    assert answer[0] == status and sentence in answer[1].decode("utf-8"), answer[0]


def test_only_roles_that_passed_the_gate_get_values(running, stub_credential_store):
    a = running.app
    token = pair(running)
    status, answer = ext(a, "/llenar/vacante", {"url": FORM_URL}, token=token)
    assert status == 404 and "no está en tu lista" in answer["error"]
    postular(running)
    status, answer = ext(a, "/llenar/vacante", {"url": FORM_URL + "#app"}, token=token)
    assert status == 200 and answer["company"] == "Example Co"
    assert answer["title"] == "Senior Program Manager, Operations" and answer["upload"] == ""
    assert any("No hay PDF" in w for w in answer["warnings"]) and any("Faltan tus datos" in w for w in answer["warnings"])
    assert stub_credential_store.calls() == [] and running.calls == []


def test_fill_returns_values_one_pdf_and_leaves_a_receipt_without_values(running, stub_credential_store):
    a, b = running.app, running.browser
    token = pair(running)
    key = postular(running)
    Path(applications.VARIANTS_DIR).mkdir(parents=True, exist_ok=True)
    (Path(applications.VARIANTS_DIR) / "Program-Regulated.pdf").write_bytes(b"%PDF-1.4 synthetic cv")
    assert b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})[0] == 303
    raw = json.loads((FIXTURES / "greenhouse.fields.json").read_text())
    status, answer = ext(a, "/llenar/valores", {"url": FORM_URL + "?gh_src=referral-token#app", "fields": raw}, token=token)
    assert status == 200
    got = by_label(answer["fields"])
    assert got["Email*"]["value"] == "ana@example.com" and got["Resume/CV*"]["action"] == "file"
    assert got["Gender"]["action"] == "leave" and got["What are your salary expectations?"]["action"] == "leave"
    assert base64.b64decode(answer["file"]["data"]) == b"%PDF-1.4 synthetic cv"
    assert answer["file"]["name"] == "CV_Ana_Ficticia.pdf" and "variante Program-Regulated" in answer["file"]["source"]
    row = app_core.find_row(key, running.targets)
    receipt, = prefill.receipts(row)
    assert receipt["file"]["sha256"] == hashlib.sha256(b"%PDF-1.4 synthetic cv").hexdigest()
    assert receipt["url"] == FORM_URL
    assert "Email*" in receipt["filled"] and ["Gender", "demografica"] in receipt["left"]
    stored = json.dumps(receipt)
    assert all(value not in stored for value in (ANA["email"], ANA["phone"], ANA["city"], ANA["linkedin"]))
    pending = {q["question"]: q for q in prefill.pending()}
    sponsorship = "Will you now or in the future require visa sponsorship to work in the United States?*"
    assert set(pending) == {sponsorship, "How did you hear about this job?"}
    assert "Formulario prellenado" in (Path(row["folder"]) / "README.md").read_text()
    # Answer once in the app; the same question then fills itself.
    page = b.get("/prellenado")[2]
    assert "Preguntas que te tocan" in page and "How did you hear about this job?" in page
    form = {"csrf": b.csrf(), "pid": pending[sponsorship]["id"], "respuesta": "No", "alcance": "all"}
    assert b.post("/prellenado/respuesta", form)[0] == 303
    status, answer = ext(a, "/llenar/valores", {"url": FORM_URL, "fields": raw}, token=token)
    assert by_label(answer["fields"])[sponsorship]["value"] == "No"
    assert [q["question"] for q in prefill.pending()] == ["How did you hear about this job?"]
    assert len(prefill.receipts(row)) == 2
    assert (Path(row["folder"]) / "README.md").read_text().count("Formulario prellenado") == 1
    assert stub_credential_store.calls() == [] and running.calls == []


def test_any_page_accepts_only_ordinary_https_and_never_linkedin():
    assert prefill.any_page("https://careers.acme.example/jobs/42/?utm=x#apply") == "https://careers.acme.example/jobs/42"
    for refused in ("https://www.linkedin.com/jobs/view/1", "https://linkedin.com/jobs", "https://es.linkedin.com/x",
                    "http://careers.acme.example/jobs/42", "https://careers.acme.example:8443/jobs/42",
                    "https://user:pw@careers.acme.example/jobs/42", "https://127.0.0.1/jobs", "https://localhost/jobs",
                    "https://[::1]/jobs", "ftp://careers.acme.example/", ""):
        with pytest.raises(ValueError, match="nunca LinkedIn"):
            prefill.any_page(refused)
    assert prefill.any_page("https://notlinkedin.com/jobs/1") == "https://notlinkedin.com/jobs/1"  # another domain


def test_on_a_page_nobody_listed_only_identity_links_cv_note_and_saved_answers_are_filled():
    data = {**ANA, "answers": [{"id": "s", "question": "How did you hear about this job?", "answer": "Un amigo",
                                "scope": "all", "kind": "text"},
                               {"id": "t", "question": "Some other question?", "answer": "Sí", "scope": "all",
                                "kind": "text"}]}
    raw = fields("greenhouse")
    decisions = prefill.plan(raw, data, "k", prefill.ANY_SYSTEM, note="Nota.", pdf=True)
    got = by_label(prefill.restrict(raw, decisions))
    filled = {label for label, d in got.items() if d["action"] != "leave"}
    assert filled == {"First Name*", "Last Name*", "Preferred First Name", "Email*", "Phone", "Location (City)",
                      "Resume/CV*", "LinkedIn Profile", "Website", "How did you hear about this job?"}
    assert got["How did you hear about this job?"]["value"] == "Un amigo"
    for label in ("What is your notice period?", "Work authorization status"):
        assert got[label]["action"] == "leave" and got[label]["reason"] == "pagina", label
    assert got["What are your salary expectations?"]["reason"] == "sueldo" and got["Gender"]["reason"] == "demografica"
    assert got["I agree to receive SMS updates about my application"]["reason"] == "consentimiento"


def test_a_page_outside_the_known_systems_fills_the_role_it_matches_or_the_one_picked(running, stub_credential_store):
    a, b = running.app, running.browser
    token = pair(running)
    page = "https://careers.exampleco.example/jobs/senior-pm"
    assert ext(a, "/llenar/roles", {"url": page}, token=token)[1] == {"match": None, "roles": []}
    key = postular(running)
    status, answer = ext(a, "/llenar/roles", {"url": page}, token=token)
    assert status == 200 and answer["match"] is None
    assert answer["roles"] == [{"key": key, "company": "Example Co", "title": "Senior Program Manager, Operations"}]
    status, answer = ext(a, "/llenar/roles", {"url": FORM_URL + "?gh_src=x"}, token=token)
    assert answer["match"] == {"key": key, "company": "Example Co", "title": "Senior Program Manager, Operations",
                               "sent": False}  # the role's own address matches by URL, and then it is the only choice
    assert answer["roles"] == []
    assert b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})[0] == 303
    raw = json.loads((FIXTURES / "greenhouse.fields.json").read_text())
    body = {"url": page, "fields": raw, "pagina": True}
    status, answer = ext(a, "/llenar/valores", body, token=token)
    assert status == 404 and "Elige la vacante" in answer["error"]
    status, answer = ext(a, "/llenar/valores", {**body, "role": "not-a-role-key"}, token=token)
    assert status == 404
    status, answer = ext(a, "/llenar/valores", {**body, "role": key}, token=token)
    assert status == 200 and answer["system"] == "pagina"
    got = by_label(answer["fields"])
    assert got["Email*"]["value"] == "ana@example.com" and got["Work authorization status"]["reason"] == "pagina"
    row = app_core.find_row(key, running.targets)
    receipt, = prefill.receipts(row)
    assert receipt["system"] == "pagina" and receipt["url"] == page
    b.post("/etapa", {"csrf": b.csrf(), "k": key, "actual": "To Apply", "etapa": "Applied"})
    assert ext(a, "/llenar/roles", {"url": page}, token=token)[1]["roles"] == []  # a sent role is not offered
    sent = ext(a, "/llenar/roles", {"url": FORM_URL}, token=token)[1]
    assert sent["match"]["key"] == key and sent["match"]["sent"] is True  # its own address still names it
    assert ext(a, "/llenar/valores", {**body, "role": key}, token=token)[0] == 404
    assert stub_credential_store.calls() == [] and running.calls == []


POPUP_PROBE = """
const fs = require("fs"), vm = require("vm");
const els = {};
const el = (id) => els[id] || (els[id] = {id, hidden: false, disabled: false, value: "", textContent: "", className: "",
  listeners: [], children: [], addEventListener(type, f) { this.listeners.push(type); this.on = this.on || {}; this.on[type] = f; },
  replaceChildren() { this.children = []; }, append(o) { this.children.push(o); }, prepend(o) { this.children.unshift(o); }});
const scenario = JSON.parse(process.argv[3]);
const sent = [];
const chrome = {runtime: {sendMessage: async (m) => { sent.push(m.type);
  return m.type === "status" ? {paired: true} : m.type === "linkedin-tab" ? {ok: false} : m.type === "page-roles" ? scenario.roles : {ok: true, filled: 3, left: 1}; }},
  tabs: {query: async () => [{id: 5}], sendMessage: async (id, m) => {
    if (m.type === "probe") throw new Error("no receiver");
    return {ok: true, filled: 3, left: 1}; }}};
const document = {getElementById: el, createElement: () => ({})};
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), {chrome, document, Option: function (text, value) { return {textContent: text, value}; }});
(async () => {
  const settle = () => new Promise((r) => setTimeout(r, 20));
  await settle();
  await el("pair-form").on.submit({preventDefault() {}});  // pairing in the popup runs start() again
  await settle();
  const status = el("status").textContent;
  el("page-role").value = el("page-role").value || "k1";
  await el("fill-page").on.click();
  console.log(JSON.stringify({sent, status, hint: el("page-hint").textContent,
    pageHidden: el("page").hidden, disabled: el("page-role").disabled,
    options: el("page-role").children.map((o) => o.value), fillListeners: el("fill-page").listeners.length}));
})();
"""


def popup_run(tmp_path, roles):
    probe = tmp_path / "popup_probe.js"
    probe.write_text(POPUP_PROBE)
    done = subprocess.run(["node", str(probe), str(EXTENSION / "popup.js"), json.dumps({"roles": roles})],
                          capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_popup_presses_once_shows_the_matched_role_alone_and_keeps_the_probes_own_reason(tmp_path):
    roles = [{"key": "k1", "company": "Example Co", "title": "PM"}]
    unmatched = popup_run(tmp_path, {"ok": True, "match": None, "roles": roles})
    assert unmatched["fillListeners"] == 1  # start() ran twice (open, then after pairing)
    assert unmatched["sent"].count("page-fill") == 1
    assert unmatched["options"] == ["", "k1"] and unmatched["disabled"] is False
    matched = popup_run(tmp_path, {"ok": True, "roles": [], "match": {**roles[0], "sent": True}})
    assert matched["options"] == ["k1"] and matched["disabled"] is True and "ya la marcaste" in matched["hint"]
    refused = popup_run(tmp_path, {"ok": False, "refused": True, "error": "Solo lleno páginas https que no sean de LinkedIn."})
    assert refused["pageHidden"] is True and "No veo un formulario" in refused["status"]
    assert refused["options"] == []  # nothing is offered for the person to press
    down = popup_run(tmp_path, {"ok": False, "error": "La app no responde en http://127.0.0.1:18094."})
    assert "La app no responde" in down["status"]


def test_the_door_refuses_linkedin_and_plain_http_pages_before_any_value(running):
    a = running.app
    token = pair(running)
    key = postular(running)
    for url in ("https://www.linkedin.com/jobs/view/1/", "https://es.linkedin.com/jobs/1", "http://careers.acme.example/x",
                "https://careers.acme.example:444/x", "https://127.0.0.1/x"):
        for path in ("/llenar/roles", "/llenar/vacante", "/llenar/valores"):
            status, answer = ext(a, path, {"url": url, "pagina": True, "role": key, "fields": []}, token=token)
            assert status == 422 and "fields" not in answer, (path, url)


def test_a_role_already_sent_warns_and_a_role_outside_the_list_is_still_refused(running):
    a, b = running.app, running.browser
    token = pair(running)
    key = postular(running)
    status, answer = ext(a, "/llenar/vacante", {"url": FORM_URL}, token=token)
    assert status == 200, answer
    assert not any("ya enviaste" in w for w in answer["warnings"])
    b.post("/etapa", {"csrf": b.csrf(), "k": key, "actual": "To Apply", "etapa": "Applied"})
    status, answer = ext(a, "/llenar/vacante", {"url": FORM_URL}, token=token)
    assert status == 200, answer
    assert answer["warnings"][0].startswith("Parece que ya enviaste")
    status, answer = ext(a, "/llenar/vacante", {"url": "https://job-boards.greenhouse.io/exampleco/jobs/999"}, token=token)
    assert status == 404 and "no está en tu lista" in answer["error"]


def test_the_approved_note_goes_up_as_a_pdf_where_the_form_asks_a_cover_letter_file(running, chrome, monkeypatch):
    a, b = running.app, running.browser
    token = pair(running)
    key = postular(running)
    monkeypatch.setattr(prefill, "approved_note", lambda row, result: ("Nota aprobada para Example Co.", None))
    Path(applications.VARIANTS_DIR).mkdir(parents=True, exist_ok=True)
    (Path(applications.VARIANTS_DIR) / "Program-Regulated.pdf").write_bytes(b"%PDF-1.4 synthetic cv")
    assert b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})[0] == 303
    raw = json.loads((FIXTURES / "greenhouse.fields.json").read_text())
    status, answer = ext(a, "/llenar/valores", {"url": FORM_URL, "fields": raw}, token=token)
    assert status == 200
    got = by_label(answer["fields"])
    assert got["Cover Letter"]["action"] == "file" and got["Cover Letter"]["which"] == "note"
    assert got["Resume/CV*"]["which"] == "resume"
    sent = base64.b64decode(answer["note_file"]["data"])
    assert sent.startswith(b"%PDF-") and b"Nota aprobada para Example Co." in sent
    assert answer["note_file"]["name"] == "CoverLetter_Ana_Ficticia.pdf"
    assert base64.b64decode(answer["file"]["data"]) == b"%PDF-1.4 synthetic cv"  # the CV is still the CV
    receipt, = prefill.receipts(app_core.find_row(key, running.targets))
    assert receipt["note_file"]["sha256"] == hashlib.sha256(sent).hexdigest()
    assert "Nota aprobada para Example Co." not in json.dumps(receipt)
    monkeypatch.setattr(prefill, "note_pdf", lambda text, data: (_ for _ in ()).throw(ValueError("Chrome no pudo.")))
    status, answer = ext(a, "/llenar/valores", {"url": FORM_URL, "fields": raw}, token=token)
    assert "note_file" not in answer and "No pude imprimir la nota" in by_label(answer["fields"])["Cover Letter"]["note"]
    monkeypatch.setattr(prefill, "approved_note", lambda row, result: (None, "No hay nota aprobada."))
    status, answer = ext(a, "/llenar/valores", {"url": FORM_URL, "fields": raw}, token=token)
    assert "note_file" not in answer and by_label(answer["fields"])["Cover Letter"]["reason"] == "nota_pdf"


def test_after_sending_the_uploaded_pdf_can_be_kept_as_the_sent_copy(running):
    a, b = running.app, running.browser
    token = pair(running)
    key = postular(running)
    Path(applications.VARIANTS_DIR).mkdir(parents=True, exist_ok=True)
    pdf = Path(applications.VARIANTS_DIR) / "Program-Regulated.pdf"
    pdf.write_bytes(b"%PDF-1.4 sent as is")
    raw = json.loads((FIXTURES / "greenhouse.fields.json").read_text())
    assert ext(a, "/llenar/valores", {"url": FORM_URL, "fields": raw}, token=token)[0] == 200
    url = "/vacante?k=" + urllib.parse.quote(key, safe="")
    assert "copia enviada el PDF" not in b.get(url)[2]  # not before «¿La enviaste? → Sí»
    assert b.post("/prellenado/congelar", {"csrf": b.csrf(), "k": key})[0] == 303
    assert documents.receipts(app_core.find_row(key, running.targets)) == []
    b.post("/etapa", {"csrf": b.csrf(), "k": key, "actual": "To Apply", "etapa": "Applied"})
    assert "copia enviada el PDF que subió el prellenado" in b.get(url)[2]
    pdf.write_bytes(b"%PDF-1.4 edited later")
    b.post("/prellenado/congelar", {"csrf": b.csrf(), "k": key})
    assert documents.receipts(app_core.find_row(key, running.targets)) == []
    pdf.write_bytes(b"%PDF-1.4 sent as is")
    b.post("/prellenado/congelar", {"csrf": b.csrf(), "k": key})
    sent, = documents.receipts(app_core.find_row(key, running.targets))
    assert sent["sha256"] == hashlib.sha256(b"%PDF-1.4 sent as is").hexdigest()
    assert "copia enviada el PDF" not in b.get(url)[2]


def test_mis_datos_page_needs_the_session_and_saves_privately(running):
    b = running.browser
    assert Browser(running.app.port).get("/prellenado")[0] == 403
    page = b.get("/prellenado")[2]
    assert "Mis datos" in page and "Ni la ventana de Hunter ni la extensión de Chrome pulsan Enviar por ahora" in page
    assert "la ventana de Hunter («Llenar en Hunter») y la extensión de Chrome" in page  # the window fills too, not only the extension
    assert "Mis datos" in b.get("/ajustes")[2]
    b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA, "email": "bad"})
    assert "email válido" in b.get("/prellenado")[2]
    b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})
    assert 'value="ana@example.com"' in b.get("/prellenado")[2]
    assert yaml.safe_load(prefill.DATA_PATH.read_text())["city"] == ANA["city"]


def test_mis_datos_lists_cv_markers_and_saving_reprints_the_pdfs_that_changed(running, chrome):
    # Intent: the person's CV must not print [phone]; saving Mis datos refreshes the affected PDFs.
    (documents.CV_ROOT / "variantes").mkdir(parents=True)
    master = documents.CV_ROOT / "maestro.md"
    master.write_text("# Ana\n\n[phone] \u2022 [email]\n\nLed [N] teams\n")
    b = running.browser
    page = b.get("/prellenado")[2]
    assert "En tus CV" in page and "maestro.md" in page and "[phone] sin dato" in page
    assert "[N] · línea 5" in page
    documents.regenerate_pdfs()
    assert b"[phone]" not in (documents.CV_ROOT / "maestro.pdf").read_bytes()
    b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA, "phone": "+52 55 5555 0100"})
    assert "[phone] ✓ se llena" in b.get("/prellenado")[2]
    assert b"+52 55 5555 0100" in (documents.CV_ROOT / "maestro.pdf").read_bytes()
    assert "[phone]" in master.read_text()


# ---- the extension itself (static checks; tests/test_prefill_extension.py runs it in Chrome) ----

def test_manifest_reaches_only_the_known_systems_and_the_local_app():
    manifest = json.loads((EXTENSION / "manifest.json").read_text())
    script, = manifest["content_scripts"]
    hosts = {urllib.parse.urlsplit(m.replace("*", "x")).hostname for m in script["matches"]}
    exact = set().union(*prefill.HOSTS.values())
    vendors = {"x.myworkdayjobs.com", "x.teamtailor.com", "x.bamboohr.com", "x.eightfold.ai"}
    custom = {site if isinstance(site, str) else site[0] for system in ("eightfold", "teamtailor")
              for site in career_sites.TABLES[system].values()
              if not (site if isinstance(site, str) else site[0]).endswith((".teamtailor.com", ".eightfold.ai"))}
    assert hosts == exact | vendors | custom
    assert all(m.startswith("https://") for m in script["matches"])
    wildcards = {m for m in script["matches"] if "*" in m.split("/")[2]}
    assert wildcards == {f"https://*.{h.split('.', 1)[1]}/*" for h in vendors}  # a subdomain wildcard, never a bare "*"
    assert script["exclude_matches"] == ["*://*.linkedin.com/*"] and script["all_frames"] is True
    assert manifest["host_permissions"] == [f"http://127.0.0.1:{appmod.PORT}/*"]
    assert manifest["permissions"] == ["storage", "activeTab", "scripting"]  # the tab's address and title for «Mandar a Hunter», and with scripting the page the person presses Llenar on
    for risky in ("externally_connectable", "web_accessible_resources", "optional_permissions", "optional_host_permissions"):
        assert risky not in manifest
    assert manifest["version"] == prefill.extension_version()


WORKER_PROBE = """
const fs = require("fs"), vm = require("vm");
const manifest = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
let listener;
const chrome = {runtime: {id: "me", getURL: (p) => "chrome-extension://me/" + p, getManifest: () => manifest,
                          onMessage: {addListener: (f) => { listener = f; }}},
                storage: {local: {get: async () => ({}), set: async () => {}, remove: async () => {}}}};
vm.runInNewContext(fs.readFileSync(process.argv[3], "utf8"), {chrome, URL, fetch: () => { throw new Error("no fetch"); }, console});
(async () => {
  const out = {};
  for (const url of JSON.parse(process.argv[4])) {
    out[url] = await new Promise((resolve) => {
      const keep = listener({type: "lookup"}, {id: "me", url}, resolve);
      if (!keep) resolve(null);
    });
  }
  console.log(JSON.stringify(out));
})();
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_worker_serves_only_listed_hosts_and_wildcards_never_match_the_bare_or_a_lookalike_domain(tmp_path):
    probe = tmp_path / "probe.js"
    probe.write_text(WORKER_PROBE)
    allowed = ["https://acme.bamboohr.com/careers/42", "https://tenant.wd5.myworkdayjobs.com/en-US/S/job/x/y_1",
               "https://apply.workable.com/acme/j/ABC123/", "https://job-boards.greenhouse.io/x/jobs/1",
               "https://mercadolibre.eightfold.ai/careers/job/9"]
    refused = ["https://bamboohr.com/careers/42", "https://evilbamboohr.com/careers/42",
               "https://acme.bamboohr.com.evil.example/careers/42", "https://www.linkedin.com/jobs/view/1",
               "https://workable.com/acme/j/ABC123/", "http://acme.bamboohr.com/careers/42", "https://example.com/"]
    done = subprocess.run(["node", str(probe), str(EXTENSION / "manifest.json"), str(EXTENSION / "worker.js"),
                           json.dumps(allowed + refused)], capture_output=True, text=True, timeout=60, check=True)
    answers = json.loads(done.stdout)
    for url in allowed:
        assert "Empareja la extensión" in answers[url]["error"], url  # past the host check, stopped only by no pairing
    for url in refused:
        assert "Solo lleno formularios" in answers[url]["error"], url


PAGE_PROBE = """
const fs = require("fs"), vm = require("vm");
const manifest = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const tabsByUrl = JSON.parse(process.argv[4]);
let listener, injected = [], fetched = [], session = {};
const chrome = {runtime: {id: "me", getURL: (p) => "chrome-extension://me/" + p, getManifest: () => manifest,
                          onMessage: {addListener: (f) => { listener = f; }}},
  storage: {local: {get: async () => ({token: "paired"}), set: async () => {}, remove: async () => {}},
            session: {get: async () => session, set: async (v) => { Object.assign(session, v); }}},
  tabs: {get: async (id) => ({id, url: tabsByUrl[id]})},
  scripting: {executeScript: async (details) => { injected.push(details); }}};
const fetchStub = async (url, init) => { fetched.push([url, JSON.parse(init.body)]);
  return {ok: true, json: async () => ({fields: []})}; };
vm.runInNewContext(fs.readFileSync(process.argv[3], "utf8"), {chrome, URL, fetch: fetchStub, console});
const send = (message, sender) => new Promise((resolve) => { if (!listener(message, {id: "me", ...sender}, resolve)) resolve(null); });
const popup = {url: "chrome-extension://me/popup.html"};
(async () => {
  const out = {};
  out.beforeClick = await send({type: "fill", fields: []}, {url: tabsByUrl[1], tab: {id: 1}, frameId: 0});
  for (const id of Object.keys(tabsByUrl)) {
    out["press" + id] = await send({type: "page-fill", tabId: Number(id), role: "k1"}, popup);
  }
  out.afterClick = await send({type: "fill", fields: []}, {url: tabsByUrl[1], tab: {id: 1}, frameId: 0});
  out.otherTab = await send({type: "fill", fields: []}, {url: tabsByUrl[1], tab: {id: 9}, frameId: 0});
  out.moved = await send({type: "fill", fields: []}, {url: "https://elsewhere.example/x", tab: {id: 1}, frameId: 0});
  out.subframe = await send({type: "fill", fields: []}, {url: tabsByUrl[1], tab: {id: 1}, frameId: 3});
  out.fromPage = await send({type: "page-fill", tabId: 1, role: "k1"}, {url: tabsByUrl[1], tab: {id: 1}, frameId: 0});
  console.log(JSON.stringify({out, injected, fetched}));
})();
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_worker_injects_only_after_the_press_and_only_into_an_https_page_that_is_not_linkedin(tmp_path):
    probe = tmp_path / "probe.js"
    probe.write_text(PAGE_PROBE)
    tabs = {"1": "https://careers.acme.example/jobs/42?x=1", "2": "https://www.linkedin.com/jobs/view/1",
            "3": "https://es.linkedin.com/jobs/1", "4": "http://careers.acme.example/jobs/42",
            "5": "https://careers.acme.example:8443/jobs", "6": "https://job-boards.greenhouse.io/x/jobs/1",
            "7": "chrome://extensions", "8": "https://127.0.0.1/jobs"}
    done = subprocess.run(["node", str(probe), str(EXTENSION / "manifest.json"), str(EXTENSION / "worker.js"),
                           json.dumps(tabs)], capture_output=True, text=True, timeout=60, check=True)
    seen = json.loads(done.stdout)
    out = seen["out"]
    assert "Pulsa Llenar" in out["beforeClick"]["error"]
    assert out["press1"]["ok"] is True
    for tab in "2345678":
        assert "Solo lleno páginas https" in out["press" + tab]["error"], tab
    assert seen["injected"] == [{"target": {"tabId": 1}, "files": ["form_workday.js", "form.js", "content.js"]}]
    assert out["afterClick"]["ok"] is True
    (path, body), = seen["fetched"]  # the one fill after the press: no value was asked for before it or elsewhere
    assert path.endswith("/llenar/valores") and body["pagina"] is True and body["role"] == "k1"
    assert body["url"] == tabs["1"]
    for refused in ("otherTab", "moved", "subframe"):
        assert "Pulsa Llenar" in out[refused]["error"] or "Solo lleno" in out[refused]["error"], refused
    assert out["fromPage"]["ok"] is False and len(seen["injected"]) == 1  # a page's message never injects


def test_extension_code_never_submits_opens_linkedin_or_clicks_outside_the_one_helper():
    sources = {p.name: code(p.read_text()) for p in EXTENSION.glob("*.js")}
    sources["popup.html"] = code((EXTENSION / "popup.html").read_text())
    for name, text in sources.items():
        if name == "popup.js":
            # The popup's only click is on its own detached link that saves the CV PDF; it never touches a page.
            assert text.count(".click(") == 1 and "link.click();" in text
            text = text.replace("link.click();", "")
        for forbidden in (".submit(", "requestSubmit", ".click(", "KeyboardEvent", "keydown", "keypress", "'Enter'",
                          '"Enter"', "innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "new Function",
                          "linkedin.com/", "window.open", "location.href =", "location.assign", "PointerEvent",
                          "initMouseEvent", "TouchEvent", "execCommand"):
            assert forbidden not in text, (name, forbidden)
        assert "(?<" not in text, name  # a look-behind keeps WebKit before Safari 16.4 from loading the whole script
        # Only the worker injects, and only for the tab the person pressed Llenar on (see the worker probe above).
        assert ("executeScript" in text) == (name == "worker.js"), name
        if name != "form.js":
            assert "MouseEvent" not in text and "dispatchEvent" not in text, name
    form = sources["form.js"]
    helper = form[form.index("  function press("):form.index("  function chooseRadio")]
    ticker = form[form.index("  function boxIsUsable("):form.index("  function sameQuestion(")]  # the window's own box helpers: usable check and tick
    assert form.count("new MouseEvent(") == 2 and "new MouseEvent(" in helper and "new MouseEvent(" in ticker
    assert re.search(r'd\.action === "tick" \? windowOnly && tick\(', form)  # the extension's apply never reaches tick: its own call carries the condition
    outside = form.replace(helper, "").replace(ticker, "")
    for event in ("click", "mousedown", "mouseup"):  # only the helper may dispatch one; fill's own events are input/change
        assert not re.search(rf"dispatchEvent\(\s*new \w*Event\(\s*[\"']{event}", outside), event
    assert [m for m in re.findall(r"dispatchEvent\(([^;]*)\)", outside)] == [
        'new Event("input", { bubbles: true })', 'new Event("change", { bubbles: true })',
        'new FocusEvent("focusout", { bubbles: true })']
    refused = re.search(r"const REFUSED = (.*);", form)[1]
    assert all(word in refused for word in ("submit", "apply", "next", "continue", "save", "add", "review"))
    # A Workday menu button opens only through the helper and only as a labelled question's own list; no other click path reaches it.
    assert helper.count("button[aria-haspopup=listbox]") == 1 and "opener && !option" in helper
    assert "REFUSED.test(" in helper and "REFUSED.test(" in ticker
    assert re.search(r"const ROBOTS = /(.*)/i;", form)[1] == respuestas_datos.ROBOTS.pattern  # one set of words for the page and for the server
    assert 'addEventListener("submit", block, true)' in form
    assert "fetch(" not in form and "fetch(" not in sources["content.js"] and "fetch(" not in sources["popup.js"]
    worker = sources["worker.js"]
    assert worker.count("fetch(") == 1 and "sender.url" in worker and 'credentials: "omit"' in worker


def test_a_saved_address_that_is_not_one_posting_grants_no_application_identity():
    """A saved link that already ends in a Greenhouse contact sub-page, or an embedded link naming two different jobs, is
    never the vacancy's application page, though it names a recognised job: the window gets no destination to read."""
    posting = "https://job-boards.greenhouse.io/exampleco/jobs/4001001"
    assert prefill.vacancy({"url": posting, "key": "k"}, posting) == {"destinations": [posting]}
    contact = posting + "/contact"
    assert prefill.vacancy({"url": contact, "key": "k"}, contact) is None
    two = "https://boards.greenhouse.io/embed/job_app?for=exampleco&token=4001001&token=4001002"
    assert prefill.vacancy({"url": two, "key": "k"}, two) is None
    one = "https://boards.greenhouse.io/embed/job_app?for=exampleco&token=4001001"
    assert prefill.vacancy({"url": one, "key": "k"}, one) == {"destinations": [one]}


def test_a_saved_bamboohr_sub_page_that_keeps_the_job_number_grants_no_application_identity():
    """BambooHR shows the form from the posting itself: a contact sub-page of the same job is recognised as that job but is
    not where the application is sent, so only the exact posting page names a destination."""
    posting = "https://exampleco.bamboohr.com/careers/42"
    assert prefill.vacancy({"url": posting, "key": "k"}, posting) == {"destinations": [posting]}
    contact = posting + "/contact"
    assert prefill.vacancy({"url": contact, "key": "k"}, contact) is None
    assert prefill.vacancy({"url": posting, "key": "k"}, contact) is None


def test_a_saved_workday_sub_page_or_another_systems_sub_page_grants_no_application_identity():
    """Workday takes the last path segment as the job id, so a saved link ending in a contact sub-page would be read as a
    job named «contact»: only the exact posting page (job id with its «_JR…» suffix, optionally followed by the apply
    steps) names a destination, and the page the window shows must have that shape too."""
    base = "https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Process-Analyst_JR-9"
    assert prefill.vacancy({"url": base, "key": "k"}, base) == {"destinations": [base]}
    contact = "https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/contact"
    assert prefill.vacancy({"url": contact, "key": "k"}, contact) is None
    for tail in ("/apply", "/apply/autofillWithResume", "/apply/applyManually", "/apply/useMyLastApplication"):
        assert prefill.vacancy({"url": base + tail, "key": "k"}, base + tail) == {"destinations": [base + tail]}, tail
    for tail in ("/apply/contact", "/apply/autofillWithResume/more", "/apply/login", "/login"):
        assert prefill.vacancy({"url": base, "key": "k"}, base + tail) is None, tail
    lever = "https://jobs.lever.co/exampleco/0a1b2c3d-0000-4000-8000-000000000001"
    assert prefill.vacancy({"url": lever, "key": "k"}, lever) == {"destinations": [lever + "/apply"]}
    assert prefill.vacancy({"url": lever, "key": "k"}, lever + "/contact") is None
    assert prefill.vacancy({"url": lever + "/contact", "key": "k"}, lever + "/contact") is None


def test_the_app_grants_no_application_identity_to_a_saved_link_that_already_names_another_operation():
    """Matching the page against a saved link that carries the same extra operation proves nothing: the page and the
    destination are each judged by their own whole shape, never one against the other."""
    base = "https://boards.greenhouse.io/embed/job_app?for=exampleco&token=4001001"
    assert prefill.vacancy({"url": base, "key": "k"}, base) == {"destinations": [base]}
    preview = base + "&action=preview"
    assert prefill.vacancy({"url": preview, "key": "k"}, preview) is None
    prefixed = "https://boards.greenhouse.io/x/embed/job_app?for=exampleco&token=4001001"
    assert prefill.vacancy({"url": prefixed, "key": "k"}, prefixed) is None
    job = "https://example.wd5.myworkdayjobs.com/en-US/Careers/job/Remote/Engineer_R-1234"
    assert prefill.vacancy({"url": job, "key": "k"}, job) == {"destinations": [job]}
    login = job + "/login"
    assert prefill.vacancy({"url": login, "key": "k"}, login) is None


def test_the_app_grants_no_application_identity_to_an_ordinary_posting_with_an_operation_in_its_query_or_a_foreign_workday_prefix():
    """An ordinary posting's destination is built without its query, so a saved link that already carries the operation
    would match the page shown; each address is judged alone, and only campaign tags may ride along."""
    plain = "https://job-boards.greenhouse.io/exampleco/jobs/4001001"
    tagged = plain + "?utm_source=mail"
    assert prefill.vacancy({"url": tagged, "key": "k"}, tagged) == {"destinations": [plain]}
    preview = plain + "?action=preview"
    assert prefill.vacancy({"url": preview, "key": "k"}, preview) is None
    tail = "job/Remote/Engineer_R-1234"
    for good in ("example.wd5.myworkdayjobs.com/Careers/" + tail, "example.wd5.myworkdayjobs.com/en-US/Careers/" + tail):
        assert prefill.vacancy({"url": "https://" + good, "key": "k"}, "https://" + good) is not None
    odd = "https://example.wd5.myworkdayjobs.com/foo/Careers/" + tail
    assert prefill.vacancy({"url": odd, "key": "k"}, odd) is None


def test_the_app_grants_no_application_identity_to_an_eightfold_tenant_its_table_does_not_know():
    """For an unregistered Eightfold company the capture keeps its domain beside host and job number
    (test_capture_links); the window opens an address without it, so the saved link must still name the registered pair."""
    fictional = "https://acme.eightfold.ai/careers/job/77?domain=acme.com"
    window = "https://acme.eightfold.ai/careers/job/77/apply"
    assert prefill.vacancy({"url": fictional, "key": "k"}, window) is None
    known = "https://mercadolibre.eightfold.ai/careers/job/9001/apply"
    assert prefill.vacancy({"url": known, "key": "k"}, known) == {"destinations": [known]}
    same = "https://mercadolibre.eightfold.ai/careers/job/9001?domain=mercadolibre.com"
    assert prefill.vacancy({"url": same, "key": "k"}, known) == {"destinations": [known]}
    other = "https://mercadolibre.eightfold.ai/careers/job/9001?domain=other.example"
    assert prefill.vacancy({"url": other, "key": "k"}, known) is None


def test_an_eightfold_link_grants_identity_only_for_one_domain_that_is_the_registered_one():
    """Both the standard and the custom registered host: an explicit company domain must appear once and equal the
    registered one; the recogniser alone would take the first value or ignore the parameter on the custom host."""
    for host, domain, job in (("mercadolibre.eightfold.ai", "mercadolibre.com", 31), ("jobs.softtek.com", "softtek.com", 32)):
        page = f"https://{host}/careers/job/{job}/apply"
        base = f"https://{host}/careers/job/{job}"
        assert prefill.vacancy({"url": f"{base}?domain={domain}", "key": "k"}, page) == {"destinations": [page]}
        for query in ("domain=other.example", f"domain={domain}&domain=other.example", f"domain=other.example&domain={domain}", "domain="):
            assert prefill.vacancy({"url": f"{base}?{query}", "key": "k"}, page) is None, (host, query)
            dotted = base.replace(host, host + ".")
            assert prefill.vacancy({"url": f"{dotted}?{query}", "key": "k"}, page.replace(host, host + ".")) is None, (host + ".", query)


def test_a_malformed_discarded_origin_does_not_stop_the_window_from_getting_its_fields(tmp_path):
    """The role's own saved address is not always the page the window shows: an unreadable one (a LinkedIn address with a bad port) beside a valid
    official address must neither raise nor take the identity away from the page that matches."""
    page = "https://mercadolibre.eightfold.ai/careers/job/41/apply"
    jd = tmp_path / "jd.md"
    jd.write_text("# Role\n- **URL:** https://mercadolibre.eightfold.ai/careers/job/41\n---\nbody\n", encoding="utf-8")
    row = {"url": "https://www.linkedin.com:99999/jobs/view/41", "key": "k", "jd_path": str(jd)}
    assert prefill.vacancy(row, page) == {"destinations": [page]}


def test_a_menu_takes_a_saved_answer_only_to_the_very_same_question():
    # Intent: a Workday menu is matched to a saved answer by its exact question: symbols count, so one language is not another.
    menu = lambda label: [{"id": "f1", "kind": "menu", "type": "listbox", "name": "", "label": label, "options": []}]
    answers = [{"question": "Experience with C#", "answer": "Yes", "scope": "all", "kind": "choice"}]
    assert prefill.plan(menu("Experience with C#"), {**ANA, "answers": answers}, "k", "workday")[0]["action"] == "fill"
    assert prefill.plan(menu("Experience with C++"), {**ANA, "answers": answers}, "k", "workday")[0]["action"] == "leave"
    assert prefill.plan(menu("Experience with C++"), {**ANA, "answers": []}, "k", "workday")[0]["action"] == "leave"
    trap = {"id": "f2", "kind": "radio", "label": "If you're a human, leave this empty", "options": ["A"]}
    assert prefill.descriptors([trap]) == []


def test_two_answers_that_differ_only_by_a_symbol_are_both_kept_and_other_menus_keep_the_old_matching(tmp_path):
    # Intent: answering only the same question: C++ and C# are saved apart, and a menu that is not Workday's still matches «Preferred shift».
    path = tmp_path / "postular.yaml"
    prefill.save_answer("Experience with C#", "Yes", "all", "choice", path, exact=True)
    prefill.save_answer("Experience with C++", "No", "all", "choice", path, exact=True)
    assert sorted(x["question"] for x in prefill.load_data(path)["answers"]) == ["Experience with C#", "Experience with C++"]
    other = [{"id": "f1", "kind": "menu", "type": "combobox", "name": "", "label": "Preferred shift (required)", "options": []}]
    answers = [{"question": "Preferred shift", "answer": "Remote", "scope": "all", "kind": "choice"}]
    assert prefill.plan(other, {**ANA, "answers": answers}, "k", "lever")[0]["value"] == "Remote"


def test_two_spellings_the_menus_read_as_one_question_keep_their_own_records_and_leave_a_contradiction_to_the_person(tmp_path):
    # Intent: «comparar en Workday; guardar y borrar por separado»: Straße and Strasse are one question for a Workday menu, yet each saved answer
    # keeps its own Borrar; two that disagree are not chosen between, the panel says so, and the question is not offered again as new.
    store, pend = tmp_path / "postular.yaml", tmp_path / "preguntas.json"
    menu = {"id": "f1", "kind": "menu", "type": "listbox", "name": "", "label": "Strasse?", "options": []}
    prefill.save_answer("Straße?", "Yes", "all", "choice", store, exact=True)
    prefill.save_answer("Strasse?", "No", "all", "choice", store, exact=True)
    answers = prefill.load_data(store)["answers"]
    assert [x["answer"] for x in answers] == ["Yes", "No"] and len({prefill.answer_id(x) for x in answers}) == 2
    decision = prefill.plan([menu], {**ANA, "answers": answers}, "k", "workday")
    assert decision[0]["reason"] == "conflicto" and "no coinciden" in decision[0]["note"]
    prefill.remember([menu], decision, {"key": "k", "company": "Example"}, "2026-01-01", pend)
    assert prefill.pending(pend) == []
    prefill.delete_answer(prefill.answer_id(answers[0]), store)
    kept = prefill.load_data(store)["answers"]
    assert [x["question"] for x in kept] == ["Strasse?"]
    assert prefill.plan([menu], {**ANA, "answers": kept}, "k", "workday")[0]["value"] == "No"
    agree = [{**answers[0], "answer": "no"}, answers[1]]
    assert prefill.plan([menu], {**ANA, "answers": agree}, "k", "workday")[0]["value"] == "No"


def test_files_of_the_earlier_version_are_kept_whole_when_the_same_questions_come_back(tmp_path):
    # Intent: updating loses nothing. The earlier version listed «Experience with C++» under the id of its cleaned words, «experience with c»
    # (typed here from that rule); seeing it again lists it once under that id, and «C» and «C#», which that id also fits, get entries of their own.
    pend, store = tmp_path / "preguntas.json", tmp_path / "postular.yaml"
    legacy = hashlib.sha256(b"experience with c|choice").hexdigest()[:12]
    pend.write_text(json.dumps([{"id": legacy, "question": "Experience with C++", "kind": "choice", "options": [], "key": "old", "company": "Example", "seen_on": "2025-12-01"}]), encoding="utf-8")
    store.write_text(yaml.safe_dump({"answers": [{"question": q, "answer": a, "scope": "all", "kind": "choice"} for q, a in (("Straße?", "Yes"), ("Strasse?", "No"))]}), encoding="utf-8")
    seen = lambda label: prefill.remember([field(label)], prefill.plan([field(label)], {**ANA, "answers": []}, "k", "workday"), {"key": "k", "company": "Example"}, "2026-01-02", pend)
    field = lambda label: {"id": "f1", "kind": "menu", "type": "listbox", "name": "", "label": label, "options": []}
    seen("Experience with C++")
    assert [(x["id"], x["question"]) for x in prefill.pending(pend)] == [(legacy, "Experience with C++")]
    seen("EXPERIENCE WITH C++")
    assert [(x["id"], x["question"]) for x in prefill.pending(pend)] == [(legacy, "EXPERIENCE WITH C++")]
    seen("Experience with C")
    seen("Experience with C#")
    listed = {x["question"]: x["id"] for x in prefill.pending(pend)}
    assert sorted(listed) == ["EXPERIENCE WITH C++", "Experience with C", "Experience with C#"] and len(set(listed.values())) == 3 and listed["EXPERIENCE WITH C++"] == legacy
    prefill.drop_pending(listed["Experience with C"], pend)
    assert sorted(x["question"] for x in prefill.pending(pend)) == ["EXPERIENCE WITH C++", "Experience with C#"]
    assert [x["answer"] for x in prefill.load_data(store)["answers"]] == ["Yes", "No"]
    prefill.delete_answer(prefill.answer_id({"question": "Strasse?", "scope": "all"}), store)
    assert [x["question"] for x in prefill.load_data(store)["answers"]] == ["Straße?"]


def test_a_row_a_workday_menu_holds_is_never_taken_by_an_ordinary_selector_and_a_long_question_is_kept_whole(tmp_path):
    # Intent: a Workday menu's pending entry and an ordinary selector's stay two actions; two Workday questions of 301+ characters keep both answers.
    pend, store = tmp_path / "preguntas.json", tmp_path / "postular.yaml"
    legacy = hashlib.sha256(b"experience with c|choice").hexdigest()[:12]
    pend.write_text(json.dumps([{"id": legacy, "question": "Experience with C++", "kind": "choice", "options": [], "key": "old", "company": "Example", "seen_on": "2025-12-01"}]), encoding="utf-8")
    field = lambda label, kind, typ: {"id": "f1", "kind": kind, "type": typ, "name": "", "label": label, "options": ["Yes", "No"] if kind == "select" else []}
    seen = lambda f: prefill.remember([f], prefill.plan([f], {**ANA, "answers": []}, "k", "workday"), {"key": "k", "company": "Example"}, "2026-01-02", pend)
    [seen(field(*args)) for args in (("Experience with C++", "menu", "listbox"), ("Experience with C", "select", "select"))]
    listed = {x["question"]: x for x in prefill.pending(pend)}
    assert listed["Experience with C++"]["id"] == legacy and listed["Experience with C"]["id"] != legacy and "exact" not in listed["Experience with C"]
    long = ["Describe your experience with %s " % ("very " * 70) + end for end in ("Python", "Rust")]
    for label, answer in zip(long, ("Yes", "No")):
        prefill.save_answer(label, answer, "all", "choice", store, exact=True)
    plan = prefill.plan([field(label, "menu", "listbox") for label in long], {**ANA, **prefill.load_data(store)}, "k", "workday")
    assert len(long[0]) > 300 and [d["value"] for d in plan] == ["Yes", "No"]


def test_other_portals_still_update_one_answer_for_a_question_with_and_without_its_required_mark(tmp_path):
    # Intent: «los demás portales siguen como hoy»: «Preferred shift» and «Preferred shift (required)» are one answer that is replaced, not two rows.
    store = tmp_path / "postular.yaml"
    prefill.save_answer("Preferred shift", "Day", "all", "choice", store)
    prefill.save_answer("Preferred shift Required", "Night", "all", "choice", store)
    assert [x["answer"] for x in prefill.load_data(store)["answers"]] == ["Night"]
    prefill.save_answer("Área preferida", "Norte", "all", "choice", store)
    prefill.save_answer("Area preferida", "Sur", "all", "choice", store)
    assert [x["answer"] for x in prefill.load_data(store)["answers"] if "referida" in x["question"]] == ["Sur"]
    pend = tmp_path / "preguntas.json"
    for label in ("Preferred shift", "Preferred shift Required"):
        shift = {"id": "f1", "kind": "select", "name": "", "label": label, "options": ["Day", "Night"]}
        prefill.remember([shift], prefill.plan([shift], {**ANA, "answers": []}, "k", "lever"), {"key": "k", "company": "Example"}, "2026-01-01", pend)
    assert [x["question"] for x in prefill.pending(pend)] == ["Preferred shift Required"] and "exact" not in prefill.pending(pend)[0]


def test_the_id_of_an_ordinary_question_is_the_one_an_earlier_version_gave_it():
    # Intent: updating loses nothing: a question whose own form adds nothing to its cleaned words keeps the id it had, so earlier answers and
    # pending entries still match. The expected id is typed from the earlier formula (sha256 of «cleaned|scope»).
    answer = {"question": "Is your name?", "scope": "all"}
    assert prefill.answer_id(answer) == hashlib.sha256(b"is your name|all").hexdigest()[:12]


@pytest.mark.parametrize("first, second", [("Experience with C#", "Experience with C++"), ("Version 1.2?", "Version 1-2?"), ("Can you work required overtime?", "Can you work optional overtime?"), ("Is travel required?", "Is travel optional?"), ("Teams of < 10 people?", "Teams of > 10 people?")])
def test_pending_questions_that_differ_only_by_a_symbol_stay_two_and_each_is_filled_from_its_own_answer(tmp_path, first, second):
    # Intent: the normal route (questions left to the person, answered in Mis datos) keeps two questions Workday tells apart (C++ and C#,
    # 1.2 and 1-2) apart from first sight to the fill, on the plan's own decisions.
    pend, store = tmp_path / "preguntas.json", tmp_path / "postular.yaml"
    menu = lambda n, label: {"id": n, "kind": "menu", "type": "listbox", "name": "", "label": label, "options": []}
    fields = [menu("f1", first), menu("f2", second)]
    decisions = prefill.plan(fields, {**ANA, "answers": []}, "k", "workday")
    prefill.remember(fields, decisions, {"key": "k", "company": "Example"}, "2026-01-01", pend)
    assert sorted(x["question"] for x in prefill.pending(pend)) == sorted([first, second])
    for q, answer in zip(sorted(prefill.pending(pend), key=lambda x: x["question"] != first), ("Yes", "No")):  # as the form saves a pending question: its own flag goes with it
        prefill.save_answer(q["question"], answer, "all", q["kind"], store, exact=q.get("exact"))
    answers = prefill.load_data(store)["answers"]
    assert [d["value"] for d in prefill.plan(fields, {**ANA, "answers": answers}, "k", "workday")] == ["Yes", "No"]