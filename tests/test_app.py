import http.client
import json
import os
import re
import socket
import sqlite3
import threading
import time
import urllib.parse

import pytest
import yaml

from tooling import app as appmod
import datetime
from tooling import applications, capture_mail, funnel_metrics, linkedin_connections, outreach, phone, prep_ui, referrals, retro_watch, search_log, second_reader, ui_text, workflow
from tooling.daily_schedule import Schedule
from tooling import app_core, role_fit, targets_edit, ui_base
from tooling import discover
from tooling import gmail_alerts as gm
from tooling import linkedin_alerts as li
from tooling import triage
from tests.test_discover import FIXTURES, TODAY, env, fake_client  # noqa: F401 (env is a fixture)
from tests.test_gmail_alerts import CLIENT_JSON, FakeGoogle
from tests.test_triage import make_profile
from tests.test_daily_schedule import FakeLaunchd


def _eml():
    with open(os.path.join(FIXTURES, "linkedin_alert.eml"), "rb") as f:
        return f.read()


class Browser:
    """Minimal client: keeps the session cookie, never follows redirects, never leaves 127.0.0.1."""

    def __init__(self, port):
        self.port, self.cookie = port, ""

    def req(self, method, path, form=None, host=None, cookie=True, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}", **(headers or {})}
        if cookie and self.cookie:
            h["Cookie"] = self.cookie
        body = None
        if form is not None:
            body = urllib.parse.urlencode(form)
            h["Content-Type"] = "application/x-www-form-urlencoded"
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        text = r.read().decode("utf-8", errors="replace")  # an export answers with a .zip
        hdrs = dict(r.getheaders())
        c.close()
        if "Set-Cookie" in hdrs:
            self.cookie = hdrs["Set-Cookie"].split(";", 1)[0]
        return r.status, hdrs, text

    def get(self, path, **kw):
        return self.req("GET", path, **kw)

    def post(self, path, form, **kw):
        return self.req("POST", path, form=form, **kw)

    def csrf(self, path="/"):
        return re.search(r'name=csrf value="([^"]+)"', self.get(path)[2]).group(1)


@pytest.fixture
def running(env, tmp_path, monkeypatch, stub_credential_store):
    monkeypatch.setattr(app_core, "_today", lambda: TODAY)
    monkeypatch.setattr(retro_watch, "ROOT", str(tmp_path))
    monkeypatch.setattr(retro_watch, "REC", str(tmp_path / "recordings"))
    monkeypatch.setattr(retro_watch, "EVAL", str(tmp_path / "evaluations"))
    monkeypatch.setattr(applications, "VARIANTS_DIR", tmp_path / "cv-variants")
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "test.yaml").write_text(yaml.safe_dump({**make_profile(), "cv_variant": "Program-Regulated"}), encoding="utf-8")
    monkeypatch.setattr(triage, "PROFILES_DIR", str(profiles))
    monkeypatch.setattr(triage, "PRIVATE_PROFILE", str(tmp_path / "absent-profile.yaml"))
    discover.run(env.targets, client=fake_client(), today=TODAY)
    li.run([_eml()], targets_path=env.targets, client=fake_client(), today=TODAY)
    entry_dir = tmp_path / "entry"
    entry_dir.mkdir(mode=0o700)
    calls = []
    google = FakeGoogle()
    a = appmod.App(0, str(entry_dir / "entrada"), targets_path=env.targets,
                   gmail_state=str(tmp_path / "gmail_state.json"), inbox_dir=str(tmp_path / "inbox"),
                   gmail_http=gm.Http(google), client_factory=lambda: fake_client(calls),
                   schedule=Schedule(tmp_path / "scheduled-repo", tmp_path / "LaunchAgents", FakeLaunchd()))
    a.data_root = str(tmp_path / "mi-busqueda")  # never the checkout's own data/
    # The mechanical F11 rule: a fetch made while the calling thread owns app.lock fails its test.
    # Violations are collected, not raised: a handler's own except would swallow an AssertionError.
    lock_violations = []

    def checking_factory():
        client = fake_client(calls)
        opener = client.opener

        def guarded(url, timeout, **kw):
            if a.lock.depth > 0 and a.lock.owner == threading.get_ident():
                lock_violations.append(url)
            return opener(url, timeout, **kw)

        client.opener = guarded
        return client

    a.client_factory = checking_factory
    a.capture_client_factory = checking_factory
    server = a.serve()
    t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    t.start()
    token = a.mint_entry()
    b = Browser(a.port)
    status, hdrs, _ = b.get(f"/entrar?t={token}")
    assert status == 303
    env.app, env.browser, env.calls, env.google, env.profiles, env.thread = a, b, calls, google, profiles, t
    yield env
    if a.search.thread:  # a first search started by a test shares the temp database with the next test
        a.search.thread.join(30)
    server.shutdown()
    server.server_close()
    a.agent_views.close()  # the tab's cleanup thread must not outlive its server
    # A model reading copies the database pipeline_db names when it opens and saves to the one it names when
    # it saves: one that outlives the test lays this test's rows over the next test's database before that
    # test's discovery run, which then takes every fixture role for a duplicate and maps no folder for it.
    settle_jobs(a)
    assert not lock_violations, f"fetches under the app lock: {lock_violations}"


def settle_jobs(app, timeout=30):
    """Wait for every session's model job (llm_jobs) to end, including one a finished job starts in its place."""
    deadline = time.monotonic() + timeout
    while True:
        # A job ends and starts the next one in a single step under this lock. Only llm_jobs' own jobs carry
        # `done`: a stand-in a test puts in the session to keep it busy has no worker to wait for.
        with app.lock:
            waiting = [job for s in app.sessions.values()
                       if (job := s.get("llm_job")) and "done" in job and not job["done"].is_set()]
        if not waiting:
            return
        for job in waiting:
            if not job["done"].wait(deadline - time.monotonic()):
                raise AssertionError(f"a model job outlived its test: {job['label']}")


def wait_reading(b):
    """Wait for the session's background reading (llm_jobs) to finish: /claude answers 200 while one runs."""
    for _ in range(200):
        if b.get("/claude")[0] != 200:
            return
        time.sleep(.05)
    raise AssertionError("the background reading did not finish")


def _db(env, sql, params=()):
    con = sqlite3.connect(env.db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _key(env, title):
    return _db(env, "SELECT key FROM opportunities WHERE title=?", (title,))[0][0]


def test_outreach_preview_confirmation_and_referral_response(running):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    url = "/vacante?k=" + urllib.parse.quote(key, safe="")
    assert "Pedir referencia" in b.get(url)[2]
    preview = "/mensaje?k=" + urllib.parse.quote(key, safe="") + "&tipo=referral"
    assert b.get(preview, cookie=False)[0] == 403
    page = b.get(preview)[2]
    assert "Copiar y abrir LinkedIn" in page and "¿lo enviaste?" in page
    assert "La app nunca envía por ti" in page
    assert _db(running, "SELECT * FROM outreach") == []
    form = dict(k=key, tipo="referral", actual="", desde="", accion="sent")
    assert b.post("/mensaje/confirmar", form)[0] == 403
    form["csrf"] = b.csrf()
    for _ in range(2):
        assert b.post("/mensaje/confirmar", form)[0] == 303
    assert len(_db(running, "SELECT * FROM outreach")) == 1
    assert "referencia aún no confirmada" in b.get(url)[2]
    b.post("/mensaje/confirmar", {**form, "accion": "confirmed"})
    assert "Referencia confirmada" in b.get(url)[2]
    assert b.get(preview + "bad")[0] == 400


def _force_recommendation(monkeypatch, rec, score, disqualifiers=()):
    real = app_core.score_row
    def fake(row, profiles, caller=None, **memo):
        jd, res = real(row, profiles, caller, **memo)
        return jd, {**res, "recommendation": rec, "final_score": score,
                    "disqualifiers": list(disqualifiers)}
    monkeypatch.setattr(app_core, "score_row", fake)


def _confirm_referral(b, key):
    form = dict(csrf=b.csrf(), k=key, tipo="referral", actual="", desde="")
    b.post("/mensaje/confirmar", {**form, "accion": "sent"})
    b.post("/mensaje/confirmar", {**form, "accion": "confirmed"})


@pytest.mark.parametrize("related,reason_for_referral", [
    (False, "este puntaje está por debajo del umbral de postular de tu perfil"),
    (True, "tu perfil lo lista como puesto afín"),
])
def test_consider_applies_only_with_confirmed_referral_and_one_line_reason(running, monkeypatch, related,
                                                                           reason_for_referral):
    # Both scores exceed the default apply threshold; only one verdict comes from the score.
    profile_path = running.profiles / "test.yaml"
    profile = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    profile["sector"]["points"]["saas"] = 9 if related else 6
    if related:
        profile["lanes"] = {"definitions": {"adjacent": {"keywords": ["program manager"]}}}
    else:
        profile["rubric"] = {"thresholds": {"apply": 80}}
    profile_path.write_text(yaml.safe_dump(profile), encoding="utf-8")
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    url = "/vacante?k=" + urllib.parse.quote(key, safe="")
    case = "/decidir?vista=todas&caso=" + urllib.parse.quote(key, safe="")
    notes_before = _db(running, "SELECT notes_raw FROM opportunities WHERE key=?", (key,))

    def case_hint():
        return re.search(r'<div class=actions><p class=hint>(.*?)</p>', b.get(case)[2], re.S)[1]

    def vacancy_hint(page):
        step = page.split("<h2>Siguiente paso</h2>", 1)[1].split("</section>", 1)[0]
        return re.search(r'<p class=hint>(.*?)</p>', step, re.S)[1]

    def never_below_threshold(notice):
        # Bug: a related role over the apply threshold read «bajo tu umbral» in Decidir and once its referral was confirmed.
        assert not related or "umbral" not in notice, notice

    page = b.get(url)[2]
    assert "value=aplicar" not in page and 'class="btn p" href="/mensaje?k=' in page
    assert len(re.findall(r'href="/mensaje\?k=[^"]*&amp;tipo=referral"', page)) == 1  # the gate asks once, not again in the fold
    hint = vacancy_hint(page)
    assert reason_for_referral in hint and "referencia confirmada" in hint
    hint = case_hint()
    assert reason_for_referral in hint and "referencia confirmada" in hint
    never_below_threshold(hint)
    form = {"csrf": b.csrf(), "k": key, "d": "aplicar"}
    assert b.post("/disposicion", form)[0] == 303
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("",)]
    rejection = re.search(r'<p class="flash err">(.*?)</p>', b.get(url)[2])[1]
    assert reason_for_referral in rejection and "referencia confirmada" in rejection

    ask = dict(csrf=b.csrf(), k=key, tipo="referral", actual="", desde="")
    b.post("/mensaje/confirmar", {**ask, "accion": "sent"})
    hint = case_hint()
    assert "esperando respuesta" in hint and reason_for_referral in hint
    never_below_threshold(hint)
    b.post("/mensaje/confirmar", {**ask, "accion": "confirmed"})
    assert b.post("/disposicion", form)[0] == 303  # missing one-line reason still blocks
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("",)]
    page = b.get(url)[2]
    rejection = re.search(r'<p class="flash err">(.*?)</p>', page)[1]
    assert "razón de una línea" in rejection
    never_below_threshold(rejection)

    assert "Postular con referencia" in page and "name=motivo" in page
    hint = vacancy_hint(page)
    assert "Tu referencia está confirmada" in hint and reason_for_referral in hint
    never_below_threshold(hint)
    assert "Postular con referencia" in b.get(case)[2]  # its case in Decidir too
    hint = case_hint()
    assert "Tu referencia está confirmada" in hint and reason_for_referral in hint
    never_below_threshold(hint)
    home = b.get("/?cartas=30")[2]
    card = re.search(r'<article class="box dcard" data-card=apply [^>]*>(?:(?!</article>).)*?'
                     r'Senior Program Manager, Operations.*?</article>', home, re.S)[0]
    hint = re.search(r'<p class=hint>(.*?)</p>', card)[1]
    assert "Tu referencia está confirmada" in hint and reason_for_referral in hint
    never_below_threshold(hint)
    reason = "Me refirió una persona del equipo de operaciones"
    assert b.post("/disposicion", {**form, "motivo": reason})[0] == 303
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("To Apply",)]
    assert _db(running, "SELECT reason FROM app_decisions WHERE key=?", (key,)) == [(reason,)]
    assert _db(running, "SELECT notes_raw FROM opportunities WHERE key=?", (key,)) == notes_before

    monkeypatch.setattr(app_core, "_today", lambda: "2026-11-30")  # next Sunday's letter
    letter = b.get("/embudo")[2]
    # Bug: the letter listed it under «Postuladas bajo el umbral con referencia», «entre 60 y 74 puntos», whatever
    # the profile's threshold or the role's verdict. The decision keeps no verdict, so the box names both rules.
    box = re.search(r"<h3>Postulaciones que necesitaron una referencia confirmada</h3>(.*?)</div>", letter, re.S)[1]
    assert reason in box and "60" not in box
    assert "por debajo del umbral de postular de tu perfil" in box and "tu perfil la lista como puesto afín" in box


def test_referral_never_skips_hard_disqualifiers(running, monkeypatch):
    _force_recommendation(monkeypatch, "SKIP", 0.0, ["ubicación fuera de tu lista"])
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    _confirm_referral(b, key)
    assert b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar", "motivo": "x"})[0] == 303
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("",)]
    page = b.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2]
    assert "No pasa tu puntaje mínimo" in page and "Postular con referencia" not in page


def test_contactos_map_memory_uses_fingerprints_never_names(running, tmp_path, monkeypatch):
    csv = tmp_path / "Connections.csv"
    csv.write_text("First Name,Last Name,Company,Position,Email Address,URL\n"
                   "Ana,Pérez,Example Co,Operations Director,ana@fictional.example,"
                   "https://www.linkedin.com/in/fictional\n", encoding="utf-8")
    monkeypatch.setattr(linkedin_connections, "CONNECTIONS_PATH", str(csv))
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")

    page = b.get("/contactos")[2]
    assert "Example Co" in page and "Ana Pérez" in page and "Pedir intro" in page

    preview = b.get("/mensaje?k=" + urllib.parse.quote(key, safe="") + "&tipo=referral")[2]
    fp = preview.split('name=huella value="')[1].split('"')[0]
    assert fp == referrals.fingerprint("Ana Pérez", "Example Co")
    assert "Ana" not in fp and "Prez" not in fp
    form = dict(csrf=b.csrf(), k=key, tipo="referral", actual="", desde="", huella=fp)
    b.post("/mensaje/confirmar", {**form, "accion": "sent"})
    b.post("/mensaje/confirmar", {**form, "accion": "confirmed"})
    assert _db(running, "SELECT contact_fp FROM outreach") == [(fp,)]
    assert "Ana" not in str(_db(running, "SELECT * FROM outreach"))

    page = b.get("/contactos")[2]
    assert "te refirió antes" in page and "ya le pediste hoy" in page


def test_followup_is_scoped_to_stage_and_only_opens_a_mail_draft(running):
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", TODAY)
    workflow.transition(key, "Applied", "To Apply", TODAY)
    b = running.browser
    preview = "/mensaje?k=" + urllib.parse.quote(key, safe="") + "&tipo=followup"
    page = b.get(preview)[2]
    assert "Copiar y abrir correo" in page and "mailto:?" in page
    form = dict(csrf=b.csrf(), k=key, tipo="followup", actual="Applied", desde=TODAY, accion="sent")
    workflow.transition(key, "Phone Screen", "Applied", TODAY)
    b.post("/mensaje/confirmar", form)
    assert _db(running, "SELECT * FROM outreach") == []


def test_five_tap_debrief_stage_clock_lesson_and_thank_you(running):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", TODAY)
    workflow.transition(key, "Applied", "To Apply", TODAY)
    assert b.get("/resumen?k=" + urllib.parse.quote(key, safe=""))[0] == 400
    workflow.transition(key, "Phone Screen", "Applied", TODAY)
    page = b.get("/resumen?k=" + urllib.parse.quote(key, safe=""))[2]
    assert page.count('<fieldset>') == 5 and "data-debrief" in page
    form = dict(k=key, actual="Phone Screen", desde=TODAY, mood="Bien", question="Caso práctico",
                weakness="SQL en vivo", next_step="next", days="7")
    assert b.post("/resumen", form)[0] == 403
    form["csrf"] = b.csrf()
    b.post("/resumen", {**form, "days": "bad"})
    assert _db(running, "SELECT * FROM interview_debriefs") == []
    for _ in range(2):
        assert b.post("/resumen", form)[0] == 303
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("Technical",)]
    assert len(_db(running, "SELECT * FROM interview_debriefs")) == 1
    page = b.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2]
    assert "Practica SQL en vivo" in page and ui_text.date("2026-12-02") in page
    assert "Agradecer la entrevista" in page and "24 h" in page
    page = b.get("/mensaje?k=" + urllib.parse.quote(key, safe="") + "&tipo=thanks")[2]
    assert "gracias por la conversación" in page and "¿lo enviaste?" in page
    assert _db(running, "SELECT * FROM outreach") == []


@pytest.fixture
def mac_zone(monkeypatch):
    # The agenda shows a start in this Mac's own zone. The booking is 10:00 in Mexico City, so the
    # test pins a Mac there: a runner on UTC would show 16:00 and fail for the zone, not the app.
    monkeypatch.setenv("TZ", "America/Mexico_City")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_booked_interview_leads_the_role_and_hides_the_score_headline(running, mac_zone):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    k = urllib.parse.quote(key, safe="")
    workflow.decide(key, "To Apply", "2026-11-01")
    workflow.transition(key, "Applied", "To Apply", "2026-11-01")
    workflow.transition(key, "Phone Screen", "Applied", "2026-11-02")
    page = b.get("/vacante?k=" + k)[2]
    assert "Toca un empujón" in page and "<div class=verdict>" not in page and "<p class=verdict-num>" not in page
    assert "Por qué no encaja del todo" in page
    form = dict(csrf=b.csrf(), k=key, ronda="Phone Screen", fecha="2026-11-26", hora="10:00", zona="America/Mexico_City")
    assert b.post("/preparar/agenda", form)[0] == 303
    page = b.get("/vacante?k=" + k)[2]
    assert "Toca un empujón" not in page and "Primera llamada · mañana, 10:00" in page
    assert f'<a class="btn p" href="/preparar?k={k}">Preparar entrevista</a>' in page
    assert "¿Cómo te fue?" not in page
    menu = page[page.index("<details class=stage-menu>"):]
    assert menu.index("Pasé a técnica") < menu.index("</details>")
    home = b.get("/")[2]  # on the home the interview is its «Siguiente paso» card: its hour, prepare or practice
    card = home[home.index("<article class=\"box dcard\" data-card=interview"):].split("</article>")[0]
    assert "Siguiente paso: entrevista con Example Co, mañana, 10:00" in card
    # Approved redesign of the Conversación: the first card holds the screen's one filled button; «Enviar» is outlined.
    assert f'<a class="btn p" href="/preparar?k={k}">Preparar entrevista</a>' in card
    assert f'<a class=btn href="/preparar?k={k}&amp;vista=practicar">Practicar</a>' in card
    screen = home.split("<main")[1].split("</main>")[0]  # the capture sheet is its own surface, with its own button
    assert "Próxima entrevista" not in home and screen.count('class="btn p"') + screen.count("class=p>") == 1  # one place for it
    assert "<span class=plabel>" not in home
    assert workflow.auto_close("2026-12-20") == 0  # 48 days in the stage, booked 24 days ago
    with pytest.MonkeyPatch.context() as mp:  # after its hour, the debrief leads
        mp.setattr(app_core, "_today", lambda: "2026-11-27")
        page = b.get("/vacante?k=" + k)[2]
        home = b.get("/")[2]
    assert f'<a class="btn p" href="/resumen?k={k}">¿Cómo te fue?</a>' in page and "Primera llamada · ayer, 10:00" in page
    assert "Preparar entrevista</a>" not in page
    assert "¿Cómo te fue con Example Co?" in home and f'<a class="btn p" href="/resumen?k={k}">' in home


def test_retro_view_uses_private_synthetic_watch_results(running, tmp_path):
    from pathlib import Path
    rec = Path(retro_watch.REC) / "Example Co"
    rec.mkdir(parents=True)
    (rec / "2026-11-22_screen.txt").write_text("synthetic " * 310)
    (rec / "2026-11-23_technical.txt").write_text("synthetic " * 10)
    (rec / "unknown.txt").write_text("synthetic " * 30)
    evaluated = Path(retro_watch.EVAL)
    evaluated.mkdir()
    (evaluated / "Example Co_2026-11-21_retro.md").write_text("Synthetic evaluation")
    (rec / "2026-11-21_screen.txt").write_text("synthetic " * 310)
    b = running.browser
    assert b.get("/proceso", cookie=False)[0] == 403
    page = b.get("/proceso")[2]
    assert "<summary>Retro pendiente · 1</summary>" in page and "Lista para evaluar" in page
    assert "Muy corta" in page and "Sin fecha" in page
    assert "2026-11-21" not in page
    assert "Senior Program Manager" in page
    assert "synthetic synthetic" not in page
    for old in ("/entrevistas", "/en-curso"):  # old bookmarks land in Proceso
        status, hdrs, _ = b.get(old)
        assert status == 303 and hdrs["Location"] == "/proceso"


def test_sunday_letter_has_weekly_rates_confirmed_referrals_and_discard_reasons(running):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", "2026-11-15")
    outreach.confirm(key, "referral", "", "", today="2026-11-15")
    outreach.confirm(key, "referral", "", "", "confirmed", "2026-11-15")
    workflow.transition(key, "Applied", "To Apply", "2026-11-16")
    workflow.transition(key, "Phone Screen", "Applied", "2026-11-20")
    workflow.transition(key, "Withdrawn", "Phone Screen", "2026-11-21")
    other = _key(running, "Operations Manager")
    workflow.decide(other, "Skipped", "2026-11-20", "nivel")
    page = b.get("/embudo")[2]
    assert "Carta del domingo" in page and ui_text.date("2026-11-22") in page
    assert ui_text.date("2026-11-16") in page and "1 de 1 (100\u00a0%)" in page
    assert "Con referencia confirmada: <b>1 de 1 (100\u00a0%)" in page
    assert "Sin referencia confirmada: <b>sin postulaciones" in page
    assert "nivel: 1" in page and page.count("Una sugerencia:") == 1
    assert "muestra pequeña" in page
    previous = b.get("/embudo?domingo=2026-11-15")[2]
    assert "No hay postulaciones con fecha" in previous
    assert b.get("/embudo?domingo=bad")[0] == 400
    assert b.get("/embudo?domingo=" + urllib.parse.quote('2026-11-22\"><b>unsafe', safe=""))[0] == 400
    assert b.get("/embudo?domingo=2026-11-23")[0] == 400
    assert b.get("/embudo?domingo=2026-11-29")[0] == 400
    assert b.get("/embudo", cookie=False)[0] == 403


# ---- only this Mac, only you ----

def test_nothing_answers_without_the_entry_cookie(running):
    fresh = Browser(running.app.port)

    assert fresh.get("/")[0] == 403
    assert fresh.get("/fuentes")[0] == 403
    assert fresh.post("/apagar", {"csrf": "x"})[0] == 403


def test_the_entry_link_is_single_use_and_expires(running, monkeypatch):
    token = running.app.mint_entry()
    b = Browser(running.app.port)

    assert b.get(f"/entrar?t={token}")[0] == 303
    assert Browser(running.app.port).get(f"/entrar?t={token}")[0] == 403
    token = running.app.mint_entry()
    running.app.entries[token] = 0  # expired
    assert Browser(running.app.port).get(f"/entrar?t={token}")[0] == 403


def test_entry_file_is_private_and_a_shared_dir_is_refused(running, tmp_path):
    path = running.app.entry_path
    assert not os.path.exists(path)  # spent by the fixture's entry
    token = running.app.mint_entry()
    assert oct(os.stat(path).st_mode & 0o777) == "0o600"
    assert open(path).read() == token
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    shared.chmod(0o755)
    with pytest.raises(SystemExit, match="0700"):
        appmod.App(0, str(shared / "entrada")).mint_entry()


def test_other_host_headers_are_refused(running):
    assert running.browser.get("/", host="evil.example:80")[0] == 403


def test_posts_need_the_csrf_token(running):
    k = _key(running, "Senior Program Manager, Operations")

    status, _, _ = running.browser.post("/disposicion", {"k": k, "d": "aplicar"})

    assert status == 403
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [("",)]


def _form_post_origin(referrer_policy, page_origin):
    """The Origin a browser sends on a same-origin form POST from a page served with
    this Referrer-Policy (Fetch, "append a request Origin header"; what Chrome does)."""
    policy = referrer_policy.split(",")[-1].strip().lower()
    return "null" if policy == "no-referrer" else page_origin


def test_same_origin_form_posts_pass_the_origin_check_as_a_browser_sends_them(running, stub_credential_store):
    # 2026-12-01: every POST from Chrome got 403 "Formulario vencido" because the pages'
    # own Referrer-Policy made Chrome send Origin: null, which the allow-list refuses.
    b = running.browser
    origin = f"http://127.0.0.1:{running.app.port}"
    status, hdrs, page = b.get("/fuentes")
    assert status == 200
    csrf = re.search(r'name=csrf value="([^"]+)"', page).group(1)
    sent = _form_post_origin(hdrs["Referrer-Policy"], origin)
    client = json.loads(CLIENT_JSON)
    client["installed"]["padding"] = "x" * 20000   # a real client file is a few KB of JSON
    form = {"csrf": csrf, "texto": json.dumps(client, indent=2)}

    status, hdrs, _ = b.post("/gmail/cliente", form, headers={"Origin": sent})

    assert status == 303 and hdrs["Location"] == "/fuentes"
    assert "job-search-as-a-process.gmail|client_id" in stub_credential_store.items()
    # the protection itself stays: an opaque or foreign origin is still refused
    for bad in ("null", "http://evil.example", f"http://127.0.0.1:{running.app.port + 1}"):
        assert b.post("/gmail/etiqueta", {"csrf": csrf, "label": "x"}, headers={"Origin": bad})[0] == 403


def test_pages_are_self_contained_and_locked_down(running):
    for path in ("/", "/decidir", "/decidir?vista=sin-descripcion", "/proceso", "/historial", "/embudo", "/biblioteca",
                 "/ajustes", "/perfil", "/fuentes"):
        status, hdrs, page = running.browser.get(path)
        assert status == 200, path
        # The tab icons, phone icon and install manifest (ui_base.HEAD_ICONS) are the only links a page may
        # carry, and only to this app's own paths: styles stay inline and nothing loads from another host.
        links = re.findall(r"<link\b[^>]*>", page, re.I)
        assert links, path
        for tag in links:
            rel = re.search(r'\brel="?([^\s">]+)', tag)
            href = re.search(r'\bhref="?([^\s">]+)', tag)
            assert rel and rel.group(1) in ("icon", "apple-touch-icon", "manifest"), (path, tag)
            assert href and href.group(1).startswith("/") and not href.group(1).startswith("//"), (path, tag)
        assert "@import" not in page and not re.search(r'src="?https?:', page)
        assert "default-src 'none'" in hdrs["Content-Security-Policy"]
        assert hdrs["Referrer-Policy"] == "same-origin"


# ---- Hoy ----

def test_decidir_lists_rows_and_decides_in_the_case_beside_them(running, monkeypatch):
    # Approved redesign of Decidir: rows with score, title, company, city, reason and caution; one case beside the
    # list holds the verdict, the criteria with their points, the gate's buttons and the two folds.
    monkeypatch.setattr(app_core, "_today", lambda: TODAY)  # the NUEVA chip compares against the real date
    b = running.browser
    status, _, page = b.get("/decidir?vista=todas")

    assert status == 200
    assert "Customer Service Representative" not in page  # disqualified: never reaches Decidir
    main = page.split("<main")[1].split("</main>")[0]
    listed, case = main.split("<a class=case-dim")
    rows = re.findall(r'<a (class=item|class="item on") href="[^"]+#caso" data-row><span class="score (\w)">'
                      r'<span class=visually-hidden>(\w+) </span>(\d+)</span><span class=item-main><span class=item-t>'
                      r'<span>([^<]+)</span>(.*?)</span><span class=item-s>(.*?)</span></span></a>', listed)
    assert [(mark, tint, verdict, title, rest) for mark, tint, verdict, _, title, _, rest in rows] == [
        ('class="item on"', "a", "Postular", "Senior Program Manager, Operations",
         "<span>Example Co · Remote - US</span><span>Encaja por título y nivel.</span><span class=ojo>Ojo: geografía.</span>"),
        ("class=item", "c", "Considerar", "Operations Manager",
         "<span>SampleCorp · Mexico City; Remote, Mexico</span><span>Encaja por geografía y sueldo.</span>"
         "<span class=ojo>Ojo: habilidades.</span>")]
    assert all("Nueva" not in chips for *_, chips, _ in rows)
    # a row decides nothing: no button, no criteria and no reason in the list
    assert "<button" not in listed and "class=bar>" not in listed and "name=razon" not in listed
    # with no choice the first row's case stands beside the list, with nothing to close
    assert '<div class="decide has-case">' in main and "<h2 id=caso-t>Senior Program Manager, Operations</h2>" in case
    assert "data-close-case" not in case and f"<p class=verdict-num>{rows[0][3]}</p>" in case
    points = re.findall(r'<span>([^<]+)</span><div class=bar><i[^>]*></i></div><span class="num[^"]*">(\d+) de (\d+)</span>', case)
    assert [(label, int(most)) for label, _, most in points] == [
        (ui_base.DIM_ES[k], round(triage.DIM_MAX[k])) for k in triage.DIMENSIONS]
    assert sum(int(got) for _, got, _ in points) == int(rows[0][3])  # no adjustments on this role: its criteria add up to its score
    assert "Bolsa oficial" in case and "class=deck-notice" in case and "name=razon" not in case and "Abrir la vacante completa" in case
    assert "<summary>Descripción del puesto</summary><pre>Example Co builds SaaS" in case
    assert "<summary>Referencias y seguimiento</summary>" in case
    # at the threshold the gate offers Postular, so asking for a referral waits in that fold
    first = urllib.parse.quote(_key(running, "Senior Program Manager, Operations"), safe="")
    assert case.count("Pedir referencia") == 1
    assert f'<p><a class=btn href="/mensaje?k={first}&amp;tipo=referral">Pedir referencia</a></p>' in case
    # the one filled button of the screen is the case's Postular; only the APPLY role's case offers it
    assert page.count("value=aplicar") == 1 and main.count("class=p>") + main.count('class="btn p"') == 1
    assert 'name=volver value="/decidir?vista=todas"' in case
    k = _key(running, "Operations Manager")
    main = b.get("/decidir?vista=todas&caso=" + urllib.parse.quote(k, safe=""))[2].split("<main")[1].split("</main>")[0]
    listed, case = main.split("<a class=case-dim")
    # a chosen row is marked as the current one and its case can be closed (a sheet on the phone)
    assert '<div class="decide has-case open">' in main and 'class="item on"' not in listed
    assert listed.count("class=item aria-current=true") == 1 and "<h2 id=caso-t>Operations Manager</h2>" in case
    assert 'href="/decidir?vista=todas" data-close-case>Cerrar</a>' in case
    assert "value=aplicar" not in case and "Necesitas una referencia confirmada para postular" in case


def test_decidir_deals_new_roles_as_cards_and_todas_ends_calmly(running, monkeypatch):
    b = running.browser
    page = b.get("/decidir")[2]  # Nuevas by default: the deck (tests/test_deck.py)
    n = int(re.search(r"Nuevas <span class=n>(\d+)</span></a>", page).group(1))
    assert n > 0 and 'aria-current=page href="/decidir?vista=nuevas">Nuevas' in page
    assert page.count("<article class=deck-card") == n and "Nueva</span>" not in page
    monkeypatch.setattr(app_core, "_today", lambda: "2026-12-30")  # a month later nothing is new
    page = b.get("/decidir")[2]
    assert "Nuevas <span class=n>0</span></a>" in page and "No hay nuevas desde ayer. Lo demás puede esperar." in page
    assert " data-row>" not in page
    page = b.get("/decidir?vista=todas")[2]
    assert "Llegaste al final. Por hoy, deja que avance." in page and " data-row>" in page


def test_a_consider_case_asks_for_a_referral(running, monkeypatch):
    _force_recommendation(monkeypatch, "CONSIDER", 68.0)
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    k = urllib.parse.quote(key, safe="")

    def case():
        return b.get(f"/decidir?vista=todas&caso={k}")[2].split("<section class=case id=caso")[1].split("</main>")[0]
    asking = case()
    assert f'<a class="btn p" href="/mensaje?k={k}&amp;tipo=referral">Pedir referencia</a>' in asking
    # the gate's button is the one ask; the fold under it does not repeat it
    assert asking.count("Pedir referencia") == 1
    assert "value=aplicar" not in asking and "name=motivo" not in asking and "value=despues" in asking
    _confirm_referral(b, key)
    confirmed = case()
    assert "name=motivo" in confirmed and "value=aplicar class=p>Postular con referencia" in confirmed


def test_decidir_queue_shows_all_eligible_roles_in_score_order_your_failing_ones_last(monkeypatch):
    rows = [{"key": str(n), "jd_path": "synthetic.md", "captured": False,
             "score": n, "rec": "APPLY" if n % 2 else "CONSIDER"} for n in range(40)]
    rows += [{"key": "skip", "jd_path": "synthetic.md", "captured": False,
              "score": 100, "rec": "SKIP"},
             {"key": "sent", "jd_path": "synthetic.md", "captured": True,
              "score": 0, "rec": "SKIP"},
             {"key": "needs", "jd_path": "", "captured": False}]
    monkeypatch.setattr(app_core, "undispositioned", lambda targets: rows)
    monkeypatch.setattr(app_core, "score_row", lambda row, profiles, **memo:
                        ("", {"final_score": row["score"], "recommendation": row["rec"]}))
    queued, needs = app_core.queues([])
    assert [r["key"] for r in queued] == [str(n) for n in reversed(range(40))] + ["sent"]
    assert [r["key"] for r in needs] == ["needs"]


def test_home_is_a_conversation_with_one_sentence_and_no_pending_counters(running):
    page = running.browser.get("/")[2]
    # one status sentence leads; the screen's name stays for a screen reader
    assert "<h1 class=visually-hidden>Conversación</h1>" in page and page.count("<p class=voice>") == 1
    assert "<p class=voice>Semana tranquila por ahora: todavía no hay postulaciones nuevas.</p>" in page
    # Vision and the approved plan «Hunter como usuario»: no list of pending items, no counter, no streak; what Hunter
    # asks comes as decision cards, at most three at a time (here the one role over the threshold and the search reminder)
    assert "<span class=plabel>" not in page and "<b class=pval>" not in page and "Encontró vacantes nuevas" not in page
    assert "racha" not in page.lower() and page.count("data-card=") == 2
    assert "¿Postulas a Senior Program Manager, Operations en Example Co?" in page
    assert "Aquí aparecerá cuántas de tus postulaciones llegan a primera llamada." in page and "Buscar ahora" not in page
    assert "Llegan a primera llamada" in page


def test_home_sentence_figure_and_sunday_letter(running, monkeypatch):
    b = running.browser
    keys = [k for k, in _db(running, "SELECT key FROM opportunities WHERE status='' ORDER BY key")][:3]
    for k in keys:
        workflow.decide(k, "To Apply", "2026-11-17")
        workflow.transition(k, "Applied", "To Apply", "2026-11-18")
    workflow.transition(keys[0], "Phone Screen", "Applied", "2026-11-20")
    monkeypatch.setattr(app_core, "_today", lambda: "2026-11-21")  # a Saturday
    page = b.get("/")[2]
    assert "<p class=voice>Vas bien. Esta semana mandaste 3 postulaciones y te llamaron de 1 empresa.</p>" in page
    # Approved redesign: the figure stands in the panel beside the conversation, never in the conversation itself.
    chat, panel = page.split("<aside class=panel")
    assert "primera llamada" not in chat and "class=weeks" not in chat
    assert "<p class=datum-num>1 de 3 (33\u00a0%)</p>" in panel
    weeks = panel.split("<div class=weeks")[1].split("</div>")[0]
    # eight weeks ending with this one (Monday 16 nov): each column carries its count, its filled part the calls
    assert weeks.count("<span") == 8 and weeks.count("<b>") == 1
    assert 'aria-label="Por semana en que postulaste, últimas 8 semanas. 16 nov: 3, 1 con primera llamada."' in weeks
    assert '<span style="height:100%" title="Semana del 16 nov: 1 de 3"><b>3</b><i style="height:33%"></i></span>' in weeks
    axis = panel.split("<div class=weeks-axis aria-hidden=true>")[1].split("</div>")[0]
    assert re.findall(r"<span>(\d+)<em>(\w*)</em></span>", axis) == [
        ("28", "sep"), ("5", "oct"), ("12", ""), ("19", ""), ("26", ""), ("2", "nov"), ("9", ""), ("16", "")]
    assert "<p class=legend><span><i></i>Postulaciones</span><span><i class=on></i>Con primera llamada</span></p>" in panel
    # under the chart, the count by stage and the rate by type of role, as rows
    stages = re.findall(r"<div class=stage-row><span>(\w+)</span><span class=bar><i [^>]*></i></span><span class=num>(\d+)</span></div>", panel)
    assert stages == [("Aplicadas", "2"), ("Entrevistas", "1"), ("Ofertas", "0"), ("Cerradas", "0")]
    assert "<div class=lane-row><span>Otros puestos</span><span class=num>1 de 3 (33\u00a0%)</span></div>" in panel
    assert (panel.index("Llegan a primera llamada") < panel.index("Dónde está cada una")
            < panel.index("Llegan a primera llamada por tipo de puesto"))
    assert "Carta del domingo" not in page and "href=/embudo" in panel
    monkeypatch.setattr(app_core, "_today", lambda: "2026-11-22")
    page = b.get("/")[2]
    assert "Carta del domingo" in page and "Esta semana mandaste 3 postulaciones" in page


def test_screen_by_week_cohorts():
    hist = [{"key": "a", "status": "Applied", "snapshot_date": "2026-11-16"},
            {"key": "a", "status": "Phone Screen", "snapshot_date": "2026-11-19"},
            {"key": "b", "status": "Applied", "snapshot_date": "2026-11-26"},
            {"key": "c", "status": "Applied", "snapshot_date": "2026-08-01"}]  # older than 8 weeks
    weeks = funnel_metrics.screen_by_week([{"key": "b", "status": "Technical"}], hist, "2026-12-01")
    assert len(weeks) == 8 and str(weeks[-1][0]) == "2026-11-30"
    assert [(str(m), n, s) for m, n, s in weeks if n] == [("2026-11-16", 1, 1), ("2026-11-23", 1, 1)]


def test_five_phone_tabs(running):
    page = running.browser.get("/")[2]
    assert "Buscar ahora" not in page
    nav = page.split('<nav class=mobile-tabs aria-label=Pestañas>')[1].split('</nav>')[0]
    assert nav.count('<a ') == 5
    assert all(x in nav for x in ("Conversación", "Proceso", "Historial", "Biblioteca"))
    assert nav.count("<svg ") == 5  # icons over the bottom bar's labels
    top = page.split("<header class=topbar>")[1].split("</header>")[0]
    assert f'<span class=logo>{ui_base.BRAND_MARK}Hunter</span>' in top  # the mark in the top bar
    assert "Buscar ahora" in running.browser.get("/fuentes")[2]


def test_navigation_is_four_moments_the_copilot_a_sheet_and_ajustes(running):
    b = running.browser
    page = b.get("/")[2]
    side = page.split("<nav class=side aria-label=Principal>")[1].split("</nav>")[0]
    top = page.split("<header class=topbar>")[1].split("</header>")[0]
    # 7 links on the sidebar: the five tabs, ＋ and Ajustes; no utility bar, no Apagar in sight
    assert side.count("<a ") == 7 and top.count("<a ") == 2
    assert "class=utility" not in page and "/apagar" not in page
    assert 'href=/capturar data-sheet=mandar' in side and "href=/ajustes" in side
    assert "<dialog id=mandar class=sheet" in page and "name=texto required" in page.split("<dialog")[1]
    assert "<dialog" not in b.get("/capturar")[2]  # the page itself is the form
    # every old screen still answers, highlighted under its moment
    for path, section in (("/embudo", "/historial"), ("/decidir", "/proceso"), ("/banco", "/biblioteca"), ("/contactos", "/biblioteca"),
                          ("/documentos", "/biblioteca"), ("/perfil", "/ajustes"), ("/fuentes", "/ajustes")):
        page = b.get(path)[2]
        assert f'aria-current=page href="{section}"' in page or f"aria-current=page href={section}" in page, path
    # a moment's views hang under it in the sidebar; the phone, which has no sidebar, gets them as tabs
    banco = b.get("/banco")[2]
    # the library's views carry their counts beside the names, as Proceso's do (intent: the shelves' sidebar keeps its counts)
    assert re.search(r'<div class=views><a aria-current=page href="/banco">Historias(?:<span class=n>\d+</span>)?</a>'
                     r'<a href="/documentos">Documentos(?:<span class=n>\d+</span>)?</a>'
                     r'<a href="/contactos">Contactos(?:<span class=n>\d+</span>)?</a></div>',
                     banco.split("<nav class=side aria-label=Principal>")[1].split("</nav>")[0])
    assert re.search(r'<nav class="segmented views" aria-label="Biblioteca"><a href="/banco" aria-current=page>Historias(?: <span class=n>\d+</span>)?</a>', banco)
    assert '<nav class="segmented views" aria-label="Proceso">' in b.get("/decidir")[2]
    assert ('<nav class="segmented views" aria-label="Historial"><a href="/historial" aria-current=page>Historial</a>'
            '<a href="/embudo">Tu semana</a></nav>') in b.get("/historial")[2]  # the first view tabs its own page too
    status, hdrs, _ = b.get("/por-completar")
    assert status == 303 and hdrs["Location"] == "/decidir?vista=sin-descripcion"
    assert 'href="/decidir?vista=sin-descripcion">Sin descripción <span class=n>3</span></a>' in b.get("/decidir")[2]
    ajustes = b.get("/ajustes")[2]
    assert "<summary>Apagar Hunter</summary>" in ajustes and "action=/apagar" in ajustes


def test_apagar_tells_the_mac_how_to_come_back_because_the_window_only_shows_the_page(running, monkeypatch):
    """The window never restarts the server, so the shut-down page says to quit and reopen."""
    a = running.app
    monkeypatch.setattr(a, "shutdown_soon", lambda: None)
    b = Browser(a.port)
    b.cookie = f"{a.cookie}={a.new_session(via='mac')}"
    status, _, page = b.post("/apagar", {"csrf": a.sessions[b.cookie.split('=')[1]]["csrf"]})
    assert status == 200 and "Cmd+Q" in page and "abre Hunter otra vez" in page
    assert "Cmd+Q" in b.get("/ajustes")[2]


def test_apagar_lives_only_on_the_mac(running):
    a = running.app
    phone_sid = a.new_session(via="phone")
    b = Browser(a.port)
    b.cookie = f"{a.cookie}={phone_sid}"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(phone, "allowed_hosts", lambda cfg, port: {f"127.0.0.1:{port}"})
        page = b.get("/ajustes")[2]
        assert "Apagar" not in page and "/apagar" not in page
        assert b.post("/apagar", {"csrf": a.sessions[phone_sid]["csrf"]})[0] == 403
    assert a.sessions  # still serving


def _contrast(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _mix(a, b, share):
    """sRGB mix of two #rrggbb colours, `share` of the first (what color-mix(in srgb, a share, b) draws)."""
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * share + int(b[i:i + 2], 16) * (1 - share)):02x}" for i in (1, 3, 5))


def _fill(selector):
    """(first token, its share, second token or None for transparent) of the color-mix in INTERACTION_CSS's rule."""
    start = ui_base.INTERACTION_CSS.index(selector)
    rule = ui_base.INTERACTION_CSS[start:ui_base.INTERACTION_CSS.index("}", start)]  # this rule only, never the next one's mix
    m = re.search(r"color-mix\(in srgb,var\(--([\w-]+)\) (\d+)%,(?:var\(--([\w-]+)\)|transparent)\)", rule)
    return m.group(1), int(m.group(2)) / 100, m.group(3)


def _tokens(css):
    return {k: v if len(v) == 7 else "#" + "".join(c * 2 for c in v[1:])
            for k, v in re.findall(r"--([\w-]+):(#[0-9a-f]{6}|#[0-9a-f]{3})\b", css)}


def test_base_accessibility_contrast_type_and_landmarks(running):
    light, dark = re.findall(r":root\{([^}]*)\}", ui_base.CSS)[:2]
    for block in (light, dark):
        t = {**_tokens(light), **_tokens(block)}
        for fg, bg in (("on-apply", "apply"), ("on-consider", "consider"), ("muted", "bg"), ("muted", "card"),
                       ("apply", "card"), ("apply", "bg"), ("consider", "card"), ("consider", "bg"), ("err", "card"), ("err", "bg"),
                       ("fg", "bg"), ("fg", "raised"), ("muted", "raised"), ("bar", "raised")):
            assert _contrast(t[fg], t[bg]) >= 4.5, (fg, bg)
        # the design base's surfaces: the sunken sidebar, the neutral and the green chip, and the two quiet notes
        for fg, bg in (("fg", "sunken"), ("muted", "sunken"), ("bar", "sunken"), ("fg", "chip"), ("muted", "chip"),
                       ("bar", "chip"), ("consider-ink", "consider-soft"), ("fg", "consider-soft"),
                       ("err-ink", "err-soft"), ("fg", "err-soft")):
            assert _contrast(t[fg], t[bg]) >= 4.5, (fg, bg)
        # control borders and the chart's whole columns (--field) reach 3:1 against the panel and the page
        assert _contrast(t["field"], t["card"]) >= 3 and _contrast(t["field"], t["bg"]) >= 3
        # the focus ring is the green --bar (WCAG 1.4.11, 3:1) on each surface a control sits on
        for bg in ("card", "bg", "sunken", "chip"):
            assert _contrast(t["bar"], t[bg]) >= 3, ("focus ring", bg)
        # a press fills a control flat; its label keeps 4.5:1 on the hover and pressed fill, whose mixes are read from
        # INTERACTION_CSS itself
        for selector, ink, surfaces in ((".btn.t:hover,", "bar", ("chip",)), (".btn.t:active,", "bar", ("chip",)),
                                        (".btn.p:hover,", "on-apply", ("apply",)), (".btn.p:active,", "on-apply", ("apply",)),
                                        (".btn:not(.p):not(.t):hover,", "fg", ("card", "bg")),
                                        (".btn:not(.p):not(.t):active,", "fg", ("card", "bg"))):
            top, share, other = _fill(selector)
            for surface in surfaces:  # a share of ink over transparent is that share over the surface beneath
                fill = _mix(t[top], t[other or surface], share)
                assert _contrast(t[ink], fill) >= 4.5, (selector, surface)
        # selected text: the page's ink on the selection
        top, share, other = _fill("::selection{background:")
        assert _contrast(t["fg"], _mix(t[top], t[other], share)) >= 4.5
    # The dark theme's ladder is its own: the empty track reads as a step off the card (audit sis07).
    dark_tokens = _tokens(dark)
    assert _contrast(dark_tokens["track"], dark_tokens["card"]) >= 1.6
    for css in (ui_base.CSS, prep_ui.FOCUS_CSS):  # interview mode adds its own sheet
        assert not re.search(r"font[^;{}]*\b\d+px", css) and "color:#fff" not in css
        assert not re.search(r"(?<![\w-])color:var\(--faint\)", css)  # the third ink draws marks, never words
    sizes = [float(x) for x in re.findall(r"font(?:-size)?:[^;{}]*?([\d.]+)rem", ui_base.CSS)]
    assert min(sizes) >= 0.8125  # 13 px at the default 16 px root
    page = running.browser.get("/decidir?vista=todas")[2]
    body = page.split("<body>", 1)[1]
    assert body.startswith("<a class=skip href=#contenido>Saltar al contenido</a>") and "<main id=contenido" in body
    assert page.count('aria-current=page href="/proceso"') == 2  # the sidebar and the phone tabs
    names = re.findall(r'<nav[^>]*aria-label=("[^"]+"|\w+)', page)
    assert len(names) == len(set(names)) == 5  # Principal, Proceso, Vistas de Decidir, Agrupar por, Pestañas
    assert page.count(" data-row>") == page.count("<span class=item-t>") > 0 and page.count("<h2 id=caso-t>") == 1


def test_every_screen_carries_the_hunter_name(running):
    page = running.browser.get("/")[2]
    assert "— Hunter</title>" in page and f"<div class=logo>{ui_base.BRAND_MARK}Hunter</div>" in page
    assert "★ Mandar a Hunter" in running.browser.get("/capturar")[2]


def test_four_decisions_same_day_survive_page_reloads(running):
    b = running.browser
    keys = [r[0] for r in _db(running, "SELECT key FROM opportunities WHERE status='' LIMIT 4")]
    assert len(keys) == 4
    token = b.csrf()
    for k in keys:
        assert b.post("/disposicion", {"csrf": token, "k": k, "d": "descartar"})[0] == 303
        b.get("/decidir")
    for k in keys:
        assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [("Skipped",)]
    assert _db(running, "SELECT COUNT(*) FROM app_decisions WHERE day=?", (TODAY,)) == [(4,)]


def test_missing_jd_expires_after_five_days_without_a_manual_decision(running, monkeypatch):
    monkeypatch.setattr(app_core, "_today", lambda: "2026-11-30")
    k = "https://www.linkedin.com/jobs/view/4100000004/"
    assert k not in running.browser.get("/decidir?vista=sin-descripcion")[2]
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [("Expired",)]
    assert _db(running, "SELECT COUNT(*) FROM app_decisions") == [(0,)]


def test_connections_on_hoy_and_vacante_including_missing_jd(running):
    from pathlib import Path
    from tooling import linkedin_connections as lc

    Path(lc.CONNECTIONS_PATH).write_text(
        "Notes:\nSynthetic contacts only\n\nFirst Name,Last Name,Company,Position\n"
        "Fictional,Alpha,Example Co,Senior Program Manager\n"
        "Fictional,Beta,SampleCorp,Engineer\n", encoding="utf-8")
    b = running.browser
    k = _key(running, "Senior Program Manager, Operations")
    page = b.get("/decidir")[2]  # the short card names who you know; the case has the suggested ask
    assert "Conoces a 1 · Fictional Alpha (Senior Program Manager)" in page
    page = b.get("/decidir?vista=todas&caso=" + urllib.parse.quote(k, safe=""))[2]
    assert "Fictional Alpha" in page and "Senior Program Manager</li>" in page
    assert "referir o poner en contacto" in page
    page = b.get("/vacante?k=" + urllib.parse.quote(k, safe=""))[2]
    assert "Fictional Alpha" in page and "Contacto en la empresa" in page
    missing = "https://www.linkedin.com/jobs/view/4100000004/"
    row = app_core.find_row(missing, running.targets)
    Path(lc.CONNECTIONS_PATH).write_text(
        "First Name,Last Name,Company,Position\n"
        f"Fictional,MissingJD,{row['company']},Engineer\n", encoding="utf-8")
    page = b.get("/vacante?k=" + urllib.parse.quote(missing, safe=""))[2]
    assert "Fictional MissingJD" in page and "sin descripción todavía" in page
    page = b.get("/fuentes")[2]
    assert "1 conexiones disponibles" in page and "Elegir Connections.csv…" in page
    Path(lc.CONNECTIONS_PATH).write_text("invalid export", encoding="utf-8")
    assert "No pude leer Connections.csv" in b.get("/fuentes")[2]


def test_aplicar_writes_the_disposition_and_the_decision_log(running):
    b = running.browser
    k = _key(running, "Senior Program Manager, Operations")

    status, hdrs, _ = b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": "aplicar", "volver": "/"})

    assert status == 303 and hdrs["Location"].startswith("/vacante?k=")
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [("To Apply",)]
    page = b.get("/")[2]
    assert "Postular: Example Co" in page  # flash
    assert "¿Postulas a Senior Program Manager, Operations" not in page  # decided: the home asks next whether it went out
    assert "¿Enviaste tu postulación a Senior Program Manager, Operations en Example Co?" in page
    folder = running.opps / "Example-Co_Senior-Program-Manager-Operations"
    assert "To Apply — decidido en la app" in (folder / "README.md").read_text(encoding="utf-8")


def test_application_confirmation_and_one_tap_stages(running, monkeypatch):
    monkeypatch.setattr(app_core, "_today", lambda: TODAY)
    b = running.browser
    k = _key(running, "Senior Program Manager, Operations")
    b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": "aplicar"})
    page = b.get("/vacante?k=" + urllib.parse.quote(k, safe=""))[2]
    assert "Postular en 3 pasos" in page and "Listo, abrir la vacante" in page
    page = b.get("/vacante?k=" + urllib.parse.quote(k, safe="") + "&paso=3")[2]
    assert "Confírmala" in page and "Todavía no" in page
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [("To Apply",)]
    before = _db(running, "SELECT date_added FROM opportunities WHERE key=?", (k,))
    for current, nxt in [("To Apply", "Applied"), ("Applied", "Phone Screen"),
                         ("Phone Screen", "Technical"), ("Technical", "Onsite"),
                         ("Onsite", "Offer"), ("Offer", "Withdrawn")]:
        assert b.post("/etapa", {"csrf": b.csrf(), "k": k, "actual": current, "etapa": nxt})[0] == 303
        assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [(nxt,)]
    assert _db(running, "SELECT date_added FROM opportunities WHERE key=?", (k,)) == before
    assert "Cerrada" in b.get("/proceso")[2]


def test_lists_hold_only_live_roles_and_counts_agree(running):
    b = running.browser
    keys = [k for k, in _db(running, "SELECT key FROM opportunities ORDER BY key")]
    live, gone, snoozed = keys[0], keys[1], keys[2]
    for k in (live, gone):
        workflow.decide(k, "To Apply", "2026-10-01")
        workflow.transition(k, "Applied", "To Apply", "2026-10-02")
    workflow.decide(snoozed, "Hold", TODAY)
    for k in (live, gone):
        row = app_core.find_row(k, running.targets)
        applications.prepare(row, {"cv_variant": "Program-Regulated", "profile": "test", "lane": "x"}, TODAY)
    assert workflow.auto_close(TODAY) == 2  # 54 silent days: both closed by the app
    with sqlite3.connect(running.db) as con:  # bring one back as a live application, by hand
        con.execute("UPDATE opportunities SET status='Applied' WHERE key=?", (live,))
        con.execute("INSERT INTO status_history(key,company,title,status,score,snapshot_date,run_id) "
                    "SELECT key,company,title,'Applied',score,?,NULL FROM opportunities WHERE key=?", (TODAY, live))
    page = b.get("/proceso")[2]
    folded = page[page.index("<summary>Cerradas · 1</summary>"):]
    assert f'/vacante?k={urllib.parse.quote(gone, safe="")}"' in folded and "Cerrada por silencio" in folded
    assert "<h2>En pausa</h2>" in page
    assert page.count("<div class=paso-role>") == 2  # the live application and the paused role; the closed one stays folded
    docs = b.get("/documentos")[2]
    assert docs.count("<div class=box><h3>") == 1 and "<summary>Cerradas · 1</summary>" in docs
    home = b.get("/")[2]
    # the hand-made re-entry counts; the app's own two closings are not news
    assert "Cerrada por silencio" not in home and "Esta semana mandaste 1 postulación." in home


def test_stages_require_csrf_and_reject_stale_forms(running, monkeypatch):
    monkeypatch.setattr(app_core, "_today", lambda: TODAY)
    b = running.browser
    k = _key(running, "Senior Program Manager, Operations")
    b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": "aplicar"})
    form = {"k": k, "actual": "To Apply", "etapa": "Applied"}
    assert b.post("/etapa", form)[0] == 403
    b.post("/etapa", {**form, "csrf": b.csrf()})
    b.post("/etapa", {"csrf": b.csrf(), "k": k, "actual": "To Apply", "etapa": "Phone Screen"})
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [("Applied",)]


@pytest.mark.parametrize("code,status", [("despues", "Hold"), ("descartar", "Skipped")])
def test_mas_tarde_and_descartar(running, code, status):
    b = running.browser
    k = _key(running, "Operations Manager")

    b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": code})

    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [(status,)]


def test_postular_prepares_a_private_packet_and_opens_only_the_official_page(running):
    from pathlib import Path
    from tooling import applications
    b = running.browser
    k = _key(running, "Senior Program Manager, Operations")
    variants = Path(applications.VARIANTS_DIR)
    variants.mkdir()
    (variants / "Program-Regulated.pdf").write_bytes(b"%PDF-synthetic-only")
    token = b.csrf()
    assert b.post("/postulacion", {"k": k})[0] == 403
    assert Browser(running.app.port).get("/postulacion/archivo?k=" + urllib.parse.quote(k, safe=""))[0] == 403
    b.post("/disposicion", {"csrf": token, "k": k, "d": "aplicar"})
    r = app_core.find_row(k, running.targets)
    folder, manifest = applications.packet(r)
    assert folder.is_relative_to(running.opps)
    assert manifest["variant"] == "Program-Regulated"
    page = b.get("/vacante?k=" + urllib.parse.quote(k, safe=""))[2]
    assert "Descargar CV" in page and "Listo, abrir la vacante" in page
    assert "value=Applied" not in page
    page = b.get("/vacante?k=" + urllib.parse.quote(k, safe="") + "&paso=2")[2]
    assert "Abrir página oficial" in page and "Hunter nunca envía por ti" in page
    assert "value=Applied" not in page
    assert 'href="https://job-boards.greenhouse.io/exampleco/jobs/4001001" target=_blank rel="noopener noreferrer"' in page
    url = "/postulacion/archivo?k=" + urllib.parse.quote(k, safe="")
    status, headers, cv = b.get(url + "&tipo=cv")
    assert status == 200 and cv == "%PDF-synthetic-only"
    assert headers["Content-Disposition"] == 'attachment; filename="CV.pdf"'
    assert "Borrador desde plantilla" in b.get(url + "&tipo=nota")[2]
    assert b.get(url + "&tipo=../../outside")[0] == 404
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [("To Apply",)]
    assert running.calls == []


def test_missing_variant_does_not_copy_another_cv(running):
    from pathlib import Path
    from tooling import applications
    variants = Path(applications.VARIANTS_DIR)
    variants.mkdir()
    (variants / "Data-GTM.pdf").write_text("Synthetic, wrong variant")
    b = running.browser
    k = _key(running, "Senior Program Manager, Operations")
    b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": "aplicar"})
    page = b.get("/vacante?k=" + urllib.parse.quote(k, safe=""))[2]
    assert "Falta tu CV para este tipo de puesto" in page
    assert "Descargar CV" not in page and "Descargar nota por completar" in page
    assert b.get("/postulacion/archivo?k=" + urllib.parse.quote(k, safe="") + "&tipo=cv")[0] == 404


# ---- Por completar ----

def test_por_completar_links_to_linkedin_and_scores_a_pasted_jd(running):
    b = running.browser
    page = b.get("/decidir?vista=sin-descripcion")[2]
    k = "https://www.linkedin.com/jobs/view/4100000004/"
    assert "Program Manager, Marketplace" in page
    assert ('href="https://www.linkedin.com/jobs/view/4100000004/" target=_blank '
            'rel="noopener noreferrer">Abrir en LinkedIn') in page

    status, _, _ = b.post("/pegar", {"csrf": b.csrf(), "k": k, "jd": "too short"})
    assert status == 303 and "muy corta" in b.get("/decidir?vista=sin-descripcion")[2]

    jd = ("We are hiring a Program Manager for our SaaS marketplace. Senior role leading continuous "
          "improvement, SQL, Python and stakeholder management. Mexico City, hybrid.")
    status, hdrs, _ = b.post("/pegar", {"csrf": b.csrf(), "k": k, "jd": jd})

    assert status == 303 and hdrs["Location"] == "/vacante?k=" + urllib.parse.quote(k, safe="")
    page = b.get(hdrs["Location"])[2]
    assert "Calificada por reglas:" in page and "Reglas por palabras clave" in page and "stakeholder management" in page
    folder = running.opps / "Fictional-Startup_Program-Manager-Marketplace"
    text = (folder / "JD.md").read_text(encoding="utf-8")
    assert "- **Source:** linkedin (board `alert`, id `4100000004`)" in text and jd in text
    rec, score = _db(running, "SELECT rec, score FROM opportunities WHERE key=?", (k,))[0]
    assert rec in ("APPLY", "CONSIDER", "SKIP") and score is not None
    assert _db(running, "SELECT url FROM scores WHERE url=?", (k,)) == [(k,)]
    assert "Program Manager, Marketplace" not in b.get("/decidir?vista=sin-descripcion")[2]
    assert running.calls == []  # scoring a paste fetches nothing


def test_descartar_sin_leer_from_por_completar(running):
    b = running.browser
    k = "https://www.linkedin.com/jobs/view/4100000005/"
    assert "formaction=/disposicion" in b.get("/decidir?vista=sin-descripcion")[2]

    b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": "descartar", "jd": "", "volver": "/decidir?vista=sin-descripcion"})

    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (k,)) == [("Skipped",)]


# ---- Vacante ----

def test_vacante_shows_breakdown_cv_variant_jd_and_log(running):
    k = _key(running, "Senior Program Manager, Operations")

    page = running.browser.get("/vacante?k=" + urllib.parse.quote(k, safe=""))[2]

    assert "Reglas por palabras clave" in page and 'data-label="Criterio">Título</td>' in page
    assert "Revisar documentos y copias enviadas" in page
    assert "Lead continuous improvement across operations" in page
    assert "Descubierta" in page  # decision log
    assert 'href="https://job-boards.greenhouse.io/exampleco/jobs/4001001"' in page


def test_a_roles_page_opens_with_the_verdict_header_of_its_case_until_it_is_sent(running):
    # Approved redesign: the vacancy page carries the same verdict header and criteria as the Decidir detail.
    # An applied role keeps its stage first and its score out of the headline (the rule the interview test pins).
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    k = urllib.parse.quote(key, safe="")

    def header(page):  # from the score to the last criterion
        return re.search(r'<div class=verdict>.*?<div class=criteria>(?:<span>[^<]+</span><div class=bar><i[^>]*></i></div>'
                         r'<span class="num[^"]*">\d+ de \d+</span>)+</div>', page, re.S).group(0)
    case = header(b.get(f"/decidir?vista=todas&caso={k}")[2])
    assert case.startswith('<div class=verdict><p class=verdict-num>85</p><span class="chip is-ok">Postular</span>'
                           "<span class=hint>de 100 · por reglas</span></div><div class=ruler ")
    assert case.count(" de ") == 1 + 6  # the ruler's name and six criteria
    page = b.get("/vacante?k=" + k)[2]
    assert header(page) == case and page.index("<div class=verdict>") < page.index("<h2>Siguiente paso</h2>")
    workflow.decide(key, "To Apply", "2026-11-24")
    assert header(b.get("/vacante?k=" + k)[2]) == case  # while the application is being prepared too
    workflow.transition(key, "Applied", "To Apply", "2026-11-24")
    page = b.get("/vacante?k=" + k)[2]
    assert "<div class=verdict>" not in page and "class=ruler" not in page and "<h2>Siguiente paso</h2>" in page
    assert '<td data-label="Puntos">25 de 25</td>' in page  # its criteria wait under «Reglas por palabras clave»


# ---- Mi perfil ----

def test_perfil_saves_the_form_and_keeps_a_backup(running):
    b = running.browser
    page = b.get("/perfil")[2]
    assert "program manager: 25" in page
    form = dict(re.findall(r'<input name=(\w+) value="([^"]*)"', page))
    form.update({k: v for k, v in re.findall(r"<textarea name=(\w+) class=\"[^\"]*\">([^<]*)</textarea>", page)})
    form.update({"csrf": b.csrf("/perfil"), "p": "test.yaml",
                 "titles": "program manager: 25\nchief of staff: 18"})

    status, _, _ = b.post("/perfil", form)

    assert status == 303
    saved = yaml.safe_load((running.profiles / "test.yaml").read_text(encoding="utf-8"))
    assert saved["aim"]["title_points"] == {"program manager": 25, "chief of staff": 18}
    assert saved["lanes"] == make_profile()["lanes"]  # untouched keys survive
    assert saved["skills"]["keywords"] == make_profile()["skills"]["keywords"]
    assert len(list((running.profiles / ".backups").iterdir())) == 1


def test_perfil_rejects_a_bad_line_and_changes_nothing(running):
    b = running.browser
    before = (running.profiles / "test.yaml").read_text(encoding="utf-8")

    b.post("/perfil", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "titles": "program manager"})

    assert "frase: puntos" in b.get("/perfil")[2]
    assert (running.profiles / "test.yaml").read_text(encoding="utf-8") == before


# ---- Fuentes ----

def test_schedule_only_changes_from_an_authenticated_csrf_protected_switch(running):
    b, schedule = running.browser, running.app.schedule
    page = b.get("/fuentes")[2]
    assert "Buscar cada mañana a las 6:30" in page and not schedule.path.exists()
    assert b.post("/fuentes/horario", {"enabled": "1"})[0] == 403
    assert not schedule.path.exists()
    b.post("/fuentes/horario", {"csrf": b.csrf("/fuentes"), "enabled": "1"})
    assert schedule.path.exists()
    assert "Apagar búsqueda diaria" in b.get("/fuentes")[2]
    b.post("/fuentes/horario", {"csrf": b.csrf("/fuentes"), "enabled": "0"})
    assert not schedule.path.exists() and schedule.status() == "off"

def _report(env, day, **data):
    os.makedirs(env.reports, exist_ok=True)
    with open(os.path.join(env.reports, f"{day}-discovery.json"), "w", encoding="utf-8") as f:
        json.dump({"date": day, "dry_run": False, **data}, f)


@pytest.mark.parametrize("stale", [False, True])
def test_fuentes_marks_every_unsupported_company_from_current_config(running, stale):
    entries = [{"company": name, "ats": "own-site"} for name in ("Factorial", "Oracle", "Unknown <site>", "Salesforce")]
    with open(running.app.targets_path, "w") as stream:
        yaml.safe_dump(entries, stream)
    assert len(targets_edit.read_targets(running.app.targets_path)) == 4
    if stale:
        _report(running, "2026-01-02", skipped=[{"company": "Salesforce", "reason": "old adapter missing"}],
                failed=[{"company": "Factorial", "error": "stale error"}], targets=[])
    page = running.browser.get("/fuentes")[2]
    assert page.count("no se puede leer automáticamente") == 3
    assert "Su página (Factorial ATS) no se puede leer" in page
    assert "Su página (Oracle Cloud HCM) no se puede leer" in page
    assert "Unknown &lt;site&gt;" in page and page.count("Mandar vacante»") >= 3
    assert "old adapter missing" not in page and "stale error" not in page
    # Salesforce has a verified reader: its system is named and it waits for a search.
    assert "Workday" in page and "Todavía no se ha leído" in page


def test_fuentes_status_says_last_read_vacancies_and_failures_in_plain_words(running):
    with open(running.app.targets_path, "w") as stream:
        yaml.safe_dump([{"company": "Salesforce", "ats": "own-site"},
                        {"company": "Example Co", "ats": "greenhouse", "token": "exampleco"}], stream)
    _report(running, "2026-11-28", targets=[{"company": "Salesforce", "found": 9, "kept": 4},
                                            {"company": "Example Co", "found": 3, "kept": 3}],
            new=[{"company": "Example Co", "title": "x"}], failed=[])
    _report(running, "2026-11-29", targets=[{"company": "Example Co", "found": 3, "kept": 2}],
            failed=[{"company": "Salesforce", "error": "try later: HTTP 429 (source rate limited)"}])
    page = running.browser.get("/fuentes")[2]
    assert "No se pudo leer el 29 nov 2026: La página pidió esperar" in page
    assert "Última lectura buena: 28 nov 2026" in page
    assert "Leída el 29 nov 2026 · 2 vacantes con tus filtros" in page
    assert "try later" not in page and "HTTP 429" not in page
    assert "1 se lee sin problemas; 1 necesita atención." in page and "Ver las otras (1)" in page


def test_fuentes_offers_get_on_board_with_its_credit_and_adds_it_only_with_a_country(running):
    b = running.browser
    page = b.get("/fuentes")[2]
    assert "Solo se le pide la categoría y tu país" in page and "enlaza a su publicación original" in page
    b.post("/fuentes/getonboard", {"csrf": b.csrf("/fuentes")})
    assert all(t.get("ats") != "getonboard" for t in targets_edit.read_targets(running.app.targets_path))
    assert "Elige tu país" in b.get("/fuentes")[2]
    targets_edit.write_location(running.app.targets_path, {"country": "MX", "cities": ["CDMX"]})
    b.post("/fuentes/getonboard", {"csrf": b.csrf("/fuentes")})
    assert {"company": "Get on Board", "ats": "getonboard"} in targets_edit.read_targets(running.app.targets_path)
    page = b.get("/fuentes")[2]
    assert "Agregar Get on Board" not in page and "Todavía no se ha leído" in page


def test_fuentes_shows_get_on_board_status_new_roles_and_a_plain_failure(running):
    targets_edit.write_location(running.app.targets_path, {"country": "MX", "cities": ["CDMX"]})
    targets_edit.add_target(running.app.targets_path, {"company": "Get on Board", "ats": "getonboard"})
    b = running.browser
    _report(running, "2026-11-28", targets=[{"company": "Get on Board", "ats": "getonboard", "found": 9, "kept": 3}],
            new=[{"company": "Boosmap", "source": "getonboard"}, {"company": "Alluxi", "source": "getonboard"},
                 {"company": "Example Co", "source": "greenhouse"}], failed=[])
    assert "Leída el 28 nov 2026 · 3 vacantes con tus filtros, 2 nuevas" in b.get("/fuentes")[2]
    _report(running, "2026-11-29", targets=[], failed=[{"company": "Get on Board", "ats": "getonboard",
                                                       "error": "HTTP 503 after 4 attempts"}])
    page = b.get("/fuentes")[2]
    assert "No se pudo leer el 29 nov 2026: La página falló de su lado" in page and "HTTP 503" not in page
    detail = b.get("/fuentes/empresa?c=Get%20on%20Board")[2]
    assert 'href="https://www.getonbrd.com/"' in detail and "Get on Board" in detail


def test_fuentes_adds_a_company_by_link_after_a_preview(running):
    b, calls = running.browser, []
    targets_edit.write_location(running.targets, {"country": "ES", "cities": ["Barcelona", "Madrid"]})
    lever = json.dumps([
        {"id": "a1", "text": "Program Manager", "categories": {"location": "Madrid, Spain"}, "workplaceType": "onsite"},
        {"id": "a2", "text": "Software Engineer", "categories": {"location": "Madrid, Spain"}},
        {"id": "a3", "text": "Program Lead", "categories": {"location": "Austin, US"}}]).encode()
    running.app.client_factory = lambda: fake_client(calls, overrides={
        discover.lever_url("fictional"): (200, {}, lever)})
    page = b.get("/fuentes")[2]
    assert "Agregar una empresa" in page and "Identificador" not in page and "Próximamente" not in page
    main = page[page.index("<main"):page.index("</main>")]
    assert main.count("class=p>") + main.count('class="btn p"') == 1  # Buscar ahora stays the only filled button

    status, hdrs, _ = b.post("/fuentes/revisar", {"csrf": b.csrf("/fuentes"),
                                                  "url": "jobs.lever.co/fictional?lever-source=x"})
    assert status == 303 and hdrs["Location"] == "/fuentes/nueva"
    page = b.get("/fuentes/nueva")[2]
    assert "Es un portal Lever." in page and "Se leerán <b>3</b> vacantes con tus filtros" in page
    assert 'value="Fictional"' in page
    assert calls == [discover.lever_url("fictional")]  # the link itself named the system: one read

    # Narrow it, count again, then add.
    form = {"csrf": b.csrf("/fuentes/nueva"), "url": "jobs.lever.co/fictional?lever-source=x",
            "company": "Fictional Startup", "ciudad1": "1", "puestos": "program", "aliases": "FS"}
    b.post("/fuentes/revisar", {**form, "recontar": "1"})
    page = b.get("/fuentes/nueva")[2]
    assert "Se leerán <b>1</b> vacante con tus filtros" in page and "Program Manager" in page
    assert len(calls) == 2  # recounting does not detect again

    status, hdrs, _ = b.post("/fuentes/agregar", {**form, "csrf": b.csrf("/fuentes/nueva")})
    assert hdrs["Location"] == "/fuentes"
    targets = yaml.safe_load(open(running.targets, encoding="utf-8"))["targets"]
    assert targets[-1] == {"company": "Fictional Startup", "ats": "lever", "token": "fictional",
                           "cities": ["Madrid"], "title_include": ["program"], "aliases": ["FS"]}
    page = b.get("/fuentes")[2]
    assert "Agregada: Fictional Startup" in page and "Todavía no se ha leído" in page
    assert len(os.listdir(os.path.join(os.path.dirname(running.targets), ".backups"))) == 2  # the location, then the add

    # The same board under another name is refused; a stale form cannot add anything.
    b.post("/fuentes/revisar", {"csrf": b.csrf("/fuentes"), "url": "https://jobs.lever.co/fictional"})
    b.post("/fuentes/agregar", {"csrf": b.csrf("/fuentes"), "url": "https://jobs.lever.co/fictional",
                                "company": "Other name"})
    assert "ya está en tu lista como Fictional Startup" in b.get("/fuentes/nueva")[2]
    b.post("/fuentes/agregar", {"csrf": b.csrf("/fuentes"), "url": "https://jobs.lever.co/other", "company": "X"})
    assert "Vuelve a revisar el enlace" in b.get("/fuentes")[2]
    assert len(yaml.safe_load(open(running.targets, encoding="utf-8"))["targets"]) == 5


def test_fuentes_unreadable_page_suggests_mandar_vacante(running):
    b, calls = running.browser, []
    running.app.client_factory = lambda: fake_client(calls, overrides={
        "https://careers.example.org/": (200, {}, b"<html><a href='/apply'>Apply</a></html>")})
    b.post("/fuentes/revisar", {"csrf": b.csrf("/fuentes"), "url": "careers.example.org/"})
    page = b.get("/fuentes/nueva")[2]
    assert "No se puede leer esta página" in page and "no reconoce el sistema" in page
    assert 'class="btn p" href=/capturar data-sheet=mandar' in page
    b.post("/fuentes/revisar", {"csrf": b.csrf("/fuentes"), "url": "https://www.linkedin.com/company/x/jobs"})
    assert "Hunter no abre LinkedIn" in b.get("/fuentes/nueva")[2]
    assert not any("linkedin" in c for c in calls)


def _retry(b, url):
    """Send «Probar otro enlace» as the browser would: its hidden fields plus the new link."""
    page = b.get("/fuentes/nueva")[2]
    form = page[page.index("action=/fuentes/revisar"):]
    hidden = dict(re.findall(r"<input type=hidden name=(\w+) value=\"([^\"]*)\"", form[:form.index("</form>")]))
    return b.post("/fuentes/revisar", {**hidden, "url": url})


def test_fuentes_another_link_after_a_failure_takes_that_links_name(running):
    b = running.browser
    running.app.client_factory = lambda: fake_client(overrides={discover.lever_url("fictional"): (200, {}, b"[]")})
    b.post("/fuentes/revisar", {"csrf": b.csrf("/fuentes"), "url": "https://job-boards.greenhouse.io/gonecompany"})
    assert "No se puede leer esta página" in b.get("/fuentes/nueva")[2]  # the board answers 404
    _retry(b, "https://jobs.lever.co/fictional")
    page = b.get("/fuentes/nueva")[2]
    assert "Es un portal Lever." in page and 'value="Fictional"' in page and "Gonecompany" not in page

    # A name the person brought («¿Seguirla?» on a role) is theirs: it stays through a failure and the next link.
    b.get("/fuentes?empresa=Fictional%20Startup")
    b.post("/fuentes/revisar", {"csrf": b.csrf("/fuentes"), "company": "Fictional Startup",
                                "url": "https://job-boards.greenhouse.io/gonecompany"})
    _retry(b, "https://jobs.lever.co/fictional")
    assert 'id=company name=company required value="Fictional Startup"' in b.get("/fuentes/nueva")[2]

    # A recount that fails sends the shown name; left as the guess, it does not follow the next link either.
    b.post("/fuentes/revisar", {"csrf": b.csrf("/fuentes"), "url": "https://jobs.lever.co/fictional"})
    running.app.client_factory = lambda: fake_client(overrides={discover.lever_url("fictional"): (404, {}, b"")})
    b.post("/fuentes/revisar", {"csrf": b.csrf("/fuentes/nueva"), "url": "https://jobs.lever.co/fictional",
                                "company": "Fictional", "recontar": "1"})
    assert "No se puede leer esta página" in b.get("/fuentes/nueva")[2]
    _retry(b, "https://jobs.lever.co/samplecorp")
    assert 'id=company name=company required value="Samplecorp"' in b.get("/fuentes/nueva")[2]


def test_fuentes_edits_filters_per_company_and_removes_it(running):
    b = running.browser
    with open(running.app.targets_path, "w") as stream:
        yaml.safe_dump({"defaults": {"title_include": ["operations"]},
                        "location": {"country": "MX", "cities": ["CDMX", "Monterrey", "Madrid"]},
                        "targets": [{"company": "Google", "ats": "own-site", "geos": ["CDMX", "Remote Spain/Mexico"]},
                                    {"company": "Example Co", "ats": "greenhouse", "token": "exampleco",
                                     "geos": ["Remote"], "why": "kept"}]}, stream)
    page = b.get("/fuentes/empresa?c=Google")[2]
    assert "Empleos de Google" in page and "tus palabras generales (operations)" in page
    assert "name=ciudad0 value=1 checked" in page and "name=ciudad3 value=1 checked" in page
    assert "name=ciudad2 value=1>" in page and "<span>Ciudad de México</span>" in page and "<span>Remoto desde México</span>" in page

    b.post("/fuentes/empresa", {"csrf": b.csrf("/fuentes"), "company": "Google", "ciudad2": "1",
                                "puestos": "program manager, operations", "sin_puestos": "intern"})
    data = yaml.safe_load(open(running.app.targets_path, encoding="utf-8"))
    assert data["targets"][0] == {"company": "Google", "ats": "own-site", "cities": ["Madrid"],
                                  "title_include": ["program manager", "operations"], "title_exclude": ["intern"]}
    assert "Filtros de Google guardados" in b.get("/fuentes/empresa?c=Google")[2]

    # An ATS board keeps its inert geos annotation; clearing the words falls back to the defaults.
    b.post("/fuentes/empresa", {"csrf": b.csrf("/fuentes"), "company": "Example Co", "ciudad3": "1"})
    data = yaml.safe_load(open(running.app.targets_path, encoding="utf-8"))
    assert data["targets"][1] == {"company": "Example Co", "ats": "greenhouse", "token": "exampleco",
                                  "geos": ["Remote"], "why": "kept", "cities": ["Remote Mexico"]}

    b.post("/fuentes/quitar", {"csrf": b.csrf("/fuentes"), "company": "Example Co"})
    data = yaml.safe_load(open(running.app.targets_path, encoding="utf-8"))
    assert [t["company"] for t in data["targets"]] == ["Google"] and data["defaults"]
    assert "Esa empresa ya no está" in (b.get("/fuentes/empresa?c=Example%20Co"), b.get("/fuentes"))[1][2]


def test_buscar_retries_pending_jds_against_the_boards(running):
    b = running.browser
    # Fictional Startup became a target after its alert arrived; its board has the pending role.
    payload = json.dumps([{
        "id": "fict-1", "text": "Program Manager, Marketplace",
        "categories": {"location": "Mexico City"},
        "description": "<p>Own the marketplace program end to end: stakeholders, SQL reporting and "
                       "continuous improvement across the ops team.</p>",
        "hostedUrl": "https://jobs.lever.co/fictional/fict-1", "createdAt": 1764000000000}]).encode()
    targets_edit.add_target(running.app.targets_path, {"company": "Fictional Startup", "ats": "lever", "token": "fictional"})
    calls = []
    running.app.client_factory = lambda: fake_client(calls, overrides={
        discover.lever_url("fictional"): (200, {}, payload)})

    b.post("/buscar", {"csrf": b.csrf()})
    running.app.search.thread.join(30)

    lines = {label: (text, ok) for label, text, ok in running.app.search.status["lines"]}
    assert "Descripciones" in lines and "1 resuelta desde la bolsa oficial" in lines["Descripciones"][0]
    assert lines["Descripciones"][1]
    folder = running.opps / "Fictional-Startup_Program-Manager-Marketplace"
    jd = (folder / "JD.md").read_text(encoding="utf-8")
    assert "- **JD resolved from:** lever board fictional, id fict-1" in jd
    assert "Program Manager, Marketplace" not in b.get("/decidir?vista=sin-descripcion")[2]
    assert all("linkedin" not in u for u in calls)


def test_buscar_stays_quiet_when_no_pending_jd_is_resolved(running):
    b = running.browser

    b.post("/buscar", {"csrf": b.csrf()})
    running.app.search.thread.join(30)

    labels = [x[0] for x in running.app.search.status["lines"]]
    assert "Descripciones" not in labels  # Example Co is ambiguous, Fictional Startup not a target


# ---- Mi embudo ----

def _set_stage(env, company, title, status, lane):
    con = sqlite3.connect(env.db)
    try:
        con.execute("UPDATE opportunities SET status=?, lane=? WHERE company=? AND title=?",
                    (status, lane, company, title))
        con.commit()
    finally:
        con.close()


def test_mi_embudo_shows_stages_and_screen_rate_per_lane(running):
    _set_stage(running, "Example Co", "Senior Program Manager, Operations", "Phone Screen", "A")
    _set_stage(running, "SampleCorp", "Operations Manager", "Applied", "A")
    _set_stage(running, "Example Co", "Backend Engineer", "Rejected - no reply", "A")
    _set_stage(running, "DemoOrg", "Head of Operations", "Offer", "B")
    _set_stage(running, "Fictional Startup", "Program Manager, Marketplace", "Applied", "B")

    status, _, page = running.browser.get("/embudo")

    assert status == 200
    # each role counts once, where it stands now
    assert '<p class=eyebrow>Aplicadas</p><p class="datum-num">2</p>' in page
    assert '<p class=eyebrow>Entrevistas</p><p class="datum-num">1</p>' in page
    assert '<p class=eyebrow>Ofertas</p><p class="datum-num">1</p>' in page
    assert '<p class=eyebrow>Cerradas</p><p class="datum-num">1</p>' in page
    # the one metric, from tooling/funnel_metrics.py: lane A 1/3, lane B 1/2
    assert "De 5 postulaciones: 2 de 5 (40\u00a0%) llegaron a primera llamada." in page
    assert "<td>Otros puestos</td><td class=n>3</td><td class=n>1 de 3 (33\u00a0%)</td>" in page
    assert "<td>Otros puestos</td><td class=n>2</td><td class=n>1 de 2 (50\u00a0%)</td>" in page


def test_mi_embudo_without_applications_yet(running):
    status, _, page = running.browser.get("/embudo")

    assert status == 200
    assert "Tu semana" in page and "Tu primera carta llega el domingo después de tu primera postulación." in page and '<p class="datum-num">0</p>' not in page and "Carta del domingo" not in page


@pytest.mark.parametrize("label,module,method", [
    ("Gmail", gm, "sync"),
    ("Tus correos Vacante", capture_mail, "sync"),
    ("Correos guardados", li, "read_inputs"),
    ("Bolsas", discover, "run"),
    ("Descripciones", li, "resolve_pending"),
])
def test_search_continues_to_scoring_after_each_source_crashes(running, monkeypatch, label, module, method):
    monkeypatch.setattr(gm, "load_state", lambda *a: {"connected": True})
    monkeypatch.setattr(gm, "sync", lambda *a, **kw: {"messages": 0, "new": []})
    monkeypatch.setattr(capture_mail, "sync", lambda *a, **kw: {"captured": 0, "pending": 0})

    def source_crash(*args, **kwargs):
        raise AttributeError("synthetic source failure")

    monkeypatch.setattr(module, method, source_crash)
    running.browser.post("/buscar", {"csrf": running.browser.csrf()})
    running.app.search.thread.join(30)
    st = running.app.search.status
    assert (label, "AttributeError: synthetic source failure", False) in st["lines"]
    assert st["lines"][-1][0] == "Puntaje" and st["lines"][-1][2]
    assert st["finished"] and not st["running"]
    log = (running.tmp_path / "search-errors.log").read_text()
    assert "source_crash" in log and "Traceback (most recent call last)" in log
    assert f"[{label}]" in log
    page = running.browser.get("/decidir")[2]
    assert "synthetic source failure" in page and "Traceback" not in page


def test_search_one_broken_board_keeps_other_boards_and_scores(running, monkeypatch):
    original = discover.fetch_target
    visited = []

    def fetch_board(client, target):
        visited.append(target["company"])
        if target["company"] == "Example Co":
            raise TypeError("synthetic board parser failure")
        return original(client, target)

    monkeypatch.setattr(discover, "fetch_target", fetch_board)
    running.app.search._run()
    st = running.app.search.status
    assert {"Example Co", "SampleCorp", "DemoOrg"} <= set(visited)
    assert ("Bolsa · Example Co", "TypeError: synthetic board parser failure", False) in st["lines"]
    assert st["lines"][-1][0] == "Puntaje" and st["lines"][-1][2]
    log = (running.tmp_path / "search-errors.log").read_text()
    assert "fetch_board" in log and "TypeError: synthetic board parser failure" in log
    day = datetime.date.today().isoformat()
    report = json.loads((running.reports / (day + "-discovery.json")).read_text())
    assert {t["company"] for t in report["targets"]} == {"SampleCorp", "DemoOrg"}
    assert report["failed"][0]["company"] == "Example Co"


def test_search_fatal_triage_error_is_logged_and_finishes(running, monkeypatch):
    def triage_crash(*args, **kwargs):
        raise RuntimeError("synthetic scoring failure")
    monkeypatch.setattr(triage, "run_daily", triage_crash)
    running.app.search._run()
    st = running.app.search.status
    assert st["lines"][-1] == ("Error", "RuntimeError: synthetic scoring failure", False)
    assert st["finished"] and not st["running"]
    assert "triage_crash" in (running.tmp_path / "search-errors.log").read_text()


def test_after_buscar_ahora_the_sidebar_says_the_day_and_hour_of_the_last_search(running, monkeypatch):
    """Intent: after «Buscar ahora» the sidebar of every screen names when the last search ended, day and hour, as the
    Conversación names its hour; it used to read the stored hour as a date and say «Última búsqueda: sin fecha»."""
    monkeypatch.setattr(app_core, "_today", lambda: datetime.date.today().isoformat())  # the clock the search reads
    b = running.browser
    b.post("/buscar", {"csrf": b.csrf()})
    running.app.search.thread.join(30)
    st = running.app.search.status
    assert not st["running"] and st["finished"]
    def foot(when):
        return "<p>Última búsqueda: " + f"{when}, {st['finished']}".replace(" ", "\u00a0") + "</p>"

    for path in ("/", "/decidir", "/fuentes"):
        page = b.get(path)[2]
        assert foot("hoy") in page and "sin fecha" not in page
    assert f"Búsqueda de las {st['finished']}." in b.get("/")[2]
    # The server can stay up for days: an older search says its day, not «hoy».
    st["finished_on"] = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    assert foot("ayer") in b.get("/decidir")[2]
    st["finished_on"] = "2025-03-02"
    assert foot("el 2 mar 2025") in b.get("/decidir")[2]


def test_search_log_io_failure_still_reaches_scoring(running, monkeypatch):
    def broken_inbox(*args, **kwargs):
        raise ValueError("synthetic inbox failure")
    def disk_full(*args, **kwargs):
        raise OSError("synthetic full disk")
    monkeypatch.setattr(li, "read_inputs", broken_inbox)
    monkeypatch.setattr(search_log, "write", disk_full)
    running.app.search._run()
    lines = running.app.search.status["lines"]
    assert any(label == "Diagnóstico" and not ok for label, _, ok in lines)
    assert lines[-1][0] == "Puntaje" and lines[-1][2]


def test_search_summary_keeps_a_line_for_a_board_read_on_its_deferred_retry(running, monkeypatch):
    original = discover.fetch_target
    tries = []

    def fetch_board(client, target):
        tries.append(target["company"])
        if target["company"] == "Example Co" and tries.count("Example Co") == 1:
            raise discover.FetchError("https://boards-api.greenhouse.io/v1/boards/exampleco/jobs",
                                      "try later: HTTP 429 (source rate limited)", 429)
        return original(client, target)

    monkeypatch.setattr(discover, "fetch_target", fetch_board)
    monkeypatch.setattr(discover.PoliteClient, "retry_later", lambda self, host: True)
    running.app.search._run()
    st = running.app.search.status
    assert tries[-1] == "Example Co" and tries.count("Example Co") == 2
    assert ("Bolsa · Example Co", "leída en un reintento al final de la búsqueda tras: "
            "try later: HTTP 429 (source rate limited)", True) in st["lines"]
    assert any(label == "Bolsas" and text.endswith("0 con error") for label, text, _ in st["lines"])


def test_page_view_scores_are_reused_only_while_every_input_is_the_same(tmp_path, monkeypatch):
    jd = tmp_path / "JD.md"
    jd.write_text("Program manager for operations, remote.", encoding="utf-8")
    row = {"key": "k1", "jd_path": str(jd), "company": "Example Co", "title": "Program Manager",
           "location": "Remote"}
    calls = []
    real = triage.score_jd_multi
    monkeypatch.setattr(triage, "score_jd_multi", lambda *a, **kw: calls.append(1) or real(*a, **kw))
    profiles, memo = [("test", make_profile())], {}

    _, first = app_core.score_row(row, profiles, memo=memo)
    _, again = app_core.score_row(row, profiles, memo=memo)
    assert again == first and again is not first and len(calls) == 1
    again["deltas"].append("mutated")  # a caller's copy never reaches the memo
    assert app_core.score_row(row, profiles, memo=memo)[1] == first and len(calls) == 1

    jd.write_text("Project manager for operations, remote.", encoding="utf-8")
    app_core.score_row(row, profiles, memo=memo)
    assert len(calls) == 2  # new JD text
    edited = make_profile()
    edited["aim"]["title_points"]["project manager"] = 1
    app_core.score_row(row, [("test", edited)], memo=memo)
    assert len(calls) == 3  # profile edit
    app_core.score_row({**row, "contacts": [{"name": "Fictional"}]}, profiles, memo=memo)
    assert len(calls) == 4  # warm path changed
    second_reader.set_enabled(False)
    app_core.score_row(row, profiles, memo=memo)
    assert len(calls) == 5  # second-reader switch / model choice (estado.json)
    second_reader._store("k1", {"id": "x", "profiles": {}})
    app_core.score_row(row, profiles, memo=memo)
    assert len(calls) == 6  # a new cached reading for this role
    second_reader._store("k1", {"id": "y", "profiles": {}}, "evaluacion")
    app_core.score_row(row, profiles, memo=memo)
    assert len(calls) == 7  # a new cached evaluation for this role
    size = len(memo)
    app_core.score_row(row, profiles, caller=object(), memo=memo)  # a buying caller is never memoized
    assert len(calls) == 8 and len(memo) == size


def test_a_page_view_reads_one_pending_snapshot_and_rescoring_waits_for_a_change(running, monkeypatch):
    b = running.browser
    assert b.get("/decidir")[0] == 200
    snapshots, scorings = [], []
    real_rows, real_score = app_core.undispositioned, triage.score_jd_multi
    monkeypatch.setattr(app_core, "undispositioned", lambda *a, **kw: snapshots.append(1) or real_rows(*a, **kw))
    monkeypatch.setattr(triage, "score_jd_multi", lambda *a, **kw: scorings.append(1) or real_score(*a, **kw))
    for path in ("/decidir", "/", "/decidir?vista=sin-descripcion"):
        snapshots.clear()
        assert b.get(path)[0] == 200
        assert len(snapshots) == 1, path
    assert scorings == []  # nothing changed since the first view


def _wizard_form(b, **extra):
    return {"csrf": b.csrf("/bienvenida"), "base": "ai-fde", "name": "datos", "titles": "analista de datos: 25",
            "skills": "datos: sql, python", "tier2": "", "relocation": "", "band_min": "0", "band_max": "0",
            "hard_floor": "0", "disqualifiers": "", "apply": "70", "consider": "50", **extra}


def test_bienvenida_asks_country_and_cities_with_no_default_city(running):
    page = running.browser.get("/bienvenida?paso=2")[2]  # step 2 asks where
    assert '<select id=pais name=pais required><option value="">Elige tu país</option>' in page
    assert "<option value=\"CO\">Colombia</option>" in page and "selected" not in page[page.index("id=pais"):page.index("id=ciudades")]
    assert "<textarea id=ciudades name=ciudades></textarea>" in page
    for city in ("CDMX", "Monterrey", "Madrid", "Barcelona"):
        assert city not in page


def test_bienvenida_saves_the_persons_country_and_cities_where_the_search_reads_them(running):
    b = running.browser
    status, hdrs, _ = b.post("/bienvenida", _wizard_form(b, pais="CO", ciudades="Bogotá\nMedellín, bogotá"))
    assert status == 303 and hdrs["Location"] == "/"
    data = yaml.safe_load(open(running.targets, encoding="utf-8"))
    assert data["location"] == {"country": "CO", "cities": ["Bogotá", "Medellín"]}
    assert len(data["targets"]) == 4  # the existing list is kept
    profile = yaml.safe_load(open(os.path.join(running.profiles, "datos.yaml"), encoding="utf-8"))
    assert profile["geography"]["tier1"] == ["Bogotá", "Medellín", "Remote Colombia"]
    (target,), _ = discover.load_targets(_only_amazon(running.targets))
    assert discover.geo_rules(discover.target_geos(target), target["home"]) == [
        ("CO", "bogota", False), ("CO", "medellin", False), ("CO", "*", True)]
    # With the form prefilled from what was saved, adding another profile keeps the same place.
    assert 'value="CO" selected' in b.get("/bienvenida?paso=2")[2]


def test_bienvenida_saves_the_minimum_salary_currency_for_scoring(running):
    b = running.browser
    status, _, _ = b.post("/bienvenida", _wizard_form(b, pais="MX", ciudades="CDMX", hard_floor="600000"))

    assert status == 303
    saved = yaml.safe_load((running.profiles / "datos.yaml").read_text(encoding="utf-8"))
    assert saved["comp"]["currency"] == "MXN"
    assert triage.score_jd("Salary: USD 50,000 per year", profile=saved)["fractions"]["comp"] == 10.0
    assert triage.score_jd("Salary: MXN 500,000 per year", profile=saved)["fractions"]["comp"] == 0.0


@pytest.mark.parametrize("pais, ciudades, encaje, note", [
    ("MX", "CDMX", False, "Sueldo anual, en MXN. Debajo de tu mínimo, la vacante no suma puntos. Con el rango en 0 y 0, Hunter "
                          "compara tu mínimo solo con vacantes que publican un sueldo anual o por hora en MXN. Con todo en 0, no juzga el sueldo."),
    ("MX", "CDMX", True, "Sueldo anual, en MXN. Debajo de tu mínimo, la vacante queda fuera si la lectura de Claude cita un "
                         "sueldo anual menor; mientras no hay lectura, las reglas solo le quitan puntos. Con el rango en 0 y 0, Hunter "
                         "compara tu mínimo solo con vacantes que publican un sueldo anual o por hora en MXN. Con todo en 0, no juzga el sueldo."),
    ("CO", "Bogotá", False, "Sueldo anual, en tu moneda. Debajo de tu mínimo, la vacante no suma puntos. "
                            "Con el rango en 0 y 0, Hunter no juzga el sueldo."),
], ids=["mexico", "mexico-encaje", "colombia"])
def test_lo_que_busco_salary_note_says_what_a_lone_minimum_does(running, pais, ciudades, encaje, note):
    """Bug: the note told every profile «Con 0 y 0 Hunter no juzga el sueldo», though a lone minimum is compared in the
    profile's currency (test_bienvenida_saves_the_minimum_salary_currency_for_scoring). Hunter reads no Colombian
    pesos, so there the salary is still not judged."""
    b = running.browser
    assert b.post("/bienvenida", _wizard_form(b, pais=pais, ciudades=ciudades, hard_floor="600000"))[0] == 303
    role_fit.set_enabled(encaje)

    assert f"<p class=hint>{note}</p>" in b.get("/perfil?p=datos.yaml")[2]


@pytest.mark.parametrize("pais, ciudades, salary", [
    ("MX", "CDMX", {"band_min": "0", "band_max": "0", "hard_floor": "1000000"}),
    ("CO", "Bogotá", {"band_min": "50000000", "band_max": "80000000", "hard_floor": "60000000"}),
    ("MX", "Monterrey", {"band_min": "0", "band_max": "0", "hard_floor": "1083624"}),  # 90,302 a month for 12 months
], ids=["mexico", "colombia", "seven-digits"])
def test_lo_que_busco_shows_a_salary_of_a_million_or_more_in_plain_digits(running, pais, ciudades, salary):
    """Bug: the salary fields showed a saved MXN 1,000,000 as 1e+06 and COP 60,000,000 as 6e+07, with six significant
    digits at most, so sending the form back untouched also saved a minimum of 1083624 as 1083620."""
    from tests.test_survey import _Form  # test_survey imports this file
    b = running.browser
    assert b.post("/bienvenida", _wizard_form(b, pais=pais, ciudades=ciudades, **salary))[0] == 303

    drawn = _Form.read(b.get("/perfil?p=datos.yaml")[2], "/perfil").sends
    assert {k: drawn[k] for k in salary} == salary

    assert b.post("/perfil", {"csrf": b.csrf("/perfil"), "p": "datos.yaml", **drawn})[0] == 303
    saved = yaml.safe_load((running.profiles / "datos.yaml").read_text(encoding="utf-8"))["comp"]
    assert {k: saved[k] for k in salary} == {k: int(v) for k, v in salary.items()}


def test_bienvenida_refuses_a_profile_without_a_country(running):
    b = running.browser
    status, _, page = b.post("/bienvenida", _wizard_form(b, pais="", ciudades="Quito"))
    assert status == 200 and "elige tu país" in page.lower() and "name=titles" in page  # the review step stays, with the reason
    assert not os.path.exists(os.path.join(running.profiles, "datos.yaml"))


def _only_amazon(targets_path):
    data = yaml.safe_load(open(targets_path, encoding="utf-8"))
    out = os.path.join(os.path.dirname(targets_path), "solo-amazon.yaml")
    with open(out, "w", encoding="utf-8") as f:
        yaml.safe_dump({"location": data["location"], "targets": [{"company": "Amazon", "ats": "own-site"}]}, f)
    return out


def test_ajustes_shows_the_version_of_hunter(running):
    from tooling.version import VERSION
    assert re.fullmatch(r"\d+(\.\d+)+(-prueba\.\d+)?", VERSION)
    assert f"<p class=hint id=version>Hunter {VERSION}</p>" in running.browser.get("/ajustes")[2]


def test_the_gmail_guide_walks_through_a_google_project_of_ones_own(running):
    b = running.browser
    assert 'href=/gmail/guia' in b.get("/fuentes")[2]
    page = b.get("/gmail/guia")[2]
    for step in ("projectcreate", "gmail.googleapis.com", "auth/overview", "auth/audience", "auth/clients"):
        assert "https://console.cloud.google.com/" in page and step in page
    assert page.count('target=_blank rel=noopener') >= 6 and "gmail.readonly" in page
    assert "<i>En prueba</i>" in page and "Reconecta Gmail" in page and "Salta al paso 6" not in page
    # Once a credential is stored the guide points at the step that is left.
    gm.save_state({"client_saved": True}, running.app.gmail_state)
    assert "Salta al paso 6" in b.get("/gmail/guia")[2] and 'href=/gmail/guia' not in b.get("/fuentes")[2]


def test_lo_que_busco_changes_where_the_person_searches(running):
    b = running.browser
    page = b.get("/perfil")[2]
    assert "<h3>Dónde buscas</h3>" in page and 'action=/perfil/ubicacion' in page
    b.post("/perfil/ubicacion", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "pais": "PE", "ciudades": "Lima, Arequipa"})
    assert yaml.safe_load(open(running.targets, encoding="utf-8"))["location"] == {"country": "PE", "cities": ["Lima", "Arequipa"]}
    page = b.get("/perfil")[2]
    assert 'value="PE" selected' in page and "Guardado. La próxima búsqueda" in page
    b.post("/perfil/ubicacion", {"csrf": b.csrf("/perfil"), "pais": "", "ciudades": "Lima"})
    assert "Elige tu país." in b.get("/perfil")[2]
    assert yaml.safe_load(open(running.targets, encoding="utf-8"))["location"]["country"] == "PE"


def test_bienvenida_mentions_the_optional_ai_key_without_asking_for_it(running):
    page = running.browser.get("/bienvenida")[2]
    assert "href=/ajustes/claude" in page and "US$1 al día" in page and "sin ninguna llave" in page
    assert "type=password" not in page and "name=clave" not in page


def test_each_launcher_link_lives_until_its_own_redemption(running):
    """Two opens of one install: the second mint must not strand the first window's link."""
    first = running.app.mint_entry()
    second = running.app.mint_entry()

    assert open(running.app.entry_path).read() == second
    assert Browser(running.app.port).get(f"/entrar?t={first}")[0] == 303
    assert open(running.app.entry_path).read() == second  # spending the older link keeps the newer file
    assert Browser(running.app.port).get(f"/entrar?t={second}")[0] == 303
    assert not os.path.exists(running.app.entry_path)
    assert Browser(running.app.port).get(f"/entrar?t={second}")[0] == 403
    assert Browser(running.app.port).get("/entrar?t=wrong")[0] == 403


def test_serving_never_asks_the_resolver_for_the_host_name(tmp_path, monkeypatch):
    # The bind used to call socket.getfqdn, which stalls about 35 s on a hosted macOS runner before the app listens.
    def resolver_asked(*_):
        raise AssertionError("the server asked the resolver for the host name")
    monkeypatch.setattr("socket.getfqdn", resolver_asked)
    a = appmod.App(0, str(tmp_path / "entrada"))
    server = a.serve()
    try:
        assert server.server_address[0] == "127.0.0.1" and server.server_name == "127.0.0.1"
    finally:
        server.server_close()


# ---- one slow request never freezes every screen (audit HTTP-2, data-2, HTTP-6) ----

def _raw_request(port, request, timeout=30):
    """One raw request: (status, headers, body); status None when the server just closes."""
    s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    try:
        s.sendall(request)
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = s.recv(4096)
            if not chunk:
                return None, {}, b""
            response += chunk
        head, body = response.split(b"\r\n\r\n", 1)
        lines = head.decode("iso-8859-1").split("\r\n")
        status = int(lines[0].split(" ")[1])
        headers = {k.lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
        # The body can arrive in later packets: read it whole (the replies here always carry a length).
        left = int(headers.get("content-length", 0)) - len(body)
        while left > 0:
            chunk = s.recv(left)
            if not chunk:
                break
            body += chunk
            left -= len(chunk)
        return status, headers, body
    finally:
        s.close()


def test_a_stalled_upload_neither_freezes_pages_nor_lives_forever(running):
    # data-2: the body is spooled before the app lock and the socket has a timeout.
    a, b = running.app, running.browser
    a.server.RequestHandlerClass.timeout = 3  # the test shortens the 30 s of SOCKET_TIMEOUT
    csrf = b.csrf("/banco")
    s = socket.create_connection(("127.0.0.1", b.port), timeout=30)
    s.sendall((f"POST /banco/subir?nombre=a.md HTTP/1.1\r\nHost: 127.0.0.1:{b.port}\r\n"
               f"Cookie: {b.cookie}\r\nX-CSRF-Token: {csrf}\r\nContent-Length: 100000\r\n\r\n").encode() + b"x" * 10)
    try:
        time.sleep(0.5)  # let the handler be inside the body read
        started = time.monotonic()
        assert b.get("/ajustes")[0] == 200
        # The page answered while the stall persisted: the stalled connection is still open.
        s.setblocking(False)
        try:
            assert s.recv(1, socket.MSG_PEEK) != b"", "the page answered only once the stall was over"
        except BlockingIOError:
            pass  # nothing arrived yet: still open, as it should be
        s.setblocking(True)
        s.settimeout(30)
        while s.recv(4096):
            pass
        assert time.monotonic() - started < 30, "the stalled connection outlived the socket timeout"
    finally:
        s.close()


def test_a_fetch_inside_alerta_does_not_stop_other_pages(running):
    # HTTP-2: /alerta fetches boards without the app lock, like /fuentes/revisar.
    a, b = running.app, running.browser
    entered, release = threading.Event(), threading.Event()

    def blocking_factory():
        client = fake_client(())
        opener = client.opener

        def blocking(url, timeout, **kw):
            entered.set()
            release.wait(60)  # well past the client's 10 s timeout: on the old shape the GET cannot answer
            return opener(url, timeout, **kw)

        client.opener = blocking
        return client

    a.client_factory = blocking_factory
    csrf = b.csrf("/fuentes")
    # The fixture alert's role is already ingested, and known roles cost no request: a fresh id and
    # title make the import resolve the board, which is where the blocked fetch stands in.
    alert = _eml().decode("utf-8").replace("4100000001", "4199999999").replace("Head of Operations", "Head of Delivery")
    answered = {}
    t = threading.Thread(target=lambda: answered.setdefault("r", b.post("/alerta", {"csrf": csrf, "texto": alert})),
                         daemon=True)
    t.start()
    assert entered.wait(60), "the alert import never fetched"
    try:
        # On the old shape this GET could only answer after the fetch was released; here the fetch
        # stays blocked, so a 200 proves the page answered during it.
        assert b.get("/historial")[0] == 200
    finally:
        release.set()
        t.join(30)


@pytest.mark.parametrize("length", ["-1", "abc"])
def test_a_bad_content_length_gets_a_400_at_once(running, length):
    # HTTP-6: one uploads.read_length turns a non-numeric or negative length into a 400 on every door.
    b = running.browser
    csrf = b.csrf("/banco")
    status, _, _ = _raw_request(b.port, (f"POST /alerta HTTP/1.1\r\nHost: 127.0.0.1:{b.port}\r\n"
                                         f"Cookie: {b.cookie}\r\nContent-Length: {length}\r\n\r\n").encode())
    assert status == 400
    status, _, body = _raw_request(b.port, (f"POST /banco/subir?nombre=a.md HTTP/1.1\r\nHost: 127.0.0.1:{b.port}\r\n"
                                            f"Cookie: {b.cookie}\r\nX-CSRF-Token: {csrf}\r\n"
                                            f"Content-Length: {length}\r\n\r\n").encode())
    assert status == 400 and json.loads(body)["error"]
    status, _, body = _raw_request(b.port, (f"POST /llenar/vacante HTTP/1.1\r\nHost: 127.0.0.1:{b.port}\r\n"
                                            f"Origin: chrome-extension://{'a' * 32}\r\nContent-Type: application/json\r\n"
                                            f"Content-Length: {length}\r\n\r\n").encode())
    assert status == 400 and json.loads(body)["error"] == "Petición no válida.", body


def test_the_library_error_pages_carry_the_security_headers(running):
    b = running.browser
    status, headers, _ = b.req("HEAD", "/")
    assert status == 501
    lowered = {k.lower() for k in headers}
    for header in ("content-security-policy", "x-content-type-options", "x-frame-options"):
        assert header in lowered, f"the 501 page misses {header}"
