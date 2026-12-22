"""The data of the cards (copiloto.situation, Labels, verify_free) and the «asistente» use the retired Tu copiloto tab
leaves priced and budgeted with no screen. Everything runs on a synthetic search, fake transports and the stub
Keychain: no network, no real data."""
import os
import time

import pytest
import yaml

from tooling import copiloto, copiloto_ui, providers, second_reader as sr
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

TODAY = "2026-12-08"
SECRET_NOTE = "mi sueldo actual es 61000 y mi jefa Marta Ibarra no sabe"


def _scored(key, company, title, score, rec, ref=""):
    return {"key": key, "company": company, "title": title, "status": "", "notes_raw": SECRET_NOTE,
            "salary": "MXN 480000", "ref_state": ref,
            "result": {"final_score": score, "recommendation": rec, "profile": "Analítica", "deltas": []}}


@pytest.fixture
def mexico_clock():
    """The card shows a booking in the viewer's own zone, so its 11:00 holds only on a Mexico City clock (CI runs in UTC)."""
    before = os.environ.get("TZ")
    os.environ["TZ"] = "America/Mexico_City"
    time.tzset()
    yield
    if before is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = before
    time.tzset()


@pytest.fixture
def search(env, monkeypatch, mexico_clock):
    """Two roles above the threshold, one below it with a confirmed referral, one applied and late, one
    technical interview booked in two days with three chosen stories."""
    interview = {"key": "i", "company": "Zafiro Labs", "title": "Líder de datos en Zafiro Labs",
                 "status": "Technical", "date_added": "2026-11-20", "folder": str(env.opps / "zafiro")}
    (env.opps / "zafiro").mkdir(parents=True)
    from tooling import prep
    prep.set_agenda(interview, "Technical", "2026-12-10", "11:00", "America/Mexico_City")
    late = {"key": "l", "company": "Cobre Norte", "title": "Analista senior", "status": "Applied",
            "date_added": "2026-11-01", "notes_raw": SECRET_NOTE}
    candidates = [_scored("a", "Marfil SA", "Analista de planeación", 82, "APPLY"),
                  _scored("b", "Ónix Corp", "Gerente de datos", 78, "APPLY"),
                  _scored("c", "Jade Group", "Jefa de operaciones", 66, "CONSIDER", ref="confirmed"),
                  _scored("d", "Ámbar", "Coordinador", 66, "CONSIDER", ref="sent")]
    hist = [{"key": "l", "status": "Applied", "snapshot_date": "2026-11-02", "op": "app-decide"},
            {"key": "i", "status": "Technical", "snapshot_date": "2026-12-01", "op": "app-decide"}]
    return copiloto.situation(candidates, [late, interview], hist, TODAY,
                              lambda row: ["Historia 1", "Historia 2", "Historia 3"] if row["key"] == "i" else [])


def test_the_situation_reads_what_waits_from_the_existing_rules(search):
    assert [c["key"] for c in search["apply"]] == ["a", "b"]  # over the threshold
    assert [c["key"] for c in search["referral"]] == ["c"]  # under it, only with the referral confirmed
    assert [(r["key"], c["label"], c["age"], over) for r, c, over in search["stuck"]] == [("l", "Postulada", 36, 22)]
    assert [(r["key"], when, days, stories) for r, _, when, days, stories in search["interviews"]] == [
        ("i", "jue 10 dic, 11:00", 2, ["Historia 1", "Historia 2", "Historia 3"])]


def test_the_assistant_is_a_use_with_a_price_a_budgeted_via_and_the_company_named(search):
    assert providers.USES["asistente"]["name"] and "asistente" in sr.BUDGET_VIAS
    assert providers.estimate("asistente", "anthropic", "claude-haiku-5-5") == pytest.approx((15000 * 0.10 + 2000 * 0.50) / 1e6)
    assert "nunca correos, nombres de personas ni grabaciones" in providers.USES["asistente"]["data"]


def test_settings_offers_no_model_choice_for_the_retired_tab(running):
    """Intent: the Tu copiloto tab is retired, so Claude y gastos lists no row for a use no screen asks with."""
    page = running.browser.get("/ajustes/claude")[2]
    assert providers.USES["asistente"]["does"] not in page and "name=uso value=\"asistente\"" not in page
    assert providers.USES["preparacion"]["does"] in page


def test_a_role_still_preparing_is_not_called_an_application_waiting_for_an_answer(env):
    preparing = {"key": "p", "company": "Lirio", "title": "Analista", "status": "To Apply", "date_added": "2026-11-01"}
    hist = [{"key": "p", "status": "To Apply", "snapshot_date": "2026-11-02", "op": "app-decide"}]
    sit = copiloto.situation([], [preparing], hist, TODAY)
    assert [c["label"] for _, c, _ in sit["stuck"]] == ["Preparando"]


@pytest.mark.parametrize("failure", [yaml.YAMLError("bad header"), TypeError("not a mapping"), OSError("gone")])
def test_a_damaged_bank_never_stops_the_home_from_counting_stories(failure, monkeypatch):
    class Prep:
        def assemble(self, row, round_name):
            raise failure
    views = copiloto_ui.Views(type("App", (), {"targets_path": None})(), Prep())
    monkeypatch.setattr(copiloto_ui.core, "find_row", lambda key, targets: {"key": key, "status": "Technical"})
    assert views.stories_for({"key": "i"}) == []


def test_last_search_reads_the_newest_report_name(tmp_path):
    for name in ("2026-12-01-discovery.json", "2026-12-05-discovery.json", "2026-12-07-triage.md"):
        (tmp_path / name).write_text("{}")
    assert copiloto.last_search(str(tmp_path)) == "2026-12-05"
    assert copiloto.last_search(str(tmp_path / "missing")) is None


def test_an_answer_that_names_a_role_label_the_visit_never_had_is_dropped():
    sent = "- vacante A · Marfil SA: «Analista»"
    kept, dropped = copiloto.verify_free("Revisa la vacante A. Revisa la vacante AAA. Revisa la vacante Z.", sent)
    assert kept == ["Revisa la vacante A."] and dropped == 2


def test_a_label_only_the_question_mentioned_is_not_one_the_visit_assigned():
    sent = "PREGUNTA ACTUAL\n¿Existe la vacante AAA?\n- vacante A · Marfil SA: «Analista»"
    answer = "Postúlate a la vacante AAA. Mira la vacante A."
    assert copiloto.verify_free(answer, sent) == (["Postúlate a la vacante AAA. Mira la vacante A."], 0)  # the text alone allows it
    assert copiloto.verify_free(answer, sent, {"vacante A"}) == (["Mira la vacante A."], 1)
    labels = copiloto.Labels()
    labels.vacancy({"key": "k", "company": "c", "title": "t"})
    labels.person_for("c", 0)
    assert labels.known() == {"vacante A", "persona 1"}
