"""Preparing several roles at once, with sending kept in the person's hands.

Intent (the approved plan for batch prepare): Por enviar's «Preparar varias en tanda» lists only the undecided roles
the score sends to Postular with their posting saved, ticks nothing until asked, and «Marcar las de poco aprendizaje»
ticks the ones whose verified reading gives learning under half its maximum. Each chosen role meets the same gate as
Postular in Decidir, the drafts cover only the chosen roles, approval stays one by one, and the next company form opens
one at a time and moves to Applied only when the person says they sent it. Also: a missing master CV is said once,
without its internal path.

Worked through the running app over the synthetic search. The verified readings are bought through the evaluator as the
daily search buys them, from typed model answers whose quotes are taken from each role's own posting; no network.
"""
import json
import re
import urllib.parse

import pytest

from tooling import app_core, cv_gen, documents, drafting, recordings as rec, second_reader as sr, triage
from tests import support_second_reader
from tests.support_app import _db, _key
from tests.support_drafting import VARIANT, setup_material
from tests.support_por_enviar import FakeApi, wait_batch

SPM, OPS, HEAD = "Senior Program Manager, Operations", "Operations Manager", "Head of Operations"
# (criterion, points, a quote from that role's posting): learning 3 of 15 is under half its maximum, 12 of 15 is not.
READINGS = {
    SPM: [("role", 28, "Lead continuous improvement across operations"),
          ("strengths", 22, "Run Lean Six Sigma projects with SQL and Python"),
          ("level", 13, "Strong stakeholder management required."),
          ("learning", 3, "Lead continuous improvement across operations"),
          ("sector", 14, "Example Co builds SaaS for logistics teams.")],
    OPS: [("role", 27, "Own the operations roadmap"), ("strengths", 20, "5+ years in operations"),
          ("level", 12, "5+ years in operations"), ("learning", 12, "Partner with finance"),
          ("sector", 13, "SampleCorp is a fintech.")],
    # 65 points: between the consider floor (60) and the apply threshold (75), so CONSIDER
    HEAD: [("role", 25, "Build the operations function"), ("strengths", 10, "Build the operations function"),
           ("level", 10, "Build the operations function"), ("learning", 10, "Build the operations function"),
           ("sector", 10, "DemoOrg is an AI-native SaaS.")],
}
DRAFT = {  # the drafting model's answer for Example Co: one traced CV change and a note whose fact is in the master
    # its "before" is a line the variant and the master share, so the change anchors whichever of them the draft edits
    "cv_changes": [{"before": "Led a team of 6 analysts across 3 regions.", "source": "M5",
                    "after": "Deployed an LLM support agent that resolved 40% of tickets.", "move_up": True,
                    "jd_quote": "Run Lean Six Sigma projects with SQL and Python", "why": "Automatización medible."}],
    "cover_note": [{"source": "", "text": "Hola equipo: me interesa la vacante."},
                   {"source": "M3", "text": "Built a capacity model in SQL that cut waiting times by 12%."}],
    "likely_questions": [],
}


def _read(running, title):
    """One verified reading for the role, bought through the evaluator."""
    row = app_core.find_row(_key(running, title), running.targets)
    answer = {"profiles": [{"profile": "test", "confidence": "alta", "disqualifiers": [], "place": "", "pay": "",
                            "criteria": [{"criterion": c, "points": p, "quote": q, "why": "Lo dice la vacante."}
                                         for c, p, q in READINGS[title]]}]}
    caller = sr.Caller(keychain=support_second_reader.Store(), api=support_second_reader.fake_api([], raw=json.dumps(answer)))
    _, res = app_core.score_row(row, triage.load_profiles(), caller=caller)
    assert res["fit"]["status"] == "ok"
    return row["key"]


@pytest.fixture
def readings(running):
    return {title: _read(running, title) for title in READINGS}


def _boxes(page):
    """{key: ticked} of the role boxes in the choose form."""
    return {urllib.parse.unquote(v): bool(c) for v, c in
            re.findall(r'<input type=checkbox name=k\d+ value="([^"]+)"( checked)?>', page)}


def test_the_batch_lists_only_apply_roles_with_a_posting_and_ticks_only_what_the_person_asks(running, readings):
    b = running.browser
    page = b.get("/por-enviar?elegir=1")[2]
    assert set(_boxes(page)) == {readings[SPM], readings[OPS]}  # CONSIDER, SKIP and roles without a posting stay out
    assert not any(_boxes(page).values())  # nothing comes ticked
    assert "Aprendizaje 3 de 15" in page and "Aprendizaje 12 de 15" in page
    marked = b.get("/por-enviar?elegir=1&marcar=poco")[2]
    assert "Buen fit pero sin crecimiento" in page
    assert _boxes(marked) == {readings[SPM]: True, readings[OPS]: False}
    assert _db(running, "SELECT COUNT(*) FROM opportunities WHERE status IS NOT NULL AND status != ''")[0][0] == 0


def test_learning_points_whose_quote_is_not_in_the_posting_are_neither_shown_nor_ticked(running, monkeypatch):
    # The reading still passes without its learning points (29 + 24 + 14 + 14 = 81), so the role stays in the list.
    monkeypatch.setitem(READINGS, OPS, [
        ("role", 29, "Own the operations roadmap"), ("strengths", 24, "5+ years in operations"),
        ("level", 14, "5+ years in operations"), ("learning", 2, "You will learn a new programming language every year"),
        ("sector", 14, "SampleCorp is a fintech.")])
    keys = {title: _read(running, title) for title in (SPM, OPS)}
    _, res = app_core.score_row(app_core.find_row(keys[OPS], running.targets), triage.load_profiles())
    assert res["fit"]["criteria"]["learning"]["counted"] is False  # the evaluator dropped the unquoted points
    page = running.browser.get("/por-enviar?elegir=1&marcar=poco")[2]
    assert _boxes(page) == {keys[SPM]: True, keys[OPS]: False}
    ops = re.search(r"<b>SampleCorp · Operations Manager</b>.*?</label>", page)[0]
    assert "Puntaje" in ops and "Aprendizaje" not in ops


@pytest.mark.parametrize("variant", [True, False], ids=["variant", "master-standing-in"])
def test_each_chosen_role_meets_the_gate_and_only_the_batch_is_drafted_approved_and_sent_by_the_person(
        running, readings, monkeypatch, tmp_path, stub_credential_store, variant):
    b = running.browser
    # An earlier application at SampleCorp, made when that role still passed: Operations Manager now asks first.
    earlier = app_core.find_row(_key(running, "Customer Service Representative"), running.targets)
    with running.app.lock:
        app_core.set_disposition(earlier, "aplicar")
    page = b.get("/por-enviar?elegir=1")[2]
    index = {urllib.parse.unquote(k): i for i, k in re.findall(r'name=k(\d+) value="([^"]+)"', page)}
    assert f"name=misma{index[readings[OPS]]} value=1> Sí, postular también a esta" in page
    assert "Ya elegiste postular a Customer Service Representative en SampleCorp" in page

    form = {f"k{index[readings[SPM]]}": readings[SPM], f"k{index[readings[OPS]]}": readings[OPS]}
    assert b.post("/por-enviar/postular", dict(csrf=b.csrf(), **form))[0] == 303
    status = dict(_db(running, "SELECT key, status FROM opportunities WHERE key IN (?,?)", (readings[SPM], readings[OPS])))
    assert status == {readings[SPM]: "To Apply", readings[OPS]: ""}  # the same-company guard held, unticked
    setup_material(app_core.find_row(readings[SPM], running.targets))
    edited = "tu variante" if variant else "tu CV maestro"
    if variant:
        (tmp_path / "cv-variants").mkdir(exist_ok=True)
        (tmp_path / "cv-variants" / "Program-Regulated.md").write_text(VARIANT)
    page = b.get("/por-enviar")[2]
    assert "Entró: Example Co · Senior Program Manager, Operations." in page
    assert "No entró: SampleCorp · Operations Manager. Ya elegiste postular" in page
    # The earlier SampleCorp role is being prepared too, outside the batch: the only preparing form is the batch's.
    assert "Preparar 1 vacante de la tanda" in page and "Preparar 2 vacantes" not in page
    review = b.post("/por-enviar/revisar", dict(csrf=b.csrf(), tanda="1"))[2]
    assert "Revisar antes de preparar 1 vacante" in review and "Customer Service Representative" not in review
    api = FakeApi(replies={"application": DRAFT})
    monkeypatch.setattr(drafting.coach, "call_api", api)
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, "synthetic-test-credential")
    token = re.search(r'name="revision" value="([^"]+)"', review)[1]
    assert b.post("/por-enviar/redactar", dict(csrf=b.csrf(), revision=token, confirmo="si"))[0] == 303
    wait_batch(running)
    # The batch role's case is two requests, its tailored CV and its note; the earlier role's case sends nothing.
    assert len(api.requests) == 2 and drafting.drafts(earlier, "application") == [] and cv_gen.drafts(earlier) == []

    page = b.get("/por-enviar")[2]
    spm = urllib.parse.quote(readings[SPM], safe="")
    assert f'1 borrador por revisar, uno por uno. <a href="/borrador?k={spm}">Revisar Example Co</a>' in page
    assert f'1 CV para la vacante por revisar, uno por uno. <a href="/cv?k={spm}">Revisar el CV de Example Co</a>' in page
    assert "Siguiente formulario" not in page  # nothing opens before the note and the variant changes are approved
    draft = drafting.drafts(app_core.find_row(readings[SPM], running.targets), "application")[0]["id"]
    b.post("/borrador/cv", dict(csrf=b.csrf(), k=readings[SPM], id=draft, cambio_0="si"))
    b.post("/borrador/nota", dict(csrf=b.csrf(), k=readings[SPM], id=draft))

    page = b.get("/por-enviar")[2]
    form = re.search(r"<h3>Siguiente formulario: Example Co · Senior Program Manager, Operations</h3>.*?</form></div>",
                     page, re.S)[0]
    assert form.count("data-llenar-clave=") == 1 and f'data-llenar-clave="{readings[SPM]}"' in form  # one form at a time
    assert f'Su CV para la vacante sigue por revisar: <a href="/cv?k={spm}">Revisar el CV</a>.' in form
    assert f"Nota y cambios a {edited} aprobados." in form
    assert f"<b>Borradores:</b> Aprobado: nota y cambios a {edited}" in page
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (readings[SPM],))[0][0] == "To Apply"  # not on load
    yes = re.search(r'<form method=post action=/etapa class=row>(.*?)</form>', form, re.S)[1]
    fields = dict(re.findall(r'name="?(\w+)"? value="([^"]*)"', yes))
    assert fields["etapa"] == "Applied" and fields["actual"] == "To Apply" and "Sí, la envié" in yes
    assert b.post("/etapa", dict(csrf=b.csrf(), k=readings[SPM], etapa="Applied", actual="To Apply",
                                 volver="/por-enviar"))[1]["Location"] == "/por-enviar"
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (readings[SPM],))[0][0] == "Applied"
    page = b.get("/por-enviar")[2]
    assert "Ya no queda ninguna de la tanda por enviar." in page and "Siguiente formulario" not in page

    assert b.post("/por-enviar/cerrar-tanda", dict(csrf=b.csrf()))[0] == 303
    assert "Tu tanda" not in b.get("/por-enviar")[2]


def test_a_missing_master_cv_is_said_once_without_its_path(running, readings, monkeypatch):
    b = running.browser
    page = b.get("/por-enviar?elegir=1")[2]
    index = dict((urllib.parse.unquote(k), i) for i, k in re.findall(r'name=k(\d+) value="([^"]+)"', page))
    b.post("/por-enviar/postular", dict(csrf=b.csrf(), **{f"k{index[readings[SPM]]}": readings[SPM]}))
    b.post("/por-enviar/cerrar-tanda", dict(csrf=b.csrf()))
    assert not (documents.CV_ROOT / "maestro.md").exists()
    page = b.get("/por-enviar")[2]
    assert page.count("Falta tu CV maestro") == 1 and "maestro.md" not in page and "action=/por-enviar/revisar" not in page
    assert b.post("/por-enviar/revisar", dict(csrf=b.csrf()))[1]["Location"] == "/por-enviar"
    assert b.get("/por-enviar")[2].count("Falta tu CV maestro") == 1


def test_the_walk_opens_one_approved_role_at_a_time_and_lists_the_rest_apart(
        running, readings, monkeypatch, tmp_path, stub_credential_store):
    """Intent (the approved plan for walking the chosen roles): «Llenar las que elegí» walks the chosen roles whose note and CV changes
    are approved and whose official page is verified, opens the next only after «Sí, la envié» or «Saltar esta», lists
    the unapproved and the page-less apart, and never marks Applied by itself."""
    b = running.browser
    earlier = app_core.find_row(_key(running, "Customer Service Representative"), running.targets)
    with running.app.lock:
        app_core.set_disposition(earlier, "aplicar")
    b.post("/por-enviar/postular", dict(csrf=b.csrf(), **{"k0": readings[SPM]}))
    setup_material(app_core.find_row(readings[SPM], running.targets))
    walk = b.get("/por-enviar/recorrido")[2]
    assert "No queda ninguna lista para abrir." in walk and "Por aprobar primero" in walk
    assert "Example Co · Senior Program Manager, Operations</a>: Sin borrador" in walk

    review = b.post("/por-enviar/revisar", dict(csrf=b.csrf(), tanda="1"))[2]
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi(replies={"application": DRAFT}))
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, "synthetic-test-credential")
    token = re.search(r'name="revision" value="([^"]+)"', review)[1]
    b.post("/por-enviar/redactar", dict(csrf=b.csrf(), revision=token, confirmo="si"))
    wait_batch(running)
    draft = drafting.drafts(app_core.find_row(readings[SPM], running.targets), "application")[0]["id"]
    b.post("/borrador/cv", dict(csrf=b.csrf(), k=readings[SPM], id=draft, cambio_0="si"))
    b.post("/borrador/nota", dict(csrf=b.csrf(), k=readings[SPM], id=draft))

    page = b.get("/por-enviar")[2]
    assert 'href="/por-enviar/recorrido">Llenar las que elegí</a>' in page
    walk = b.get("/por-enviar/recorrido")[2]
    assert walk.count("data-llenar-clave=") == 1 and f'data-llenar-clave="{readings[SPM]}"' in walk
    assert "Aún no se abre" in walk and "<b>Lista para tu Submit.</b>" not in walk
    role = app_core.find_row(readings[SPM], running.targets)
    receipt = documents.role_root(role) / ".prellenado.json"
    receipt.write_text(json.dumps([{"filled": ["Nombre"], "left": ["Teléfono", "Ciudad"]}]), encoding="utf-8")
    assert "Se detuvo: 2 campos por llenar tú" in b.get("/por-enviar/recorrido")[2]
    receipt.write_text(json.dumps([{"filled": ["Nombre"], "left": []}]), encoding="utf-8")
    assert "<b>Lista para tu Submit.</b>" in b.get("/por-enviar/recorrido")[2]
    assert "Saltar esta" in walk and 'value="/por-enviar/recorrido"' in walk  # «Sí, la envié» comes back to the walk
    assert "Por aprobar primero" in walk and "Customer Service Representative" in walk
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (readings[SPM],))[0][0] == "To Apply"

    assert b.post("/por-enviar/saltar", dict(csrf=b.csrf(), k=readings[SPM]))[1]["Location"] == "/por-enviar/recorrido"
    walk = b.get("/por-enviar/recorrido")[2]
    assert "No queda ninguna lista para abrir." in walk and "data-llenar-clave=" not in walk
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (readings[SPM],))[0][0] == "To Apply"  # skipping decides nothing
    assert "Sin página oficial verificada" not in walk


def test_a_role_without_a_verified_official_page_is_listed_apart_with_why(running, monkeypatch):
    """Intent (same part): an approved role with no page Hunter can verify is never guessed or opened."""
    from tooling import por_enviar_ui
    views = por_enviar_ui.Views(running.app, lambda: [], lambda k: None, None, None, None, None, None)
    row = {"key": "k1", "company": "SinPagina", "title": "Analista", "status": "To Apply", "url": "https://www.linkedin.com/jobs/view/1"}
    monkeypatch.setattr(views, "drafts_state", lambda h, r: ("Aprobado", "approved"))

    class Hand:
        sess = {}
    ready, to_approve, no_page = views.walk_split(Hand, [row])
    assert (ready, to_approve) == ([], []) and no_page == [row]
