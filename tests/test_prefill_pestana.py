"""The popup's new doors: what fits the tab (/llenar/pestana), «Mandar a Hunter» on any public page, Postular, and the
role picker on a known system's form.

Intent (the approved extension plan): from the job on screen the person reaches a filled application without Hunter or the
extension ever touching linkedin.com; Postular is the same gate as Decidir; every fill is still the person's click.
"""
import base64
import json
import sqlite3
from pathlib import Path

import pytest

from tooling import app_core, applications, decision, prefill, prefill_ui, second_reader, triage
from tests.test_app import running, _db, _key  # noqa: F401
from tests.test_discover import env, fake_client  # noqa: F401
from tests.test_prefill import ANA, FIXTURES, FORM_URL, ext, pair, postular

PDF = b"%PDF-1.4 synthetic cv for tests\n"
LINKEDIN = "https://www.linkedin.com/jobs/view/7700000001/?trackingId=abc"
PAGE = "https://careers.fictional.example/jobs/program-lead?gh_jid=77"


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: False)


DESCRIPTION = ("Lead regulated program operations across teams: own the roadmap, manage vendors and report on delivery "
               "every quarter to the leadership of a growing company.")


def posting(title="Program Lead", company="Fictional Co"):
    return ('<html><script type="application/ld+json">' + json.dumps({
        "@type": "JobPosting", "title": title, "hiringOrganization": {"name": company},
        "jobLocation": {"address": {"addressLocality": "Remote US"}}, "description": f"<p>{DESCRIPTION}</p>"})
        + "</script></html>").encode()


def serve(running, pages):
    calls = []
    running.app.capture_client_factory = lambda: fake_client(calls, overrides={u: (200, {}, b) for u, b in pages.items()})
    return calls


def jd_of(running, key):
    row = app_core.find_row(key, running.targets)
    with open(row["jd_path"], encoding="utf-8") as f:
        return f.read().split("\n---\n", 1)[-1].strip()


def prepare(running):
    """The fixture's best role, prepared, with a CV PDF and Mis datos (what a real person has done before filling)."""
    b = running.browser
    key = postular(running)
    Path(applications.VARIANTS_DIR).mkdir(parents=True, exist_ok=True)
    (Path(applications.VARIANTS_DIR) / "Program-Regulated.pdf").write_bytes(PDF)
    assert b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})[0] == 303
    return key


def rows(running):
    return _db(running, "SELECT key, status FROM opportunities ORDER BY key")


# ---- routes ----

def test_the_two_new_routes_are_the_extensions_own_door(running):
    a = running.app
    token = pair(running)
    before = rows(running)
    for path, body in (("/llenar/pestana", {"url": LINKEDIN}), ("/llenar/postular", {"key": "x"})):
        assert ext(a, path, body, token=None)[0] == 401
        assert ext(a, path, body, token="guess")[0] == 401
        assert ext(a, path, body, token=token, origin="chrome-extension://" + "p" * 32)[0] == 401
        assert ext(a, path, body, token=token, origin=None)[0] == 403
        assert ext(a, path, body, token=token, host="mac.tailnet.ts.net")[0] == 403
        assert ext(a, path, body, token=token, ctype="text/plain")[0] == 415
        assert ext(a, path, token=token, method="GET")[0] == 405
    assert ext(a, "/llenar/nada", {}, token=token)[0] == 404
    assert rows(running) == before and running.calls == []


# ---- what fits the tab ----

def test_the_lookup_names_what_fits_each_tab_and_changes_nothing(running):
    a = running.app
    token = pair(running)
    before = rows(running)

    def fit(url):
        status, answer = ext(a, "/llenar/pestana", {"url": url}, token=token)
        assert status == 200, answer
        return answer
    assert fit(LINKEDIN) == {"kind": "linkedin", "can_send": True, "match": None, "easy": None, "roles": [],
                               "known": None}
    assert fit("https://www.linkedin.com/feed/")["kind"] == "none" and fit("https://www.linkedin.com/feed/")["can_send"] is False
    for url in ("http://careers.fictional.example/jobs/1", "https://127.0.0.1/jobs/1", "https://careers.example:8443/jobs/1",
                "chrome://extensions", ""):
        assert fit(url)["kind"] == "none" and fit(url)["can_send"] is False
    page = fit(PAGE)
    assert page["kind"] == "page" and page["can_send"] is True and page["match"] is None and page["roles"] == []
    key = postular(running)
    form = fit("https://jobs.lever.co/othercorp/AbC-123/apply")
    assert form["kind"] == "form" and [r["key"] for r in form["roles"]] == [key] and form["match"] is None
    own = fit(FORM_URL + "?gh_src=x")
    assert own["kind"] == "form" and own["match"]["key"] == key and own["roles"] == []
    assert [r for r in rows(running) if r[1]] == [(key, "To Apply")]  # only the role the test itself prepared
    assert [r for r in rows(running) if r[0] != key] == [r for r in before if r[0] != key] and running.calls == []


# ---- «Mandar a Hunter» on a public page ----

def test_a_public_page_is_read_like_the_plus_button_and_saved_outside_the_app_lock(running, monkeypatch):
    token = pair(running)
    calls = serve(running, {PAGE: posting()})
    seen = []
    real = app_core.capture_one

    def probing(*args, **kw):
        seen.append(running.app.lock.depth)  # 0: the route did not wrap the board lookup in the app lock
        return real(*args, **kw)
    monkeypatch.setattr(app_core, "capture_one", probing)
    status, answer = ext(running.app, "/llenar/capturar", {"url": PAGE + "#apply"}, token=token)
    assert status == 200 and answer["outcome"] == "saved" and answer["has_description"] is True
    assert (answer["company"], answer["title"]) == ("Fictional Co", "Program Lead") and seen == [0]
    assert answer["verdict"] in {"APPLY", "CONSIDER", "SKIP"} and isinstance(answer["score"], int)
    assert calls == [PAGE] and not any("linkedin" in c for c in calls)  # the posting itself, the fragment left behind
    assert _db(running, "SELECT COUNT(*) FROM captured_roles WHERE key=?", (answer["key"],)) == [(1,)]
    status, again = ext(running.app, "/llenar/capturar", {"url": PAGE}, token=token)
    assert again["outcome"] == "already-known" and again["key"] == answer["key"]


def test_a_page_hunter_cannot_read_opens_the_paste_box_with_what_it_found(running):
    token = pair(running)
    serve(running, {PAGE: b"<html><body><h1>Careers</h1><p>Loading...</p></body></html>"})
    before = rows(running)
    status, answer = ext(running.app, "/llenar/capturar", {"url": PAGE}, token=token)
    assert status == 200 and answer["outcome"] == "needs-more" and answer["message"]
    assert set(answer["found"]) == {"title", "company", "location", "jd"} and rows(running) == before
    status, saved = ext(running.app, "/llenar/capturar", {"url": PAGE, "title": "Program Lead", "company": "Fictional Co",
                                                           "texto": DESCRIPTION}, token=token)
    assert status == 200 and saved["outcome"] == "saved" and saved["has_description"] is True


@pytest.mark.parametrize("url", ["http://careers.fictional.example/jobs/1", "https://127.0.0.1/jobs/1",
                                 "https://careers.fictional.example:8443/jobs/1", "https://u:p@careers.fictional.example/jobs/1",
                                 "https://localhost/jobs/1", "ftp://careers.fictional.example/jobs/1", ""])
def test_only_public_https_pages_are_sent_and_nothing_is_requested_for_the_rest(running, url):
    token = pair(running)
    calls = serve(running, {})
    before = rows(running)
    status, answer = ext(running.app, "/llenar/capturar", {"url": url, "title": "x", "company": "y"}, token=token)
    assert status == 422 and "vacantes de LinkedIn o páginas https" in answer["error"]
    assert rows(running) == before and calls == []


# ---- Postular, the same gate as Decidir ----

def test_postular_offers_aplicar_with_a_description_and_decides_like_decidir(running):
    a, b = running.app, running.browser
    token = pair(running)
    best = _key(running, "Senior Program Manager, Operations")
    jd = jd_of(running, best)
    serve(running, {})
    status, sent = ext(a, "/llenar/capturar", {"url": LINKEDIN, "title": "Senior Program Manager, Operations", "company": "Zeta Co", "texto": jd}, token=token)
    assert status == 200 and sent["verdict"] == "APPLY" and sent["postular"] is True and sent["same_company"] == ""
    status, link_only = ext(a, "/llenar/capturar", {"url": "https://www.linkedin.com/jobs/view/7700000002/", "title": "Ops",
                                                     "company": "Yota Co"}, token=token)
    assert link_only["postular"] is False and link_only["score"] is None
    status, done = ext(a, "/llenar/postular", {"key": sent["key"]}, token=token)
    assert status == 200 and done["key"] == sent["key"] and "Zeta Co" in done["message"]
    # Decidir's own door decides the equivalent role the same way: the same status and a prepared packet.
    assert b.post("/disposicion", {"csrf": b.csrf(), "k": best, "d": "aplicar"})[0] == 303
    status_of = dict(rows(running))
    assert status_of[sent["key"]] == status_of[best] == "To Apply"
    assert applications.packet(app_core.find_row(sent["key"], running.targets)) and applications.packet(app_core.find_row(best, running.targets))
    assert ext(a, "/llenar/postular", {"key": sent["key"]}, token=token)[0] == 422  # already decided


def refusal(running, form):
    """What Decidir's gate answers for `form`, without deciding anything."""
    ok, text, _, _ = decision.decide(running.app, triage.load_profiles(), form)
    return ok, text


def test_postular_refuses_what_decidir_refuses_and_what_needs_hunter(running):
    a = running.app
    token = pair(running)
    consider = _key(running, "Operations Manager")
    skip = _key(running, "Backend Engineer")
    best = _key(running, "Senior Program Manager, Operations")
    link_only = "https://www.linkedin.com/jobs/view/4100000004/"
    before = rows(running)
    for key in (consider, skip, link_only, "no-such-role"):
        # «Postular de todos modos» is Decidir's alone: this door takes no override, whatever the popup sends.
        status, answer = ext(a, "/llenar/postular", {"key": key, "contra": "1", "motivo": "quiero"}, token=token)
        assert status == 422 and answer["error"], key
        if key != "no-such-role":
            assert "solo postulo las que Hunter marca Postular" in answer["error"], key  # this door's own rule, before Decidir's gate
    assert refusal(running, {"k": consider, "d": "aplicar"})[0] is False  # Decidir wants a confirmed referral and a reason
    assert refusal(running, {"k": skip, "d": "aplicar"})[0] is False
    assert refusal(running, {"k": link_only, "d": "aplicar"})[0] is False  # nothing to read: Decidir asks for the description
    assert rows(running) == before
    # The same company as a role already applied to: the confirmation is Decidir's, word for word.
    b = running.browser
    assert b.post("/disposicion", {"csrf": b.csrf(), "k": best, "d": "aplicar"})[0] == 303
    serve(running, {})
    status, sent = ext(a, "/llenar/capturar", {"url": LINKEDIN, "title": "Senior Program Manager, Operations, EMEA", "company": "Example Co",
                                                "texto": jd_of(running, best)}, token=token)
    assert sent["postular"] is True and sent["same_company"]
    ok, text = refusal(running, {"k": sent["key"], "d": "aplicar"})
    status, answer = ext(a, "/llenar/postular", {"key": sent["key"]}, token=token)
    assert not ok and status == 422 and answer["error"] == text
    assert "Marca «Sí, postular también a esta» para seguir." in answer["error"] and "Example Co" in answer["error"]
    status, done = ext(a, "/llenar/postular", {"key": sent["key"], "misma_empresa": True}, token=token)
    assert status == 200 and dict(rows(running))[sent["key"]] == "To Apply"


# ---- a known system's form that matches no role ----

def test_a_known_systems_form_with_no_role_takes_the_picked_preparing_role_and_fills_its_system(running):
    a = running.app
    token = pair(running)
    key = prepare(running)
    url = "https://jobs.lever.co/othercorp/AbC-123/apply"
    raw = json.loads((FIXTURES / "lever.fields.json").read_text())
    body = {"url": url, "fields": raw}
    status, answer = ext(a, "/llenar/valores", body, token=token)
    assert status == 404 and "no está en tu lista" in answer["error"]  # no pick, nothing is filled
    assert ext(a, "/llenar/valores", {**body, "role": "not-a-role"}, token=token)[0] == 404
    assert ext(a, "/llenar/valores", {**body, "role": _key(running, "Backend Engineer")}, token=token)[0] == 404  # not preparing
    status, answer = ext(a, "/llenar/valores", {**body, "role": key}, token=token)
    assert status == 200 and answer["system"] == "lever" and answer["upload"] == "Program-Regulated.pdf"
    email = next(d for d in answer["fields"] if d["action"] == "fill" and d.get("value") == ANA["email"])
    assert email and base64.b64decode(answer["file"]["data"]) == PDF  # the whole fill of Lever, not the restricted page one
    receipt, = prefill.receipts(app_core.find_row(key, running.targets))
    assert receipt["system"] == "lever" and receipt["url"] == url


# ---- the Easy Apply copy panel ----

def linkedin_role(running, token):
    """A LinkedIn job sent with a description that passes the gate, then prepared from the popup's Postular."""
    best = _key(running, "Senior Program Manager, Operations")
    serve(running, {})
    status, sent = ext(running.app, "/llenar/capturar", {"url": LINKEDIN, "title": "Senior Program Manager, Operations", "company": "Zeta Co",
                                                          "texto": jd_of(running, best)}, token=token)
    assert sent["postular"] is True
    assert ext(running.app, "/llenar/postular", {"key": sent["key"]}, token=token)[0] == 200
    return sent["key"]


def test_a_prepared_linkedin_role_offers_its_cv_note_data_and_answers_only_to_copy(running):
    a = running.app
    token = pair(running)
    b = running.browser
    Path(applications.VARIANTS_DIR).mkdir(parents=True, exist_ok=True)
    (Path(applications.VARIANTS_DIR) / "Program-Regulated.pdf").write_bytes(PDF)
    assert b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})[0] == 303
    key = linkedin_role(running, token)
    prefill.save_answer("Why this company?", "Because of the regulated programs.", key, "text")
    status, panel = ext(a, "/llenar/pestana", {"url": LINKEDIN}, token=token)
    assert status == 200 and panel["kind"] == "linkedin" and panel["match"]["key"] == key
    easy = panel["easy"]
    assert (easy["company"], easy["cv"], easy["cv_name"], easy["datos"], easy["answers"]) == ("Zeta Co", True, "CV_Ana_Ficticia.pdf", True, 1)
    assert easy["note"] is False and easy["note_reason"]  # no approved note yet: the reason says so
    status, cv = ext(a, "/llenar/pestana", {"url": LINKEDIN, "copiar": "cv"}, token=token)
    assert base64.b64decode(cv["easy"]["file"]["data"]) == PDF and cv["easy"]["file"]["name"] == "CV_Ana_Ficticia.pdf"
    lines = ext(a, "/llenar/pestana", {"url": LINKEDIN, "copiar": "datos"}, token=token)[1]["easy"]["text"].splitlines()
    assert lines == ["Nombre(s) legal(es): Ana", "Apellido(s): Ficticia", "Nombre preferido: Anita", "Email: ana@example.com",
                     "Teléfono: +52 55 0000 0000", "Ciudad: Ciudad de México, México",
                     "URL de LinkedIn: https://www.linkedin.com/in/ana-ficticia", "Portafolio o sitio web: https://ana.example.com",
                     "GitHub: https://github.com/ana-ficticia", "Autorización de trabajo: Ciudadana mexicana; sin patrocinio en México.",
                     "Preaviso: 2 semanas"]
    assert ext(a, "/llenar/pestana", {"url": LINKEDIN, "copiar": "respuestas"}, token=token)[1]["easy"]["text"] \
        == "Why this company?: Because of the regulated programs."
    status, none = ext(a, "/llenar/pestana", {"url": LINKEDIN, "copiar": "nota"}, token=token)
    assert status == 422 and "nota" in none["error"].lower()
    assert ext(a, "/llenar/pestana", {"url": LINKEDIN, "copiar": "otra"}, token=token)[0] == 422
    assert ext(a, "/llenar/pestana", {"url": PAGE, "copiar": "datos"}, token=token)[0] == 422  # only from a LinkedIn job of yours
    assert not any("linkedin" in c for c in running.calls)
    assert prefill.receipts(app_core.find_row(key, running.targets)) == []  # copying leaves no upload receipt: nothing was filled


def test_a_linkedin_job_of_no_prepared_role_gets_no_panel_and_no_copy(running):
    token = pair(running)
    status, answer = ext(running.app, "/llenar/pestana", {"url": "https://www.linkedin.com/jobs/view/4100000004/", "copiar": "datos"},
                         token=token)
    assert status == 200 and answer["easy"] is None and answer["match"] is None  # a copy needs a role: it answers the plain lookup


def test_the_public_page_address_loses_its_fragment_and_keeps_its_query(running):
    assert prefill_ui.Views.public_page("https://careers.fictional.example/jobs/1?gh_jid=3#x") == "https://careers.fictional.example/jobs/1?gh_jid=3"


# ---- a role Hunter already has but has not decided ----

def test_the_lookup_shows_the_score_and_postular_of_a_role_hunter_already_has(running):
    a = running.app
    token = pair(running)
    best = _key(running, "Senior Program Manager, Operations")
    serve(running, {})
    status, sent = ext(a, "/llenar/capturar", {"url": LINKEDIN, "title": "Senior Program Manager, Operations", "company": "Zeta Co",
                                                "texto": jd_of(running, best)}, token=token)
    before = rows(running)
    for url in (LINKEDIN, LINKEDIN.split("?")[0]):
        status, panel = ext(a, "/llenar/pestana", {"url": url}, token=token)
        known = panel["known"]
        assert status == 200 and panel["match"] is None and panel["easy"] is None
        assert (known["key"], known["outcome"], known["verdict"], known["postular"]) == (sent["key"], "already-known", "APPLY", True)
        assert known["score"] == sent["score"] and known["ruler"] == sent["ruler"]
    assert ext(a, "/llenar/pestana", {"url": "https://www.linkedin.com/jobs/view/7700000009/"}, token=token)[1]["known"] is None
    assert rows(running) == before  # looking never saves or decides anything


def test_the_lookup_names_claude_as_the_source_of_a_score_it_read(running, monkeypatch):
    """The popup used to call every score a rules score; a role Claude read says so."""
    a = running.app
    token = pair(running)
    best = _key(running, "Senior Program Manager, Operations")
    serve(running, {})
    ext(a, "/llenar/capturar", {"url": LINKEDIN, "title": "Senior Program Manager, Operations", "company": "Zeta Co",
                                 "texto": jd_of(running, best)}, token=token)
    assert ext(a, "/llenar/pestana", {"url": LINKEDIN}, token=token)[1]["known"]["source"] == "por reglas"
    real = app_core.score_row

    def read_by_claude(row, profiles, *args, **kw):
        out = real(row, profiles, *args, **kw)
        return out[0], {**out[1], "fit": {"status": "ok"}, "fit_reading": {"provider": "anthropic"}}

    monkeypatch.setattr(app_core, "score_row", read_by_claude)
    assert ext(a, "/llenar/pestana", {"url": LINKEDIN}, token=token)[1]["known"]["source"] == "leída por Claude"

    def zeroed_by_claude(row, profiles, *args, **kw):
        out = read_by_claude(row, profiles, *args, **kw)
        return out[0], {**out[1], "fit": {"status": "filtered", "source": "evaluator"}}

    monkeypatch.setattr(app_core, "score_row", zeroed_by_claude)
    assert ext(a, "/llenar/pestana", {"url": LINKEDIN}, token=token)[1]["known"]["source"] == "leída por Claude"


def test_a_public_page_hunter_already_holds_is_known_by_its_own_address(running):
    token = pair(running)
    serve(running, {PAGE: posting()})
    status, sent = ext(running.app, "/llenar/capturar", {"url": PAGE}, token=token)
    status, panel = ext(running.app, "/llenar/pestana", {"url": PAGE + "#apply"}, token=token)
    assert panel["kind"] == "page" and panel["known"]["key"] == sent["key"] and panel["known"]["has_description"] is True


# ---- addresses that are not public postings ----

def test_a_linkedin_short_link_is_refused_by_the_send_and_not_offered_by_the_lookup(running):
    url = "https://lnkd.in/abc123"
    token = pair(running)
    calls = serve(running, {})
    before = rows(running)
    status, answer = ext(running.app, "/llenar/capturar", {"url": url}, token=token)
    assert status == 422 and "vacantes de LinkedIn o páginas https" in answer["error"]
    status, fit = ext(running.app, "/llenar/pestana", {"url": url}, token=token)
    assert status == 200 and fit["kind"] == "none" and fit["can_send"] is False and fit["known"] is None
    assert rows(running) == before and calls == []


def test_a_held_role_without_its_description_keeps_the_send_form(running):
    token = pair(running)
    serve(running, {})
    status, sent = ext(running.app, "/llenar/capturar", {"url": LINKEDIN, "title": "Program Lead", "company": "Zeta Co"}, token=token)
    assert sent["has_description"] is False
    status, panel = ext(running.app, "/llenar/pestana", {"url": LINKEDIN}, token=token)
    assert status == 200 and panel["known"] is None and panel["can_send"] is True  # pasting the text completes it


def test_two_postings_of_one_careers_page_are_told_apart_by_their_query(running):
    token = pair(running)
    other = "https://careers.fictional.example/jobs/program-lead?gh_jid=78"
    serve(running, {PAGE: posting()})
    status, sent = ext(running.app, "/llenar/capturar", {"url": PAGE}, token=token)
    here = ext(running.app, "/llenar/pestana", {"url": PAGE}, token=token)[1]
    assert here["known"]["key"] == sent["key"]
    elsewhere = ext(running.app, "/llenar/pestana", {"url": other}, token=token)[1]
    assert elsewhere["known"] is None and elsewhere["can_send"] is True and elsewhere["match"] is None  # the send is offered
    con = sqlite3.connect(running.db)
    con.execute("UPDATE opportunities SET status='To Apply' WHERE key=?", (sent["key"],))
    con.commit()
    con.close()
    assert ext(running.app, "/llenar/pestana", {"url": PAGE}, token=token)[1]["match"]["key"] == sent["key"]
    shared = ext(running.app, "/llenar/pestana", {"url": other}, token=token)[1]
    assert shared["match"] is None and shared["can_send"] is True  # a preparing role of the same path hides nothing of this posting
    # Both lookups of a page (the send and Llenar) answer the same: a tracking variant is the role, a sibling posting is none.
    tracked = PAGE + "&utm_source=linkedin"
    for url, role in ((PAGE, sent["key"]), (tracked, sent["key"]), (other, None)):
        status, answer = ext(running.app, "/llenar/roles", {"url": url}, token=token)
        assert status == 200 and (answer["match"] or {}).get("key") == role, url
        assert (ext(running.app, "/llenar/pestana", {"url": url}, token=token)[1]["match"] or {}).get("key") == role, url


def test_a_held_role_reports_its_stage(running):
    token = pair(running)
    serve(running, {PAGE: posting()})
    status, sent = ext(running.app, "/llenar/capturar", {"url": PAGE}, token=token)
    assert ext(running.app, "/llenar/pestana", {"url": PAGE}, token=token)[1]["known"]["stage"] == "Por decidir"
    con = sqlite3.connect(running.db)
    con.execute("UPDATE opportunities SET status='Skipped' WHERE key=?", (sent["key"],))
    con.commit()
    con.close()
    known = ext(running.app, "/llenar/pestana", {"url": PAGE}, token=token)[1]["known"]
    assert known["stage"] == "Cerrada" and known["postular"] is False


def test_a_role_kept_by_its_linkedin_job_matches_pages_by_its_official_address_with_the_same_rule(running, monkeypatch):
    token = pair(running)
    serve(running, {})
    status, sent = ext(running.app, "/llenar/capturar", {"url": LINKEDIN, "title": "Program Lead", "company": "Zeta Co", "texto": DESCRIPTION}, token=token)
    con = sqlite3.connect(running.db)
    con.execute("UPDATE opportunities SET status='To Apply' WHERE key=?", (sent["key"],))
    con.commit()
    con.close()
    official = "https://careers.fictional.example/jobs/program-lead?gh_jid=77"
    monkeypatch.setattr(prefill.a, "official_url", lambda row: official)
    sibling = "https://careers.fictional.example/jobs/program-lead?gh_jid=78"
    for url, role in ((official, sent["key"]), (official + "&utm_source=x", sent["key"]), (sibling, None)):
        assert (ext(running.app, "/llenar/roles", {"url": url}, token=token)[1]["match"] or {}).get("key") == role, url
        assert (ext(running.app, "/llenar/pestana", {"url": url}, token=token)[1]["match"] or {}).get("key") == role, url


def test_an_undecided_role_is_known_on_its_page_opened_with_a_tracking_parameter(running):
    token = pair(running)
    serve(running, {PAGE: posting()})
    status, sent = ext(running.app, "/llenar/capturar", {"url": PAGE}, token=token)
    known = ext(running.app, "/llenar/pestana", {"url": PAGE + "&utm_source=linkedin"}, token=token)[1]["known"]
    assert known and known["key"] == sent["key"]
    assert ext(running.app, "/llenar/pestana", {"url": PAGE.replace("=77", "=78")}, token=token)[1]["known"] is None


@pytest.mark.parametrize("url", ["http://careers.fictional.example/jobs/1", "https://127.0.0.1/jobs/1", "", "chrome://extensions"])
def test_an_address_that_is_no_page_is_the_page_of_no_role(url):
    """Two addresses that are both no page must not count as the same page (a LinkedIn or empty role address)."""
    assert prefill.same_page(url, "") is False and prefill.same_page(url, LINKEDIN) is False
    assert prefill.match_page(PAGE, [{"key": "k", "status": "To Apply", "url": LINKEDIN}]) is None
