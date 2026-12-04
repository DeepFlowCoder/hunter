import base64
import hashlib
import http.client
import json
from pathlib import Path
import re
import sys
import urllib.parse

import pytest
import yaml

from tooling import app as appmod, applications, documents, drafting, prefill
from tooling import app_core
from tests.test_app import running, _db, _key, Browser  # noqa: F401
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_drafting import drafted, OUTPUT, Store, fake_api  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures" / "prellenado"
EXTENSION = Path(__file__).parent.parent / "extension"
ORIGIN = "chrome-extension://" + "abcdefghijklmnopabcdefghijklmnop"
FORM_URL = "https://job-boards.greenhouse.io/exampleco/jobs/4001001"
ANA = {"first_name": "Ana", "last_name": "Ficticia", "preferred_name": "Anita", "email": "ana@example.com",
       "phone": "+52 55 0000 0000", "city": "Ciudad de México, México",
       "linkedin": "https://www.linkedin.com/in/ana-ficticia", "portfolio": "https://ana.example.com",
       "github": "https://github.com/ana-ficticia", "work_authorization": "Ciudadana mexicana; sin patrocinio en México.",
       "notice_period": "2 semanas"}


def fields(system):
    return prefill.descriptors(json.loads((FIXTURES / f"{system}.fields.json").read_text(encoding="utf-8")))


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


def test_match_needs_the_exact_role_in_a_preparing_stage():
    rows = [{"key": "a", "url": FORM_URL, "status": "To Apply"},
            {"key": "b", "url": "https://jobs.lever.co/samplecorp/abc", "status": "Applied"}]
    assert prefill.match(FORM_URL + "?gh_src=x", rows, {})["key"] == "a"
    sources = {"c": {"source": "ashby", "board": "DemoOrg", "external_id": "5C1E"}}
    rows.append({"key": "c", "url": "", "status": "Staged"})
    assert prefill.match("https://jobs.ashbyhq.com/demoorg/5c1e/application", rows, sources)["key"] == "c"
    with pytest.raises(LookupError, match="ya enviada"):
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
    assert reasons == {"Cover Letter": "archivo",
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
    assert got["Resume"]["action"] == "file" and got["Cover Letter"]["reason"] == "archivo"
    assert got["Are you legally authorized to work in the United States?"]["reason"] == "elegibilidad"
    assert got["Can we contact you on WhatsApp about this role?"]["reason"] == "consentimiento"
    assert got["Expected compensation"]["reason"] == "sueldo" and got["Pronouns"]["reason"] == "demografica"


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
    drafting.edit(row, result, saved["id"], "note", OUTPUT["cover_note"].replace(" Llevo 10 años liderando equipos.", ""))
    relative = drafting.approve_note(row, result, saved["id"], TODAY)
    text, reason = prefill.approved_note(row, result)
    assert reason is None and "resolved 40% of tickets" in text
    approved = documents.role_root(row) / relative
    approved.write_text(approved.read_text() + "Llevo 10 años liderando equipos.\n")
    text, reason = prefill.approved_note(row, result)
    assert text is None and "ya no se verifica" in reason


# ---- the extension's door in the app ----

def ext(app, path, body=None, *, token=None, origin=ORIGIN, host=None, method="POST", ctype="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
    headers = {"Host": host or f"127.0.0.1:{app.port}", "Content-Type": ctype, "X-Prellenado-Version": "1.0.0"}
    if origin:
        headers["Origin"] = origin
    if token:
        headers["X-Prellenado-Token"] = token
    c.request(method, path, body=json.dumps(body or {}) if method == "POST" else None, headers=headers)
    r = c.getresponse()
    status, raw = r.status, r.read()
    c.close()
    try:
        return status, json.loads(raw or b"{}")
    except ValueError:
        return status, {"html": raw.decode("utf-8")}  # the app's own refusal page, before the door


def pair(running):
    b = running.browser
    assert b.post("/prellenado/emparejar", {"csrf": b.csrf()})[0] == 303
    code = re.search(r">([A-Z0-9]{4})-([A-Z0-9]{4})<", b.get("/prellenado")[2])
    status, answer = ext(running.app, "/llenar/emparejar", {"code": f"{code[1].lower()} {code[2]}"})
    assert status == 200
    return answer["token"]


def postular(running):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    assert b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar"})[0] == 303
    return key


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
    assert "Mis datos" in page and "Nunca pulsa Enviar" in page
    assert "Mis datos" in b.get("/ajustes")[2]
    b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA, "email": "bad"})
    assert "email válido" in b.get("/prellenado")[2]
    b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})
    assert 'value="ana@example.com"' in b.get("/prellenado")[2]
    assert yaml.safe_load(prefill.DATA_PATH.read_text())["city"] == ANA["city"]


def test_mis_datos_lists_cv_markers_and_saving_reprints_the_pdfs_that_changed(running, tmp_path, monkeypatch):
    # Intent: the person's CV must not print [phone]; saving Mis datos refreshes the affected PDFs.
    fake = tmp_path / "chrome"
    fake.write_text(f"#!{sys.executable}\nimport sys\nout = next(a.split('=', 1)[1] for a in sys.argv if a.startswith('--print-to-pdf='))\n"
                    "open(out, 'wb').write(b'%PDF-fake ' + open(sys.argv[-1].replace('file://', ''), 'rb').read())\n")
    fake.chmod(0o755)
    monkeypatch.setattr(documents, "CHROMES", (str(fake),))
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

def test_manifest_reaches_only_the_three_systems_and_the_local_app():
    manifest = json.loads((EXTENSION / "manifest.json").read_text())
    script, = manifest["content_scripts"]
    hosts = {urllib.parse.urlsplit(m.replace("*", "x")).hostname for m in script["matches"]}
    assert hosts == set().union(*prefill.HOSTS.values())
    assert all(m.startswith("https://") for m in script["matches"])
    assert script["exclude_matches"] == ["*://*.linkedin.com/*"] and script["all_frames"] is True
    assert manifest["host_permissions"] == [f"http://127.0.0.1:{appmod.PORT}/*"]
    assert manifest["permissions"] == ["storage"]
    for risky in ("externally_connectable", "web_accessible_resources", "optional_permissions", "optional_host_permissions"):
        assert risky not in manifest
    assert manifest["version"] == prefill.extension_version()


def code(text):
    """Source without comments: whole-line // comments, trailing '  // ' comments and <!-- -->."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return "\n".join(line.split("  // ")[0] for line in text.splitlines() if not line.strip().startswith("//"))


def test_extension_code_never_submits_clicks_buttons_or_opens_linkedin():
    sources = {p.name: code(p.read_text()) for p in EXTENSION.glob("*.js")}
    sources["popup.html"] = code((EXTENSION / "popup.html").read_text())
    for name, text in sources.items():
        for forbidden in (".submit(", "requestSubmit", ".click(", "KeyboardEvent", "keydown", "keypress", "'Enter'",
                          '"Enter"', "innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "new Function",
                          "linkedin.com/", "window.open", "location.href =", "location.assign"):
            assert forbidden not in text, (name, forbidden)
    form = sources["form.js"]
    assert form.count("new MouseEvent(") == 1
    radio = form[form.index("function chooseRadio"):form.index("function fill(")]
    assert 'radio.type !== "radio"' in radio and "new MouseEvent(" in radio
    assert 'addEventListener("submit", block, true)' in form
    assert "fetch(" not in form and "fetch(" not in sources["content.js"] and "fetch(" not in sources["popup.js"]
    worker = sources["worker.js"]
    assert worker.count("fetch(") == 1 and "sender.url" in worker and 'credentials: "omit"' in worker
