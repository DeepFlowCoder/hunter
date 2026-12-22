"""«Postular de todos modos»: applying on purpose against Hunter's verdict, kept on record.

Intent source: the request to override a «No pasa» verdict, or one that needs a referral, and apply anyway, keeping a
record that it went against the recommendation; and the approved Vision line that allows it with a one-line reason
that is saved, marked as going against the recommendation and shown in the weekly summary. The Chrome extension and
Por enviar's batch never apply against the verdict: only the person's own choice in Decidir does.

Worked through the running app over the synthetic search; the verdicts are forced on one role with a posting.
"""
import re
import urllib.parse

from tests.test_app import _db, _force_recommendation, _key, running  # noqa: F401 (fixture)
from tests.test_deck import _card_form, _db_write, _decide
from tests.test_discover import env  # noqa: F401 (fixture)
from tooling import app_core

ROLE = "Senior Program Manager, Operations"
FOLDER = "Example-Co_Senior-Program-Manager-Operations"
REASON = "Conozco su producto por dentro y quiero intentarlo"


def _decision(env, key):
    return _db(env, "SELECT choice, reason, against FROM app_decisions WHERE key=?", (key,))


def _status(env, key):
    return _db(env, "SELECT status FROM opportunities WHERE key=?", (key,))[0][0] or None


def _gate_of(page):
    return page.split("<form class=btns method=post action=/disposicion>", 1)[1].split("</form>", 1)[0]


def _flash(page):
    return re.search(r'<p class="flash err">(.*?)</p>', page)[1]


def test_no_pasa_applies_anyway_only_with_a_reason_and_keeps_it_on_record(running, monkeypatch):
    _force_recommendation(monkeypatch, "SKIP", 0.0, ["ubicación fuera de tu lista"])
    b = running.browser
    key = _key(running, ROLE)
    # Decidir lists a «No pasa» role only when the person sent it themself
    _db_write(running, f"INSERT INTO captured_roles VALUES ('{key}', '2020-01-01', 'manual')")
    case = "/decidir?vista=todas&caso=" + urllib.parse.quote(key, safe="")
    vacancy = "/vacante?k=" + urllib.parse.quote(key, safe="")
    notes_before = _db(running, "SELECT notes_raw FROM opportunities WHERE key=?", (key,))
    for page in (b.get(case)[2], b.get(vacancy)[2]):
        gate = _gate_of(page)
        folded = gate.split("<details class=anyway>", 1)
        # The gate's own step stays the one in sight: its only Postular is folded, never filled, and says it goes against.
        assert len(folded) == 2 and "value=aplicar" not in folded[0]
        assert "<summary>Postular de todos modos</summary>" in folded[1] and "name=contra value=1" in folded[1]
        assert "class=p" not in folded[1] and "name=motivo" in folded[1]

    form = {"csrf": b.csrf(), "k": key, "d": "aplicar"}
    assert b.post("/disposicion", form)[0] == 303  # Postular without the fold's choice stays refused
    assert "usa «Postular de todos modos»" in _flash(b.get(vacancy)[2]) and _status(running, key) is None
    assert b.post("/disposicion", {**form, "contra": "1", "motivo": "  "})[0] == 303
    assert "razón de una línea para postular de todos modos" in _flash(b.get(vacancy)[2])
    assert _status(running, key) is None and _decision(running, key) == []

    assert b.post("/disposicion", {**form, "contra": "1", "motivo": REASON})[0] == 303
    assert _status(running, key) == "To Apply"
    assert _decision(running, key) == [("To Apply", REASON, "SKIP")]
    assert _db(running, "SELECT notes_raw FROM opportunities WHERE key=?", (key,)) == notes_before
    log = (running.opps / FOLDER / "README.md").read_text(encoding="utf-8")
    assert "To Apply — decidido en la app — de todos modos, contra «No pasa»" in log

    monkeypatch.setattr(app_core, "_today", lambda: "2026-11-30")  # next Sunday's letter
    letter = b.get("/embudo")[2]
    box = re.search(r"<h3>Postulaciones contra la recomendación</h3>(.*?)</div>", letter, re.S)[1]
    assert f"<b>Example Co</b> · no pasaba tu puntaje mínimo: «{REASON}»" in box
    assert "<h3>Postulaciones que necesitaron una referencia confirmada</h3>" not in letter


def test_considerar_without_a_referral_applies_anyway_from_the_deck_against_considerar(running, monkeypatch):
    _force_recommendation(monkeypatch, "CONSIDER", 68.0)
    key = _key(running, ROLE)
    form = _card_form(running, ROLE)
    assert "/mensaje?k=" in form  # Pedir referencia stays the gate's step
    assert form.split("<details class=anyway>", 1)[0].count("value=aplicar") == 0 and "name=contra value=1" in form
    refused = _decide(running, key, d="aplicar", motivo=REASON)
    assert refused["ok"] is False and "usa «Postular de todos modos»" in refused["mensaje"]
    assert _decide(running, key, d="aplicar", contra="1", motivo=REASON)["ok"] is True
    assert _decision(running, key) == [("To Apply", REASON, "CONSIDER")]


def test_a_role_that_passes_has_no_fold_and_its_postular_is_never_marked_against(running):
    b = running.browser
    key = _key(running, ROLE)
    gate = _gate_of(b.get("/vacante?k=" + urllib.parse.quote(key, safe=""))[2])
    assert "<details class=anyway>" not in gate and "<button name=d value=aplicar class=p>Postular</button>" in gate
    assert b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar", "contra": "1", "motivo": REASON})[0] == 303
    assert _decision(running, key) == [("To Apply", "", None)]


def test_por_enviars_batch_never_applies_against_the_verdict(running, monkeypatch):
    _force_recommendation(monkeypatch, "SKIP", 0.0)
    b = running.browser
    key = _key(running, ROLE)
    assert b.post("/por-enviar/postular", {"csrf": b.csrf(), "k0": key, "contra": "1", "contra0": "1",
                                           "motivo": REASON, "motivo0": REASON})[0] == 303
    assert f"No entró: Example Co · {ROLE}. No pasa tu puntaje mínimo" in b.get("/por-enviar")[2]
    assert _status(running, key) is None and _decision(running, key) == []
